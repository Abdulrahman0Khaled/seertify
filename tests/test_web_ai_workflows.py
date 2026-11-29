
import tests  # Isolate telemetry before importing monitored application code.
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import web_app
from cv_evidence import build_cv_evidence
from ai_service import AIService
from personalization import job_identity


class ExpandedPlatformWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = {"id": "candidate-one", "email": "one@example.com", "name": "Alice"}
        self.patches = [patch.object(web_app, "USER_SPACES", Path(self.tmp.name)),
                        patch.object(web_app, "get_current_user", side_effect=lambda: self.user),
                        patch.dict("os.environ", {"OPENROUTER_API_KEY": "", "GEMINI_API_KEY": ""})]

        for patcher in self.patches:
            patcher.start()
        self.client = web_app.app.test_client()
        web_app.save_profile(self.user, {"name": "Alice", "title": "Python Engineer", "skills": ["python"],
                "summary": "Built Python APIs.", "experience": "Built APIs at Acme between 2022 and 2024.",
                "experience_years": 2, "languages": ["English"]})
        self.jobs = [
            {"id": "first", "title": "Python Engineer", "company": "Acme", "skills": ["python"],
             "description": "Python APIs.", "location": "Riyadh", "portal": "freehire", "url": "https://example.com/jobs/one"},
            {"id": "second", "title": "Java Engineer", "company": "Beta", "skills": ["java"],
             "description": "Java services.", "location": "Jeddah", "portal": "freehire", "url": "https://example.com/jobs/two"}]

    def tearDown(self):
        for patcher in reversed(self.patches):
            patcher.stop()
        self.tmp.cleanup()

    def mock_service(self):
        patcher = patch.object(web_app, "_ai_service")
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        service = mocked.return_value
        service.status.return_value = {"enabled": True}
        return service

    def create_mock_draft(self):
        service = self.mock_service()
        _, evidence = web_app._cv_workflow_context(self.user)
        fact = next(item for item in evidence if item["section"] == "experience")
        data = {"headline": "Python Engineer", "summary": {"text": "Built Python APIs.", "evidence_ids": [fact["id"]]},
                "skills": ["python"], "sections": [{"heading": "Experience", "items": [
                    {"text": fact["text"], "evidence_ids": [fact["id"]]}]}], "missing_information": ["Add a measurable outcome."], "cautions": [], "draft": True}
        service.tailor_cv.return_value = {"ok": True, "data": data, "cached": True, "code": "ok"}
        response = self.client.post("/api/cv/drafts", json={"job": self.jobs[0], "language": "en"})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["draft"], service

    def test_cv_draft_can_be_created_edited_and_downloaded_without_changing_original(self):
        cv_dir = web_app.get_user_cv_dir(self.user)
        original = cv_dir / "cv.txt"
        original.write_text("Original candidate source", encoding="utf-8")
        profile_before = web_app.load_profile(self.user)
        draft, service = self.create_mock_draft()
        self.assertEqual(draft["status"], "needs_review")
        self.assertTrue(draft["evidence"])
        self.assertIn("one@example.com", draft["identity"]["email"])
        text = "# Python Engineer\n\nUser reviewed their actual work.\n<script>inert</script>"
        saved = self.client.put("/api/cv/drafts/" + draft["id"], json={"text": text}).json["draft"]
        self.assertEqual(saved["revision"], 2)
        self.assertTrue(saved["user_edited"])
        exported = self.client.get("/api/cv/drafts/" + draft["id"] + "/download?format=docx")
        self.assertEqual(exported.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(exported.data)) as document:
            xml = document.read("word/document.xml").decode()
        self.assertIn("one@example.com", xml)
        self.assertIn("&lt;script&gt;", xml)
        self.assertEqual(original.read_text(), "Original candidate source")
        self.assertEqual(web_app.load_profile(self.user), profile_before)
        self.assertEqual(service.tailor_cv.call_count, 1)  # Editing and downloading are entirely local.

    def test_saved_drafts_are_private_and_invalid_identifiers_are_rejected(self):
        draft, _ = self.create_mock_draft()
        self.user = {"id": "candidate-two", "email": "two@example.com", "name": "Bob"}
        self.assertEqual(self.client.get("/api/cv/drafts").json["drafts"], [])
        self.assertEqual(self.client.get("/api/cv/drafts/" + draft["id"]).status_code, 404)
        self.assertEqual(self.client.get("/api/cv/drafts/not-an-id").status_code, 400)
        self.assertEqual(self.client.put("/api/cv/drafts/" + draft["id"], json={"text": "Overwrite"}).status_code, 404)
        self.assertEqual(self.client.delete("/api/cv/drafts/" + draft["id"]).status_code, 404)

    def test_draft_can_be_deleted_without_affecting_the_original_profile(self):
        draft, service = self.create_mock_draft()
        original = web_app.load_profile(self.user)
        response = self.client.delete("/api/cv/drafts/" + draft["id"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/cv/drafts").json["drafts"], [])
        self.assertEqual(self.client.get("/api/cv/drafts/" + draft["id"]).status_code, 404)
        self.assertEqual(web_app.load_profile(self.user), original)
        self.assertEqual(service.tailor_cv.call_count, 1)

    def test_full_draft_library_blocks_generation_before_any_paid_call(self):
        service = self.mock_service()
        with patch.object(web_app, "_cv_draft_store") as store:
            store.return_value.has_capacity.return_value = False
            response = self.client.post("/api/cv/drafts", json={})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json["code"], "DRAFT_LIMIT")
        service.tailor_cv.assert_not_called()

    def test_unknown_evidence_cannot_be_saved_even_if_provider_claims_success(self):
        service = self.mock_service()
        service.tailor_cv.return_value = {"ok": True, "data": {"headline": "Engineer", "summary": {
            "text": "Fictional credentials", "evidence_ids": ["unknown-source"]}, "skills": [], "sections": [],
            "missing_information": [], "cautions": []}}
        response = self.client.post("/api/cv/drafts", json={})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json["code"], "DRAFT_NOT_SAVED")
        self.assertEqual(self.client.get("/api/cv/drafts").json["drafts"], [])

    def test_cv_review_uses_server_candidate_evidence_and_no_client_profile_override(self):
        service = self.mock_service()
        service.review_cv.return_value = {"ok": True, "data": {"summary": "Improve clear evidence."}}
        response = self.client.post("/api/cv/review", json={"profile": {"skills": ["fictional"]}, "job": self.jobs[0]})
        self.assertEqual(response.status_code, 200)
        profile = service.review_cv.call_args.args[1]
        self.assertEqual(profile["skills"], ["python"])
        self.assertTrue(service.review_cv.call_args.kwargs["evidence"])

    def test_targeted_draft_is_blocked_by_a_confirmed_language_mismatch(self):
        service = self.mock_service()
        job = {**self.jobs[0], "description": "Fluency in Danish is required."}
        response = self.client.post("/api/cv/drafts", json={"job": job})
        self.assertEqual(response.status_code, 422)
        service.tailor_cv.assert_not_called()

    def test_missing_key_does_not_fabricate_cv_review_or_generated_resume(self):
        for route in ("/api/cv/review", "/api/cv/drafts"):
            response = self.client.post(route, json={})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json["ok"])
            self.assertEqual(response.json["code"], "not_configured")
        self.assertEqual(self.client.get("/api/cv/drafts").json["drafts"], [])

    def test_comparison_fallback_is_honest_and_excludes_hard_mismatches(self):
        web_app.save_profile(self.user, {**web_app.load_profile(self.user), "desired_locations": ["Riyadh"]})
        response = self.client.post("/api/jobs/compare", json={"jobs": self.jobs})
        self.assertEqual(response.status_code, 200)
        data = response.json["data"]
        rows = {row["job"]["company"]: row for row in data["comparisons"]}
        self.assertEqual(rows["Beta"]["fit_band"], "Blocked")
        self.assertIsNone(rows["Beta"]["score"])
        self.assertNotIn(rows["Beta"]["job_id"], data["recommended_order"])
        self.assertEqual(rows["Acme"]["score_source"], "local_estimate")
        self.assertFalse(response.json["ai"]["used"])
        self.assertEqual(rows["Acme"]["job"]["id"], "first")
        self.assertEqual(rows["Acme"]["job"]["job_id"], "first")

    def test_comparison_is_one_batched_paid_action_and_keeps_uncertainty(self):
        service = self.mock_service()
        def compare(user_id, profile, jobs, **options):
            self.assertEqual(len(jobs), 2)
            rows = [{"job_id": job["id"], "score": None, "fit_band": "Needs review",
                     "scores": {"technical": 90, "experience": 70, "behavioral": None, "career": 90},
                     "language_gate": "UNKNOWN", "location_gate": "UNKNOWN", "eligibility_gate": "UNKNOWN"} for job in jobs]
            return {"ok": True, "data": {"comparisons": rows, "recommended_order": [job["id"] for job in jobs], "summary": "Culture is unverified."}, "cached": False}
        service.compare_jobs.side_effect = compare
        response = self.client.post("/api/jobs/compare", json={"jobs": self.jobs, "priorities": "Learning opportunities"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ai"]["used"])
        self.assertIsNone(response.json["data"]["comparisons"][0]["score"])
        self.assertEqual(service.compare_jobs.call_count, 1)
        service.evaluate.assert_not_called()

    def test_comparison_validates_count_and_duplicates_before_paid_requests(self):
        service = self.mock_service()
        for jobs in ([self.jobs[0]], [self.jobs[0], self.jobs[0]], self.jobs * 3):
            self.assertEqual(self.client.post("/api/jobs/compare", json={"jobs": jobs}).status_code, 400)
        service.compare_jobs.assert_not_called()

    def test_search_refinement_returns_suggestions_without_running_a_search(self):
        service = self.mock_service()
        service.refine_search.return_value = {"ok": True, "data": {"positions": ["Python Engineer"], "keywords": ["APIs"], "rationale": "Use your API experience", "missing_information": []}}
        with patch.object(web_app, "run_searches") as search:
            response = self.client.post("/api/search/refine", json={"request_text": "ابحث عن وظائف تناسب خبرتي في بناء APIs"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["data"]["positions"], ["Python Engineer"])
        search.assert_not_called()
        self.assertEqual(web_app.load_profile(self.user)["skills"], ["python"])

    def test_real_service_accepts_achievements_languages_and_saves_grounded_sources(self):
        profile = {**web_app.load_profile(self.user), "achievements": "Reduced deployment errors through automated API checks.",
                   "languages": ["English (C1)"]}
        web_app.save_profile(self.user, profile)
        def generate(config, payload):
            context = json.loads(payload["messages"][1]["content"])["untrusted_task_data"]
            source = next(item for item in context["evidence"] if item["section"] == "achievements")
            language = next(item for item in context["evidence"] if item["section"] == "languages")
            data = {"headline": "Python Engineer", "summary": {"text": source["text"], "evidence_ids": [source["id"]]},
                    "skills": ["python"], "sections": [{"heading": "Languages", "items": [
                        {"text": language["text"], "evidence_ids": [language["id"]]}]}],
                    "missing_information": [], "cautions": []}
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data)}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 100, "cost": 0.0001}}
        with patch.dict("os.environ", {"AI_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "test-local-provider-key"}), patch.object(AIService, "_post", side_effect=generate) as post:
            response = self.client.post("/api/cv/drafts", json={"language": "en"})
            self.assertEqual(response.status_code, 200, response.json)
            self.assertTrue(response.json["ok"], response.json)
            self.assertTrue(response.json["ai"]["used"])
            self.assertTrue(response.json["draft"]["evidence"])
            self.assertEqual(post.call_count, 1)

    def test_comparison_failure_is_retained_when_reusing_job_for_cv_tailoring(self):
        job = {**self.jobs[0], "evaluation": {"eligibility_gate": "FAIL"}}
        service = self.mock_service()
        response = self.client.post("/api/cv/drafts", json={"job": job})
        self.assertEqual(response.status_code, 422)
        service.tailor_cv.assert_not_called()


class CandidateEvidenceTests(unittest.TestCase):
    def test_ids_are_stable_and_contact_details_are_not_sent(self):
        profile = {"name": "Alice Example", "title": "Python Engineer", "skills": ["python"],
                   "experience": "Alice Example built APIs in 2022. Contact alice@example.com +201012345678"}
        first, second = build_cv_evidence(profile), build_cv_evidence(profile)
        self.assertEqual(first, second)
        all_text = " ".join(item["text"] for item in first)
        self.assertNotIn("alice@example.com", all_text)
        self.assertNotIn("+201012345678", all_text)
        self.assertNotIn("Alice Example", all_text)
        self.assertIn("2022", all_text)

    def test_job_requirements_are_never_used_as_candidate_evidence(self):
        profile = {"title": "Python Engineer", "skills": ["python"]}
        cv = "Languages\nEnglish\nExperience\nEngineer at Acme, 2022 - 2024\nBuilt Python APIs\nEducation\nBSc Computer Science"
        evidence = build_cv_evidence(profile, cv)
        self.assertTrue(any("Acme" in item["text"] for item in evidence))
        self.assertTrue(any(item["section"] == "languages" and "English" in item["text"] for item in evidence))
        self.assertLessEqual(len(evidence), 40)


if __name__ == "__main__":
    unittest.main()

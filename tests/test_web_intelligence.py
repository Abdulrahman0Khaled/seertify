
import tests  # Isolate telemetry before importing monitored application code.
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from app_config import load_environment
from personalization import PreferenceStore, job_identity, normalize_queries, safe_url
from search_sources import build_commands


class IntelligentPlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.user = {"id": "candidate-a", "email": "a@example.com", "name": "Alice"}
        self.other = {"id": "candidate-b", "email": "b@example.com", "name": "Bob"}
        self.patches = [patch.object(web_app, "USER_SPACES", self.root),
                        patch.object(web_app, "MARKET_DB", self.root / "market.sqlite3"),
                        patch.object(web_app, "get_current_user", side_effect=lambda: self.user),
                        patch.dict("os.environ", {"OPENROUTER_API_KEY": "", "GEMINI_API_KEY": ""})]

        for p in self.patches:
            p.start()
        self.client = web_app.app.test_client()
        self.job = {"id": "job-1", "title": "Python Engineer", "company": "Acme", "location": "Riyadh, Saudi Arabia",
                    "description": "Develop Python APIs with Flask.", "skills": ["python", "flask"],
                    "url": "https://example.com/jobs/1", "portal": "freehire", "work_mode": "onsite"}
        web_app.save_profile(self.user, {"title": "Python Engineer", "skills": ["python", "flask"], "experience_years": 4})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_multiple_positions_union_deduplicates_and_obeys_selected_city(self):
        outside = {**self.job, "id": "outside", "url": "https://example.com/jobs/2", "location": "Jeddah, Saudi Arabia"}
        duplicate = {**self.job, "search_query": "Flask Developer"}
        with patch.object(web_app, "run_searches", return_value=([{**self.job, "search_query": "Python Engineer"}, duplicate, outside], [], 0)) as run:
            response = self.client.post("/api/search", json={"portal": "freehire", "queries": ["Python Engineer", "Flask Developer"], "locations": ["Riyadh"]})
        self.assertEqual(response.status_code, 200)
        data = response.json
        self.assertEqual(len(run.call_args.args[1]), 2)
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["matched_queries"], ["Flask Developer", "Python Engineer"])
        self.assertEqual(data["meta"]["locations_used"], ["Riyadh"])

    def test_one_click_search_uses_real_profile_without_api_key(self):
        with patch.object(web_app, "run_searches", return_value=([self.job], [], 0)):
            response = self.client.post("/api/search", json={"portal": "freehire", "personalized": True})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Python Engineer", response.json["meta"]["queries_used"])
        self.assertFalse(response.json["ai"]["used"])

    def test_no_profile_personalized_search_explains_required_context(self):
        web_app.save_profile(self.user, {"title": "", "skills": []})
        response = self.client.post("/api/search", json={"portal": "freehire", "personalized": True})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json["code"], "PROFILE_REQUIRED")

    def test_explicit_positions_skip_planning_and_location_expansion(self):
        with patch.object(web_app, "_ai_service") as ai, patch.object(web_app, "run_searches", return_value=([self.job], [], 0)):
            response = self.client.post("/api/search", json={"portal": "freehire", "personalized": True, "queries": ["Accountant"], "locations": ["Riyadh"]})
        # لا تخطيط (استعلام صريح) ولا ترتيب بالموديل (اختياري الآن) ⇒ لا استدعاء
        # ذكاء في المسار الافتراضي، فالترتيب حتمي وفوري.
        ai.assert_not_called()
        self.assertEqual(response.json["meta"]["queries_used"], ["Accountant"])
        self.assertEqual(response.json["meta"]["locations_used"], ["Riyadh"])

    def test_invalid_search_input_rejected_before_sources_are_called(self):
        for body in ({"queries": ["role"] * 2 + ["b", "c", "d", "e"]}, {"limit": 500},
                     {"locations": [{"city": "Riyadh"}]}, {"remote": "any-invalid"}, ["query"]):
            with self.subTest(body=body), patch.object(web_app, "run_searches") as sources:
                self.assertEqual(self.client.post("/api/search", json=body).status_code, 400)
                sources.assert_not_called()

    def test_bookmarks_survive_new_store_and_are_private(self):
        created = self.client.post("/api/bookmarks", json=self.job).json["bookmark"]
        self.assertEqual(created["id"], job_identity(self.job))
        self.assertEqual(len(PreferenceStore(self.root / self.user["id"]).bookmarks()), 1)
        self.user = self.other
        self.assertEqual(self.client.get("/api/bookmarks").json["bookmarks"], [])
        self.assertEqual(self.client.delete("/api/bookmarks/" + created["id"]).status_code, 404)

    def test_bookmarks_are_idempotent_and_can_be_removed(self):
        self.client.post("/api/bookmarks", json=self.job)
        self.client.post("/api/bookmarks", json={**self.job, "url": self.job["url"] + "?utm_source=ads"})
        saved = self.client.get("/api/bookmarks").json["bookmarks"]
        self.assertEqual(len(saved), 1)
        self.assertEqual(self.client.delete("/api/bookmarks/" + saved[0]["id"]).status_code, 200)
        self.assertEqual(self.client.get("/api/bookmarks").json["bookmarks"], [])

    def test_bookmark_without_portal_id_retains_identity_on_roundtrip(self):
        job = {"title": "Engineer", "company": "ACME", "location": "Remote"}
        identity = job_identity(job)
        job.update({"id": identity, "bookmark_id": identity})
        saved = self.client.post("/api/bookmarks", json=job).json["bookmark"]
        self.assertEqual(saved["id"], identity)
        self.assertEqual(job_identity(saved), identity)

    def test_activity_learns_interests_only_and_reset_preserves_bookmarks(self):
        self.client.post("/api/bookmarks", json=self.job)
        preferences = self.client.get("/api/preferences").json
        self.assertGreater(preferences["history_count"], 0)
        self.assertEqual(web_app.load_profile(self.user)["skills"], ["python", "flask"])
        self.client.post("/api/preferences", json={"reset_history": True})
        self.assertEqual(self.client.get("/api/preferences").json["history_count"], 0)
        self.assertEqual(len(self.client.get("/api/bookmarks").json["bookmarks"]), 1)

    def test_disabling_learning_prevents_new_events_and_ignores_old_signals(self):
        self.client.post("/api/activity", json={"type": "view", "job": self.job})
        self.client.post("/api/preferences", json={"personalization_enabled": False})
        self.client.post("/api/activity", json={"type": "apply", "job": self.job})
        store = PreferenceStore(self.root / self.user["id"])
        self.assertEqual(store.memory()["roles"], [])
        self.assertEqual(store.preferences()["history_count"], 0)
        self.client.post("/api/preferences", json={"personalization_enabled": True})
        self.assertEqual(store.preferences()["history_count"], 1)

    def test_dismissed_jobs_are_omitted_from_personalized_results(self):
        self.client.post("/api/activity", json={"type": "dismiss", "job": self.job})
        with patch.object(web_app, "run_searches", return_value=([self.job], [], 0)):
            results = self.client.post("/api/search", json={"portal": "freehire", "personalized": True, "queries": ["Python"], "match_location": False}).json["results"]
        self.assertEqual(results, [])

    def test_partial_source_failure_keeps_successful_results(self):
        warning = {"query": "Flask", "code": "SOURCE_TIMEOUT", "message": "Temporary timeout"}
        with patch.object(web_app, "run_searches", return_value=([self.job], [warning], 1)):
            data = self.client.post("/api/search", json={"portal": "freehire", "queries": ["Python", "Flask"]}).json
        self.assertEqual(len(data["results"]), 1)
        public_warning, = data["meta"]["warnings"]
        self.assertEqual(public_warning["portal"], "freehire")
        self.assertEqual(public_warning["query"], warning["query"])
        self.assertEqual(public_warning["code"], warning["code"])
        self.assertIn("مدير المنصة", public_warning["message"])
        self.assertNotIn("Temporary timeout", public_warning["message"])

    def test_different_skills_do_not_match_by_substring(self):
        fit = web_app.evaluate_job_match("JavaScript Developer", "Acme", "JavaScript development", ["javascript"],
                                         {"skills": ["java"], "title": "Java Developer", "experience_years": 3})
        self.assertNotIn("javascript", fit["matched_skills"])

    def test_local_matching_exposes_missing_evidence_without_inventing_dimensions(self):
        fit = web_app.evaluate_job_match("Python Engineer", "Acme", "Python APIs", ["python"],
                                         {"skills": ["python"], "title": "Python Engineer"})
        self.assertIsInstance(fit["score"], int)  # Ordering remains available and explicitly heuristic.
        self.assertEqual(fit["score_kind"], "heuristic_ranking")
        self.assertIsNone(fit["behavior_score"])
        self.assertIsNone(fit["exp_score"])
        self.assertIn("behavioral", fit["unknown_dimensions"])
        self.assertIn("experience", fit["unknown_dimensions"])
        self.assertEqual(fit["confidence"], "low")
        self.assertTrue(fit["limitations"])

    def test_local_matching_without_candidate_or_posting_is_unknown_not_a_low_fit(self):
        cases = [("Python Engineer", "Python required", ["python"], {}),
                 ("", "", [], {"skills": ["python"], "title": "Python Engineer"})]
        for title, description, skills, profile in cases:
            with self.subTest(profile=profile):
                fit = web_app.evaluate_job_match(title, "Acme", description, skills, profile)
                self.assertIsNone(fit["score"])
                self.assertEqual(fit["fit_band"], "Needs review")

    def test_invalid_experience_and_unknown_location_cannot_become_match_strengths(self):
        for experience in (None, "invalid", float("nan"), float("inf"), True):
            with self.subTest(experience=experience):
                fit = web_app.evaluate_job_match("Senior Python Engineer", "Acme", "Python APIs", ["python"],
                                                 {"skills": ["python"], "experience_years": experience, "location": "Riyadh"})
                self.assertIsNone(fit["exp_score"])
                self.assertIsNone(fit["location_score"])
                self.assertFalse(any("موقع الوظيفة متوافق" in text for text in fit["strengths"]))

    def test_ai_unknown_dimensions_are_not_replaced_with_local_numbers(self):
        semantic = {"job_id": "job-1", "scores": {"technical": 95, "experience": None, "behavioral": None, "career": 80},
                    "eligibility_gate": "UNKNOWN", "language_gate": "UNKNOWN", "location_gate": "UNKNOWN", "score": None,
                    "strengths": ["Python"], "gaps": ["Experience unknown"], "recommendation": "Review the missing evidence", "confidence": "high"}
        with patch.object(web_app, "_ai_service") as service:
            service.return_value.status.return_value = {"enabled": True}
            service.return_value.evaluate.return_value = {"ok": True, "data": {"evaluations": [semantic]}, "cached": False, "code": "ok"}
            response = self.client.post("/api/evaluate", json=self.job)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json["score"])
        self.assertIsNone(response.json["exp_score"])
        self.assertIsNone(response.json["behavior_score"])
        self.assertEqual(response.json["tech_score"], 95)
        self.assertEqual(response.json["score_source"], "insufficient_evidence")
        self.assertEqual(response.json["fit_band"], "Needs review")
        self.assertEqual(response.json["confidence"], "low")

    def test_local_cover_does_not_invent_accomplishments(self):
        response = self.client.post("/api/generate-cover-letter", json={"job": self.job, "language": "en"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["ai"]["used"])
        self.assertIn("[Add a real example", response.json["cover_letter"])
        self.assertNotIn("my teams", response.json["cover_letter"])
        self.assertTrue(response.json["cautions"])

    def test_language_requirement_blocks_drafting_even_without_llm(self):
        web_app.save_profile(self.user, {**web_app.load_profile(self.user), "languages": ["English"]})
        job = {**self.job, "description": "Fluency in Danish is required. Develop Python APIs."}
        response = self.client.post("/api/generate-cover-letter", json=job)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json["code"], "REQUIREMENTS_NOT_MET")

    def test_unknown_languages_remain_unknown_rather_than_a_false_failure(self):
        job = {**self.job, "description": "Fluency in English is required."}
        response = self.client.post("/api/evaluate", json=job)
        self.assertEqual(response.json["language_gate"], "UNKNOWN")

    def test_personalized_queries_do_not_teach_generated_preferences(self):
        with patch.object(web_app, "run_searches", return_value=([self.job], [], 0)):
            self.client.post("/api/search", json={"portal": "freehire", "personalized": True, "match_location": False})
        self.assertEqual(PreferenceStore(self.root / self.user["id"]).memory()["roles"], [])

    def test_requirements_at_tail_of_long_description_are_preserved(self):
        text = "Python engineering " * 1600 + "Fluency in Danish is required."
        web_app.save_profile(self.user, {**web_app.load_profile(self.user), "languages": ["English"]})
        response = self.client.post("/api/evaluate", json={**self.job, "description": text})
        self.assertEqual(response.json["language_gate"], "FAIL")

    def test_missing_llm_key_leaves_interview_explicitly_unconfigured(self):
        response = self.client.post("/api/interview", json={"job": self.job})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["ok"])
        self.assertEqual(response.json["code"], "not_configured")
        self.assertNotIn("API_KEY", json.dumps(self.client.get("/api/ai/status").json))

    def test_profile_rejects_nonlist_skills_and_preserves_unknown_experience(self):
        for skills in (42, {"python": True}, ["python", {"name": "flask"}]):
            self.assertEqual(self.client.post("/api/profile", json={"skills": skills}).status_code, 400)
        self.assertEqual(self.client.post("/api/profile", json={"experience_years": None}).status_code, 200)
        self.assertIsNone(self.client.get("/api/profile").json["experience_years"])

    def test_full_job_detail_is_loaded_without_fetching_supplied_url(self):
        with patch.object(web_app, "run_detail", return_value={"body": "<script>steal()</script><p>Python engineering.</p><p>English required.</p>"}) as detail:
            response = self.client.post("/api/jobs/detail", json={"job": self.job})
        self.assertTrue(response.json["available"])
        self.assertNotIn("steal", response.json["job"]["description"])
        self.assertIn("English required", response.json["job"]["description"])
        self.assertEqual(detail.call_args.args, (web_app.ROOT, "freehire", "job-1"))

    def test_job_detail_failure_preserves_current_job(self):
        with patch.object(web_app, "run_detail", side_effect=RuntimeError("Unavailable")):
            response = self.client.post("/api/jobs/detail", json={"job": self.job})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["available"])
        self.assertEqual(response.json["job"]["title"], self.job["title"])

    def test_openrouter_success_is_used_and_local_hard_gate_is_preserved(self):
        semantic = {"job_id": "job-1", "scores": {"technical": 95, "experience": 95, "behavioral": 75, "career": 95},
                    "eligibility_gate": "UNKNOWN", "language_gate": "PASS", "location_gate": "PASS", "score": 92,
                    "strengths": ["Relevant Python experience"], "gaps": [], "recommendation": "Apply", "confidence": "high"}
        with patch.object(web_app, "_ai_service") as service:
            service.return_value.status.return_value = {"enabled": True}
            service.return_value.evaluate.return_value = {"ok": True, "data": {"evaluations": [semantic]}, "cached": True, "code": "ok"}
            data = self.client.post("/api/evaluate", json=self.job).json
            self.assertEqual(data["score"], 92)
            self.assertEqual(data["method"], "ai_semantic")
            self.assertTrue(data["ai"]["cached"])
            web_app.save_profile(self.user, {**web_app.load_profile(self.user), "desired_locations": ["Jeddah"]})
            data = self.client.post("/api/evaluate", json=self.job).json
            self.assertEqual(data["score"], 0)
            self.assertEqual(data["location_gate"], "FAIL")

    def test_tracker_save_defaults_to_draft_without_fake_document_paths(self):
        data = self.client.post("/api/tracker", json={"company": "Acme", "role": "Engineer"}).json["application"]
        self.assertEqual(data["status"], "drafted")
        self.assertEqual(data["cv_file"], "")
        self.assertEqual(data["cover_letter_file"], "")


class SearchAdapterTests(unittest.TestCase):
    def commands(self, portal, positions=None, locations=None):
        return build_commands(web_app.ROOT, portal, positions or ["Python Engineer"], locations or [], "", "", 10, 2,
                              web_app.parse_search_location, web_app.ISO_TO_COUNTRY_NAME)

    def test_each_portal_uses_its_documented_keyword_and_pagination_flags(self):
        for portal, flag in (("freehire", "--query"), ("linkedin", "--query"), ("jobindex", "--query"),
                             ("jobnet", "--search-string"), ("jobdanmark", "--text"), ("jobbank", "--key")):
            with self.subTest(portal=portal):
                command = self.commands(portal)[0][1]
                self.assertEqual(command[command.index(flag) + 1], "Python Engineer")
                self.assertEqual("--page" in command, portal != "jobbank")

    def test_linkedin_fetches_each_selected_city(self):
        commands = self.commands("linkedin", locations=["Riyadh", "Dammam", "Remote"])
        self.assertEqual(len(commands), 3)
        locations = [command[command.index("--location") + 1] for _, command in commands]
        self.assertTrue(any("Riyadh" in loc for loc in locations))
        self.assertTrue(any("Dammam" in loc for loc in locations))
        self.assertIn("Remote", locations)

    def test_freehire_country_and_city_are_both_scoped(self):
        command = self.commands("freehire", locations=["Riyadh"])[0][1]
        self.assertIn("--city", command)
        self.assertIn("--country", command)
        self.assertIn("SA", command)

    def test_urls_disallow_active_content_credentials_and_control_characters(self):
        for url in ("javascript:alert(1)", "https://user:secret@example.com", "https://example.com/\nfoo", "//example.com"):
            self.assertEqual(safe_url(url), "")
        self.assertEqual(safe_url("https://example.com/jobs/1"), "https://example.com/jobs/1")

    def test_queries_are_normalized_without_losing_multiword_titles(self):
        self.assertEqual(normalize_queries("Python Engineer، DevOps Engineer\npython engineer"), ["Python Engineer", "DevOps Engineer"])

    def test_env_loader_preserves_deployment_values_and_never_executes_substitutions(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"TEST_AI_EXISTING": "deployed"}):
            path = Path(tmp) / ".env"
            path.write_text("TEST_AI_EXISTING=file\nTEST_AI_LITERAL='$(echo secret)'\n", encoding="utf-8")
            load_environment(path)
            import os
            self.assertEqual(os.environ["TEST_AI_EXISTING"], "deployed")
            self.assertEqual(os.environ["TEST_AI_LITERAL"], "$(echo secret)")

    def test_spoken_language_is_not_inferred_from_project_dataset(self):
        from cv_parser import parse_cv
        parsed = parse_cv("Alice Engineer\nPython Developer\nProjects\nProcessed German and Arabic datasets for classification.")
        self.assertEqual(parsed["languages"], [])

    def test_language_section_and_explicit_proficiency_are_recognized(self):
        from cv_parser import parse_cv
        self.assertEqual(parse_cv("Alice\nLanguages: English, Arabic\nSkills: Python")["languages"], ["English", "Arabic"])
        self.assertEqual(parse_cv("Alice\nFluent in German\nPython Developer")["languages"], ["German"])


if __name__ == "__main__":
    unittest.main()

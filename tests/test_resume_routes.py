"""Real Flask/SQLite/document journeys using synthetic users and bounded mocks."""
import tests
import copy
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import web_app
from ai_service import AIConfig, AIService
from resume_model import make_evidence, validate_resume
from resume_store import ResumeStore


class ResumeRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.user = {"id": "studio-alice", "email": "alice@example.invalid", "name": "Synthetic Alice"}
        self.current_user = self.user
        self.patches = [patch.object(web_app, "USER_SPACES", self.root / "users"),
                        patch.object(web_app, "get_current_user", side_effect=lambda: self.current_user),
                        patch.dict(os.environ, {"JOB_ARCHIVE_DB": str(self.root / "jobs.sqlite3")})]
        for item in self.patches:
            item.start()
        self.client = web_app.app.test_client()
        self.document = validate_resume({"language": "ar", "basics": {
            "name": "سارة التجريبية", "label": "مهندسة Python", "email": "sara@example.invalid",
            "phone": "+966 500000000", "summary": "Built APIs with Python", "location": "الرياض"},
            "work": [{"name": "Synthetic & Co", "position": "Engineer", "startDate": "2021-02",
                      "endDate": "2024-10", "highlights": ["Built APIs with Python"],
                      "results": ["Reduced processing time by 20%"]}],
            "skills": [{"name": "Python"}], "education": [{"institution": "جامعة تجريبية", "area": "هندسة"}]})
        self.fake_ai = Mock()
        self.fake_ai.resume_ocr_status.return_value = {"enabled": False}
        self.fake_ai.rewrite_resume_fragment.return_value = {"ok": True, "usage": {"charged": False},
            "data": {"proposed_text": "Developed APIs using Python", "reason": "Clearer wording",
                     "questions": [], "evidence_ids": ["ev-1"]}}
        self.patches.append(patch.object(web_app, "_ai_service", return_value=self.fake_ai))
        self.patches[-1].start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def create(self, document=None):
        response = self.client.post("/api/resumes", json={"title": "Synthetic master", "document": document or self.document})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def test_job_picker_excludes_duplicates_for_title_and_company_searches(self):
        archive = web_app._job_archive()
        archive.record([{"id": key, "title": "Engineer", "company": "Acme", "location": "Riyadh"}
                        for key in ("original", "duplicate")])
        archive.dedupe_mark()
        for query in ("", "Engineer", "Acme"):
            response = self.client.get("/api/resumes/jobs", query_string={"q": query})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json["jobs"]), 1)
        # Existing saved references to either ID remain addressable in the archive.
        with archive._connect() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)

    def test_crud_history_restore_and_no_profile_overwrite(self):
        original_profile = web_app.load_profile(self.user)
        item = self.create()
        self.assertTrue(item["document"]["evidence"])
        document = copy.deepcopy(item["document"])
        document["basics"]["label"] = "مهندسة برمجيات"
        updated = self.client.patch(f"/api/resumes/{item['id']}", json={"document": document, "revision": 1})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["revision"], 2)
        versions = self.client.get(f"/api/resumes/{item['id']}/versions").json["versions"]
        self.assertEqual([x["revision"] for x in versions], [2, 1])
        restored = self.client.post(f"/api/resumes/{item['id']}/restore", json={"revision": 2, "restore_revision": 1})
        self.assertEqual(restored.json["document"]["basics"]["label"], self.document["basics"]["label"])
        self.assertEqual(restored.json["revision"], 3)
        self.assertEqual(web_app.load_profile(self.user), original_profile)
        self.assertEqual(self.client.delete(f"/api/resumes/{item['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/resumes/{item['id']}").status_code, 404)

    def test_source_import_download_verify_without_ai_or_profile_change(self):
        blob = ("Synthetic User\nPython Engineer\nsynthetic@example.invalid\n"
                "Summary\nBuilt internal Python tools for reporting and data processing.\n"
                "Experience\nEngineer at Synthetic Company\n2020 - 2024\n"
                "Skills\nPython, SQL, Flask\n").encode()
        profile = web_app.load_profile(self.user)
        response = self.client.post("/api/resumes/import", data={"file": (io.BytesIO(blob), "resume.txt")},
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 201, response.json)
        item = response.json
        self.assertTrue(all(x["status"] == "extracted_unconfirmed" for x in item["document"]["evidence"]))
        source = item["sources"][0]
        download = self.client.get(f"/api/resumes/{item['id']}/sources/{source['source_id']}")
        self.assertEqual(download.data, blob)
        verified = self.client.post(f"/api/resumes/{item['id']}/verify", json={"confirmed": True, "revision": 1})
        self.assertEqual(verified.status_code, 200, verified.json)
        self.assertTrue(all(x["status"] == "verified" for x in verified.json["document"]["evidence"]))
        self.assertEqual(web_app.load_profile(self.user), profile)
        self.fake_ai.rewrite_resume_fragment.assert_not_called()

    def test_json_import_resets_trust_even_when_source_claims_verified(self):
        doc = copy.deepcopy(self.document)
        doc["evidence"] = make_evidence(doc, "verified", "user")
        response = self.client.post("/api/resumes/import", data={"file": (
            io.BytesIO(json.dumps(doc).encode()), "resume.json")}, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 201, response.json)
        self.assertTrue(all(x["status"] == "extracted_unconfirmed" for x in response.json["document"]["evidence"]))

    def test_archive_job_is_snapshotted_and_master_preserved(self):
        item = self.create()
        archive = web_app._job_archive()
        with archive._connect() as connection:
            connection.execute("INSERT INTO jobs(job_id,title,company,description) VALUES(?,?,?,?)",
                               ("saved-1", "Python Engineer", "Synthetic Employer", "Python and SQL required"))
        listed = self.client.get("/api/resumes/jobs?q=Python")
        self.assertEqual(listed.json["jobs"][0]["job_id"], "saved-1")
        tailored = self.client.post(f"/api/resumes/{item['id']}/tailor", json={"revision": 1, "job_id": "saved-1"})
        self.assertEqual(tailored.status_code, 201, tailored.json)
        self.assertEqual(tailored.json["parent_id"], item["id"])
        self.assertEqual(tailored.json["job_target"]["source_cv_id"], item["id"])
        self.assertEqual(tailored.json["job_target"]["source_cv_revision"], 1)
        self.assertEqual(tailored.json["job_target"]["description"], "Python and SQL required")
        self.assertEqual(tailored.json["job_target"]["source"], "existing_job_archive")
        with archive._connect() as connection:
            connection.execute("UPDATE jobs SET description='Changed after snapshot' WHERE job_id='saved-1'")
        fresh = self.client.get(f"/api/resumes/{tailored.json['id']}").json
        self.assertEqual(fresh["job_target"]["description"], "Python and SQL required")
        self.assertEqual(self.client.get(f"/api/resumes/{item['id']}").json["revision"], 1)
        self.assertEqual(len(self.client.get("/api/resumes").json["resumes"]), 2)

    def test_ai_proposal_accept_and_reject_are_real_local_edits(self):
        item = self.create()
        route = f"/api/resumes/{item['id']}"
        proposal = self.client.post(route + "/suggest", json={"revision": 1, "use_ai": True, "field_path": "basics.summary"})
        self.assertEqual(proposal.status_code, 201, proposal.json)
        self.assertEqual(self.client.get(route).json["document"]["basics"]["summary"], "Built APIs with Python")
        accepted = self.client.post(route + "/suggestions/" + proposal.json["suggestion"]["id"],
            json={"revision": 1, "decision": "accept", "proposed_text": "Developed APIs using Python"})
        self.assertEqual(accepted.status_code, 200, accepted.json)
        self.assertEqual(accepted.json["revision"], 2)
        expected = copy.deepcopy(item["document"])
        actual = accepted.json["document"]
        self.assertEqual(actual["basics"]["summary"], "Developed APIs using Python")
        for key in ("work", "education", "certificates", "projects", "skills"):
            self.assertEqual(actual[key], expected[key])
        verified = self.client.post(route + "/verify", json={"revision": 2, "confirmed": True})
        self.assertEqual(verified.status_code, 200, verified.json)
        self.fake_ai.rewrite_resume_fragment.return_value["data"]["proposed_text"] = "Developed APIs with Python"
        proposal = self.client.post(route + "/suggest", json={"revision": 3, "use_ai": True, "field_path": "basics.summary"})
        self.assertEqual(proposal.status_code, 201, proposal.json)
        rejected = self.client.post(route + "/suggestions/" + proposal.json["suggestion"]["id"],
            json={"revision": 3, "decision": "reject", "proposed_text": "ignored"})
        self.assertEqual(rejected.status_code, 200, rejected.json)
        self.assertEqual(rejected.json["revision"], 3)

    def test_unsupported_ai_proposal_does_not_change_revision(self):
        item = self.create()
        self.fake_ai.rewrite_resume_fragment.return_value["data"]["proposed_text"] = "Led Kubernetes migration saving 45%"
        result = self.client.post(f"/api/resumes/{item['id']}/suggest", json={"revision": 1,
            "use_ai": True, "field_path": "basics.summary"})
        self.assertEqual(result.status_code, 422)
        self.assertEqual(self.client.get(f"/api/resumes/{item['id']}").json["revision"], 1)

    def test_real_docx_export_and_all_text_formats_roundtrip(self):
        doc = copy.deepcopy(self.document)
        doc["basics"]["summary"] = 'Built "Python" tools & APIs <with> care.'
        item = self.create(doc)
        for fmt in ("docx", "txt", "json", "html", "md"):
            with self.subTest(format=fmt):
                rendered = self.client.post(f"/api/resumes/{item['id']}/render", json={"revision": 1, "format": fmt})
                self.assertEqual(rendered.status_code, 201, rendered.json)
                self.assertNotEqual(rendered.json["validation"]["status"], "failed")
                download = self.client.get(rendered.json["download_url"])
                self.assertEqual(download.status_code, 200)
                self.assertIn("attachment", download.headers["Content-Disposition"])
                self.assertIn("no-store", download.headers["Cache-Control"])
                self.assertIn("Synthetic & Co", rendered.json["validation"]["extracted_text"])

    def test_pdf_unavailable_is_explicit_failure_and_no_export(self):
        item = self.create()
        with patch.dict(os.environ, {"RESUME_GOTENBERG_URL": ""}), patch("resume_documents.shutil.which", return_value=None):
            response = self.client.post(f"/api/resumes/{item['id']}/render", json={"revision": 1, "format": "pdf"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["code"], "PDF_CONVERTER_UNAVAILABLE")

    def test_rejects_invalid_and_cross_site_requests_and_requires_revision(self):
        item = self.create()
        route = f"/api/resumes/{item['id']}"
        self.assertEqual(self.client.patch(route, json={"document": item["document"]}).status_code, 428)
        self.assertEqual(self.client.patch(route, json={"document": item["document"], "revision": 1},
            headers={"Origin": "https://untrusted.example"}).status_code, 403)
        self.assertEqual(self.client.post(route + "/verify", json={"revision": 1}).status_code, 400)
        self.assertEqual(self.client.post("/api/resumes", json=[]).status_code, 400)
        bad = copy.deepcopy(item["document"])
        bad["basics"]["secret_unknown"] = "private-marker"
        response = self.client.patch(route, json={"revision": 1, "document": bad})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("private-marker", response.get_data(as_text=True))

    def test_source_export_and_page_require_owner_authentication(self):
        item = self.create()
        rendered = self.client.post(f"/api/resumes/{item['id']}/render", json={"revision": 1, "format": "txt"})
        self.current_user = {"id": "studio-bob", "email": "bob@example.invalid", "name": "Synthetic Bob"}
        self.assertEqual(self.client.get(rendered.json["download_url"]).status_code, 404)
        self.current_user = None
        for path in ("/resume-studio", "/api/resumes", "/api/resumes/jobs", "/api/resumes/capabilities", rendered.json["download_url"]):
            self.assertEqual(self.client.get(path).status_code, 401, path)

    def test_studio_page_has_local_assets_and_strict_csp(self):
        page = self.client.get("/resume-studio")
        self.assertEqual(page.status_code, 200)
        self.assertIn("object-src 'none'", page.headers["Content-Security-Policy"])
        for asset in ("resume-studio.js", "resume-studio.css"):
            response = self.client.get("/static/ui/" + asset)
            try:
                self.assertEqual(response.status_code, 200)
            finally:
                response.close()

    def test_create_and_tailor_retries_are_idempotent(self):
        headers = {"Idempotency-Key": "synthetic-create-1"}
        request_data = {"title": "Idempotent", "document": self.document}
        first = self.client.post("/api/resumes", json=request_data, headers=headers)
        second = self.client.post("/api/resumes", json=request_data, headers=headers)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json["id"], second.json["id"])
        modified = copy.deepcopy(request_data)
        modified["title"] = "Different request"
        self.assertEqual(self.client.post("/api/resumes", json=modified, headers=headers).status_code, 409)
        data = {"revision": 1, "description": "Python software engineering position"}
        headers = {"Idempotency-Key": "synthetic-tailor-1"}
        url = f"/api/resumes/{first.json['id']}/tailor"
        first_tailor = self.client.post(url, json=data, headers=headers)
        second_tailor = self.client.post(url, json=data, headers=headers)
        self.assertEqual(first_tailor.json["id"], second_tailor.json["id"])

    def test_career_bridge_and_application_record_use_existing_services(self):
        item = self.create()
        context = self.client.get(f"/api/resumes/{item['id']}/career-context")
        self.assertEqual(context.status_code, 200, context.json)
        self.assertIn("Python", context.json["profile"]["skills"])
        self.assertNotIn("experience_years", context.json["profile"])
        rendered = self.client.post(f"/api/resumes/{item['id']}/render", json={"revision": 1, "format": "txt"})
        data = {"revision": 1, "export_id": rendered.json["export"]["id"], "company": "Synthetic Employer", "role": "Engineer"}
        linked = self.client.post(f"/api/resumes/{item['id']}/link-application", json=data)
        self.assertEqual(linked.status_code, 201, linked.json)
        self.assertFalse(linked.json["submitted"])
        repeated = self.client.post(f"/api/resumes/{item['id']}/link-application", json=data)
        self.assertTrue(repeated.json["already_linked"])
        applications = self.client.get("/api/tracker").json["applications"]
        self.assertEqual(len(applications), 1)
        self.assertEqual(applications[0]["cv_file"], linked.json["reference"])
        self.assertEqual(applications[0]["status"], "drafted")


class ResumeFragmentProviderTests(unittest.TestCase):
    def test_existing_provider_budget_schema_and_cache_are_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = AIService(Path(tmp) / "ai.sqlite3", config=AIConfig(api_key="fake-only-no-network"))
            original = "Built APIs with Python"
            evidence = [{"id": "ev-fragment", "status": "verified", "original_text": original}]
            data = {"proposed_text": "Developed APIs using Python", "reason": "Clarity", "questions": [], "evidence_ids": ["ev-fragment"]}
            response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data)}}]}
            with patch.object(service, "_post", return_value=response) as post:
                first = service.rewrite_resume_fragment("synthetic-user", original, evidence)
                second = service.rewrite_resume_fragment("synthetic-user", original, evidence)
            self.assertTrue(first["ok"], first)
            self.assertTrue(second["cached"])
            self.assertEqual(post.call_count, 1)


if __name__ == "__main__":
    unittest.main()

"""Targeted regressions for issues established by the comprehensive audit."""
import csv
import io
import json
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import tests  # Isolate operational telemetry before importing the monitored app.
import web_app
from resume_model import from_profile
from tracker_store import TrackerError, TrackerStore


class AuditRemediationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = {"id": "audit-candidate", "email": "audit@example.com", "name": "Candidate"}
        self.user_spaces = patch.object(web_app, "USER_SPACES", Path(self.tmp.name))
        self.current_user = patch.object(web_app, "get_current_user", side_effect=lambda: self.user)
        self.user_spaces.start(); self.current_user.start()
        self.addCleanup(self.user_spaces.stop); self.addCleanup(self.current_user.stop)
        self.client = web_app.app.test_client()
        web_app.save_profile(self.user, {"name": "Candidate", "title": "Engineer", "skills": ["Python"]})

    def tearDown(self):
        self.tmp.cleanup()

    def test_freeform_profile_survives_builder_save_docx_pdf_and_reopen(self):
        source = {
            "name": "Candidate", "title": "مهندس برمجيات",
            "experience": "عملت على أنظمة دفع عالية التوفر.\nI improved settlement reliability.",
            "education": "بكالوريوس علوم الحاسب — جامعة الملك سعود",
            "projects": "منصة تطوع: بنيت واجهة عربية لإدارة الفرص.",
        }
        web_app.save_profile(self.user, source)
        document = self.client.get("/api/studio/builder/profile").json["document"]
        markers = ["أنظمة دفع عالية التوفر", "settlement reliability", "جامعة الملك سعود", "منصة تطوع"]
        joined = json.dumps(document, ensure_ascii=False)
        for marker in markers:
            self.assertIn(marker, joined)
        self.assertEqual(document["work"], [])  # No invented employer, role or dates.

        draft = self.client.post("/api/studio/builder/drafts", json={
            "state": {"title": "Candidate resume", "document": document, "template_id": "ats-classic"}})
        self.assertEqual(draft.status_code, 201, draft.json)
        finished = self.client.post(f"/api/studio/builder/drafts/{draft.json['id']}/finish",
                                    json={"revision": draft.json["revision"]})
        self.assertEqual(finished.status_code, 201, finished.json)
        resume_id = finished.json["id"]

        for fmt in ("docx", "pdf"):
            rendered = self.client.post(f"/api/resumes/{resume_id}/render", json={
                "revision": finished.json["revision"], "format": fmt, "template_id": "ats-classic"})
            self.assertEqual(rendered.status_code, 201, rendered.json)
            downloaded = self.client.get(rendered.json["download_url"])
            self.assertEqual(downloaded.status_code, 200)
            if fmt == "docx":
                from docx import Document
                docx = Document(io.BytesIO(downloaded.data))
                xml = "\n".join(paragraph.text for paragraph in docx.paragraphs)
                for marker in markers:
                    self.assertIn(marker, xml)
            else:
                from pypdf import PdfReader
                extracted = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(downloaded.data)).pages)
                for marker in markers:
                    self.assertIn(marker, extracted)

        reopened = self.client.get(f"/api/resumes/{resume_id}")
        self.assertEqual(reopened.status_code, 200)
        reopened_text = json.dumps(reopened.json["document"], ensure_ascii=False)
        for marker in markers:
            self.assertIn(marker, reopened_text)

    def test_freeform_aliases_are_retained_alongside_structured_profile_records(self):
        document = from_profile({
            "experience_entries": [{"company": "Structured Co", "title": "Engineer"}],
            "experience": "  نص الخبرة الأصلي  ",
            "education": "  نص التعليم الأصلي  ",
            "structured_projects": [{"name": "Structured Project"}],
            "projects": "  نص المشروع الأصلي  ",
        })
        self.assertEqual(document["work"][0]["name"], "Structured Co")
        self.assertEqual(document["projects"][0]["name"], "Structured Project")
        raw_items = [item for section in document["sections"] for item in section["items"]]
        self.assertIn("  نص الخبرة الأصلي  ", raw_items)
        self.assertIn("  نص التعليم الأصلي  ", raw_items)
        self.assertIn("  نص المشروع الأصلي  ", raw_items)

    def test_career_insights_handles_missing_or_empty_tracker_without_nameerror(self):
        from unittest.mock import Mock
        with patch("career_engine.build_career_graph", return_value={}), \
             patch("career_engine.categorize_gaps", return_value={"top_priorities": []}), \
             patch("career_engine.compute_role_readiness", return_value={"readiness_score": 10}), \
             patch("career_engine.recommend_certifications_and_projects", return_value=[]), \
             patch.object(web_app, "_market_corpus", return_value=object()), \
             patch.object(web_app, "_ai_service") as factory:
            service = factory.return_value
            service.status.return_value = {"enabled": False}
            service.career_insight.return_value = {"ok": False, "code": "not_configured", "error": "Unavailable"}
            response = self.client.post("/api/career-insights", json={"target_role": "Engineer"})
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json["tracker_summary"]["total"], 0)
            added = self.client.post("/api/tracker", json={"company": "Example", "role": "Engineer", "status": "interview"})
            self.assertEqual(added.status_code, 200, added.json)
            response = self.client.post("/api/career-insights", json={"target_role": "Engineer"})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["tracker_summary"]["total"], 1)
        self.assertEqual(response.json["tracker_summary"]["interview"], 1)
        self.assertEqual(response.json["target_role"], "Engineer")

    def test_tracker_idempotency_status_policy_legacy_unknowns_and_if_match(self):
        workspace, tracker_csv, _ = web_app.get_user_workspace(self.user["id"], self.user["email"], self.user["name"])
        store = TrackerStore(tracker_csv, web_app.TRACKER_COLUMNS)
        payload = {"company": "Example", "role": "Engineer", "status": "applied"}
        first = self.client.post("/api/tracker", json=payload, headers={"Idempotency-Key": "attempt-1"})
        second = self.client.post("/api/tracker", json=payload, headers={"Idempotency-Key": "attempt-1"})
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(second.status_code, 200, second.json)
        self.assertEqual(len(self.client.get("/api/tracker").json["applications"]), 1)
        self.assertEqual(self.client.post("/api/tracker", json=payload,
                         headers={"Idempotency-Key": "intentional-second"}).status_code, 200)
        self.assertEqual(len(self.client.get("/api/tracker").json["applications"]), 2)
        rejected = self.client.post("/api/tracker", json={**payload, "status": "mystery"})
        self.assertEqual(rejected.status_code, 400)

        # A historical unknown string remains visible and is reported separately.
        with tracker_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=web_app.TRACKER_COLUMNS)
            writer.writeheader(); writer.writerow({"company": "Legacy", "role": "Engineer", "status": "old-value"})
        stats = self.client.get("/api/tracker").json["stats"]
        self.assertEqual(stats["rejected"], 0)
        self.assertEqual(stats["unknown"], 1)

        existing, revision = store.snapshot()
        update = self.client.put("/api/tracker/0", json={"notes": "reviewed"}, headers={"If-Match": '"stale"'})
        self.assertEqual(update.status_code, 409)
        self.assertEqual(store.snapshot()[0][0]["status"], "old-value")

    def test_search_expiry_policy_handles_today_zones_future_and_unknown(self):
        now = datetime(2026, 10, 23, 12, tzinfo=ZoneInfo("Asia/Riyadh"))
        self.assertTrue(web_app._job_is_expired({"deadline": "2026-10-22"}, now=now))
        self.assertFalse(web_app._job_is_expired({"deadline": "2026-10-23"}, now=now))
        self.assertFalse(web_app._job_is_expired({"deadline": "2026-10-24"}, now=now))
        # 08:00Z is 11:00 in Riyadh and has passed at noon local time.
        self.assertTrue(web_app._job_is_expired({"expires_at": "2026-10-23T08:00:00Z"}, now=now))
        self.assertFalse(web_app._job_is_expired({"deadline": "unknown", "portal": "freehire"}, now=now))
        self.assertTrue(web_app._job_is_expired({"postedDate": "2026-08-01", "portal": "linkedin"}, now=now))

    def test_search_sort_contract_keeps_general_date_and_relevance_modes_explicit(self):
        jobs = [{"id": "old-high-fit", "date": "2026-10-01", "fit_score": 95, "rank_score": 98},
                {"id": "new-low-fit", "date": "2026-10-22", "fit_score": 20, "rank_score": 22}]
        self.assertEqual(web_app._effective_search_sort("auto", False), "newest")
        self.assertEqual(web_app._effective_search_sort("auto", True), "relevance")
        self.assertEqual(web_app._sort_search_results(jobs, "newest")[0]["id"], "new-low-fit")
        self.assertEqual(web_app._sort_search_results(jobs, "relevance")[0]["id"], "old-high-fit")
        with self.assertRaises(ValueError):
            web_app._effective_search_sort("random", False)

    def test_invalid_status_and_bad_media_keep_actionable_client_messages(self):
        invalid = self.client.post("/api/tracker", json={"company": "X", "role": "Y", "status": "unknown"})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("supported application status", invalid.json["error"])
        upload = self.client.post("/api/resumes/import", data={"file": (io.BytesIO(b"bad"), "resume.exe")},
                                  content_type="multipart/form-data")
        self.assertEqual(upload.status_code, 415)
        self.assertIn("PDF, DOCX, TXT", upload.json["error"])

    def test_build_identity_endpoint_is_explicit_and_uncached(self):
        response = self.client.get("/health/version")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["build_id"])
        self.assertIn("git_revision", response.json)
        self.assertEqual(response.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()

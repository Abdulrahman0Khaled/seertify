
import tests  # Isolate telemetry before importing monitored application code.
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app


class WebCVMarketEndpointsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = {"id": "test-user-xyz", "email": "tester@example.com", "name": "Tester"}
        self.patches = [
            patch.object(web_app, "USER_SPACES", Path(self.tmp.name)),
            patch.object(web_app, "MARKET_DB", Path(self.tmp.name) / "test_market.sqlite3"),
            patch.object(web_app, "get_current_user", side_effect=lambda: self.user),
            patch.dict("os.environ", {"OPENROUTER_API_KEY": ""}),
        ]
        for p in self.patches:
            p.start()
        self.client = web_app.app.test_client()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_multi_cv_upload_activate_and_listing(self):
        cv1_data = io.BytesIO(b"Data Science CV with Python, Pandas, PyTorch, SQL and ML models.\nExperience: 3 years at AI Corp.")
        res1 = self.client.post(
            "/api/cv",
            data={
                "cv": (cv1_data, "ds_cv.txt"),
                "name": "Data Science Resume",
                "target_roles": "Data Scientist, ML Engineer",
                "activate": "true",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res1.status_code, 200, res1.get_json())
        json1 = res1.get_json()
        self.assertTrue(json1["success"])
        cv1_id = json1["cv"]["id"]
        self.assertEqual(json1["active_cv_id"], cv1_id)

        # Upload a second CV
        cv2_data = io.BytesIO(b"Backend Engineer CV with Python, FastAPI, Docker, and PostgreSQL.\nExperience: 4 years at Cloud Corp.")
        res2 = self.client.post(
            "/api/cv",
            data={
                "cv": (cv2_data, "be_cv.txt"),
                "name": "Backend Resume",
                "target_roles": "Backend Engineer",
                "activate": "false",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res2.status_code, 200, res2.get_json())
        json2 = res2.get_json()
        self.assertTrue(json2["success"])
        cv2_id = json2["cv"]["id"]
        # cv1 is still active
        self.assertEqual(json2["active_cv_id"], cv1_id)

        # Check /api/cvs listing
        res_list = self.client.get("/api/cvs")
        self.assertEqual(res_list.status_code, 200)
        cvs = res_list.get_json()["cvs"]
        self.assertEqual(len(cvs), 2)

        # Activate cv2
        res_act = self.client.post(f"/api/cvs/{cv2_id}/activate")
        self.assertEqual(res_act.status_code, 200)
        self.assertEqual(res_act.get_json()["active_cv_id"], cv2_id)

    def test_cv_assessment_endpoint(self):
        cv_text = b"Jane Doe\nSoftware Developer\njane@example.com\nSummary: 3 years building web APIs.\nExperience:\nEngineer at Acme (2022-Present): delivered API services for 50k users.\nSkills: Python, Docker, SQL"
        upload_res = self.client.post(
            "/api/cv",
            data={"cv": (io.BytesIO(cv_text), "resume.txt"), "name": "Jane CV", "activate": "true"},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload_res.status_code, 200, upload_res.get_json())

        assess_res = self.client.post("/api/cv/assess", json={})
        self.assertEqual(assess_res.status_code, 200)
        data = assess_res.get_json()
        self.assertTrue(data["ok"])
        self.assertIn("score", data["data"])
        self.assertIn("dimensions", data["data"])

    def test_market_insights_endpoint(self):
        # Record sample jobs first
        corpus = web_app._market_corpus()
        corpus.record_jobs(
            [
                {
                    "id": "j-101",
                    "title": "Cloud Architect",
                    "company": "SaaS Co",
                    "location": "Riyadh",
                    "description": "AWS Certified Solutions Architect required. Terraform and Kubernetes needed.",
                    "skills": ["aws", "terraform", "kubernetes"],
                    "url": "https://example.com/j101",
                    "portal": "freehire",
                }
            ],
            source="freehire",
        )

        insights_res = self.client.post(
            "/api/market/insights",
            json={"positions": ["Cloud Architect"], "locations": ["Riyadh"], "days": 90, "use_ai": False},
        )
        self.assertEqual(insights_res.status_code, 200)
        data = insights_res.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["report"]["sample"]["jobs"], 1)
        self.assertIn("recommendations", data["report"])


if __name__ == "__main__":
    unittest.main()

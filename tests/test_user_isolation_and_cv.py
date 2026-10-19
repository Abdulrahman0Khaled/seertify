
import tests  # Isolate telemetry before importing monitored application code.
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cv_parser import parse_cv, extract_skills, canonical_skill
import web_app


class UserIsolationAndCVTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.patcher = patch.object(web_app, "USER_SPACES", Path(self.tmp_dir))
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_user_workspaces_are_strictly_isolated(self):
        user_a = {"id": "user-aaa-111", "email": "a@example.com", "name": "Alice"}
        user_b = {"id": "user-bbb-222", "email": "b@example.com", "name": "Bob"}

        # Workspace A
        dir_a, tracker_a, profile_a = web_app.get_user_workspace(user_a["id"], user_a["email"], user_a["name"])
        # Workspace B
        dir_b, tracker_b, profile_b = web_app.get_user_workspace(user_b["id"], user_b["email"], user_b["name"])

        # They must be in completely separate directories
        self.assertNotEqual(dir_a, dir_b)
        self.assertTrue(str(dir_a).endswith("user-aaa-111"))
        self.assertTrue(str(dir_b).endswith("user-bbb-222"))

        # Writing to profile A does not modify profile B
        prof_a_data = {"name": "Alice", "title": "Lead Python Engineer", "skills": ["python", "fastapi"]}
        web_app.save_profile(user_a, prof_a_data)

        loaded_b = web_app.load_profile(user_b)
        self.assertNotEqual(loaded_b.get("title"), "Lead Python Engineer")
        self.assertEqual(loaded_b.get("name"), "Bob")

    def test_cv_upload_and_customization_does_not_affect_other_user(self):
        user_a = {"id": "user-aaa-111", "email": "a@example.com", "name": "Alice"}
        user_b = {"id": "user-bbb-222", "email": "b@example.com", "name": "Bob"}

        cv_text = """Alice Wonder
Senior Machine Learning Engineer
alice@example.com
Summary: 7+ years of experience in AI, LLMs, PyTorch, and Python.
Experience:
Senior ML Engineer (2019 - Present)
Skills: Python, PyTorch, Docker, LLMs, Kubernetes, SQL
"""
        parsed = parse_cv(cv_text)
        self.assertIn("pytorch", parsed["skills"])
        self.assertIn("python", parsed["skills"])

        # Apply to User A
        applied_a = web_app.apply_cv_to_profile(web_app.load_profile(user_a), parsed)
        web_app.save_profile(user_a, applied_a)

        # Check User A's updated profile
        prof_a = web_app.load_profile(user_a)
        self.assertEqual(prof_a["title"], "Senior Machine Learning Engineer")
        self.assertIn("pytorch", prof_a["skills"])

        # Verify User B remains completely untouched
        prof_b = web_app.load_profile(user_b)
        self.assertNotEqual(prof_b.get("title"), "Senior Machine Learning Engineer")
        self.assertNotIn("pytorch", prof_b.get("skills", []))

    def test_job_match_tailoring_per_user(self):
        user_a = {"id": "user-aaa-111", "email": "a@example.com", "name": "Alice"}
        user_b = {"id": "user-bbb-222", "email": "b@example.com", "name": "Bob"}

        # User A is ML engineer
        web_app.save_profile(user_a, {
            "title": "Machine Learning Engineer",
            "skills": ["python", "pytorch", "tensorflow", "docker", "llm"],
            "experience_years": 5
        })

        # User B is frontend designer
        web_app.save_profile(user_b, {
            "title": "UI Designer",
            "skills": ["figma", "css", "html", "ui/ux"],
            "experience_years": 2
        })

        # A job posting for ML Engineer
        job_title = "Senior AI & Machine Learning Engineer"
        job_company = "TechAI"
        job_desc = "We need expert in Python, PyTorch and LLMs with 5 years experience."
        job_skills = ["python", "pytorch", "llm"]

        match_a = web_app.evaluate_job_match(job_title, job_company, job_desc, job_skills, web_app.load_profile(user_a))
        match_b = web_app.evaluate_job_match(job_title, job_company, job_desc, job_skills, web_app.load_profile(user_b))

        # Alice should score much higher than Bob on this job
        self.assertGreater(match_a["score"], match_b["score"])
        self.assertEqual(match_a["fit_band"], "Strong Fit")
        self.assertIn("python", match_a["matched_skills"])
        self.assertEqual(len(match_b["matched_skills"]), 0)


if __name__ == "__main__":
    unittest.main()


import tempfile
import unittest
from pathlib import Path

from market_insights import MarketCorpus, resume_evaluation


class MarketInsightsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "market.sqlite3"
        self.corpus = MarketCorpus(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_and_report_market_postings(self):
        jobs = [
            {
                "id": "job-1",
                "title": "Senior Python Engineer",
                "company": "Tech Corp",
                "location": "Riyadh, Saudi Arabia",
                "description": "We need Python and Docker. AWS Certified Solutions Architect is required. Fastapi preferred.",
                "skills": ["python", "docker", "fastapi"],
                "url": "https://example.com/job1",
                "portal": "freehire",
            },
            {
                "id": "job-2",
                "title": "Machine Learning Engineer",
                "company": "AI Labs",
                "location": "Riyadh, Saudi Arabia",
                "description": "Python, PyTorch and Docker required. Kubernetes experience is a plus.",
                "skills": ["python", "pytorch", "docker"],
                "url": "https://example.com/job2",
                "portal": "freehire",
            },
            {
                "id": "job-3",
                "title": "Java Backend Developer",
                "company": "Enterprise",
                "location": "London, UK",
                "description": "Java and Spring Boot required.",
                "skills": ["java", "spring"],
                "url": "https://example.com/job3",
                "portal": "linkedin",
            },
        ]
        stats = self.corpus.record_jobs(jobs, source="freehire")
        self.assertEqual(stats["added"], 3)

        # Report for Riyadh
        rep = self.corpus.report(
            positions=["Python Engineer", "Machine Learning"],
            locations=["Riyadh"],
            skills=["python"],  # Candidate has python, lacks docker, fastapi, pytorch
            certifications=[],
            days=90,
        )
        sample = rep["sample"]
        self.assertEqual(sample["jobs"], 2)
        # Skills demand: docker should be in recommendations because candidate lacks docker
        rec_names = [r["name"] for r in rep["recommendations"]]
        self.assertIn("docker", rec_names)
        self.assertIn("AWS Certified Solutions Architect", rec_names)

    def test_resume_evaluation_scoring_and_dimensions(self):
        cv_text = """
John Doe
Software Engineer
john@example.com | +966555123456 | Riyadh, Saudi Arabia

Summary
Experienced software developer with 4 years building scalable web systems and APIs.

Experience
Senior Software Developer at CloudTech (2022 - Present)
- Developed and launched microservices that improved API response time by 35% for 200,000 active users.
- Built automated CI/CD pipelines reducing deployment errors by 50%.

Skills
Python, Docker, SQL, FastAPI, Git, Linux, PostgreSQL

Education
Bachelor of Computer Science, King Saud University (2021)
"""
        parsed = {
            "title": "Software Engineer",
            "skills": ["python", "docker", "sql", "fastapi", "git", "linux", "postgresql"],
            "experience_years": 4,
        }
        profile = {
            "name": "John Doe",
            "title": "Software Engineer",
            "skills": parsed["skills"],
            "experience_years": 4,
            "location": "Riyadh, Saudi Arabia",
        }
        eval_result = resume_evaluation(profile, parsed, cv_text)
        self.assertIsNotNone(eval_result["score"])
        self.assertGreater(eval_result["score"], 70)
        self.assertEqual(len(eval_result["dimensions"]), 6)
        dimension_keys = [d["key"] for d in eval_result["dimensions"]]
        self.assertEqual(dimension_keys, ["readability", "sections", "evidence", "outcomes", "contact", "skills"])


if __name__ == "__main__":
    unittest.main()


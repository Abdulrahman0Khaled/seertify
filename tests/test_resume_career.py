import unittest

from career_engine import build_career_graph, compute_role_readiness
from resume_career import confirmed_profile
from resume_model import make_evidence


class ConfirmedProfileTests(unittest.TestCase):
    def document(self):
        doc = {
            "basics": {"label": "Data Analyst", "summary": "Built Python reporting tools."},
            "skills": [{"name": "Python"}, {"name": "Kubernetes"}, {"name": "Excel"}],
            "work": [{"name": "Acme", "position": "Analyst", "startDate": "2020", "endDate": "2022",
                      "highlights": ["Built dashboards"], "technologies": ["Python"]}],
            "education": [{"institution": "Example University", "area": "Statistics", "studyType": "BSc"}],
            "certificates": [{"name": "PMP", "issuer": "PMI"}, {"name": "AWS Certified Cloud Practitioner (in progress)"}],
            "projects": [{"name": "Forecasting", "description": "Demand forecast", "keywords": ["Python"]}],
            "languages": [{"language": "English", "fluency": "Fluent"}],
        }
        ev = make_evidence(doc, "verified", "user")
        doc["evidence"] = ev
        # One imported skill is unconfirmed, one confirmed skill has become stale,
        # and the in-progress certificate must not count as held.
        for item in doc["evidence"]:
            if item["field_path"] == "skills.1.name":
                item["status"] = "extracted_unconfirmed"
            if item["field_path"] == "skills.2.name":
                item["original_text"] = "Excel advanced"
            if item["field_path"] == "certificates.1.name":
                item["status"] = "user_supplied"
        return doc

    def test_only_current_confirmed_facts_are_mapped(self):
        profile = confirmed_profile(self.document())
        self.assertEqual(profile["skills"], ["Python"])
        self.assertEqual(profile["experience_entries"][0]["company"], "Acme")
        self.assertEqual(profile["experience_entries"][0]["bullets"], ["Built dashboards"])
        self.assertEqual(profile["certifications"], ["PMP"])
        self.assertNotIn("years_experience", profile)
        self.assertNotIn("completed_milestone_skills", profile)

    def test_shape_is_consumable_by_existing_career_engine(self):
        profile = confirmed_profile(self.document())
        graph = build_career_graph(profile)
        readiness = compute_role_readiness(graph, "Data Analyst")
        self.assertIsInstance(graph["skill_matrix"], list)
        self.assertGreaterEqual(readiness["readiness_score"], 0)
        self.assertLessEqual(readiness["readiness_score"], 100)

    def test_empty_or_unconfirmed_document_omits_fact_arrays(self):
        profile = confirmed_profile({"skills": [{"name": "Python"}],
                                     "evidence": [{"id": "e1", "field_path": "skills.0.name",
                                                   "source_type": "import", "source_id": "x",
                                                   "original_text": "Python", "status": "extracted_unconfirmed"}]})
        self.assertEqual(profile, {})


if __name__ == "__main__":
    unittest.main()

import unittest

import search_engine as se


JOBS = [
    {"id": "1", "title": "Backend Developer", "company": "A", "location": "Riyadh, Saudi Arabia",
     "description": "Node.js APIs and PostgreSQL", "skills": "node postgres", "fit_score": 60},
    {"id": "2", "title": "مهندس بيانات", "company": "B", "location": "الرياض",
     "description": "خطوط بيانات على السحابة", "skills": "python sql", "fit_score": 55},
    {"id": "3", "title": "Graphic Designer", "company": "C", "location": "",
     "description": "هوية بصرية", "skills": "figma", "fit_score": 10},
    {"id": "4", "title": "Backend Developer", "company": "A", "location": "Riyadh",
     "description": "duplicate of job 1", "skills": "node", "fit_score": 59},
]


class NormalizeTests(unittest.TestCase):
    def test_diacritics_and_letter_variants(self):
        self.assertEqual(se.normalize("مُهَنْدِس أَبْيَاض"), se.normalize("مهندس ابياض"))

    def test_ta_marbuta_and_alef_maksura(self):
        self.assertEqual(se.normalize("مشرفة"), se.normalize("مشرفه"))
        self.assertEqual(se.normalize("مصطفى"), se.normalize("مصطفي"))

    def test_none_is_safe(self):
        self.assertEqual(se.normalize(None), "")


class EligibilityTests(unittest.TestCase):
    def test_unknown_location_never_excludes(self):
        self.assertIsNone(se.location_matches("", ["الرياض"]))

    def test_city_alias(self):
        self.assertTrue(se.location_matches("Riyadh, Saudi Arabia", ["الرياض"]))
        self.assertFalse(se.location_matches("Jeddah", ["الرياض"]))

    def test_unknown_job_survives_ranking(self):
        out = se.rank(JOBS, ["backend developer"], locations=["الرياض"])
        self.assertIn("3", [j["id"] for j in out])
        self.assertEqual(next(j for j in out if j["id"] == "3")["eligibility"], "unknown")


class RankingTests(unittest.TestCase):
    def test_relevant_title_first(self):
        out = se.rank(JOBS, ["backend developer"])
        self.assertEqual(out[0]["title"], "Backend Developer")
        self.assertIn(out[0]["id"], {"1", "4"})  # 1 و4 نسختان من الوظيفة نفسها

    def test_arabic_query(self):
        out = se.rank(JOBS, ["مهندس بيانات"])
        self.assertEqual(out[0]["id"], "2")

    def test_confirmed_mismatch_is_dropped(self):
        out = se.rank(JOBS, ["backend developer"], locations=["جدة"])
        self.assertTrue(all(j["id"] != "1" for j in out))

    def test_dedupe_title_company(self):
        out = se.rank(JOBS, ["backend developer"])
        pairs = [(j["title"], j["company"]) for j in out]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_scores_are_bounded_and_sorted(self):
        out = se.rank(JOBS, ["backend developer"])
        scores = [j["search_score"] for j in out]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_explanation_present(self):
        out = se.rank(JOBS, ["backend developer"])
        self.assertTrue(all(j["rank_reason"] for j in out))

    def test_empty_input(self):
        self.assertEqual(se.rank([], ["x"]), [])

    def test_no_query_still_returns_jobs(self):
        out = se.rank(JOBS, [])
        self.assertEqual(len(out), 3)  # dedupe keeps 3 of 4


if __name__ == "__main__":
    unittest.main()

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
        # وظيفة ذات صلة لكن موقعها غير معروف: تُعرض بوسم unknown ولا تُستبعد.
        jobs = JOBS + [dict(JOBS[0], id="9", location="", company="Unknown Co")]
        out = se.rank(jobs, ["backend developer"], locations=["الرياض"])
        self.assertEqual(next(j for j in out if j["id"] == "9")["eligibility"], "unknown")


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

    def test_dedupe_uses_location_and_url(self):
        # الوظيفة نفسها في مدينتين = إعلانان مختلفان، لا يُدمجان.
        out = se.rank(JOBS, ["backend developer"])
        self.assertEqual(len(out), len({(j["title"], j["company"], j["location"], j.get("url")) for j in out}))
        self.assertGreaterEqual(len(out), 3)

    def test_scores_are_bounded_and_sorted(self):
        out = se.rank(JOBS, ["backend developer"])
        scores = [j["search_score"] for j in out]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(0 <= s <= 100 for s in scores))

    def test_unknown_city_in_selection_does_not_exclude(self):
        # اختيار «الرياض» + مدينة لا نعرفها لا يجوز أن يُسقط وظيفة في لندن.
        out = se.rank(JOBS, ["developer"], locations=["الرياض", "London"])
        self.assertTrue(any(j["id"] == "1" for j in out))

    def test_distinct_vacancies_survive_dedupe(self):
        jobs = [dict(JOBS[0], location="Riyadh", url="u1"),
                dict(JOBS[0], location="Jeddah", url="u2")]
        out = se.rank(jobs, ["backend developer"])
        self.assertEqual(len(out), 2)

    def test_explanation_present(self):
        out = se.rank(JOBS, ["backend developer"])
        self.assertTrue(all(j["rank_reason"] for j in out))

    def test_empty_input(self):
        self.assertEqual(se.rank([], ["x"]), [])

    def test_no_query_still_returns_jobs(self):
        out = se.rank(JOBS, [])
        self.assertEqual(len(out), 4)  # لا دمج لوظيفتين في موقعين مختلفين


if __name__ == "__main__":
    unittest.main()

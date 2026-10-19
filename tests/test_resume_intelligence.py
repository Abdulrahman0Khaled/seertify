import unittest

from resume_intelligence import analyze_resume, suggestions, tailor_document, validate_rewrite
from resume_model import from_parsed, make_evidence, validate_resume


class ResumeIntelligenceTests(unittest.TestCase):
    def test_match_counts_only_confirmed_evidence_once_and_reports_no_ats_score(self):
        doc = validate_resume({"basics": {"summary": "Python engineer"},
            "skills": [{"name": "Python"}, {"name": "SQL"}],
            "evidence": make_evidence({"basics": {"summary": "Python engineer"},
                                        "skills": [{"name": "Python"}]}, "verified", "user")})
        report = analyze_resume(doc, {"title": "Python SQL Engineer", "description": "Python and SQL; 5 years required"})
        self.assertIn("python", [x.casefold() for x in report["job_match"]["supported"]["skills"]])
        self.assertNotIn("sql", [x.casefold() for x in report["job_match"]["supported"]["skills"]])
        self.assertEqual(report["job_match"]["gaps"]["years"], [5])
        self.assertIsNone(report["parsability"]["ats_score"])
        self.assertEqual(report["parsability"]["status"], "not_assessed")

    def test_imported_unconfirmed_facts_do_not_count_as_supported(self):
        doc = from_parsed({"skills": ["Python"], "experience": [{"company": "Acme", "title": "Engineer"}]})
        result = analyze_resume(doc, {"description": "Python required"})
        self.assertEqual(result["job_match"]["supported"]["skills"], [])
        self.assertEqual([x.casefold() for x in result["job_match"]["gaps"]["skills"]], ["python"])

    def test_arabic_skill_alias_matches_python_but_negated_and_unexperienced_mentions_do_not(self):
        positive = validate_resume({"skills": [{"name": "بايثون"}],
            "evidence": make_evidence({"skills": [{"name": "بايثون"}]}, "verified", "user")})
        match = analyze_resume(positive, {"description": "Python required"})["job_match"]
        self.assertEqual([x.casefold() for x in match["supported"]["skills"]], ["python"])
        for text in ("No experience with Python", "I have not used Python", "Python with no professional experience",
                     "لا أملك خبرة في بايثون", "لم أستخدم Python", "بايثون بدون خبرة"):
            doc = validate_resume({"work": [{"summary": text}],
                "evidence": make_evidence({"work": [{"summary": text}]}, "verified", "user")})
            with self.subTest(text=text):
                report = analyze_resume(doc, {"description": "Python required"})["job_match"]
                self.assertEqual(report["supported"]["skills"], [])

    def test_certificate_matches_only_confirmed_certificate_name_not_prose_or_in_progress(self):
        job = {"description": "PMP certification required"}
        prose = validate_resume({"basics": {"summary": "Preparing for PMP"},
            "evidence": make_evidence({"basics": {"summary": "Preparing for PMP"}}, "verified", "user")})
        self.assertEqual(analyze_resume(prose, job)["job_match"]["supported"]["certificates"], [])
        extracted = from_parsed({"certifications": ["PMP"]})
        self.assertEqual(analyze_resume(extracted, job)["job_match"]["supported"]["certificates"], [])
        preparing = validate_resume({"certificates": [{"name": "PMP (in progress)"}],
            "evidence": make_evidence({"certificates": [{"name": "PMP (in progress)"}]}, "verified", "user")})
        self.assertEqual(analyze_resume(preparing, job)["job_match"]["supported"]["certificates"], [])
        held = validate_resume({"certificates": [{"name": "PMP"}],
            "evidence": make_evidence({"certificates": [{"name": "PMP"}]}, "verified", "user")})
        self.assertEqual(analyze_resume(held, job)["job_match"]["supported"]["certificates"], ["PMP"])

    def test_tailoring_only_reorders_existing_content(self):
        doc = validate_resume({"work": [{"id": "old", "position": "Analyst", "highlights": ["Reporting"]},
                                         {"id": "match", "position": "Engineer", "highlights": ["Python APIs"]}],
                              "evidence": [{"id": "ev-1", "field_path": "work.0.highlights.0", "source_type": "user",
                                            "source_id": "f", "original_text": "Reporting", "status": "verified",
                                            "confidence": 1, "location": "", "updated_at": ""}],
                              "section_order": ["education", "work", "skills"]})
        tailored, change = tailor_document(doc, {"description": "Python APIs engineer"})
        self.assertEqual([x["id"] for x in tailored["work"]], ["match", "old"])
        self.assertEqual(tailored["skills"], doc["skills"])
        self.assertEqual(tailored["evidence"][0]["field_path"], "work.1.highlights.0")
        self.assertEqual(tailored["evidence"][0]["original_text"], "Reporting")
        self.assertTrue(change["preserved_all_content"])
        self.assertEqual(change["added_facts"], [])

    def test_rewrite_screen_blocks_new_metrics_dates_certifications_and_leadership(self):
        cases = [("Built a dashboard", "Built a dashboard improving output by 45%", "numbers_or_metrics"),
                 ("Worked as engineer", "Worked as engineer since 2021", "dates"),
                 ("Used project management", "Earned PMP certification", "unsupported_certification"),
                 ("Contributed to migration", "Led the migration", "leadership_escalation")]
        for original, proposed, expected in cases:
            result = validate_rewrite(original, proposed, [])
            self.assertFalse(result["accepted"])
            self.assertIn(expected, result["reasons"])
            self.assertFalse(result["semantic_proof"])
        passed = validate_rewrite("Built APIs with Python", "Developed APIs using Python", [{"text": "Built APIs with Python"}])
        self.assertTrue(passed["accepted"])
        self.assertTrue(passed["requires_human_review"])
        technology = validate_rewrite("Developed APIs using Python", "Developed APIs with Python",
                                      [{"text": "Developed APIs using Python"}])
        self.assertTrue(technology["accepted"], technology["reasons"])

    def test_rewrite_rejects_removed_metrics_new_technology_and_company_names(self):
        cases = [("Improved output by 20%", "Improved output", "numbers_or_metrics"),
                 ("Built a service", "Built a Kubernetes service", "unsupported_skill_or_technology"),
                 ("Delivered reports", "Delivered reports at ExampleCorp", "possible_new_organization_or_entity"),
                 ("أعددت تقارير", "أعددت تقارير في شركة مثال", "possible_new_organization_or_entity"),
                 ("أعددت تقارير", "أعددت تقارير لدى مؤسسة جديدة", "possible_new_organization_or_entity")]
        for original, proposed, expected in cases:
            self.assertIn(expected, validate_rewrite(original, proposed, [])["reasons"])

    def test_requirements_are_labeled_required_preferred_or_uncategorized(self):
        report = analyze_resume(validate_resume({}), {"description": "Python is required\nSQL preferred\nExcel"})
        req = report["job_match"]["requirements"]
        self.assertTrue(req["required"])
        self.assertTrue(req["preferred"])
        self.assertTrue(req["uncategorized"])

    def test_suggestions_ask_for_missing_information_without_filling_it(self):
        doc = validate_resume({"language": "en", "work": [{"name": "Acme", "position": "Analyst",
                    "highlights": ["Prepared monthly reports"]}]})
        result = suggestions(doc)
        self.assertTrue(result["requires_user_confirmation"])
        self.assertGreaterEqual(len(result["questions"]), 2)
        self.assertEqual(doc["work"][0]["endDate"], "")

    def test_date_review_issues_flag_malformed_and_reversed_dates_but_allow_present(self):
        doc = validate_resume({"work": [{"startDate": "2022-13-40", "endDate": "2021"},
                                          {"startDate": "2020-02", "endDate": "Present"},
                                          {"startDate": "2022", "endDate": "2021"}]})
        issues = analyze_resume(doc)["review_issues"]
        codes = [item["code"] for item in issues]
        self.assertIn("malformed_date", codes)
        self.assertIn("end_before_start", codes)
        self.assertFalse(any(item["field_path"] == "work.1.endDate" for item in issues))


if __name__ == "__main__":
    unittest.main()

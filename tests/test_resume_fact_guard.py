import unittest

from resume_fact_guard import compare_rewrite_facts, professional_fact_blockers, review_professional_facts


class ResumeFactGuardTests(unittest.TestCase):
    def test_review_reports_alignment_without_claiming_truth_and_hides_values(self):
        document = {
            "language": "en", "basics": {"name": "Amina Noor"},
            "work": [{"name": "Northstar Labs", "position": "Data Analyst", "startDate": "2020", "endDate": "2022"}],
            "education": [{"institution": "Delta University", "studyType": "BSc", "startDate": "2016", "endDate": "2020"}],
            "certificates": [{"name": "PMP", "issuer": "PMI", "date": "2021"}],
            "evidence": [
                {"field_path": "basics.name", "status": "verified", "original_text": "Amina Noor"},
                {"field_path": "work.0.name", "status": "extracted_unconfirmed", "original_text": "Northstar Labs"},
                {"field_path": "work.0.position", "status": "extracted_unconfirmed", "original_text": "Data Analyst"},
                {"field_path": "education.0.studyType", "status": "extracted_unconfirmed", "original_text": "BSc"},
            ],
        }
        result = review_professional_facts(document, ["Ａmina   Noor worked at Northstar Labs as Data Analyst"])
        by_path = {item["field_path"]: item for item in result["fields"]}
        self.assertEqual(by_path["basics.name"]["status"], "user_confirmed")
        self.assertEqual(by_path["work.0.name"]["status"], "source_supported")
        self.assertFalse(by_path["work.0.name"]["factual_truth_verified"])
        self.assertEqual(by_path["education.0.studyType"]["status"], "human_review_required")
        self.assertIn({"code": "missing_evidence", "field_path": "certificates.0.name"}, result["issues"])
        self.assertNotIn("Amina Noor", repr(result))
        self.assertFalse(result["factual_truth_verified"])

    def test_conflicting_evidence_and_malformed_or_reversed_dates_are_reported(self):
        document = {"work": [{"name": "Acme", "position": "Engineer", "startDate": "2022", "endDate": "2020"},
                              {"startDate": "2022-13"}],
                    "evidence": [{"field_path": "work.0.name", "status": "verified", "original_text": "Acme"},
                                 {"field_path": "work.0.name", "status": "conflicting", "original_text": "Other Co"}]}
        result = review_professional_facts(document)
        issues = {(x["code"], x["field_path"]) for x in result["issues"]}
        self.assertIn(("conflicting_evidence", "work.0.name"), issues)
        self.assertIn(("malformed_date", "work.1.startDate"), issues)
        self.assertIn(("end_before_start", "work.0.endDate"), issues)

    def test_source_alignment_uses_boundaries_and_verified_text_must_be_current(self):
        document = {
            "basics": {"name": "Ann"},
            "work": [{"name": "Acme", "position": "Engineer"}],
            "evidence": [
                {"field_path": "basics.name", "status": "verified", "original_text": "Ann"},
                {"field_path": "work.0.name", "status": "verified", "original_text": "Old Co"},
                {"field_path": "work.0.name", "status": "extracted_unconfirmed", "original_text": "Acme"},
            ],
        }
        result = review_professional_facts(document, ["Annual report 20201"])
        by_path = {item["field_path"]: item for item in result["fields"]}
        self.assertFalse(by_path["basics.name"]["source_aligned"])  # Ann is not Annual.
        self.assertFalse(by_path["work.0.name"]["source_aligned"])
        self.assertFalse(by_path["work.0.name"]["status"] == "user_confirmed")
        self.assertFalse(result["requires_human_review"] is False)

    def test_blank_legacy_sources_are_ignored(self):
        result = review_professional_facts({"basics": {"name": "Amina"}}, ["", "   ", "\n"])
        self.assertNotIn({"code": "not_found_in_sources", "field_path": "basics.name"}, result["issues"])

    def test_verification_blockers_scan_past_review_truncation(self):
        work = [{"name": "Company", "position": "Engineer", "startDate": "2020", "endDate": "2021"}
                for _ in range(80)]
        work[-1]["startDate"] = "2022-13"
        document = {"work": work,
                    "evidence": [{"field_path": "work.0.name", "status": "verified", "original_text": "Company"},
                                 {"field_path": "work.0.name", "status": "conflicting", "original_text": "Other"}]}
        review = review_professional_facts(document)
        self.assertTrue(review["truncation"]["fields"])
        self.assertNotIn({"code": "malformed_date", "field_path": "work.79.startDate"}, review["issues"])
        blockers = professional_fact_blockers(document)
        self.assertIn({"code": "malformed_date", "field_path": "work.79.startDate"}, blockers)
        self.assertIn({"code": "conflicting_evidence", "field_path": "work.0.name"}, blockers)
        self.assertTrue(all(set(item) == {"code", "field_path"} for item in blockers))

    def test_empty_review_and_truncation_counts_are_explicit(self):
        empty = review_professional_facts({})
        self.assertFalse(empty["requires_human_review"])
        self.assertFalse(empty["factual_truth_verified"])
        document = {"work": [{"name": "Company", "position": "Engineer", "startDate": "2020", "endDate": "2021"}
                             for _ in range(51)]}
        result = review_professional_facts(document)
        self.assertEqual(result["field_count"], 204)
        self.assertEqual(result["fields_returned"], 150)
        self.assertEqual(result["issue_count"], 204)
        self.assertEqual(result["issues_returned"], 200)
        self.assertEqual(result["truncation"], {"fields": True, "issues": True})

    def test_rewrite_allows_ordinary_paraphrase_and_normalizes_arabic_digits(self):
        self.assertTrue(compare_rewrite_facts("Built Python tools.", "Developed Python tools.")["accepted"])
        self.assertTrue(compare_rewrite_facts("Improved speed by ٢٠٪ in 2022.", "Improved speed by 20% in 2022.")["accepted"])

    def test_rewrite_detects_new_qualification_and_number_metric_swap(self):
        added_degree = compare_rewrite_facts("Studied computer science.", "Earned a bachelor's degree in computer science.")
        self.assertFalse(added_degree["accepted"])
        self.assertIn("qualification_added", added_degree["issues"])
        swap = compare_rewrite_facts("Raised accuracy by 20%.", "Raised revenue by 20%.")
        self.assertFalse(swap["accepted"])
        self.assertIn("numeric_context_changed", swap["issues"])

    def test_rewrite_detects_polarity_in_progress_and_protected_fact_changes(self):
        polarity = compare_rewrite_facts("I have no Python experience.", "I have Python experience.")
        self.assertIn("polarity_changed", polarity["issues"])
        credential = compare_rewrite_facts("PMP in progress.", "PMP certified.")
        self.assertIn("qualification_status_changed", credential["issues"])
        arabic_credential = compare_rewrite_facts("شهادة PMP قيد التحضير.", "شهادة PMP معتمدة.")
        self.assertIn("qualification_status_changed", arabic_credential["issues"])
        arabic_polarity = compare_rewrite_facts("لا أملك خبرة في بايثون.", "أملك خبرة في بايثون.")
        self.assertIn("polarity_changed", arabic_polarity["issues"])
        protected = compare_rewrite_facts("Built Python APIs.", "Built Python APIs at Acme.", ["Acme"])
        self.assertIn("protected_fact_added", protected["issues"])
        self.assertNotIn("protected_fact_added", compare_rewrite_facts("Worked annually.", "Worked annually.", ["Ann"])["issues"])

    def test_rewrite_rejects_changed_dates_and_reports_removed_facts(self):
        result = compare_rewrite_facts("Worked 2020 to 2022, serving 14 clients.", "Worked 2021 to 2022, serving 10 clients.")
        self.assertFalse(result["accepted"])
        self.assertIn("date_fact_changed", result["issues"])
        self.assertIn("numeric_fact_changed", result["issues"])
        self.assertTrue(result["removed_facts"])
        self.assertFalse(result["semantic_proof"])

    def test_rewrite_cannot_promote_title_or_proficiency(self):
        for original, proposed in (("Software Engineer", "Senior Software Engineer"),
                                   ("Used Python", "Python expert"),
                                   ("مهندس برمجيات", "مهندس برمجيات أول"),
                                   ("استخدمت بايثون", "خبير في بايثون")):
            with self.subTest(proposed=proposed):
                self.assertIn("unsupported_proficiency_or_seniority", compare_rewrite_facts(original, proposed)["issues"])
        self.assertTrue(compare_rewrite_facts("Senior engineer built APIs", "Senior engineer developed APIs")["accepted"])


if __name__ == "__main__":
    unittest.main()

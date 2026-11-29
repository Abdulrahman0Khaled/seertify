"""اختبارات حارس توسّع النطاق وتغطية متطلبات الوظيفة."""
import unittest

from cv_quality import coverage_caution, keyword_coverage, scope_flags


class ScopeFlagTests(unittest.TestCase):
    def test_flags_management_not_supported_by_evidence(self):
        evidence = ["تصميم خطوط إنتاج بيانات موزعة باستخدام Kubernetes وKafka لمعالجة 10 ملايين طلب."]
        draft = "أدرت مجموعات Kubernetes في بيئة الإنتاج بكفاءة عالية."
        flags = scope_flags(draft, evidence)
        self.assertEqual(len(flags), 1)
        self.assertIn("Kubernetes", flags[0])

    def test_accepts_management_when_evidence_supports_it(self):
        evidence = ["أدرت مجموعات Kubernetes في الإنتاج لمدة ثلاث سنوات."]
        draft = "أدرت مجموعات Kubernetes في بيئة الإنتاج."
        self.assertEqual(scope_flags(draft, evidence), [])

    def test_ignores_sentences_without_technical_object(self):
        self.assertEqual(scope_flags("أدرت فريقاً من خمسة مهندسين.", ["قيادة فريق من 5 مهندسين"]), [])


class CoverageTests(unittest.TestCase):
    def test_reports_covered_and_missing(self):
        job = {"title": "مهندس DevOps", "requirements": ["Kubernetes", "Terraform", "CI/CD"]}
        draft = {"headline": "مهندس سحابة", "summary": {"text": "خبرة في Kubernetes"}, "skills": ["Docker"], "sections": []}
        coverage = keyword_coverage(draft, job)
        self.assertIn("Kubernetes", coverage["covered"])
        self.assertIn("Terraform", coverage["missing"])
        self.assertGreater(coverage["ratio"], 0)

    def test_no_job_returns_empty(self):
        self.assertEqual(keyword_coverage({"headline": "x"}, {}), {})

    def test_caution_only_when_missing(self):
        self.assertIsNone(coverage_caution({"covered": ["A"], "missing": [], "ratio": 1.0}))
        self.assertIn("Terraform", coverage_caution({"covered": ["A"], "missing": ["Terraform"], "ratio": 0.5}))


if __name__ == "__main__":
    unittest.main()

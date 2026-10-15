"""اختبارات انحدار لسبب المشكلة الجذري: بنية الأسطر من استخراج PDF.

المشكلة الأصلية: استخراج PDF يعيد جملة واحدة على 2-3 أسطر (نص مضبوط الحافة)
ويُخرج رموز القوائم من خطوط رمزية (Wingdings). فكل تحليل يعامل «السطر» كوحدة
معنى فينهار: سيرة فيها 3 وظائف تُختزل إلى مسمّى واحد بلا أي تحذير.

هذه الاختبارات تمنع تكراره مستقبلاً.
"""
import unittest

from cv_parser import (canonicalize_symbols, extract_experience_entries, normalize_extracted_text,
                       parse_cv, split_sections, wrapped_line_ratio)

WINGDINGS_BULLET = "\uf0b7"  # رمز القائمة في خطوط Symbol/Wingdings

# سيرة مصنوعة بتنسيق مضبوط الحافة تماماً كاستخراج PDF الحقيقي:
# كل جملة مقطوعة على سطرين، والقوائم برموز Wingdings، والمسمّى والجهة على سطر واحد
WRAPPED_CV = """SARA ALQAHTANI
Jeddah
sara@example.com
+966 55 123 4567
Summary
Data enthusiast with five years of experience building reporting pipelines and
supporting analytics teams across retail and logistics operations. Comfortable
with SQL, Python and dashboard design.
Experience
Senior Data Analyst - Namaa Retail Group | March 2019 - Present
\uf0b7 Built and maintained reporting pipelines used by the merchandising team to
track weekly performance and stock movement.
\uf0b7 Automated reconciliation checks that cut manual review time by sixty percent
across the quarterly close.
Data Analyst - Gulf Logistics Co | June 2016 - February 2019
\uf0b7 Produced shipment dashboards in Power BI for regional operations managers to
monitor on-time delivery.
Junior Analyst - Sadaf Trading | September 2015 - May 2016
\uf0b7 Compiled sales reports and cleaned product master data for the finance team to
support monthly closing.
Education
Bachelor of Science in Statistics, King Abdulaziz University, 2015
Skills: SQL, Python, Power BI, Excel, Tableau, Data Modeling
"""


class TestTextNormalization(unittest.TestCase):
    def test_wrapped_lines_are_rejoined(self):
        text = ("Data enthusiast with five years of experience building reporting pipelines and\n"
                "supporting analytics teams across retail and logistics operations.\n")
        joined = normalize_extracted_text(text)
        self.assertEqual(len([l for l in joined.split("\n") if l.strip()]), 1)
        self.assertIn("pipelines and supporting analytics", joined)

    def test_bullet_continuation_is_rejoined(self):
        """البند النقطي يُلتفّ أيضاً — كان لا يُدمج فتضيع بنية القسم."""
        text = ("\uf0b7 Built reporting pipelines used by the merchandising team to\n"
                "track weekly performance and stock movement.\n")
        joined = normalize_extracted_text(text)
        self.assertIn("team to track weekly", joined)

    def test_structural_lines_are_never_merged(self):
        text = ("Experience\n"
                "Senior Data Analyst - Namaa Retail Group | March 2019 - Present\n"
                "\uf0b7 First bullet item that is long enough to be joined if we allowed it\n"
                "\uf0b7 Second bullet item that must stay on its own separate line here\n"
                "sara@example.com\n"
                "https://linkedin.com/in/sara\n")
        joined = normalize_extracted_text(text)
        lines = [l for l in joined.split("\n") if l.strip()]
        self.assertIn("Experience", lines)                      # عنوان قسم لم يُدمج
        self.assertEqual(sum(1 for l in lines if l.startswith("•")), 2)  # بندان لا ثلاثة
        self.assertIn("sara@example.com", lines)                # اتصال لم يُدمج

    def test_symbol_bullets_are_canonicalised(self):
        self.assertEqual(canonicalize_symbols(f"{WINGDINGS_BULLET} item"), "• item")
        self.assertNotIn("\uf0b7", canonicalize_symbols(f"{WINGDINGS_BULLET} item"))
        self.assertEqual(canonicalize_symbols("no\u200bbreak\xad"), "nobreak")

    def test_wrapped_ratio_detects_broken_layout(self):
        self.assertGreater(wrapped_line_ratio(WRAPPED_CV), 0.15)
        self.assertEqual(wrapped_line_ratio("One line.\nTwo lines.\nThree lines."), 0.0)


class TestExperienceExtractionFromBrokenLayout(unittest.TestCase):
    """سيرة مكسورة الأسطر ورموزها الرمزية كانت تُنتج مسمّى واحداً — الآن كاملة."""

    def setUp(self):
        self.parsed = parse_cv(WRAPPED_CV)

    def test_all_three_roles_are_extracted(self):
        entries = self.parsed["experience_entries"]
        self.assertEqual(len(entries), 3, [e["title"] for e in entries])
        self.assertEqual([e["title"] for e in entries],
                         ["Senior Data Analyst", "Data Analyst", "Junior Analyst"])

    def test_companies_come_from_the_title_line(self):
        entries = self.parsed["experience_entries"]
        self.assertEqual(entries[0]["company"], "Namaa Retail Group")
        self.assertEqual(entries[1]["company"], "Gulf Logistics Co")
        self.assertEqual(entries[2]["company"], "Sadaf Trading")
        self.assertEqual(self.parsed["companies"],
                         ["Namaa Retail Group", "Gulf Logistics Co", "Sadaf Trading"])

    def test_no_wingdings_leaks_into_output(self):
        for entry in self.parsed["experience_entries"]:
            for bullet in entry["bullets"]:
                self.assertNotIn("\uf0b7", bullet)

    def test_queries_cover_every_role(self):
        queries = " | ".join(self.parsed["suggested_queries"])
        for role in ("Senior Data Analyst", "Data Analyst", "Junior Analyst"):
            self.assertIn(role, queries)

    def test_quality_gate_reports_the_repaired_layout(self):
        quality = self.parsed["extraction_quality"]
        self.assertGreater(quality["wrapped_line_ratio"], 0.15)
        self.assertGreater(quality["symbol_chars_cleaned"], 0)
        self.assertFalse(quality["suspect"])
        self.assertTrue(any("مقطوعة في منتصف الجملة" in w for w in self.parsed["warnings"]))

    def test_sections_detected(self):
        sections = split_sections(normalize_extracted_text(WRAPPED_CV))
        self.assertIn("experience", sections)
        self.assertIn("skills", sections)


class TestQualityGateCatchesSilentFailure(unittest.TestCase):
    """البوّابة تُعلن الانهيار بدل إنتاج ملف ناقص بصمت."""

    def test_unreadable_experience_section_is_flagged(self):
        # قسم خبرات بلا أي مسمّى قابل للقراءة (نص مبهم بلا تواريخ أو كلمات مسمّى)
        odd = ("Some Person\nodd@example.com\n"
               "Experience\ntypographic decoration only here\nmore decoration text\n"
               "Skills: SQL, Python\n" + "filler words " * 120)
        parsed = parse_cv(odd)
        self.assertTrue(parsed["extraction_quality"]["suspect"])
        self.assertTrue(any("لم نقرأ منه أي وظيفة" in w for w in parsed["warnings"]))

    def test_clean_cv_is_not_flagged(self):
        parsed = parse_cv(WRAPPED_CV)
        self.assertFalse(parsed["extraction_quality"]["suspect"])


if __name__ == "__main__":
    unittest.main()

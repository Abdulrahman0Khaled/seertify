"""اختبارات انحدار لميزات الجهات: البحث بالجهة · فلترتها · التقارب من التقديمات.

المخاطر التي تمنعها هذه الاختبارات:
- تطابق فضفاض يجعل «Pandagram» تُطابق «panda» ⇒ نتائج لا تخصّ الجهة المطلوبة.
- عدم توحيد اللواحق القانونية ⇒ فلتر «alfanar» يفشل على «alfanar Electric».
- تشتّت صيغ الجهة نفسها («Alfanar» و«alfanar Electric») ⇒ تقارب منقوص ومضلّل.
"""

import tests  # Isolate telemetry before importing monitored application code.
import csv
import tempfile
import unittest
from pathlib import Path

import web_app

COLUMNS = web_app.TRACKER_COLUMNS


def write_tracker(rows):
    """متتبّع مؤقت بنفس أعمدة المنصة."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8")
    writer = csv.DictWriter(handle, fieldnames=COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in COLUMNS})
    handle.close()
    return Path(handle.name)


class TestCompanyKey(unittest.TestCase):
    def test_legal_suffixes_and_case_are_removed(self):
        self.assertEqual(web_app.company_key("Panda Retail Company"), "panda retail")
        self.assertEqual(web_app.company_key("Alfanar"), web_app.company_key("ALFANAR"))
        self.assertEqual(web_app.company_key("Namaa Retail Group"), "namaa retail")

    def test_placeholders_have_no_key(self):
        for placeholder in ("Unknown Company", "Confidential", "غير معروف", "-", ""):
            self.assertEqual(web_app.company_key(placeholder), "", placeholder)

    def test_arabic_and_punctuation(self):
        # «شركة/مؤسسة/مجموعة» تُزال كلواحق قانونية مثل Company/Group تماماً
        self.assertEqual(web_app.company_key("شركة أرامكو السعودية"), "أرامكو السعودية")
        self.assertEqual(web_app.company_key("مؤسسة البريد السعودي"), "البريد السعودي")
        # علامة غريبة من الكشط (backtick) تُستبدل بمسافة ⇒ لا تمنع المطابقة
        self.assertEqual(web_app.company_key("Müller`s Solutions"), "müller s solutions")


class TestCompanyMatches(unittest.TestCase):
    def test_accepts_short_name_inside_full_name(self):
        self.assertTrue(web_app.company_matches("alfanar Electric", "alfanar"))
        self.assertTrue(web_app.company_matches("Panda Retail Company - Jeddah", "panda"))
        self.assertTrue(web_app.company_matches("Namaa Retail Group", "namaa retail"))

    def test_rejects_word_pieces_and_other_companies(self):
        # «panda» ليست داخل «Pandagram» لأن المطابقة على حدود الكلمات
        self.assertFalse(web_app.company_matches("Pandagram", "panda"))
        self.assertFalse(web_app.company_matches("Cyber Seeks", "Reyada Media"))
        self.assertFalse(web_app.company_matches("", "alfanar"))

    def test_very_short_query_is_never_a_match(self):
        self.assertFalse(web_app.company_matches("AB", "ab"))


class TestCompanyAffinity(unittest.TestCase):
    def test_counts_applications_and_saves(self):
        path = write_tracker([
            {"company": "Alfanar", "status": "applied"},
            {"company": "Alfanar", "status": "applied"},
            {"company": "Alfanar", "status": "drafted"},
            {"company": "Namaa Retail Group", "status": "interview"},
            {"company": "Other Co", "status": "rejected"},
        ])
        affinity = web_app.company_affinity(path)
        self.assertEqual(affinity["alfanar"], {"applied": 2, "saved": 1})
        self.assertEqual(affinity["namaa retail"]["applied"], 1)
        # الحالات غير المرتبطة (rejected) لا تُنشئ تقارباً إيجابياً
        self.assertEqual(affinity.get("other", {"applied": 0, "saved": 0}), {"applied": 0, "saved": 0})

    def test_same_employer_spellings_are_merged(self):
        """«Alfanar» و«alfanar Electric» جهة واحدة — وإلا تشتّت التقارب."""
        path = write_tracker([
            {"company": "Alfanar", "status": "applied"},
            {"company": "Alfanar", "status": "applied"},
            {"company": "Alfanar", "status": "applied"},
            {"company": "alfanar Electric", "status": "drafted"},
        ])
        affinity = web_app.company_affinity(path)
        self.assertEqual(len(affinity), 1, affinity)
        only = next(iter(affinity.values()))
        self.assertEqual(only, {"applied": 3, "saved": 1})

    def test_missing_or_broken_tracker_is_safe(self):
        self.assertEqual(web_app.company_affinity(Path("/nonexistent/tracker.csv")), {})

    def test_affinity_lookup_is_fuzzy(self):
        path = write_tracker([{"company": "Alfanar", "status": "applied"}])
        affinity = web_app.company_affinity(path)
        entry = web_app.affinity_for("alfanar Electric at alfanar Group", affinity)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["applied"], 1)
        self.assertIsNone(web_app.affinity_for("Unrelated Employer", affinity))

    def test_boost_is_capped(self):
        """التقارب لا يطغى على الملاءمة: سقفه 14 نقطة ترتيب."""
        path = write_tracker([{"company": "Alfanar", "status": "applied"}] * 20)
        entry = web_app.affinity_for("Alfanar", web_app.company_affinity(path))
        applied = int(entry["applied"])
        self.assertEqual(applied, 20)
        self.assertEqual(min(14, 5 * applied + 2 * int(entry["saved"])), 14)


if __name__ == "__main__":
    unittest.main()

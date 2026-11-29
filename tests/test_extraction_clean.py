import unittest

import studio_processing as sp


class CleanExtractedTests(unittest.TestCase):
    def test_presentation_forms_become_standard_arabic(self):
        # PDF يستخرج «اﻟﺴﻴﺮة» بأشكال عرض لا تُطابق البحث ولا تُقرأ في الواجهة.
        self.assertEqual(sp._clean_extracted("اﻟﺴﻴﺮة اﻟﺬاﺗﻴﺔ"), "السيرة الذاتية")

    def test_english_untouched(self):
        line = "Senior data engineer at Telecom"
        self.assertEqual(sp._clean_extracted(line), line)

    def test_rtl_marks_removed(self):
        self.assertEqual(sp._clean_extracted("محاسب\u200f"), "محاسب")

    def test_glued_cells_get_separated(self):
        row = [{"text": "الجلسة", "x0": "10"}, {"text": "المدة", "x0": "80"}]
        self.assertEqual(sp._clean_extracted("الجلسةالمدة", row), "الجلسة المدة")

    def test_spaced_text_kept_as_is(self):
        row = [{"text": "الجلسة", "x0": "10"}, {"text": "المدة", "x0": "80"}]
        self.assertEqual(sp._clean_extracted("الجلسة المدة", row), "الجلسة المدة")

    def test_empty_is_safe(self):
        self.assertEqual(sp._clean_extracted(None), "")
        self.assertEqual(sp._clean_extracted(""), "")


if __name__ == "__main__":
    unittest.main()

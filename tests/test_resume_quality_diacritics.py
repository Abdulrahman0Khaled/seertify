"""Offline comparison: preserve Arabic marks while avoiding false OCR routing."""
import os
import unittest
from unittest.mock import Mock, patch

from resume_quality import assess_text_quality, pdf_page_texts


ARABIC = "مُهَنْدِس بَرْمَجِيَّات ذُو خِبْرَة فِي تَطْوِير تَطْبِيقَات الوِيب وَقَوَاعِد البَيَانَات وَتَحْلِيل النُظُم وَإِدَارَة المَشَارِيع"


class DiacriticQualityTests(unittest.TestCase):
    def assess(self, text, enabled):
        with patch.dict(os.environ, {"RESUME_TEXT_QUALITY_V2": "true" if enabled else "false"}):
            return assess_text_quality(text)

    def test_flag_keeps_existing_behavior_until_approved(self):
        old = self.assess(ARABIC, False)
        new = self.assess(ARABIC, True)
        self.assertIn("fragmented_text", old["reasons"])
        self.assertFalse(new["needs_ocr"])
        self.assertEqual(old["version"], "1")
        self.assertEqual(new["version"], "2")

    def test_native_transcript_keeps_all_marks_and_needs_no_layout_fallback(self):
        page = Mock()
        page.extract_text.return_value = ARABIC
        page.get.return_value.get_object.return_value = {}
        reader = Mock(pages=[page])
        with patch.dict(os.environ, {"RESUME_TEXT_QUALITY_V2": "true"}), patch("pdfplumber.open") as fallback:
            result = pdf_page_texts(reader, b"synthetic")
        self.assertEqual(result[0]["text"], ARABIC)
        self.assertFalse(result[0]["needs_ocr"])
        fallback.assert_not_called()

    def test_real_fragmentation_and_corruption_remain_rejected_in_both_languages(self):
        samples = ["م ه ن د س ب ر م ج ي ا ت م ت خ ص ص ف ي ع ل م ا ل ب ي ا ن ا ت",
                   "a b c d e f g h i j k l m n o p q r s t u v w x",
                   "Engineer with unreadable (cid:123) symbols in the profile.",
                   "مهندس برمجيات يتضمن نصه حرفًا تالفًا \ufffd ضمن الخبرات والمهارات",
                   "A long enough synthetic text with a null\x00control character.",
                   "اَ" * 25]
        for text in samples:
            with self.subTest(text=text):
                self.assertTrue(self.assess(text, True)["needs_ocr"])

    def test_english_arabic_and_mixed_readable_controls_remain_usable(self):
        for text in ["Software engineer building reliable Python APIs and SQL databases.",
                     "مهندسة برمجيات تعمل على بناء وتطوير الأنظمة الداخلية",
                     ARABIC + " Python SQL developer",
                     "Résumé engineer develops reliable software and manages technical projects."]:
            with self.subTest(text=text):
                self.assertFalse(self.assess(text, True)["needs_ocr"])

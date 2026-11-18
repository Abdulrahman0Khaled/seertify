import os
import unittest
from unittest.mock import patch

from local_language import experimental_script_hint, normalize_search_text, script_profile


POSITIVE_PAIRS = [
    ("مُهَنْدِس بيانات", "مهندس بيانات"),
    ("مـهندس بيانات", "مهندس بيانات"),
    ("إدارة المشاريع", "ادارة المشاريع"),
    ("مُطوّر Python", "مطور Python"),
    ("خبرة ٣ سنوات", "خبرة 3 سنوات"),
    ("خبرة ۳ سنوات", "خبرة 3 سنوات"),
    ("مطور\u200f Python", "مطور Python"),
    ("Ｎｏｄｅ.js Developer", "Node.js Developer"),
    ("C# Developer", "c# developer"),
    ("  مهندس\tبيانات ", "مهندس بيانات"),
]
NEGATIVE_PAIRS = [
    ("C developer", "C++ developer"),
    ("C# developer", "C++ developer"),
    (".NET developer", "NET developer"),
    ("Node.js", "Nodejs"),
    ("قادة", "قاده"),
    ("مدير مبتدئ", "مدير خبير"),
    ("لا يشترط ترخيص", "يشترط ترخيص"),
    ("خبرة 3 سنوات", "خبرة 4 سنوات"),
]


class LocalLanguageTests(unittest.TestCase):
    def test_retrieval_variants_and_technical_distinctions(self):
        for left, right in POSITIVE_PAIRS:
            with self.subTest(left=left):
                self.assertEqual(normalize_search_text(left), normalize_search_text(right))
        for left, right in NEGATIVE_PAIRS:
            with self.subTest(left=left):
                self.assertNotEqual(normalize_search_text(left), normalize_search_text(right))

    def test_script_does_not_claim_language(self):
        for text, expected in [
            ("مهندس برمجيات وخبرة في تطوير التطبيقات", "arabic"),
            ("Software engineer building applications", "latin"),
            ("Développeur logiciel avec expérience", "latin"),
            ("تطوير البرمجيات Software development", "mixed"),
            ("Разработка программного обеспечения", "other"),
            ("SQL ٣", "unknown"),
            ("1234 !!!", "unknown"),
        ]:
            with self.subTest(text=text):
                result = script_profile(text)
                self.assertEqual(result["script"], expected)
                self.assertFalse(result["language_verified"])

    def test_feature_is_opt_in(self):
        with patch.dict(os.environ, {"LOCAL_LANGUAGE_HINTS_ENABLED": "false"}):
            self.assertFalse(experimental_script_hint("نص عربي واضح بما يكفي")["enabled"])
        with patch.dict(os.environ, {"LOCAL_LANGUAGE_HINTS_ENABLED": "true"}):
            self.assertEqual(experimental_script_hint("نص عربي واضح بما يكفي")["script"], "arabic")

    def test_limits_and_normalization_idempotency(self):
        for text, _ in POSITIVE_PAIRS:
            normalized = normalize_search_text(text)
            self.assertEqual(normalize_search_text(normalized), normalized)
        with self.assertRaises(ValueError):
            script_profile("x" * 100_001)
        with self.assertRaises(TypeError):
            normalize_search_text(None)
        with self.assertRaises(ValueError):
            script_profile("text", minimum_letters=0)

import unittest

import bidi_fix


class RepairTests(unittest.TestCase):
    def test_reversed_mixed_line_is_restored(self):
        broken = "incident response — و1 SOC و SIEM أمن سيبراني"
        fixed = bidi_fix.repair_line(broken)
        self.assertTrue(fixed.startswith("سيبراني"))
        self.assertIn("incident response", fixed)  # ترتيب الكلمتين اللاتينيتين محفوظ

    def test_correct_arabic_line_untouched(self):
        line = "خبرة في Kubernetes و Docker لإدارة الحاويات على السحابة"
        self.assertEqual(bidi_fix.repair_line(line), line)

    def test_pure_english_untouched(self):
        line = "Senior data engineer with six years building pipelines"
        self.assertEqual(bidi_fix.repair_line(line), line)

    def test_pure_arabic_untouched(self):
        line = "أخصائي موارد بشرية مسؤول عن التوظيف والتدريب"
        self.assertEqual(bidi_fix.repair_line(line), line)

    def test_label_lines_are_never_reordered(self):
        # سطور «Label: قيمة» سليمة أصلاً، وأي قلب يفسد بيانات حقيقية.
        for line in ("Name: أحمد علي", "Phone: +20 100 200 3000 هاتف",
                     "Email: a@b.com أحمد", "Python للمبتدئين course"):
            self.assertEqual(bidi_fix.repair_line(line), line)

    def test_numbers_and_dates_survive(self):
        line = "Phone: +966 55 123 4567 هاتف العمل"
        self.assertEqual(bidi_fix.repair_line(line), line)
        date = "تاريخ 12/06/2019"
        self.assertIn("12/06/2019", bidi_fix.repair_line(date))

    def test_connector_only_arabic_is_not_reordered(self):
        # لا توجد كلمة عربية حقيقية ⇒ احتمال أن السطر سليم، فلا نلمسه.
        line = "Terraform — 1 , GitOps و DevOps CI/CD pipelines"
        self.assertEqual(bidi_fix.repair_line(line), line)

    def test_latin_lead_with_real_arabic_content_is_reordered(self):
        broken = "Terraform — محاسبة مالية GitOps و DevOps CI/CD pipelines"
        fixed = bidi_fix.repair_line(broken)
        self.assertTrue(fixed.startswith("DevOps"))
        self.assertIn("Terraform", fixed)

    def test_does_not_mirror_characters(self):
        line = "MySQL و PostgreSQL"
        self.assertEqual(bidi_fix.repair_line(line), line)
        self.assertNotIn("LQSyM", bidi_fix.repair_line(line))

    def test_empty_is_safe(self):
        self.assertEqual(bidi_fix.repair_line(""), "")
        self.assertEqual(bidi_fix.repair(""), "")


if __name__ == "__main__":
    unittest.main()

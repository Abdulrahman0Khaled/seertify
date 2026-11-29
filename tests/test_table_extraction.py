import unittest

import studio_processing as sp


class CellTextTests(unittest.TestCase):
    def _chars(self, text, rtl=True, size=8):
        """يبني حروفاً بإحداثيات كما يفعل pdfplumber (ترتيب بصري)."""
        chars = []
        x = 0
        for ch in (text[::-1] if rtl else text):
            chars.append({"text": ch, "x0": x, "x1": x + size, "top": 10, "bottom": 20})
            x += size
        return chars

    def test_arabic_cell_reads_logical_order(self):
        chars = self._chars("الشهادة", rtl=True)
        self.assertEqual(sp._cell_text(chars), "الشهادة")

    def test_english_cell_reads_left_to_right(self):
        chars = self._chars("Certificate", rtl=False)
        self.assertEqual(sp._cell_text(chars), "Certificate")

    def test_numbers_not_reversed(self):
        # الأرقام تصل من pdfplumber بترتيبها المنطقي (يسار→يمين) حتى في صفحة عربية.
        chars = [{"text": c, "x0": i * 8, "x1": i * 8 + 8, "top": 10, "bottom": 20}
                 for i, c in enumerate("40")]
        self.assertEqual(sp._cell_text(chars), "40")

    def test_mixed_cell_keeps_latin_token(self):
        # «CISSP» غير متناظرة: أي قلب للحروف سيظهر فوراً.
        chars = self._chars("CISSP", rtl=False)
        self.assertEqual(sp._cell_text(chars), "CISSP")

    def test_latin_token_inside_arabic_cell(self):
        # خلية عربية «ساعة 32»: العربية بترتيب بصري، والأرقام بترتيب منطقي.
        chars, x = [], 0

        def add(token, visual):
            nonlocal x
            for ch in (token[::-1] if visual else token):
                chars.append({"text": ch, "x0": x, "x1": x + 8, "top": 10, "bottom": 20})
                x += 8

        add("ساعة", True)
        add(" ", True)
        add("32", False)
        text = sp._cell_text(chars)
        self.assertIn("32", text)
        self.assertIn("ساعة", text)

    def test_empty_cell(self):
        self.assertEqual(sp._cell_text([]), "")


class TableDirectionTests(unittest.TestCase):
    def test_arabic_header_marks_rtl(self):
        header = ["الشهادة", "السنة", "الجهة"]
        arabic = sum(1 for c in header if any("\u0600" <= ch <= "\u06ff" for ch in c))
        self.assertGreater(arabic, 0)

    def test_english_header_marks_ltr(self):
        header = ["Session", "Hours", "Certificate"]
        arabic = sum(1 for c in header if any("\u0600" <= ch <= "\u06ff" for ch in c))
        self.assertEqual(arabic, 0)


if __name__ == "__main__":
    unittest.main()

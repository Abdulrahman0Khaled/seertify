"""Real PDF geometry checks for logical RTL order and bounded layout output."""
from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

import pdfplumber
from pypdf import PdfReader
from weasyprint import HTML

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio_processing import MAX_LAYOUT_LINES, _check_layout_line_count, process


def make_pdf(body: str, page_css="@page { size: A4; margin: 36px }") -> bytes:
    html = f"""<!doctype html><html><head><meta charset='utf-8'>
      <style>{page_css}
      body {{ font-family: 'DejaVu Sans'; font-size: 14px }}
      p {{ margin: 0 0 18px }} .rtl {{ direction: rtl; text-align: right }}
      .ltr {{ direction: ltr; text-align: left }}</style>
      </head><body>{body}</body></html>"""
    return HTML(string=html).write_pdf()


class StudioProcessingTest(unittest.TestCase):
    def test_bilingual_pdf_lines_keep_logical_arabic_and_mixed_word_order(self):
        blob = make_pdf("<p class='rtl'>سارة التجريبية</p>"
                        "<p class='ltr'>Senior AI Engineer sara.test@example.test +971 50 123 4567</p>"
                        "<p class='rtl'>مهندسة Python في الرياض 2024</p>"
                        "<p class='ltr'>Phone +971 50 123 4567</p>")
        # Verify the source has real per-character geometry before testing our
        # layout reconstruction. pdfplumber returns these Arabic runs in visual
        # glyph order for this WeasyPrint fixture.
        with pdfplumber.open(io.BytesIO(blob)) as pdf:
            page = pdf.pages[0]
            self.assertGreater(len(page.chars), 20)
            self.assertTrue(page.extract_words())

        native = [line.strip() for line in PdfReader(io.BytesIO(blob)).pages[0].extract_text().splitlines()
                  if line.strip()]
        result = process(blob, "pdf", allow_ocr=False)
        lines = [line for page in result["pages"] for line in page["lines"]]
        text = "\n".join(line["text"] for line in lines)
        self.assertIn("سارة التجريبية", text)
        self.assertIn("Senior AI Engineer", text)
        self.assertIn("sara.test@example.test", text)
        self.assertIn("+971 50 123 4567", text)
        for token in ("مهندسة", "Python", "الرياض", "2024"):
            self.assertIn(token, text)
        self.assertIn("Phone +971 50 123 4567", text)
        self.assertTrue(all(line["bbox"][2] > 0 and line["bbox"][3] > 0 for line in lines))
        self.assertTrue(all(line["method"] == "native_pypdf_text+pdfplumber_geometry" for line in lines))
        self.assertTrue(all(line["text"] in native for line in lines))

    def test_parallel_columns_are_read_by_column_without_mixing_rows(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        writer = PdfWriter(); page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        chunks = []
        for i in range(8):
            for x, text in ((40, f"Left line {i} experience"), (420, f"Right line {i} skills")):
                chunks.append(f"BT /F1 12 Tf {x} {700-i*20} Td ({text}) Tj ET")
        stream = DecodedStreamObject(); stream.set_data("\n".join(chunks).encode()); page[NameObject("/Contents")] = writer._add_object(stream)
        output = io.BytesIO(); writer.write(output)
        result = process(output.getvalue(), "pdf", allow_ocr=False)["pages"][0]
        self.assertEqual(result["columns_detected"], 2)
        text = [line["text"] for line in result["lines"]]
        self.assertEqual(len(text), 16)
        self.assertTrue(all("Left" in line for line in text[:8]))
        self.assertTrue(all("Right" in line for line in text[8:]))

    def test_pdf_layout_line_count_has_canonical_limit(self):
        _check_layout_line_count(MAX_LAYOUT_LINES)
        with self.assertRaisesRegex(ValueError, "^DOCUMENT_LINE_LIMIT$"):
            _check_layout_line_count(MAX_LAYOUT_LINES + 1)


if __name__ == "__main__":
    unittest.main()


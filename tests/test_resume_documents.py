"""Fast local contract tests for resume document boundaries and rendering."""
import io
import json
import unittest
import zipfile

from docx import Document
from pypdf import PdfWriter

from resume_documents import (
    DocumentError,
    TEMPLATES,
    ingest_document,
    render_document,
    validate_artifact,
)


def sample_resume(language="en"):
    return {
        "language": language,
        "career_level": "mid",
        "basics": {"name": "مها سالم" if language == "ar" else "Maya Salem",
                   "label": "مهندسة برمجيات" if language == "ar" else "Software Engineer",
                   "email": "maya@example.com", "phone": "+1 555 0100", "location": "Dubai",
                   "summary": "خبرة في تطوير الأنظمة" if language == "ar" else "Builds reliable systems",
                   "url": "", "profiles": []},
        "work": [{"name": "Example Co", "position": "Engineer", "startDate": "2021-01",
                  "endDate": "2024-06", "summary": "Built services", "highlights": ["Maintained Python APIs"],
                  "technologies": ["Python"], "employment_type": "", "results": []}],
        "education": [], "certificates": [], "skills": [{"name": "Python", "keywords": [], "level": "", "category": ""}],
        "projects": [], "languages": [], "sections": [],
        "section_order": ["summary", "work", "education", "skills", "projects", "certificates", "languages"],
    }


class ResumeDocumentTests(unittest.TestCase):
    def test_template_registry_contains_six_bilingual_styles(self):
        self.assertEqual(len(TEMPLATES), 6)
        self.assertTrue(all(item["languages"] == ["ar", "en"] for item in TEMPLATES))
        self.assertEqual(len({item["id"] for item in TEMPLATES}), 6)

    def test_docx_render_is_editable_and_independently_readable(self):
        for language in ("en", "ar"):
            with self.subTest(language=language):
                result = render_document(sample_resume(language), "docx")
                self.assertTrue(result["blob"].startswith(b"PK"))
                self.assertIn(result["validation"]["status"], {"valid", "valid_with_warnings"})
                self.assertTrue(result["validation"]["checks"]["resume_facts_present"])
                reopened = Document(io.BytesIO(result["blob"]))
                text = "\n".join(p.text for p in reopened.paragraphs)
                self.assertIn(sample_resume(language)["basics"]["name"], text)
                if language == "ar":
                    xml = reopened.paragraphs[0]._p.xml
                    self.assertIn("w:bidi", xml)
                    self.assertIn("w:rtl", xml)

    def test_every_template_renders_and_passes_content_order_checks(self):
        for template in TEMPLATES:
            language = "ar" if template["id"] == "arabic-professional" else "en"
            with self.subTest(template=template["id"]):
                result = render_document(sample_resume(language), "docx", template["id"])
                self.assertIn(result["validation"]["status"], {"valid", "valid_with_warnings"})
                self.assertTrue(result["validation"]["checks"]["resume_facts_present"])

    def test_import_preserves_source_and_builds_unconfirmed_canonical_facts(self):
        source = b"Maya Salem\nSoftware Engineer\nmaya@example.com\n\nExperience\n2021 - 2024\nBuilt Python services and maintained APIs."
        result = ingest_document(source, "candidate.txt")
        self.assertEqual(result["source_blob"], source)
        self.assertEqual(result["source"]["sha256"], __import__("hashlib").sha256(source).hexdigest())
        self.assertEqual(result["document"]["basics"]["email"], "maya@example.com")
        self.assertTrue(any(item["status"] == "extracted_unconfirmed" for item in result["document"]["evidence"]))

    def test_docx_import_reads_paragraphs_and_table_content_in_order(self):
        document = Document()
        document.add_paragraph("First paragraph")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Table role"
        table.cell(0, 1).text = "Table company"
        document.add_paragraph("Last paragraph")
        stream = io.BytesIO()
        document.save(stream)
        result = ingest_document(stream.getvalue(), "source.docx")
        extracted = result["extraction"]["text"]
        self.assertLess(extracted.index("First paragraph"), extracted.index("Table role"))
        self.assertLess(extracted.index("Table company"), extracted.index("Last paragraph"))

    def test_json_import_requires_canonical_shape_and_type_match(self):
        source = json.dumps(sample_resume(), ensure_ascii=False).encode()
        imported = ingest_document(source, "resume.json")
        self.assertEqual(imported["document"]["basics"]["name"], "Maya Salem")
        with self.assertRaises(DocumentError) as caught:
            ingest_document(b'{"unexpected_field":true}', "resume.json")
        self.assertEqual(caught.exception.code, "INVALID_RESUME_JSON")
        with self.assertRaises(DocumentError) as mismatch:
            ingest_document(b"not a pdf", "resume.pdf")
        self.assertEqual(mismatch.exception.code, "TYPE_MISMATCH")

    def test_scanned_pdf_and_unsupported_layout_are_explicit(self):
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        stream = io.BytesIO()
        writer.write(stream)
        with self.assertRaises(DocumentError) as caught:
            ingest_document(stream.getvalue(), "scan.pdf", run_ocr=True)
        self.assertEqual(caught.exception.code, "OCR_UNAVAILABLE")
        with self.assertRaises(DocumentError) as preserve:
            ingest_document(b"PK fake", "source.docx", mode="preserve_layout")
        self.assertEqual(preserve.exception.code, "UNSUPPORTED_LAYOUT_MODE")

    def test_docx_zip_and_page_size_limits(self):
        with self.assertRaises(DocumentError) as invalid:
            ingest_document(b"PKnotzip", "source.docx")
        self.assertEqual(invalid.exception.code, "INVALID_DOCX")
        with self.assertRaises(DocumentError) as oversized:
            ingest_document(b"x" * (5 * 1024 * 1024 + 1), "source.txt")
        self.assertEqual(oversized.exception.code, "DOCUMENT_TOO_LARGE")

    def test_validation_detects_lost_required_text(self):
        resume = sample_resume()
        corrupt = io.BytesIO()
        doc = Document()
        doc.add_paragraph("A different person")
        doc.save(corrupt)
        result = validate_artifact(resume, corrupt.getvalue(), "docx")
        self.assertEqual(result["status"], "failed")
        self.assertIn("missing_core_field", result["issues"])

    def test_validation_detects_lost_employer_even_when_contact_remains(self):
        resume = sample_resume()
        damaged = io.BytesIO()
        doc = Document()
        doc.add_paragraph("Maya Salem")
        doc.add_paragraph("Software Engineer")
        doc.add_paragraph("maya@example.com | +1 555 0100 | Dubai")
        for heading in ("Profile", "Experience", "Education", "Skills", "Projects", "Certifications", "Languages"):
            doc.add_paragraph(heading)
        doc.save(damaged)
        result = validate_artifact(resume, damaged.getvalue(), "docx")
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["checks"]["core_fields_present"])
        self.assertFalse(result["checks"]["resume_facts_present"])


if __name__ == "__main__":
    unittest.main()


class LinkedInImportRegressionTests(unittest.TestCase):
    def test_linkedin_is_contact_not_summary(self):
        from resume_documents import ingest_document
        data = ingest_document(b"Jane Doe\nProfessional Summary\nSoftware engineer.\nLinkedIn: https://linkedin.com/in/jane-doe\n\nSkills\nPython", "resume.txt")
        basics = data["document"]["basics"]
        self.assertEqual(basics["summary"], "Software engineer.")
        self.assertEqual(basics["profiles"], [{"network": "LinkedIn", "url": "https://linkedin.com/in/jane-doe"}])

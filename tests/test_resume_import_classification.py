"""Classification regressions across contact types and input formats."""
import io
import unittest

from cv_parser import parse_cv
from resume_documents import ingest_document


class ResumeImportClassificationTests(unittest.TestCase):
    def test_contact_lines_do_not_pollute_summary(self):
        text = ('Sara Salem\nProfile\nData analyst with 5 years of experience.\n'
                'Email: sara@example.com\nGitHub: github.com/sara\n'
                'Phone: +966 55 123 4567\nBuilds reliable reports.\n'
                'Website: https://example.org\nSkills\nSQL')
        result = ingest_document(text.encode(), 'resume.txt')['document']['basics']
        self.assertEqual(result['summary'], 'Data analyst with 5 years of experience. Builds reliable reports.')
        self.assertEqual(result['email'], 'sara@example.com')
        self.assertEqual(result['url'], 'https://example.org')
        self.assertEqual(result['profiles'], [{'network': 'GitHub', 'url': 'https://github.com/sara'}])

    def test_arabic_contact_labels_and_innocent_numbers(self):
        parsed = parse_cv('سارة سالم\nالملخص المهني\nخبرة في إدارة 12 مشروعاً.\nالبريد الإلكتروني: sara@example.com\nالموقع: https://example.org\nالخبرات\nمديرة مشاريع')
        self.assertIn('12 مشروعاً', parsed['summary'])
        self.assertNotIn('example', parsed['summary'])
        self.assertNotIn('البريد', parsed['summary'])

    def test_section_text_is_not_guessed_as_identity(self):
        parsed = parse_cv('Profile\nExperienced software engineer.\nSkills\nPython')
        self.assertEqual(parsed['name'], '')
        self.assertEqual(parsed['title'], '')
        self.assertEqual(parsed['summary'], 'Experienced software engineer.')

    def test_pdf_contact_classification(self):
        from weasyprint import HTML
        pdf = HTML(string="<p>Sara Salem</p><p>Summary</p><p>Data analyst.</p><p>Email: sara@example.com</p><p>GitHub: github.com/sara</p><p>Skills</p><p>SQL</p>").write_pdf()
        basics = ingest_document(pdf, 'resume.pdf')['document']['basics']
        self.assertEqual(basics['summary'], 'Data analyst.')
        self.assertEqual(basics['profiles'][0]['network'], 'GitHub')

    def test_docx_contact_classification(self):
        from docx import Document
        doc = Document()
        for line in ['Sara Salem', 'Summary', 'Data analyst.', 'Email: sara@example.com',
                     'LinkedIn: https://linkedin.com/in/sara', 'Skills', 'SQL']:
            doc.add_paragraph(line)
        blob = io.BytesIO()
        doc.save(blob)
        basics = ingest_document(blob.getvalue(), 'resume.docx')['document']['basics']
        self.assertEqual(basics['summary'], 'Data analyst.')
        self.assertEqual(basics['profiles'][0]['network'], 'LinkedIn')


if __name__ == '__main__':
    unittest.main()

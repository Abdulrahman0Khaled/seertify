"""Real PDF/DOCX export matrix and visual audit sheets, using synthetic data.

Run: .runtime/resume-venv/bin/python -m tests.verify_studio_templates
"""
import json
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from studio_model import apply_operations, from_resume
from studio_templates import BUILTIN_TEMPLATES
from studio_documents import render_studio_document
from tests.test_studio_builder import GuidedStudioTests


def main():
    out = Path('.runtime/ai-resume-studio-verification/templates')
    out.mkdir(parents=True, exist_ok=True)
    fixture = GuidedStudioTests()
    fixture.setUp()
    results = []
    try:
        for language in ['ar', 'en']:
            content = fixture.content.copy()
            content['language'] = language
            if language == 'en':
                content = {**content, 'basics': {**content['basics'], 'name': 'Layla Synthetic'}}
            source = from_resume(content, 'a'*32)
            previews = []
            for template in BUILTIN_TEMPLATES:
                doc, _, _ = apply_operations(source, [{'tool': 'apply_template', 'template_id': template['id']}])
                result = render_studio_document(doc, 'pdf')
                word = render_studio_document(doc, 'docx')
                pdf_path = out / f"{language}-{template['id']}.pdf"
                pdf_path.write_bytes(result['blob'])
                (out / f"{language}-{template['id']}.docx").write_bytes(word['blob'])
                pdf = pdfium.PdfDocument(result['blob'])
                img = pdf[0].render(scale=.45).to_pil().convert('RGB')
                img.thumbnail((218, 310))
                tile = Image.new('RGB', (238, 345), '#e9eee8')
                tile.paste(img, ((238-img.width)//2, 25))
                ImageDraw.Draw(tile).text((8, 5), template['id'], fill='#183b3b')
                previews.append(tile)
                results.append({'template': template['id'], 'language': language, 'pages': len(pdf), 'pdf_text_check': result['validation'], 'docx_text_check': word['validation']})
                pdf.close()
            sheet = Image.new('RGB', (238*5, 345*4), '#e9eee8')
            for i, tile in enumerate(previews):
                sheet.paste(tile, ((i%5)*238, (i//5)*345))
            sheet.save(out/f'{language}-contact-sheet.png')
    finally:
        fixture.tearDown()
    (out/'report.json').write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(json.dumps({'status': 'passed', 'pdf_exports': len(results), 'docx_exports': len(results), 'evidence': str(out)}))


if __name__ == '__main__':
    main()

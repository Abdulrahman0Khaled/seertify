"""Loopback-only browser fixture: real app APIs with disposable candidate data.

Authentication and paid CV enrichment are replaced only in this test process.
"""
import contextlib
import json
import os
import signal
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import tests  # Isolate telemetry before importing the application.
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from werkzeug.serving import make_server
import web_app


def main():
    def stop_server(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop_server)
    with tempfile.TemporaryDirectory(prefix="mobile-ui-") as directory, contextlib.ExitStack() as stack:
        root = Path(directory)
        text = "Jane Test\nSoftware Engineer\njane@example.test\nSummary: 4 years building Python applications.\nExperience:\nSoftware Engineer at Example 2022-2026. Built APIs serving 1000 users.\nSkills: Python, SQL, Docker, FastAPI\nEducation: Bachelor of Computer Science, 2021\n"
        (root / "resume.txt").write_text(text)
        with zipfile.ZipFile(root / "resume.docx", "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join(f'<w:p><w:r><w:t>{line}</w:t></w:r></w:p>' for line in text.splitlines()) + '</w:body></w:document>')
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(('BT /F1 11 Tf 40 740 Td 16 TL ' + ' T* '.join(f'({line}) Tj' for line in text.splitlines()) + ' ET').encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
        writer.write(root / "resume.pdf")
        user = {"id": "mobile-test", "email": "jane@example.test", "name": "Jane Test", "is_admin": False}
        for patcher in [patch.object(web_app, "USER_SPACES", root / "users"), patch.object(web_app, "MARKET_DB", root / "market.sqlite3"), patch.object(web_app, "get_current_user", return_value=user), patch.object(web_app, "_ai_enrich_cv", side_effect=lambda user, parsed, text: parsed), patch.dict(os.environ, {"OPENROUTER_API_KEY": "", "OPENAI_API_KEY": ""})]:
            stack.enter_context(patcher)
        web_app.app.config.update(TESTING=True)
        server = make_server("127.0.0.1", 0, web_app.app, threaded=True)
        print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}", "fixtures": str(root)}), flush=True)
        try:
            server.serve_forever()
        finally:
            server.server_close()


if __name__ == "__main__":
    main()

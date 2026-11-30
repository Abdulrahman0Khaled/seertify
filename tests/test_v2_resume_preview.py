import io
import tempfile
from pathlib import Path
from unittest.mock import patch

import tests
from docx import Document
import web_app


def test_preview_extracts_without_saving():
    with tempfile.TemporaryDirectory() as root, \
         patch.object(web_app, "USER_SPACES", Path(root)), \
         patch.object(web_app, "get_current_user", return_value={"id": "preview-user", "name": "Sara", "email": "sara@example.invalid"}):
        client = web_app.app.test_client()
        doc = Document()
        for line in ("Sara Salem", "Summary", "Data analyst.", "Email: sara@example.invalid", "Skills", "SQL"):
            doc.add_paragraph(line)
        blob = io.BytesIO()
        doc.save(blob)
        blob.seek(0)
        result = client.post("/api/v2/resumes/preview", data={"file": (blob, "resume.docx")}, headers={"Origin": "http://localhost"})
        assert result.status_code == 200
        assert result.json["document"]["basics"]["email"] == "sara@example.invalid"
        assert client.get("/api/cv/drafts").json["drafts"] == []
        assert client.get("/api/resumes").json["resumes"] == []


def test_preview_returns_parser_error():
    with patch.object(web_app, "get_current_user", return_value={"id": "preview-user", "name": "Sara", "email": "sara@example.invalid"}):
        client = web_app.app.test_client()
        result = client.post("/api/v2/resumes/preview", data={"file": (io.BytesIO(b"invalid"), "resume.pdf")}, headers={"Origin": "http://localhost"})
        assert result.status_code >= 400
        assert result.json["error"]

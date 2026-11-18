"""Real synthetic import/export and private authenticated I/O acceptance tests."""
from __future__ import annotations

import base64
import copy
import importlib.util
import io
import json
import tempfile
import time
import unittest
import zipfile
from functools import wraps
from pathlib import Path
from unittest.mock import Mock, patch

from flask import Flask

from resume_documents import DocumentError
from resume_model import validate_resume
from resume_store import ResumeStore
from studio_documents import import_studio_document, reconstruct_document, render_studio_document, studio_html
from studio_io_routes import register_studio_io_routes
from studio_routes import register_studio_routes
from studio_store import StudioStore


def synthetic(language="en"):
    return validate_resume({"language":language,"basics":{"name":"سارة التجريبية" if language=="ar" else "Synthetic User",
        "summary":"مهندسة Python في الرياض 2024" if language=="ar" else "Built Python APIs in 2024.",
        "email":"synthetic@example.test"},"skills":[{"name":"Python"}]})


class VisualIOTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.user={"id":"alice"}
        self.ai=Mock()
        self.ai.resume_ocr_status.return_value={"enabled":False}
        self.app=Flask(__name__)
        self.app.config["STUDIO_RENDER_ROOT"]=self.root/"render-jobs"
        def login_required(fn):
            @wraps(fn)
            def wrapped(*args,**kwargs):
                if self.user is None:
                    return {"error":"Authentication required"},401
                return fn(self.user,*args,**kwargs)
            return wrapped
        for register in (register_studio_routes,register_studio_io_routes):
            register(self.app,login_required=login_required,workspace=lambda user:self.root,ai_service=lambda user:self.ai)
        self.client=self.app.test_client()
        self.resumes=ResumeStore(self.root,"alice")
        self.item=self.resumes.create(synthetic(),"Synthetic")
        self.store=StudioStore(self.root,"alice")
        self.doc=self.store.get(self.item["id"])
        self.base=f"/api/studio/resumes/{self.item['id']}"

    def tearDown(self):
        queue=self.app.extensions.get("studio_render_queue")
        if queue:
            queue.close()
        self.tmp.cleanup()

    def test_private_export_and_stale_version(self):
        for version in (None,"1",0,2):
            response=self.client.post(self.base+"/export",json={"format":"json","version_id":version})
            self.assertEqual(response.status_code,409)
        response=self.client.post(self.base+"/export",json={"format":"json","version_id":1})
        self.assertEqual(response.status_code,200,response.get_json())
        self.assertEqual(json.loads(response.data),self.doc)
        self.assertEqual(response.headers["Cache-Control"],"no-store, private")
        self.assertIn("checked_elements",json.loads(response.headers["X-Studio-Validation"]))
        self.user={"id":"bob"}
        self.assertEqual(self.client.post(self.base+"/export",json={"format":"json","version_id":1}).status_code,404)
        self.user=None
        self.assertEqual(self.client.post(self.base+"/export",json={"format":"json","version_id":1}).status_code,401)

    def test_export_rejects_overflow_without_changing_design(self):
        original=copy.deepcopy(self.doc)
        overflowing=copy.deepcopy(original)
        element=overflowing["elements"][0]
        element.update(text="overflow " * 100, field_path="")
        element["layout"].update(y=1060,width=100,height=20)
        with patch("studio_io_routes.StudioStore.get", return_value=overflowing):
            response=self.client.post(self.base+"/export",json={"format":"pdf","version_id":1})
        self.assertEqual(response.status_code,202,response.get_json())
        job=response.get_json();deadline=time.monotonic()+90
        while job["status"] in {"queued","running"} and time.monotonic()<deadline:
            time.sleep(.1)
            job=self.client.get(self.base+"/renders/"+job["id"]).get_json()
        self.assertEqual(job["status"],"failed",job)
        self.assertEqual(job["error_code"],"LAYOUT_OVERFLOW")
        self.assertEqual(self.store.get(self.item["id"]),original)

    def test_export_retains_snapshot_when_a_save_happens_during_render(self):
        original = copy.deepcopy(self.doc)
        element_id = original["elements"][0]["id"]

        def render(snapshot, format):
            self.store.update(self.item["id"], 1, [{"tool": "set_element_style",
                "element_id": element_id, "style": {"color": "#112233"}}])
            self.assertEqual(snapshot, original)
            return {"blob": json.dumps(snapshot).encode(), "mime": "application/json",
                "filename": "snapshot.json", "validation": {"status": "passed"}}

        with patch("studio_io_routes.render_studio_document", side_effect=render):
            response = self.client.post(self.base + "/export", json={"format": "json", "version_id": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Studio-Version"], "1")
        self.assertEqual(json.loads(response.data), original)
        self.assertEqual(self.store.get(self.item["id"])["version_id"], 2)

    def test_invalid_files_and_origin(self):
        self.assertEqual(self.client.post("/api/studio/import",data={"file":(io.BytesIO(b"x"),"test.pdf")}).status_code,415)
        response=self.client.post("/api/studio/import",data={"file":(io.BytesIO(b"x"),"test.png")})
        self.assertEqual(response.status_code,422,response.get_json())
        response=self.client.post(self.base+"/export",json={"format":"json","version_id":1},headers={"Origin":"https://other.invalid"})
        self.assertEqual(response.status_code,403)
        self.ai.ocr_resume_document.assert_not_called()

    def test_default_import_automatically_uses_provider_for_scanned_pages(self):
        from tests.test_resume_ingestion import pdf_with_pages
        self.ai.ocr_resume_document.return_value={"ok":True,"data":{"pages":[
            {"page_number":1,"text":"Synthetic User\nEngineer\nExperience\nBuilt Python APIs"}],
            "warnings":[]},"usage":{"charged":True}}
        response=self.client.post("/api/studio/import",data={"file":(io.BytesIO(pdf_with_pages([""])),"scan.pdf")})
        self.assertEqual(response.status_code,201,response.json)
        self.assertTrue(response.json["extraction"]["ocr_used"])
        self.assertTrue(response.json["usage"]["charged"])
        self.ai.ocr_resume_document.assert_called_once()

    def test_visual_json_roundtrip_resets_evidence_and_identity(self):
        artifact=render_studio_document(self.doc,"json")
        response=self.client.post("/api/studio/import",data={"file":(io.BytesIO(artifact["blob"]),"copy.json")})
        self.assertEqual(response.status_code,201,response.get_json())
        copydoc=response.json["visual_document"]
        self.assertNotEqual(copydoc["document_id"],self.doc["document_id"])
        self.assertEqual([e["text"] for e in copydoc["elements"]],[e["text"] for e in self.doc["elements"]])
        self.assertTrue(all(e["status"]=="extracted_unconfirmed" for e in copydoc["content"]["evidence"]))

    def test_resume_deletion_removes_visual_history_and_proposals(self):
        element=self.doc["elements"][0]
        self.store.preview(self.item["id"],1,[{"tool":"set_element_style","element_id":element["id"],"style":{"color":"#112233"}}])
        self.resumes.delete(self.item["id"])
        with self.resumes._connect() as con:
            for table in ("visual_documents","visual_versions","visual_proposals"):
                self.assertEqual(con.execute(f"SELECT count(*) FROM {table} WHERE resume_id=?",(self.item["id"],)).fetchone()[0],0)


@unittest.skipUnless(importlib.util.find_spec("weasyprint"),"Install requirements-studio.txt for renderer acceptance")
class RealVisualDocuments(unittest.TestCase):
    def test_image_quality_decides_whether_external_ocr_is_needed(self):
        from resume_documents import ingest_document
        local_line = {"text":"Synthetic Person builds reliable software systems", "bbox":[10,10,200,20],
                      "font_size":14, "method":"tesseract", "confidence":0.95}
        page = {"page_number":1,"width":794,"height":1123,"lines":[local_line]}
        local_geometry = {"pages":[page]}
        remote_result = ingest_document(b"Synthetic Person\nSoftware engineer builds reliable systems", "extracted.txt")
        remote_result["extraction"].update(ocr_used=True, page_texts=[{"page_number":1,"text":"Synthetic Person\nSoftware engineer builds reliable systems"}])
        remote_result["usage"]={"charged":True}
        with patch("studio_documents._worker", return_value=local_geometry), patch("resume_ingestion.ingest_pdf_hybrid") as remote:
            import_studio_document(b"image", "photo.png", processing_mode="auto", ocr_service=Mock(), user_id="alice")
            remote.assert_not_called()
        local_line["confidence"] = 0.1
        converted = {"pdf":base64.b64encode(b"%PDF-test").decode()}
        with patch("studio_documents._worker", side_effect=[local_geometry, converted]), patch("resume_ingestion.ingest_pdf_hybrid", return_value=remote_result) as remote:
            result=import_studio_document(b"image", "photo.png", processing_mode="auto", ocr_service=Mock(), user_id="alice")
            remote.assert_called_once()
            self.assertTrue(result["extraction"]["ocr_used"])

    def test_external_ocr_pages_keep_correct_source_page_numbers(self):
        from tests.test_resume_ingestion import pdf_with_pages
        ai=Mock()
        ai.ocr_resume_document.return_value={"ok":True,"data":{"pages":[
            {"page_number":1,"text":"Synthetic User\nSoftware Engineer\nExperience\nBuilt Python APIs at Example Systems"},
            {"page_number":2,"text":"Skills\nPython SQL testing\nEducation\nExample University engineering"}],"warnings":[]},"usage":{"charged":False}}
        imported=import_studio_document(pdf_with_pages(["",""]),"scanned.pdf",processing_mode="external",ocr_service=ai,user_id="alice",reconstruction="original")
        source={**imported["source"],"source_id":imported["source"]["sha256"],"extraction":imported["extraction"]}
        doc=reconstruct_document({"id":"f"*32,"document":imported["document"],"sources":[source]})
        self.assertEqual({r["page_number"] for r in doc["source_references"]},{1,2})
        self.assertTrue(all(r["bbox"] is None for r in doc["source_references"]))
        self.assertEqual(doc["layout"]["mode"],"ats")

    def test_inline_links_and_marks_survive_word_and_html(self):
        from studio_model import from_resume
        doc=from_resume(validate_resume({"basics":{"name":"Synthetic link"}}),"d"*32)
        doc["elements"][0]["rich_text"]={"type":"doc","content":[{"type":"paragraph","content":[
            {"type":"text","text":"Synthetic ","marks":[{"type":"bold"}]},
            {"type":"text","text":"link","marks":[{"type":"link","attrs":{"href":"https://example.invalid"}},{"type":"italic"}]}]}]}
        html=render_studio_document(doc,"html")["blob"].decode()
        self.assertIn('<strong>Synthetic </strong>',html)
        self.assertIn('href="https://example.invalid"',html)
        word=render_studio_document(doc,"docx")["blob"]
        with zipfile.ZipFile(io.BytesIO(word)) as archive:
            xml=archive.read("word/document.xml").decode()
            relations=archive.read("word/_rels/document.xml.rels").decode()
        self.assertIn("w:hyperlink",xml)
        self.assertIn("<w:b/>",xml)
        self.assertIn("<w:i/>",xml)
        self.assertIn("https://example.invalid",relations)

    def test_mixed_page_sizes_preserved_in_pdf_and_word(self):
        from studio_model import from_resume
        from pypdf import PdfReader
        from docx import Document
        doc=from_resume(synthetic(),"b"*32)
        doc["pages"].append({"id":"page-two","width":600,"height":800})
        doc["elements"].append({**doc["elements"][0],"id":"second-page","page_id":"page-two","text":"Second page","field_path":"",
            "layout":{**doc["elements"][0]["layout"],"width":500}})
        pdf=PdfReader(io.BytesIO(render_studio_document(doc,"pdf")["blob"]))
        self.assertEqual(len(pdf.pages),2)
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.width),doc["pages"][0]["width"]*.75,delta=.1)
        self.assertAlmostEqual(float(pdf.pages[1].mediabox.width),450,delta=1)
        word=Document(io.BytesIO(render_studio_document(doc,"docx")["blob"]))
        self.assertEqual(len(word.sections),2)
        self.assertAlmostEqual(word.sections[1].page_width/914400,6.25,places=2)

    def test_actual_rendered_paragraph_overflow_blocks_export(self):
        from studio_model import from_resume
        doc=from_resume(synthetic(),"b"*32)
        element=doc["elements"][0]
        # A short declared rectangle cannot hide text that actually needs many lines.
        element.update(text="overflow "*100,field_path="")
        element["layout"].update(y=1060,width=100,height=20)
        with self.assertRaises(DocumentError) as error:
            render_studio_document(doc,"pdf")
        self.assertEqual(error.exception.code,"LAYOUT_OVERFLOW")

    def test_arabic_mixed_text_pdf_word_and_raster_exports(self):
        from studio_model import from_resume
        doc=from_resume(synthetic("ar"),"a"*32)
        for fmt in ("pdf","docx","html","json","png"):
            with self.subTest(format=fmt):
                artifact=render_studio_document(doc,fmt)
                self.assertTrue(artifact["blob"])
                self.assertTrue(artifact["validation"]["status"].startswith("valid"))
                if fmt=="pdf":
                    self.assertIn("سارة",artifact["validation"]["extracted_text"])
                    self.assertIn("2024",artifact["validation"]["extracted_text"])

    def test_native_pdf_geometry_is_stable_and_keeps_unmapped_lines(self):
        from studio_model import from_resume
        original=from_resume(synthetic(),"b"*32)
        blob=render_studio_document(original,"pdf")["blob"]
        imported=import_studio_document(blob,"synthetic.pdf",reconstruction="original")
        source={**imported["source"],"source_id":imported["source"]["sha256"],"extraction":imported["extraction"]}
        item={"id":"c"*32,"document":imported["document"],"sources":[source]}
        doc=reconstruct_document(item)
        again=reconstruct_document(item)
        self.assertEqual([e["id"] for e in doc["elements"]],[e["id"] for e in again["elements"]])
        self.assertTrue(doc["source_references"])
        self.assertTrue(all(e["field_path"] for e in doc["elements"]))
        self.assertEqual(doc["layout"]["mode"],"free")
        self.assertTrue(all(len(ref["bbox"])==4 for ref in doc["source_references"]))

    def test_escaped_text_never_becomes_active_markup(self):
        from studio_model import from_resume
        doc=from_resume(validate_resume({"basics":{"name":"<script>alert(1)</script>"}}),"d"*32)
        output=studio_html(doc)
        self.assertNotIn("<script>",output)
        self.assertIn("&lt;script&gt;",output)
        self.assertEqual(render_studio_document(doc,"pdf")["validation"]["status"],"valid")


if __name__=="__main__":
    unittest.main()

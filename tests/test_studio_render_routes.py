"""Authenticated canonical artifact API acceptance with real rendering."""
import hashlib
import io
import json
import time
import unittest

from pypdf import PdfReader

from tests import test_studio_documents as fixtures


class CanonicalRoutesTests(unittest.TestCase):
    setUp=fixtures.VisualIOTests.setUp
    tearDown=fixtures.VisualIOTests.tearDown
    def test_canonical_revision_pages_downloads_and_owner_isolation(self):
        response=self.client.post(self.base+"/renders",json={"version_id":1})
        self.assertIn(response.status_code,(200,202),response.get_json())
        job=response.get_json();job_url=self.base+"/renders/"+job["id"]
        deadline=time.monotonic()+90
        while job["status"] in {"queued","running"} and time.monotonic()<deadline:
            time.sleep(.1);job=self.client.get(job_url).get_json()
        self.assertEqual(job["status"],"ready",job)
        self.assertEqual(job["version_id"],1)
        self.assertTrue(job["manifest"]["text_layer"])
        duplicate=self.client.post(self.base+"/renders",json={"version_id":1})
        self.assertEqual(duplicate.get_json()["id"],job["id"])
        pdf=self.client.get(job_url+"/download?format=pdf")
        self.addCleanup(pdf.close)
        self.assertEqual(pdf.status_code,200)
        self.assertEqual(pdf.headers["X-Studio-Artifact"],job["artifact_id"])
        self.assertEqual(hashlib.sha256(pdf.data).hexdigest(),job["manifest"]["pdf"]["sha256"])
        self.assertIn("Synthetic",PdfReader(io.BytesIO(pdf.data)).pages[0].extract_text())
        page=self.client.get(job_url+"/pages/1")
        self.addCleanup(page.close)
        self.assertEqual(hashlib.sha256(page.data).hexdigest(),job["manifest"]["pages"][0]["sha256"])
        png=self.client.get(job_url+"/download?format=png")
        self.addCleanup(png.close)
        self.assertEqual(hashlib.sha256(png.data).hexdigest(),job["manifest"]["png"]["sha256"])
        self.assertEqual(self.client.get(job_url+"/pages/0").status_code,404)
        self.assertEqual(self.client.get(job_url+"/download?format=html").status_code,415)
        self.assertEqual(self.client.post(self.base+"/renders",json={"version_id":2}).status_code,409)
        element=self.doc["elements"][0]
        self.store.update(self.item["id"],1,[{"tool":"set_element_style","element_id":element["id"],"style":{"color":"#112233"}}])
        # An explicitly requested historical artifact remains pinned to v1.
        historical=self.client.get(job_url+"/download?format=pdf")
        self.addCleanup(historical.close)
        self.assertEqual(historical.headers["X-Studio-Version"],"1")
        self.assertEqual(self.client.post(self.base+"/renders",json={"version_id":1}).status_code,409)
        self.user={"id":"bob"}
        self.assertEqual(self.client.get(job_url).status_code,404)
        self.assertEqual(self.client.get(job_url+"/pages/1").status_code,404)
        self.assertEqual(self.client.get(job_url+"/download?format=pdf").status_code,404)
        from resume_store import ResumeStore
        other=ResumeStore(self.root,"bob").create(self.doc["content"],"Other synthetic")
        other_job_url=f"/api/studio/resumes/{other['id']}/renders/{job['id']}"
        self.assertEqual(self.client.get(other_job_url).status_code,404)
        self.assertEqual(self.client.get(other_job_url+"/pages/1").status_code,404)
        self.user=None
        self.assertEqual(self.client.get(job_url).status_code,401)

    def test_canonical_flag_off_preserves_legacy_json_export(self):
        self.app.config["STUDIO_CANONICAL_RENDERING"]=False
        self.assertEqual(self.client.post(self.base+"/renders",json={"version_id":1}).status_code,404)
        self.assertFalse(self.client.get("/api/studio/io-capabilities").get_json()["canonical_rendering"])
        response=self.client.post(self.base+"/export",json={"version_id":1,"format":"json"})
        self.assertEqual(json.loads(response.data),self.doc)

    def test_legacy_export_enqueues_without_blocking_http_worker(self):
        self.app.config["STUDIO_RENDER_EXTERNAL_WORKER"]=True
        response=self.client.post(self.base+"/export",json={"version_id":1,"format":"pdf"})
        self.assertEqual(response.status_code,202,response.get_json())
        self.assertEqual(response.get_json()["status"],"queued")
        self.assertEqual(response.headers["Retry-After"],"2")
        status=self.client.get(response.headers["Location"])
        self.assertEqual(status.get_json()["status"],"queued")
        self.assertFalse(self.app.extensions["studio_render_queue"]._threads)

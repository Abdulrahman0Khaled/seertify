import copy
import io
import os
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import cv_drafts
from cv_drafts import CVDraftStore
from cv_parser import extract_text


EVIDENCE = [
    {"id": "ev-summary", "section": "summary", "text": "Python developer who builds APIs."},
    {"id": "ev-work", "section": "experience", "text": "Built an API using Python and C++."},
]
DATA = {
    "headline": "Python Developer",
    "summary": {"text": "Python developer who builds APIs.", "evidence_ids": ["ev-summary"]},
    "skills": ["Python", "C++", "C#"],
    "sections": [{"heading": "Experience", "items": [
        {"text": "Built an API using Python and C++.", "evidence_ids": ["ev-work"]}]}],
    "missing_information": ["Confirm employment dates."],
    "cautions": ["Review every claim before submitting."],
}
IDENTITY = {"name": "Alice Example", "email": "alice@example.com", "phone": "+45 12345678",
            "location": "Copenhagen", "untrusted_extra": "https://example.com/tracker"}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class CVDraftStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / "user-a"
        self.store = CVDraftStore(self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def create(self, **kwargs):
        options = {"data": DATA, "evidence": EVIDENCE, "identity": IDENTITY,
                   "job": {"title": "Backend Engineer", "company": "Example"}}
        options.update(kwargs)
        return self.store.create(**options)

    def test_creation_is_private_reviewable_and_does_not_touch_source_cv(self):
        source = self.workspace / "cv" / "uploaded.docx"
        source.parent.mkdir()
        source.write_bytes(b"Original CV kept verbatim")
        profile = self.workspace / "profile.json"
        profile.write_text('{"name":"Alice"}')
        record = self.create()
        self.assertEqual(record["status"], "needs_review")
        self.assertFalse(record["user_edited"])
        self.assertEqual(record["revision"], 1)
        self.assertRegex(record["id"], r"^[a-f0-9]{32}$")
        self.assertTrue(record["created_at"].endswith("Z"))
        self.assertEqual(record["data"], DATA)
        self.assertEqual(record["evidence"], EVIDENCE)
        self.assertNotIn("alice@example.com", record["body_markdown"])
        self.assertNotIn("untrusted_extra", record["identity"])
        self.assertEqual(source.read_bytes(), b"Original CV kept verbatim")
        self.assertEqual(profile.read_text(), '{"name":"Alice"}')
        self.assertEqual(os.stat(self.store.database).st_mode & 0o777, 0o600)

    def test_server_selected_workspace_prevents_other_user_access(self):
        record = self.create()
        other = CVDraftStore(Path(self.temp.name) / "user-b")
        self.assertEqual(other.list(), [])
        for call in (lambda: other.get(record["id"]),
                     lambda: other.update(record["id"], "replacement"),
                     lambda: other.download(record["id"], "docx")):
            with self.assertRaises(KeyError):
                call()
        self.assertEqual(self.store.get(record["id"]), record)

    def test_invalid_ids_fail_before_read_or_mutation(self):
        self.create()
        for invalid in ("../user-a", "/etc/passwd", "a" * 31, "a" * 33, "A" * 32,
                        "a" * 32 + "\n", "", None, 10, {"id": "a" * 32}):
            for call in (lambda: self.store.get(invalid),
                         lambda: self.store.update(invalid, "test"),
                         lambda: self.store.download(invalid)):
                with self.subTest(id=invalid), self.assertRaises(ValueError):
                    call()

    def test_edits_are_plain_text_versioned_and_preserve_grounding_and_identity(self):
        record = self.create()
        text = '# My CV\n\nC++ / C#\n<script>alert("literal")</script>\n![tracker](https://x.invalid/x)'
        updated = self.store.update(record["id"], text)
        self.assertEqual(updated["body_markdown"], text)
        self.assertEqual(updated["revision"], 2)
        self.assertTrue(updated["user_edited"])
        self.assertEqual(updated["status"], "needs_review")
        self.assertEqual(updated["created_at"], record["created_at"])
        self.assertEqual(updated["identity"], record["identity"])
        self.assertEqual(updated["data"], record["data"])
        self.assertEqual(updated["evidence"], record["evidence"])
        original = self.store.get(record["id"], revision=1)
        self.assertEqual(original["body_markdown"], record["body_markdown"])
        self.assertFalse(original["user_edited"])
        self.assertEqual(self.store.get(record["id"]), updated)

    def test_list_provides_bounded_previews_without_evidence_or_contacts(self):
        record = self.create()
        preview = self.store.list()[0]
        self.assertEqual(preview["id"], record["id"])
        self.assertEqual(preview["headline"], "Python Developer")
        self.assertEqual(preview["target_company"], "Example")
        self.assertLessEqual(len(preview["preview"]), 180)
        for private in ("identity", "data", "evidence", "body_markdown"):
            self.assertNotIn(private, preview)

    def test_markdown_export_adds_only_confirmed_local_identity(self):
        record = self.create()
        content, filename, mime = self.store.download(record["id"], "markdown")
        text = content.decode("utf-8")
        self.assertTrue(filename.endswith("-v1.md"))
        self.assertEqual(mime, "text/markdown; charset=utf-8")
        self.assertIn("Alice Example", text)
        self.assertIn("alice@example.com | +45 12345678 | Copenhagen", text)
        self.assertIn("C++, C#", text)
        self.assertNotIn("untrusted_extra", text)
        self.assertNotIn("https://example.com/tracker", text)
        self.assertNotIn("Confirm employment dates", text)

    def test_docx_is_valid_word_zip_parseable_with_no_active_content(self):
        record = self.create()
        content, filename, mime = self.store.download(record["id"], "docx")
        self.assertTrue(filename.endswith("-v1.docx"))
        self.assertIn("wordprocessingml.document", mime)
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            self.assertEqual(set(archive.namelist()), {"[Content_Types].xml", "_rels/.rels", "word/document.xml",
                "word/styles.xml", "word/numbering.xml", "word/_rels/document.xml.rels"})
            for entry in archive.namelist():
                parsed = ET.fromstring(archive.read(entry))
                if entry.endswith(".rels"):
                    self.assertTrue(all(rel.attrib.get("TargetMode") != "External" for rel in parsed))
            document = ET.fromstring(archive.read("word/document.xml"))
            self.assertEqual(document.find(f".//{WORD}cols").attrib[f"{WORD}num"], "1")
            self.assertIsNotNone(document.find(f".//{WORD}numPr"))
            self.assertIsNotNone(document.find(f".//{WORD}pStyle"))
        path = self.workspace / "roundtrip.docx"
        path.write_bytes(content)
        extracted = extract_text(path)
        self.assertIn("Alice Example", extracted)
        self.assertIn("alice@example.com", extracted)
        self.assertIn("+45 12345678", extracted)
        self.assertIn("C++, C#", extracted)
        self.assertLess(extracted.index("Python Developer"), extracted.index("Experience"))

    def test_xml_and_html_input_remains_literal_not_document_markup(self):
        record = self.create()
        malicious = 'C++ / C# & <w:hyperlink xmlns:w="evil">literal</w:hyperlink> <script>alert(1)</script>'
        self.store.update(record["id"], malicious)
        content, _, _ = self.store.download(record["id"], "docx")
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml = archive.read("word/document.xml")
            document = ET.fromstring(xml)
        self.assertIsNone(document.find(f".//{WORD}hyperlink"))
        self.assertIn(malicious, [node.text for node in document.iter(f"{WORD}t")])
        self.assertIn(b"&lt;script&gt;", xml)
        self.assertIn(b"&amp;", xml)

    def test_arabic_unicode_roundtrip_and_language_direction(self):
        data = copy.deepcopy(DATA)
        data["headline"] = "مهندس برمجيات"
        data["summary"]["text"] = "أطوّر واجهات باستخدام Python وC++."
        data["sections"][0]["heading"] = "الخبرة"
        record = self.create(data=data, language="ar", identity={"name": "أحمد", "email": "ahmed@example.com"})
        content, _, _ = self.store.download(record["id"])
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
            styles = ET.fromstring(archive.read("word/styles.xml"))
        self.assertIsNotNone(document.find(f".//{WORD}bidi"))
        self.assertIsNotNone(document.find(f".//{WORD}rtl"))
        self.assertEqual(document.find(f".//{WORD}lang").attrib[f"{WORD}val"], "ar")
        self.assertEqual(styles.find(f".//{WORD}lang").attrib[f"{WORD}bidi"], "ar")
        path = self.workspace / "arabic.docx"
        path.write_bytes(content)
        self.assertIn("أحمد", extract_text(path))
        self.assertIn("المهارات", extract_text(path))
        self.assertIn("مهندس برمجيات", extract_text(path))

    def test_unknown_or_missing_evidence_rejected_before_persistence(self):
        for references in (["missing"], []):
            data = copy.deepcopy(DATA)
            data["summary"]["evidence_ids"] = references
            with self.assertRaises(ValueError):
                self.create(data=data)
        self.assertEqual(self.store.list(), [])
        record = self.create(evidence={entry["id"]: entry for entry in EVIDENCE})
        self.assertEqual(set(record["evidence"]), {"ev-summary", "ev-work"})

    def test_size_and_shape_limits_fail_without_changing_current_draft(self):
        record = self.create()
        for value in ("x" * (cv_drafts.MAX_BODY_CHARS + 1), "", "\x00", None, {"text": "body"}, "\ud800"):
            with self.subTest(value=str(value)[:20]), self.assertRaises(ValueError):
                self.store.update(record["id"], value)
        self.assertEqual(self.store.get(record["id"])["revision"], 1)
        for value in (None, {}, {**DATA, "sections": [{}]}, {**DATA, "skills": ["x"] * 61}):
            with self.assertRaises(ValueError):
                self.create(data=value)
        for value in ("../ar", "", "ar<script>", None):
            with self.assertRaises(ValueError):
                self.create(language=value)
        for value in ("pdf", "../../html", {}, None):
            with self.assertRaises(ValueError):
                self.store.download(record["id"], value)

    def test_cap_is_atomic_across_concurrent_store_instances(self):
        def create(_):
            try:
                return CVDraftStore(self.workspace).create(DATA, evidence=EVIDENCE)["id"]
            except ValueError:
                return None
        with patch.object(cv_drafts, "MAX_DRAFTS", 3), ThreadPoolExecutor(max_workers=8) as pool:
            records = list(pool.map(create, range(8)))
        self.assertEqual(len([item for item in records if item]), 3)
        self.assertEqual(len(self.store.list()), 3)

    def test_concurrent_edits_are_unique_versions_and_old_history_is_bounded(self):
        record = self.create()
        with patch.object(cv_drafts, "MAX_REVISIONS", 3), ThreadPoolExecutor(max_workers=4) as pool:
            records = list(pool.map(lambda number: self.store.update(record["id"], f"User revision {number}"), range(4)))
        self.assertEqual(sorted(item["revision"] for item in records), [2, 3, 4, 5])
        self.assertEqual(self.store.get(record["id"])["revision"], 5)
        with self.assertRaises(KeyError):
            self.store.get(record["id"], revision=1)
        self.assertEqual(self.store.get(record["id"], revision=3)["revision"], 3)
        self.assertEqual(self.store.get(record["id"])["evidence"], EVIDENCE)
        for revision in (0, -1, "1", True):
            with self.assertRaises(ValueError):
                self.store.get(record["id"], revision=revision)

    def test_store_rejects_symlink_database(self):
        workspace = Path(self.temp.name) / "other"
        workspace.mkdir()
        target = self.workspace / "source_cv.txt"
        target.write_text("source unchanged")
        (workspace / "cv_drafts.sqlite3").symlink_to(target)
        with self.assertRaises(OSError):
            CVDraftStore(workspace)
        self.assertEqual(target.read_text(), "source unchanged")

    def test_delete_removes_all_versions_and_frees_quota_without_touching_sources(self):
        source = self.workspace / "cv" / "source_cv.pdf"
        source.parent.mkdir()
        source.write_bytes(b"original CV remains unchanged")
        profile = self.workspace / "profile.json"
        profile.write_text('{"name":"Alice"}')
        with patch.object(cv_drafts, "MAX_DRAFTS", 1):
            self.assertTrue(self.store.has_capacity())
            record = self.create()
            self.store.update(record["id"], "A user edit")
            self.assertFalse(self.store.has_capacity())
            self.assertTrue(self.store.delete(record["id"]))
            self.assertTrue(self.store.has_capacity())
            self.assertEqual(self.store.list(), [])
            with self.store._connect() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM draft_versions").fetchone()[0], 0)
            for revision in (None, 1, 2):
                with self.assertRaises(KeyError):
                    self.store.get(record["id"], revision=revision)
            replacement = self.create()
            self.assertNotEqual(replacement["id"], record["id"])
        self.assertEqual(source.read_bytes(), b"original CV remains unchanged")
        self.assertEqual(profile.read_text(), '{"name":"Alice"}')

    def test_delete_is_private_and_invalid_missing_ids_leave_drafts_untouched(self):
        record = self.create()
        other = CVDraftStore(Path(self.temp.name) / "user-b")
        other_record = other.create(DATA, evidence=EVIDENCE)
        with self.assertRaises(KeyError):
            other.delete(record["id"])
        with self.assertRaises(ValueError):
            self.store.delete("../../user-b/cv_drafts.sqlite3")
        self.assertEqual(self.store.get(record["id"]), record)
        self.assertTrue(self.store.delete(record["id"]))
        with self.assertRaises(KeyError):
            self.store.delete(record["id"])
        self.assertEqual(other.get(other_record["id"]), other_record)


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from resume_model import ResumeDocument, from_parsed, from_profile, make_evidence, validate_resume
from resume_store import ResumeError, ResumeStore


class ResumeModelTests(unittest.TestCase):
    def test_model_is_strict_bounded_and_has_stable_defaults(self):
        doc = validate_resume({"basics": {"name": "Candidate"}})
        self.assertEqual(doc["schema_version"], "1.0")
        self.assertEqual(doc["language"], "en")
        self.assertEqual(doc["work"], [])
        with self.assertRaises(ValueError):
            validate_resume({"surprise": True})
        with self.assertRaises(ValueError):
            validate_resume({"language": "fr"})
        with self.assertRaises(ValueError):
            validate_resume({"basics": {"name": "x" * 201}})
        with self.assertRaises(ValueError):
            validate_resume({"skills": [{"name": "Python", "keywords": ["x" * 121]}]})
        with self.assertRaises(ValueError):
            validate_resume({"work": [{"highlights": ["x" * 2001]}]})

    def test_profile_and_import_mappings_preserve_explicit_data_without_inference(self):
        profile = from_profile({"name": "A", "experience_years": 15,
                                "experience_entries": [{"company": "Acme", "title": "Analyst", "start": "2020"}],
                                "skills": ["Python"], "certifications": ["PMP"],
                                "completed_milestone_skills": ["Kubernetes"]})
        self.assertEqual(profile["work"][0]["startDate"], "2020")
        self.assertEqual(profile["work"][0]["endDate"], "")
        self.assertEqual(profile["certificates"][0]["name"], "PMP")
        self.assertEqual([s["name"] for s in profile["skills"]], ["Python"])
        self.assertFalse(any("experience_years" == e["field_path"] for e in profile["evidence"]))
        self.assertTrue(all(e["status"] == "user_supplied" for e in profile["evidence"]))
        imported = from_parsed({"experience": [{"company": "Imported", "start": "2019"}],
                                "education": [{"degree": "MSc", "field": "Data"}],
                                "projects": [{"name": "P"}]}, "raw text", "src-a")
        self.assertEqual(imported["work"][0]["endDate"], "")
        self.assertEqual(imported["education"][0]["studyType"], "MSc")
        self.assertEqual(imported["projects"][0]["name"], "P")
        self.assertTrue(all(e["status"] == "extracted_unconfirmed" for e in imported["evidence"]))
        self.assertTrue(all(e["source_id"] == "src-a" for e in imported["evidence"]))

    def test_parsed_identity_has_unconfirmed_provenance_and_placeholders_are_dropped(self):
        parsed = from_parsed({"name": "Sam Example", "email": "sam@example.com", "phone": "+1 555 555 5555",
                              "title": "Engineer", "skills": ["Python"]}, raw="CV text", source_id="source-1")
        evidence = {item["field_path"]: item for item in parsed["evidence"]}
        for field in ("basics.name", "basics.email", "basics.phone"):
            self.assertEqual(evidence[field]["status"], "extracted_unconfirmed")
            self.assertEqual(evidence[field]["source_id"], "source-1")
        placeholder = from_parsed({"name": "[YOUR_NAME]", "email": "[EMAIL]"})
        self.assertEqual(placeholder["basics"]["name"], "")
        self.assertEqual(placeholder["basics"]["email"], "")
        unparsed_name = from_parsed({}, raw="Sam Example worked at Acme.", source_id="opaque-source")
        self.assertEqual(unparsed_name["basics"]["name"], "")

    def test_make_evidence_is_bounded_and_validates_source_values(self):
        ev = make_evidence({"basics": {"name": "A"}}, "verified", "user", "form-1")
        self.assertEqual(ev[0]["field_path"], "basics.name")
        self.assertEqual(ev[0]["confidence"], 1)
        with self.assertRaises(ValueError):
            make_evidence({}, "unknown", "user")


class ResumeStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.a = ResumeStore(self.root / "a", "user-a")
        self.b = ResumeStore(self.root / "b", "user-b")
        self.doc = validate_resume({"basics": {"name": "Candidate"}})

    def tearDown(self):
        self.tmp.cleanup()

    def test_revisions_conflicts_restore_and_owner_scope(self):
        item = self.a.create(self.doc, title="Master")
        self.assertEqual(item["revision"], 1)
        changed = dict(self.doc)
        changed["basics"] = {**self.doc["basics"], "label": "Engineer"}
        updated = self.a.update(item["id"], changed, 1)
        self.assertEqual(updated["revision"], 2)
        with self.assertRaises(ResumeError) as conflict:
            self.a.update(item["id"], self.doc, 1)
        self.assertEqual(conflict.exception.status, 409)
        restored = self.a.restore(item["id"], 1, 2)
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["document"]["basics"]["label"], "")
        with self.assertRaises(ResumeError) as hidden:
            self.b.get(item["id"])
        self.assertEqual(hidden.exception.status, 404)
        self.assertEqual(self.b.list(), [])

    def test_schema_migration_records_user_version_and_adds_source_metadata(self):
        import sqlite3
        path = self.root / "legacy" / "resume_studio.sqlite3"
        path.parent.mkdir()
        with sqlite3.connect(path) as con:
            con.execute("CREATE TABLE resume_sources(user_id TEXT NOT NULL,resume_id TEXT NOT NULL,source_id TEXT NOT NULL,name TEXT NOT NULL,format TEXT NOT NULL,sha256 TEXT NOT NULL,blob BLOB NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(user_id,resume_id,source_id))")
        legacy = ResumeStore(path.parent, "legacy-user")
        with sqlite3.connect(path) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 2)
            columns = {row[1] for row in con.execute("PRAGMA table_info(resume_sources)")}
            idem_columns = {row[1] for row in con.execute("PRAGMA table_info(resume_idempotency)")}
        self.assertIn("extraction", columns)
        self.assertIn("request_hash", idem_columns)
        blob = b"legacy"
        digest = __import__("hashlib").sha256(blob).hexdigest()
        item = legacy.create(self.doc, source={"id": "a" * 64, "filename": "legacy.txt", "format": "txt",
                                               "sha256": digest, "blob": blob, "extraction": {"language": "en"}})
        self.assertEqual(legacy.source(item["id"], "a" * 64)["blob"], blob)

    def test_sources_exports_suggestions_and_delete_are_scoped(self):
        item = self.a.create(self.doc)
        source = self.a.add_source(item["id"], blob=b"original", filename="resume.pdf", format="pdf")
        self.assertEqual(self.a.source(item["id"], source["id"])["blob"], b"original")
        export = self.a.add_export(item["id"], 1, "docx", b"artifact", {"text_check": "passed"})
        self.assertTrue(self.a.export(item["id"], export["id"])["is_current_revision"])
        suggestion = self.a.add_suggestion(item["id"],
            {"field_path": "basics.summary", "original_text": "", "proposed_text": "A proposal",
             "reason": "Review wording", "evidence_ids": [], "base_revision": 1, "validation": {"accepted": True}})
        decisions = self.a.decide_suggestion(item["id"], suggestion["id"], "accept", 1)
        self.assertEqual(decisions["decision"]["status"], "accept")
        self.assertEqual(decisions["document"]["basics"]["summary"], "A proposal")
        with self.assertRaises(ResumeError):
            self.a.decide_suggestion(item["id"], suggestion["id"], "reject", 2)
        other = self.b.create(self.doc)
        self.assertNotEqual(item["id"], other["id"])
        self.a.delete(item["id"])
        with self.assertRaises(ResumeError):
            self.a.export(item["id"], export["id"])
        self.assertEqual(self.b.get(other["id"])["revision"], 1)

    def test_create_accepts_prehashed_source_descriptor_without_exposing_bytes_in_aggregate(self):
        import hashlib
        blob = b"source document"
        digest = hashlib.sha256(blob).hexdigest()
        item = self.a.create(self.doc, source={"id": digest, "filename": "resume.txt", "format": "txt",
            "sha256": digest, "blob": blob, "extraction": {"language": "en"}})
        self.assertEqual(item["sources"][0]["filename"], "resume.txt")
        self.assertNotIn("blob", item["sources"][0])
        stored = self.a.source(item["id"], digest)
        self.assertEqual(stored["blob"], blob)
        self.assertEqual(stored["extraction"], {"language": "en"})

    def test_create_idempotency_returns_same_record_and_rejects_key_reuse(self):
        import hashlib
        source_blob = b"same source"
        source = {"id": hashlib.sha256(source_blob).hexdigest(), "filename": "same.txt", "format": "txt",
                  "sha256": hashlib.sha256(source_blob).hexdigest(), "blob": source_blob, "extraction": {"language": "en"}}
        from resume_model import make_evidence
        doc_one = {**self.doc, "basics": {**self.doc["basics"], "summary": "Same fact"}}
        doc_one["evidence"] = make_evidence(doc_one, "verified", "user")
        doc_two = {**doc_one, "evidence": [{**item, "updated_at": "2099-01-01T00:00:00Z"}
                                               for item in doc_one["evidence"]]}
        target_one, target_two = {"job_id": "job-1", "snapshot_at": "t1"}, {"job_id": "job-1", "snapshot_at": "t2"}
        first = self.a.create(doc_one, title="Same", source=source, job_target=target_one, idempotency_key="request-1")
        retry = self.a.create(doc_two, title="Same", source=source, job_target=target_two, idempotency_key="request-1")
        self.assertEqual(retry["id"], first["id"])
        self.assertEqual(retry, first)
        self.assertEqual(len(self.a.list()), 1)
        with self.assertRaises(ResumeError) as conflict:
            changed = {**doc_two, "basics": {**doc_two["basics"], "summary": "Changed factual content"}}
            self.a.create(changed, title="Same", source=source, job_target=target_two, idempotency_key="request-1")
        self.assertEqual(conflict.exception.code, "IDEMPOTENCY_CONFLICT")

    def test_suggestions_cannot_target_identity_skills_provenance_or_review_state(self):
        item = self.a.create(self.doc)
        for path in ("basics.email", "skills.0.name", "evidence.0.status", "work.0.company"):
            with self.subTest(path=path), self.assertRaises(ResumeError):
                self.a.add_suggestion(item["id"], {"field_path": path, "original_text": "", "proposed_text": "x",
                    "reason": "not an editable narrative field", "base_revision": 1})

    def test_suggestion_requires_current_text_and_rejected_decision_cannot_be_replayed(self):
        item = self.a.create(self.doc)
        with self.assertRaises(ResumeError) as wrong_original:
            self.a.add_suggestion(item["id"], {"field_path": "basics.summary", "original_text": "old",
                "proposed_text": "new", "reason": "test", "base_revision": 1})
        self.assertEqual(wrong_original.exception.code, "SUGGESTION_FIELD_CHANGED")
        suggestion = self.a.add_suggestion(item["id"], {"field_path": "basics.summary", "original_text": "",
            "proposed_text": "A draft", "reason": "test", "base_revision": 1})
        self.a.decide_suggestion(item["id"], suggestion["id"], "reject", 1)
        with self.assertRaises(ResumeError) as replay:
            self.a.decide_suggestion(item["id"], suggestion["id"], "accept", 1)
        self.assertEqual(replay.exception.code, "SUGGESTION_ALREADY_DECIDED")

    def test_stale_exports_and_suggestions_are_visible_or_rejected(self):
        item = self.a.create(self.doc)
        export = self.a.add_export(item["id"], 1, "pdf", b"old", {})
        suggestion = self.a.add_suggestion(item["id"],
            {"field_path": "basics.summary", "original_text": "", "proposed_text": "Draft",
             "reason": "Potential improvement", "base_revision": 1})
        self.a.update(item["id"], self.doc, 1)
        self.assertFalse(self.a.export(item["id"], export["id"])["is_current_revision"])
        with self.assertRaises(ResumeError) as stale:
            self.a.decide_suggestion(item["id"], suggestion["id"], "accepted", 2)
        self.assertEqual(stale.exception.code, "STALE_SUGGESTION")

    def test_update_relabels_only_changed_provenance_and_failed_exports_are_rejected(self):
        from resume_model import make_evidence
        doc = validate_resume({"basics": {"name": "Candidate", "summary": "Old"}})
        doc["evidence"] = make_evidence(doc, "verified", "profile")
        item = self.a.create(doc)
        changed = {**doc, "basics": {**doc["basics"], "summary": "New"}}
        saved = self.a.update(item["id"], changed, 1)
        evidence = {e["field_path"]: e for e in saved["document"]["evidence"]}
        self.assertEqual(evidence["basics.name"]["status"], "verified")
        self.assertEqual(evidence["basics.summary"]["status"], "extracted_unconfirmed")
        self.assertTrue(saved["needs_reconfirmation"])
        self.assertEqual(evidence["basics.summary"]["original_text"], "New")
        with self.assertRaises(ResumeError) as invalid_revision:
            self.a.add_export(item["id"], 999, "pdf", b"bad", {"passed": True})
        self.assertEqual(invalid_revision.exception.code, "VERSION_NOT_FOUND")
        with self.assertRaises(ResumeError) as failed_qa:
            self.a.add_export(item["id"], 2, "pdf", b"bad", {"passed": False})
        self.assertEqual(failed_qa.exception.code, "EXPORT_VALIDATION_FAILED")

    def test_create_with_source_failure_rolls_back_resume_and_snapshot(self):
        from unittest.mock import patch
        original = self.a._insert_source
        def fail_after_insert_attempt(con, resume_id, source):
            original(con, resume_id, source)
            raise ResumeError("simulated source constraint failure")
        with patch.object(self.a, "_insert_source", side_effect=fail_after_insert_attempt):
            with self.assertRaises(ResumeError):
                self.a.create(self.doc, source={"id": "f" * 64, "filename": "extra.txt", "format": "txt",
                                                "blob": b"extra", "sha256": __import__("hashlib").sha256(b"extra").hexdigest()})
        self.assertEqual(self.a.list(), [])


if __name__ == "__main__":
    unittest.main()

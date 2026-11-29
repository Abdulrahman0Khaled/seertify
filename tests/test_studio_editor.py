"""Transactional visual editor journeys using synthetic data and bounded AI mocks."""
import copy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from functools import wraps
from pathlib import Path
from unittest.mock import Mock, patch

from flask import Flask

from resume_model import make_evidence, validate_resume
from resume_store import ResumeError, ResumeStore
from studio_agent import plan_document_edit
from studio_model import apply_operations, from_resume, validate_studio_document
from studio_routes import register_studio_routes
from studio_store import StudioStore


class StudioEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.canonical = validate_resume({"language": "ar", "basics": {"name": "سارة التجريبية", "summary": "Built APIs using Python", "email": "synthetic@example.invalid"}, "work": [{"name": "Synthetic Co", "position": "Engineer", "startDate": "2021", "highlights": ["Built APIs using Python"]}], "skills": [{"name": "Python"}]})
        self.canonical["evidence"] = make_evidence(self.canonical)
        self.resumes = ResumeStore(self.root, "alice")
        self.resume = self.resumes.create(self.canonical, "Synthetic resume")
        self.store = StudioStore(self.root, "alice")
        self.doc = self.store.get(self.resume["id"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_simultaneous_saves_have_one_winner_and_one_conflict(self):
        stores = [StudioStore(self.root, "alice"), StudioStore(self.root, "alice")]
        barrier = Barrier(2)
        element_id = self.doc["elements"][0]["id"]

        def save(index):
            barrier.wait(timeout=10)
            color = ("#112233", "#445566")[index]
            try:
                result = stores[index].update(self.resume["id"], 1, [
                    {"tool": "set_element_style", "element_id": element_id, "style": {"color": color}}
                ])
                return ("saved", color, result["version_id"])
            except ResumeError as exc:
                return ("conflict", exc.code, exc.status)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, range(2)))
        saved = [r for r in results if r[0] == "saved"]
        self.assertEqual(len(saved), 1, results)
        self.assertIn(("conflict", "VERSION_CONFLICT", 409), results)
        current = self.store.get(self.resume["id"])
        self.assertEqual(current["version_id"], 2)
        self.assertEqual(next(e for e in current["elements"] if e["id"] == element_id)["style"]["color"], saved[0][1])

    def test_slow_layout_releases_write_lock_and_rechecks_revision(self):
        entered,release=Event(),Event()
        import studio_store
        original=studio_store.apply_operations
        element_id=self.doc["elements"][0]["id"]

        def measure(document,operations,templates):
            if operations[0]["style"]["color"]=="#112233":
                entered.set()
                if not release.wait(10):
                    raise AssertionError("Test failed to release simulated measurement")
            return original(document,operations,templates)

        def save(color):
            try:
                return StudioStore(self.root,"alice").update(self.resume["id"],1,[
                    {"tool":"set_element_style","element_id":element_id,"style":{"color":color}}])
            except ResumeError as error:
                return error.code

        with patch("studio_store.apply_operations",side_effect=measure),ThreadPoolExecutor(max_workers=2) as pool:
            slow=pool.submit(save,"#112233")
            try:
                self.assertTrue(entered.wait(5))
                winner=pool.submit(save,"#445566").result(timeout=5)
                self.assertEqual(winner["version_id"],2)
            finally:
                release.set()
            self.assertEqual(slow.result(timeout=5),"VERSION_CONFLICT")

    def test_selected_text_batch_and_canonical_single_truth(self):
        field = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        ops = [{"tool": "replace_text", "element_id": field["id"], "start": 6, "end": 10, "text": "services"}]
        updated = self.store.update(self.resume["id"], 1, ops)
        self.assertEqual(updated["version_id"], 2)
        self.assertEqual(updated["content"]["basics"]["summary"], "Built services using Python")
        self.assertEqual(self.resumes.get(self.resume["id"])["document"], updated["content"])
        original_text = {el["id"]: el["text"] for el in self.doc["elements"]}
        self.assertTrue(all(el["text"] == original_text[el["id"]] for el in updated["elements"] if el["id"] != field["id"]))
        with self.assertRaises(ResumeError) as stale:
            self.store.update(self.resume["id"], 1, ops)
        self.assertEqual(stale.exception.status, 409)

    def test_failed_batch_is_rolled_back_without_partial_style_or_content(self):
        field = self.doc["elements"][0]
        with self.assertRaises(Exception):
            self.store.update(self.resume["id"], 1, [{"tool": "set_element_style", "element_id": field["id"], "style": {"font_size": 22}}, {"tool": "replace_text", "element_id": "missing", "text": "x"}])
        self.assertEqual(self.store.get(self.resume["id"]), self.doc)
        self.assertEqual(self.resumes.get(self.resume["id"])["revision"], 1)

    def test_preview_reject_and_apply_with_concurrent_change(self):
        field = self.doc["elements"][0]
        ops = [{"tool": "set_element_style", "element_id": field["id"], "style": {"color": "#112233"}}]
        proposal = self.store.preview(self.resume["id"], 1, ops)
        self.assertEqual(self.store.get(self.resume["id"]), self.doc)
        self.store.decision(self.resume["id"], proposal["proposal_id"])
        self.assertEqual(self.store.get(self.resume["id"]), self.doc)
        with self.assertRaises(ResumeError):
            self.store.decision(self.resume["id"], proposal["proposal_id"], 1, apply=True)
        proposal = self.store.preview(self.resume["id"], 1, ops)
        self.store.update(self.resume["id"], 1, [{"tool": "set_columns", "columns": [.7, .3]}])
        with self.assertRaises(ResumeError) as stale:
            self.store.decision(self.resume["id"], proposal["proposal_id"], 1, apply=True)
        self.assertEqual(stale.exception.code, "VERSION_CONFLICT")

    def test_apply_restore_and_explicit_page_move(self):
        element_id = self.doc["elements"][0]["id"]
        proposal = self.store.preview(self.resume["id"], 1, [{"tool": "add_page", "page": {"id": "page-second"}}, {"tool": "move_element", "element_id": element_id, "page_id": "page-second", "x": 80, "y": 80}])
        applied = self.store.decision(self.resume["id"], proposal["proposal_id"], 1, apply=True)
        self.assertEqual(applied["version_id"], 2)
        self.assertEqual(next(el for el in applied["elements"] if el["id"] == element_id)["page_id"], "page-second")
        restored = self.store.restore(self.resume["id"], 2, 1)
        self.assertEqual(restored["version_id"], 3)
        self.assertEqual(restored["pages"], self.doc["pages"])

    def test_column_move_updates_actual_position_and_width(self):
        element_id = self.doc["elements"][0]["id"]
        updated = self.store.update(self.resume["id"], 1, [{"tool": "set_columns", "columns": [.65, .35]}, {"tool": "move_element", "element_id": element_id, "column": 1}])
        element = next(el for el in updated["elements"] if el["id"] == element_id)
        self.assertEqual(element["layout"]["column"], 1)
        self.assertGreater(element["layout"]["x"], 400)
        self.assertLess(element["layout"]["width"], 300)

    def test_private_documents_templates_proposals_and_history(self):
        other = StudioStore(self.root, "bob")
        proposal = self.store.preview(self.resume["id"], 1, [{"tool": "set_mode", "mode": "free"}])
        template = self.store.save_template({"name": "Private design"}, self.resume["id"])
        self.assertNotIn(template["id"], {t["id"] for t in other.templates()})
        self.assertTrue(all(not el["text"] and not el["source_reference_ids"] for el in template["elements"]))
        for action in (lambda: other.get(self.resume["id"]), lambda: other.versions(self.resume["id"]), lambda: other.decision(self.resume["id"], proposal["proposal_id"], 1, apply=True)):
            with self.assertRaises(ResumeError) as denied:
                action()
            self.assertEqual(denied.exception.status, 404)
        self.resumes.delete(self.resume["id"])
        with self.assertRaises(ResumeError):
            self.store.get(self.resume["id"])

    def test_rejects_executable_template_urls_styles_and_rich_text(self):
        field = self.doc["elements"][0]
        bad_ops = [
            {"tool": "set_element_style", "element_id": field["id"], "style": {"background": "url(javascript:alert(1))"}},
            {"tool": "set_element_style", "element_id": field["id"], "style": {"font_size": 3}},
            {"tool": "add_element", "element": {"page_id": "page-1", "type": "image", "url": "https://example.invalid/tracking.png"}},
            {"tool": "replace_text", "element_id": field["id"], "text": "text", "rich_text": {"type": "doc", "content": [{"type": "script", "text": "alert(1)"}]}},
            {"tool": "execute_python", "code": "print('no')"},
        ]
        for op in bad_ops:
            with self.assertRaises(Exception):
                self.store.update(self.resume["id"], 1, [op])
        with self.assertRaises(Exception):
            self.store.save_template({"name": "Unsafe", "html": "<script>alert(1)</script>"})
        self.assertEqual(self.store.get(self.resume["id"])["version_id"], 1)

    def test_rich_word_marks_and_manual_added_content(self):
        element = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        rich = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Built ", "marks": [{"type": "bold"}]}, {"type": "text", "text": "APIs using Python"}]}]}
        updated = self.store.update(self.resume["id"], 1, [{"tool": "replace_text", "element_id": element["id"], "text": element["text"], "rich_text": rich}, {"tool": "add_element", "element": {"type": "text", "text": "User supplied project", "page_id": "page-1"}}])
        self.assertEqual(next(el for el in updated["elements"] if el["id"] == element["id"])["rich_text"], rich)
        added = next(el for el in updated["elements"] if el["text"] == "User supplied project")
        self.assertTrue(added["field_path"].startswith("sections."))
        self.assertIn("User supplied project", str(self.resumes.get(self.resume["id"])["document"]))

    def test_fact_guard_blocks_numbers_credentials_and_agent_insertions(self):
        element = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        for op in ([{"tool": "replace_text", "element_id": element["id"], "text": "Built APIs using Python and increased revenue 90%"}], [{"tool": "add_section", "section": {"title": "Certifications"}, "text": "AWS Certified"}], [{"tool": "add_element", "element": {"page_id": "page-1", "text": "AWS Certified"}}]):
            with self.assertRaises(ResumeError) as rejected:
                self.store.preview(self.resume["id"], 1, op, agent=True)
            self.assertEqual(rejected.exception.code, "UNSUPPORTED_FACTS")
        self.assertEqual(self.store.get(self.resume["id"]), self.doc)

    def test_external_canonical_edits_require_explicit_sync(self):
        canonical = copy.deepcopy(self.canonical)
        canonical["basics"]["summary"] = "User edited in structured editor"
        self.resumes.update(self.resume["id"], canonical, 1)
        with self.assertRaises(ResumeError) as conflict:
            self.store.get(self.resume["id"])
        self.assertEqual(conflict.exception.code, "CANONICAL_VERSION_CONFLICT")
        synced = self.store.sync(self.resume["id"], 1)
        self.assertEqual(synced["version_id"], 2)
        self.assertEqual(synced["content"]["basics"]["summary"], canonical["basics"]["summary"])

    def test_local_multistep_agent_uses_no_remote_model(self):
        ai = Mock()
        plan = plan_document_edit(ai, "alice", self.doc, "اجعل التصميم رسمي وغيّر الألوان إلى أزرق وأضف قسم للمشاريع", templates=self.store.templates())
        self.assertGreater(len(plan["operations"]), 2)
        ai._run.assert_not_called()
        self.assertFalse(plan["usage"]["charged"])
        preview = self.store.preview(self.resume["id"], 1, plan["operations"], agent=True)
        self.assertEqual(preview["document"]["template_id"], "executive")
        self.assertTrue(any(s["title"] == "المشاريع" for s in preview["document"]["sections"]))

    def test_structured_agent_receives_selection_layout_and_user_request(self):
        field = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        ai = Mock()
        ai._run.return_value = {"ok": True, "data": {"message": "Clearer wording", "operations": [{"tool": "replace_text", "element_id": field["id"], "text": "Developed APIs using Python"}], "warnings": []}, "usage": {"charged": False}}
        result = plan_document_edit(ai, "alice", self.doc, "Rewrite professionally", selection={"element_id": field["id"], "start": 0, "end": len(field["text"]), "text": field["text"]}, templates=self.store.templates())
        context = ai._run.call_args.args[3]
        self.assertIn("layout", context["document"])
        self.assertEqual(context["editor_instruction"], "Rewrite professionally")
        self.assertEqual(context["selection"]["text"], field["text"])
        proposal = self.store.preview(self.resume["id"], 1, result["operations"], agent=True)
        self.assertEqual(proposal["document"]["content"]["basics"]["summary"], "Developed APIs using Python")

    def test_agent_partial_negated_and_out_of_selection_requests_are_not_applied(self):
        ai = Mock()
        ai._run.return_value = {"ok": True, "data": {"message": "Need clarification", "operations": [], "warnings": []}}
        for instruction in ("Make the layout formal and delete all experience", "لا تغير الألوان إلى أزرق"):
            plan = plan_document_edit(ai, "alice", self.doc, instruction, templates=self.store.templates())
            self.assertEqual(plan["operations"], [])
        self.assertEqual(ai._run.call_count, 2)
        field = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        selection = {"element_id": field["id"], "start": 0, "end": len(field["text"])}
        ai._run.return_value = {"ok": True, "data": {"message": "Bad scope", "operations": [{"tool": "delete_section", "section_id": field["section_id"]}], "warnings": []}}
        with self.assertRaises(ResumeError) as denied:
            plan_document_edit(ai, "alice", self.doc, "Rewrite professionally", selection=selection)
        self.assertEqual(denied.exception.code, "SELECTION_SCOPE_VIOLATION")
        with self.assertRaises(ResumeError) as stale:
            plan_document_edit(ai, "alice", self.doc, "Rewrite", selection={**selection, "text": "stale selection"})
        self.assertEqual(stale.exception.code, "SELECTION_CONFLICT")

    def test_title_edit_retains_visual_layout_and_keeps_canonical_baseline(self):
        renamed = self.store.rename(self.resume["id"], 1, "Updated title")
        self.assertEqual(renamed["version_id"], 2)
        self.assertEqual(renamed["elements"], self.doc["elements"])
        self.assertEqual(self.resumes.get(self.resume["id"])["title"], "Updated title")
        self.assertEqual(self.store.get(self.resume["id"])["version_id"], 2)
        self.store.update(self.resume["id"], 2, [{"tool": "set_mode", "mode": "free"}])

    def test_readable_reflow_keeps_all_content(self):
        field = next(el for el in self.doc["elements"] if el["field_path"] == "basics.summary")
        updated = self.store.update(self.resume["id"], 1, [{"tool": "replace_text", "element_id": field["id"], "text": "Readable text " * 380}, {"tool": "set_columns", "columns": [.6, .4]}])
        self.assertEqual(updated["content"]["basics"]["summary"], ("Readable text " * 380).strip())
        self.assertGreater(len(updated["pages"]), 1)
        self.assertTrue(all(el["style"]["font_size"] >= 11 for el in updated["elements"]))

    def test_single_page_tool_is_local_readable_and_honest_when_infeasible(self):
        ai = Mock()
        plan = plan_document_edit(ai, "alice", self.doc, "اجعل السيرة من صفحة واحدة وحافظ على كل خبراتي")
        self.assertEqual(plan["operations"], [{"tool": "fit_pages", "page_count": 1}])
        ai._run.assert_not_called()
        preview = self.store.preview(self.resume["id"], 1, plan["operations"], agent=True)
        self.assertEqual(preview["document"]["content"], self.doc["content"])
        self.assertEqual(len(preview["document"]["pages"]), 1)
        massive = copy.deepcopy(self.doc)
        massive["layout"]["columns"] = [1]
        summary = next(el for el in massive["elements"] if el["field_path"] == "basics.summary")
        summary["text"] = "Long content " * 450
        massive["content"]["basics"]["summary"] = summary["text"]
        for index in range(1, 7):
            text = "Preserved experience " * 80
            massive["content"]["work"][0]["highlights"].append(text)
            extra = copy.deepcopy(summary)
            extra.update(id=f"long-experience-{index}", field_path=f"work.0.highlights.{index}", text=text, reading_order=100 + index)
            massive["elements"].append(extra)
        massive = validate_studio_document(massive)
        compacted, _, warnings = apply_operations(massive, [{"tool": "fit_pages", "page_count": 1}])
        self.assertEqual(compacted["content"], massive["content"])
        self.assertTrue(all(el["style"]["font_size"] >= 11 for el in compacted["elements"]))
        self.assertTrue(any("could not be achieved" in warning for warning in warnings))

    def test_generated_template_is_saved_only_after_acceptance(self):
        template = {"id": "template-generated-safe", "name": "Generated layout", "layout": {"mode": "free", "columns": [.7, .3]}, "style": {"font_family": "Arial", "color": "#123456"}}
        operations = [{"tool": "create_template", "template": template}, {"tool": "apply_template", "template_id": template["id"]}]
        proposal = self.store.preview(self.resume["id"], 1, operations, agent=True)
        self.assertNotIn(template["id"], {t["id"] for t in self.store.templates()})
        self.assertEqual(proposal["document"]["template_id"], template["id"])
        self.store.decision(self.resume["id"], proposal["proposal_id"], 1, apply=True)
        self.assertIn(template["id"], {t["id"] for t in self.store.templates()})
        self.assertEqual(self.store.get(self.resume["id"])["layout"]["columns"], [.7, .3])

    def test_saved_free_template_reuses_bound_positions_without_copying_facts(self):
        name = next(el for el in self.doc["elements"] if el["field_path"] == "basics.name")
        self.store.update(self.resume["id"], 1, [{"tool": "set_mode", "mode": "free"}, {"tool": "move_element", "element_id": name["id"], "x": 250, "y": 80}, {"tool": "set_element_style", "element_id": name["id"], "style": {"font_size": 32, "color": "#115e59"}}])
        template = self.store.save_template({"name": "Reusable positions"}, self.resume["id"])
        self.assertNotIn("سارة التجريبية", str(template))
        self.assertTrue(any(el["field_path"] == "basics.name" for el in template["elements"]))
        second = self.resumes.create(validate_resume({"basics": {"name": "Different User", "summary": "Different career"}}))
        second_doc = self.store.get(second["id"])
        applied = self.store.update(second["id"], 1, [{"tool": "apply_template", "template_id": template["id"]}])
        new_name = next(el for el in applied["elements"] if el["field_path"] == "basics.name")
        self.assertEqual(new_name["text"], "Different User")
        self.assertEqual(new_name["layout"]["x"], 250)
        self.assertEqual(new_name["layout"]["y"], 80)
        self.assertEqual(new_name["style"]["font_size"], 32)
        self.assertEqual(applied["content"], second_doc["content"])
        self.assertNotIn("سارة التجريبية", str(applied["content"]))

    def test_planner_nullable_schema_works_with_real_shared_validator(self):
        from ai_service import SCHEMAS, validate_schema
        from studio_agent import PLANNER_SCHEMA, _OP_PROPERTIES, register_ai_task
        register_ai_task()
        operation = {key: None for key in _OP_PROPERTIES}
        operation.update(tool="set_mode", mode="free")
        response = {"message": "Preview ready", "operations": [operation], "warnings": []}
        validate_schema(response, PLANNER_SCHEMA)
        validate_schema(response, SCHEMAS["studio_agent"])

    def test_unconfirmed_rewrites_are_blocked_at_execution_boundary(self):
        imported = copy.deepcopy(self.doc)
        for evidence in imported["content"]["evidence"]:
            evidence["status"] = "extracted_unconfirmed"
        field = next(el for el in imported["elements"] if el["field_path"] == "basics.summary")
        with self.assertRaises(ResumeError) as denied:
            apply_operations(imported, [{"tool": "replace_text", "element_id": field["id"], "text": "Developed APIs using Python"}], agent=True)
        self.assertEqual(denied.exception.code, "EVIDENCE_CONFIRMATION_REQUIRED")

    def test_visual_verification_preserves_layout_and_requires_explicit_review(self):
        imported = copy.deepcopy(self.canonical)
        for evidence in imported["evidence"]:
            evidence["status"] = "extracted_unconfirmed"
        resume = self.resumes.create(imported)
        document = self.store.get(resume["id"])
        name = next(el for el in document["elements"] if el["field_path"] == "basics.name")
        moved = self.store.update(resume["id"], 1, [{"tool": "set_mode", "mode": "free"}, {"tool": "move_element", "element_id": name["id"], "x": 300, "y": 90}])
        with self.assertRaises(ResumeError):
            self.store.verify(resume["id"], 2)
        verified = self.store.verify(resume["id"], 2, confirmed=True)
        self.assertEqual(verified["elements"], moved["elements"])
        self.assertTrue(all(ev["status"] == "verified" for ev in verified["content"]["evidence"]))
        self.assertEqual(self.resumes.get(resume["id"])["document"], verified["content"])
        self.assertEqual(self.store.get(resume["id"])["version_id"], 3)


class StudioAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.user = {"id": "alice"}
        self.app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / "templates"))
        def login_required(fn):
            @wraps(fn)
            def wrapped(*args, **kwargs):
                if self.user is None:
                    return {"error": "Authentication required"}, 401
                return fn(self.user, *args, **kwargs)
            return wrapped
        self.ai = Mock()
        register_studio_routes(self.app, login_required=login_required, workspace=lambda user: self.root, ai_service=lambda user: self.ai)
        self.client = self.app.test_client()
        self.resume = ResumeStore(self.root, "alice").create(validate_resume({"basics": {"name": "Synthetic"}}))
        self.base = "/api/studio/resumes/" + self.resume["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_api_edit_preview_reject_restore_and_origin(self):
        doc = self.client.get(self.base).get_json()
        element_id = doc["elements"][0]["id"]
        ops = [{"tool": "set_element_style", "element_id": element_id, "style": {"color": "#123456"}}]
        self.assertEqual(self.client.patch(self.base, json={"operations": ops}).status_code, 428)
        proposal = self.client.post(self.base + "/preview", json={"version_id": 1, "operations": ops}).get_json()
        self.assertEqual(self.client.post(self.base + "/proposals/" + proposal["proposal_id"] + "/reject").status_code, 200)
        updated = self.client.patch(self.base, json={"version_id": 1, "operations": ops})
        self.assertEqual(updated.status_code, 200, updated.json)
        self.assertEqual(updated.json["version_id"], 2)
        self.assertEqual(self.client.get(self.base + "/versions").json["versions"][0]["version_id"], 2)
        self.assertEqual(self.client.post(self.base + "/undo", json={"version_id": 2}).json["version_id"], 3)
        self.assertEqual(self.client.patch(self.base, json={"version_id": 3, "operations": ops}, headers={"Origin": "https://hostile.invalid"}).status_code, 403)
        self.assertIn("no-store", updated.headers["Cache-Control"])
        self.user = {"id": "bob"}
        self.assertEqual(self.client.get(self.base).status_code, 404)
        self.user = None
        self.assertEqual(self.client.get(self.base).status_code, 401)

    def test_api_local_agent_generates_reviewable_preview_only(self):
        self.client.get(self.base)
        proposal = self.client.post(self.base + "/agent", json={"version_id": 1, "instruction": "Make the layout formal"})
        self.assertEqual(proposal.status_code, 200, proposal.json)
        self.assertEqual(proposal.json["status"], "pending")
        self.assertEqual(self.client.get(self.base).json["version_id"], 1)
        applied = self.client.post(self.base + "/proposals/" + proposal.json["proposal_id"] + "/apply", json={"version_id": 1})
        self.assertEqual(applied.status_code, 200, applied.json)
        self.assertEqual(applied.json["template_id"], "executive")
        self.ai._run.assert_not_called()


if __name__ == "__main__":
    unittest.main()

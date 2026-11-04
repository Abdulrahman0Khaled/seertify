"""Real SQLite, canonical/visual models and Flask boundaries; synthetic facts."""
import copy
import tempfile
import unittest
from functools import wraps
from pathlib import Path

from flask import Flask, request

from resume_model import make_evidence, validate_resume
from resume_store import ResumeError
from studio_builder import BuilderStore, extract_answers
from studio_model import apply_operations, from_resume
from studio_routes import register_studio_routes
from studio_store import StudioStore


class GuidedStudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = StudioStore(self.root, "alice")
        self.builder = BuilderStore(self.store)
        self.content = validate_resume({"language": "ar", "career_level": "Senior", "basics": {"name": "ليلى التجريبية", "label": "AI Engineer", "email": "layla@example.invalid", "summary": "Built Python services with a research team."}, "work": [{"name": "Synthetic Labs", "position": "Engineer", "startDate": "2021", "highlights": ["Built Python services"]}], "education": [{"institution": "Synthetic University", "studyType": "BSc"}], "skills": [{"name": "Python"}], "projects": [{"name": "Internal platform", "description": "Built an internal data platform."}], "languages": [{"language": "العربية", "fluency": "اللغة الأم"}]})
        self.content["evidence"] = make_evidence(self.content)
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / "templates"))
        def login(fn):
            @wraps(fn)
            def wrapped(*args, **kwargs):
                return fn({"id": request.headers.get("X-Fixture-User", "alice")}, *args, **kwargs)
            return wrapped
        register_studio_routes(app, login_required=login, workspace=lambda _: self.root,
                               profile=lambda _: {"name": "Profile Test", "skills": ["SQL"]}, ai_service=lambda _: None)
        self.client = app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def draft(self, **overrides):
        return self.builder.save({"document": self.content, **overrides})

    def test_optional_level_skips_and_reopen_draft(self):
        draft = self.draft(step=10)
        self.assertEqual(self.builder.get(draft["id"]), draft)
        item = self.builder.finish(draft["id"], 1)
        visual = self.store.get(item["id"])
        self.assertEqual(visual["content"]["career_level"], "Senior")
        self.assertFalse(any(e["text"] == "Senior" for e in visual["elements"]))
        self.assertEqual(self.builder.finish(draft["id"], 1)["id"], item["id"])
        self.assertEqual(self.builder.list(), [])
        self.assertEqual(len(self.store.resumes.list()), 1)

    def test_explicitly_display_level(self):
        draft = self.draft(display_level=True)
        item = self.builder.finish(draft["id"], 1)
        self.assertTrue(any(e["text"] == "Senior" for e in self.store.get(item["id"])["elements"]))

    def test_empty_document_stays_in_guided_questions(self):
        draft = self.builder.save({"document": {}})
        with self.assertRaises(ResumeError) as caught:
            self.builder.finish(draft["id"], 1)
        self.assertEqual(caught.exception.code, "EMPTY_BUILDER")
        self.assertEqual(self.store.resumes.list(), [])
        empty_entry = self.builder.save({"document": {"work": [{}], "skills": [{}]}})
        with self.assertRaises(ResumeError) as caught:
            self.builder.finish(empty_entry["id"], 1)
        self.assertEqual(caught.exception.code, "EMPTY_BUILDER")

    def test_draft_revision_conflict_and_post_finish_write(self):
        draft = self.draft()
        self.builder.save(draft["state"], draft["id"], 1)
        for action in [lambda: self.builder.save(draft["state"], draft["id"], 1), lambda: self.builder.finish(draft["id"], 1)]:
            with self.assertRaises(ResumeError) as caught:
                action()
            self.assertEqual(caught.exception.code, "DRAFT_CONFLICT")
        self.builder.finish(draft["id"], 2)
        with self.assertRaises(ResumeError):
            self.builder.save(draft["state"], draft["id"], 2)

    def test_user_scoped_drafts_and_origin_guard(self):
        draft = self.draft()
        other = BuilderStore(StudioStore(self.root, "bob"))
        self.assertEqual(other.list(), [])
        with self.assertRaises(ResumeError):
            other.get(draft["id"])
        for method, suffix, payload in [("GET", "", None), ("PATCH", "", {"state": draft["state"], "revision": 1}), ("POST", "/finish", {"revision": 1})]:
            r = self.client.open('/api/studio/builder/drafts/'+draft["id"]+suffix, method=method, json=payload, headers={"X-Fixture-User": "bob"})
            self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/studio/builder/drafts', json={}, headers={"Origin": "https://untrusted.invalid"})
        self.assertEqual(r.status_code, 403)

    def test_literal_conversation_preserves_manual_fields_until_approval(self):
        original = copy.deepcopy(self.content)
        response = self.client.post('/api/studio/builder/extract', json={"document": original, "text": "الاسم: اسم مقترح؛ المسمى: مهندسة بيانات؛ المهارات: Python، SQL؛ البريد: demo@example.invalid"})
        self.assertEqual(response.status_code, 200)
        proposals = response.json["proposals"]
        name = next(p for p in proposals if p["path"] == "basics.name")
        self.assertTrue(name["overwrites_manual"])
        self.assertEqual(original, self.content)
        skills = next(p for p in proposals if p["path"] == "skills")
        self.assertEqual([s["name"] for s in skills["value"]], ["Python", "SQL"])
        prose = extract_answers("أنا مهندس ذكاء اصطناعي وعملت على تحليل البيانات.", original)
        self.assertEqual(prose["proposals"][0]["value"], "مهندس ذكاء اصطناعي")
        self.assertFalse(any(p["path"].startswith("work") for p in prose["proposals"]))

    def test_registry_distinct_geometry_and_five_family_switch_no_data_loss(self):
        doc = from_resume(self.content, "a"*32)
        templates = self.store.templates()
        self.assertEqual(len(templates), 20)
        signatures = set()
        for template in templates:
            updated, _, _ = apply_operations(doc, [{"tool": "apply_template", "template_id": template["id"]}], templates)
            self.assertEqual(updated["content"], doc["content"])
            self.assertTrue(all(e["style"]["direction"] == "rtl" for e in updated["elements"]))
            self.assertEqual({e["id"]: e["text"] for e in updated["elements"]}, {e["id"]: e["text"] for e in doc["elements"]})
            signatures.add(tuple((round(e["layout"]["x"]), round(e["layout"]["y"]), round(e["layout"]["width"]), e["style"]["font_family"], e["style"]["font_size"]) for e in updated["elements"]))
        self.assertEqual(len(signatures), 20)
        for template_id in ["executive", "technology", "research", "arabic-professional", "portfolio"]:
            doc, _, _ = apply_operations(doc, [{"tool": "apply_template", "template_id": template_id}], templates)
            self.assertEqual(doc["content"], self.content)

    def test_style_persistence_size_visibility_and_atomic_invalid_tokens(self):
        draft = self.draft()
        item = self.builder.finish(draft["id"], 1)
        doc = self.store.get(item["id"])
        ops = [{"tool": "set_document_theme", "tokens": {"accent": "#172554", "block_gap": 3}, "style": {"font_family": "Georgia", "font_size": 13}}, {"tool": "set_layout", "layout": {"padding": 36}}, {"tool": "set_page_size", "size": "Letter"}, {"tool": "set_section_visibility", "section_id": "section-work", "visible": False}]
        result = self.store.update(item["id"], doc["version_id"], ops)
        self.assertEqual(self.store.get(item["id"]), result)
        self.assertEqual(result["pages"][0]["width"], 816)
        self.assertEqual(result["content"], doc["content"])
        with self.assertRaises(Exception):
            self.store.update(item["id"], result["version_id"], [{"tool": "set_document_theme", "tokens": {"accent": "url(https://untrusted.invalid)"}}])
        self.assertEqual(self.store.get(item["id"]), result)

    def test_preview_and_variant_preserve_master_and_isolation(self):
        draft = self.draft(template_id="research")
        item = self.builder.finish(draft["id"], 1)
        doc = self.store.get(item["id"])
        path = '/api/studio/resumes/'+item["id"]
        preview = self.client.post(path+'/template-preview', json={"version_id": doc["version_id"], "template_id": "creative"})
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(self.store.get(item["id"]), doc)
        self.assertEqual(self.store.versions(item["id"]).__len__(), 2)
        variant = self.client.post(path+'/variant', json={"version_id": doc["version_id"], "title": "Target job", "job": {"title": "ML Engineer"}})
        self.assertEqual(variant.status_code, 201)
        copy_doc = self.store.get(variant.json["id"])
        self.assertEqual(copy_doc["content"], doc["content"])
        self.assertEqual(copy_doc["template_id"], doc["template_id"])
        self.assertEqual(variant.json["parent_id"], item["id"])
        self.assertEqual(self.store.get(item["id"]), doc)
        foreign = self.client.post(path+'/variant', json={"version_id": doc["version_id"]}, headers={"X-Fixture-User": "bob"})
        self.assertEqual(foreign.status_code, 404)

    def test_profile_and_compound_local_agent_edit(self):
        self.assertEqual(self.client.get('/api/studio/builder/profile').json["document"]["basics"]["name"], "Profile Test")
        draft = self.draft()
        item = self.builder.finish(draft["id"], 1)
        doc = self.store.get(item["id"])
        response = self.client.post('/api/studio/resumes/'+item["id"]+'/agent', json={"version_id": doc["version_id"], "instruction": "غيّر العناوين إلى الكحلي وصغّر المسافات بين الخبرات"})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["document"]["styles"]["accent"], "#172554")
        self.assertEqual(response.json["document"]["styles"]["block_gap"], 3)
        self.assertEqual(self.store.get(item["id"]), doc)

    def test_individual_revert_preserves_later_manual_style_and_detects_conflict(self):
        item = self.store.resumes.create(self.content)
        doc = self.store.get(item["id"])
        element_id = doc["elements"][0]["id"]
        proposal = self.store.preview(item["id"], 1, [{"tool": "set_element_style", "element_id": element_id, "style": {"color": "#112233"}}], agent=True)
        self.store.decision(item["id"], proposal["proposal_id"], 1, apply=True)
        self.store.update(item["id"], 2, [{"tool": "set_element_style", "element_id": element_id, "style": {"font_size": 26}}])
        reverted = self.store.revert_change(item["id"], 3, proposal["proposal_id"], 0)
        element = next(e for e in reverted["elements"] if e["id"] == element_id)
        self.assertEqual(element["style"]["font_size"], 26)
        self.assertEqual(element["style"]["color"], doc["elements"][0]["style"]["color"])
        with self.assertRaises(ResumeError) as conflict:
            self.store.revert_change(item["id"], 4, proposal["proposal_id"], 0)
        self.assertEqual(conflict.exception.code, "REVERT_CONFLICT")
        self.assertEqual(self.store.applied_changes(item["id"])[0]["proposal_id"], proposal["proposal_id"])
        foreign = self.client.post('/api/studio/resumes/'+item["id"]+'/revert-change', json={"version_id": 4, "proposal_id": proposal["proposal_id"], "index": 0}, headers={"X-Fixture-User": "bob"})
        self.assertEqual(foreign.status_code, 404)

    def test_optional_variant_ranking_preserves_evidence_and_master(self):
        content = copy.deepcopy(self.content)
        content["work"].insert(0, {"name": "Other Synthetic", "position": "Writer"})
        content = validate_resume(content)
        content["evidence"] = make_evidence(content)
        item = self.store.resumes.create(content)
        master = self.store.get(item["id"])
        response = self.client.post('/api/studio/resumes/'+item["id"]+'/variant', json={"version_id": 1, "title": "Python role", "job": {"title": "Engineer", "description": "Build Python services"}, "tailor": True})
        self.assertEqual(response.status_code, 201, response.json)
        variant = self.store.get(response.json["id"])
        self.assertEqual(variant["content"]["work"][0]["name"], "Synthetic Labs")
        self.assertEqual({e["id"] for e in variant["elements"]}, {e["id"] for e in master["elements"]})
        self.assertEqual(self.store.resumes.get(variant["document_id"])["document"], variant["content"])
        self.assertEqual(self.store.get(item["id"]), master)

    def test_delete_draft_requires_revision_and_never_deletes_completed_cv(self):
        draft = self.draft()
        with self.assertRaises(ResumeError):
            self.builder.delete(draft["id"], 2)
        self.builder.delete(draft["id"], 1)
        with self.assertRaises(ResumeError):
            self.builder.get(draft["id"])
        draft = self.draft()
        item = self.builder.finish(draft["id"], 1)
        with self.assertRaises(ResumeError):
            self.builder.delete(draft["id"], 1)
        self.assertEqual(self.store.resumes.get(item["id"])["id"], item["id"])

    def test_provider_extraction_contract_rejects_invented_record_values(self):
        # Unit-only provider transport fixture. Browser journeys use real Flask
        # responses and do not claim a live provider success from this test.
        from unittest.mock import Mock
        from studio_builder import extract_with_provider
        service = Mock()
        service._run.return_value = {"ok": True, "data": {"fields": [], "records": [
            {"section": "work", "fields": [{"key": "name", "value": "Synthetic Labs"}, {"key": "position", "value": "Engineer"}, {"key": "startDate", "value": "2024"}]},
            {"section": "certificates", "fields": [{"key": "name", "value": "Invented license"}]}], "follow_up": "What did you build?"}, "usage": {"charged": False}}
        result = extract_with_provider(service, 'alice', 'Engineer at Synthetic Labs in 2024', {})
        self.assertEqual(len(result['proposals']), 1)
        self.assertEqual(result['proposals'][0]['path'], 'work')
        self.assertEqual(result['proposals'][0]['value'][0]['name'], 'Synthetic Labs')
        self.assertFalse(any(p['path'] == 'certificates' for p in result['proposals']))

    def test_explicit_page_break_survives_content_reflow(self):
        draft = self.draft(template_id='arabic-professional')
        item = self.builder.finish(draft['id'], 1)
        doc = self.store.get(item['id'])
        paragraph = next(e for e in doc['elements'] if e['field_path'] == 'work.0.highlights.0')
        broken = self.store.update(item['id'], doc['version_id'], [{'tool': 'set_page_break', 'element_id': paragraph['id'], 'enabled': True}])
        element = next(e for e in broken['elements'] if e['id'] == paragraph['id'])
        self.assertNotEqual(element['page_id'], broken['pages'][0]['id'])
        after = self.store.update(item['id'], broken['version_id'], [{'tool': 'replace_text', 'element_id': paragraph['id'], 'text': 'Built Python services with a team'}])
        self.assertEqual(next(e for e in after['elements'] if e['id'] == paragraph['id'])['page_id'], element['page_id'])

    def test_builder_task_registered_in_real_ai_service_before_network(self):
        from ai_service import AIConfig, AIService
        from studio_builder import extract_with_provider
        service = AIService(self.root/'ai.sqlite3', config=AIConfig(api_key='synthetic-not-a-real-key', max_input_tokens=1000))
        # The real service must recognize the task and reject its input budget
        # before any network call. A missing output-limit registration used to
        # raise an uncaught KeyError here, masked by the route's 422 guard.
        with self.assertRaises(ResumeError) as caught:
            extract_with_provider(service, 'alice', 'Name: Mira Synthetic', {})
        self.assertEqual(caught.exception.code, 'BUILDER_AI_UNAVAILABLE')
        self.assertFalse(caught.exception.usage['charged'])


if __name__ == '__main__':
    unittest.main()

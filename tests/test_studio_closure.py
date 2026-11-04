"""Acceptance regressions; synthetic data, provider transport doubled offline."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import tests
from ai_service import AIConfig, AIService

class ProviderContractTests(unittest.TestCase):
    def test_gemini_documented_structured_format_and_accounting(self):
        client=Mock()
        client.__enter__=Mock(return_value=client)
        client.__exit__=Mock(return_value=False)
        client.interactions.create.return_value=SimpleNamespace(status='completed',output_text='{"answer":"literal"}',usage=SimpleNamespace(total_input_tokens=10,total_output_tokens=5,total_thought_tokens=2))
        schema={"type":"object","properties":{"answer":{"type":"string"}},"required":["answer"]}
        with tempfile.TemporaryDirectory() as tmp, patch('google.genai.Client',return_value=client):
            config=AIConfig(provider='gemini',api_key='synthetic',model='gemini-3.8-flash')
            answer,usage=AIService(Path(tmp)/'ai.db')._call_gemini(config,'system','input',schema,100)
        body=client.interactions.create.call_args.kwargs
        self.assertEqual(body['response_format'],{'type':'text','mime_type':'application/json','schema':schema})
        self.assertEqual(body['generation_config']['max_output_tokens'],100)
        self.assertEqual(answer,{'answer':'literal'})
        self.assertEqual(usage['completion_tokens'],7)

from resume_model import validate_resume,make_evidence
from studio_model import from_resume,apply_operations
from studio_store import StudioStore
from resume_store import ResumeError

class ClosureDocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=StudioStore(Path(self.tmp.name),'alice')
        self.content=validate_resume({'language':'en','basics':{'name':'Synthetic Person','summary':'Built Python services.'},'work':[{'name':'Synthetic Labs','startDate':'2021','location':'Remote'}]})
        self.content['evidence']=make_evidence(self.content)
        self.item=self.store.resumes.create(self.content,title='Synthetic master');self.doc=self.store.get(self.item['id'])
    def tearDown(self):self.tmp.cleanup()
    def test_field_visibility_survives_template_without_canonical_deletion(self):
        el=next(e for e in self.doc['elements'] if e['field_path']=='work.0.startDate')
        doc=self.store.update(self.item['id'],1,[{'tool':'set_element_visibility','element_id':el['id'],'visible':False}])
        doc=self.store.update(self.item['id'],2,[{'tool':'apply_template','template_id':'creative'}])
        self.assertEqual(doc['content'],self.content)
        self.assertFalse(next(e for e in doc['elements'] if e['id']==el['id'])['visible'])
    def test_compare_versions_and_selective_style_restore_preserves_other_edits(self):
        el=self.doc['elements'][0]
        self.store.update(self.item['id'],1,[{'tool':'set_element_style','element_id':el['id'],'style':{'color':'#000000'}}])
        left={'resume_id':self.item['id'],'version_id':1};right={**left,'version_id':2}
        diff=self.store.compare(left,right);change=next(c for c in diff['changes'] if c['kind']=='style' and c['key']=='color')
        self.store.update(self.item['id'],2,[{'tool':'set_element_style','element_id':el['id'],'style':{'italic':True}}])
        doc=self.store.restore_difference(self.item['id'],3,left,right,change['id'])
        now=next(e for e in doc['elements'] if e['id']==el['id'])
        self.assertEqual(now['style']['color'],el['style']['color']);self.assertTrue(now['style']['italic'])
        self.store.update(self.item['id'],4,[{'tool':'set_element_style','element_id':el['id'],'style':{'color':'#111111'}}])
        with self.assertRaises(ResumeError):self.store.restore_difference(self.item['id'],5,left,right,change['id'])
    def test_compare_foreign_snapshot_denied(self):
        bob=StudioStore(Path(self.tmp.name),'bob')
        with self.assertRaises(ResumeError):bob.compare({'resume_id':self.item['id']},{'resume_id':self.item['id']})
    def test_measured_oversized_paragraph_partition_and_actual_pdf(self):
        from studio_documents import render_studio_document
        text=' '.join('Built Python services with a team.' for _ in range(150))
        content=validate_resume({'language':'en','basics':{'name':'Synthetic Long','summary':text}})
        doc=from_resume(content,'a'*32)
        doc,_,_=apply_operations(doc,[{'tool':'apply_template','template_id':'technology'},{'tool':'set_document_theme','style':{'font_size':24}}],self.store.templates())
        el=next(e for e in doc['elements'] if e['field_path']=='basics.summary')
        self.assertGreater(len(el['flow_fragments']),1)
        self.assertEqual(''.join(text[f['start']:f['end']] for f in el['flow_fragments']),text)
        self.assertTrue(all(f['layout']['y']+f['layout']['height']<=doc['pages'][0]['height']-doc['layout']['padding'] for f in el['flow_fragments']))
        artifact=render_studio_document(doc,'pdf');self.assertEqual(artifact['validation']['missing_element_ids'],[])
    def test_rich_list_continuations_and_explicit_heading_break(self):
        from studio_documents import render_studio_document
        doc=copy_document=self.doc
        target=next(e for e in doc['elements'] if e['field_path']=='basics.summary')
        texts=['Built Python services with a team. '*50,'Reviewed team services. '*50]
        text='\n'.join(t.strip() for t in texts)
        rich={'type':'doc','content':[{'type':'orderedList','attrs':{'start':3},'content':[{'type':'listItem','content':[{'type':'paragraph','content':[{'type':'text','text':t.strip(),'marks':[{'type':'italic'}]}]}]} for t in texts]}]}
        doc,_,_=apply_operations(doc,[{'tool':'replace_text','element_id':target['id'],'text':text,'rich_text':rich},{'tool':'set_element_style','element_id':target['id'],'style':{'font_size':24,'line_height':2.4}},{'tool':'set_page_break','element_id':target['id'],'enabled':True}])
        el=next(e for e in doc['elements'] if e['id']==target['id'])
        self.assertNotEqual(el['page_id'],doc['pages'][0]['id'])
        self.assertGreater(len(el['flow_fragments']),1)
        self.assertEqual(render_studio_document(doc,'pdf')['validation']['missing_element_ids'],[])
    def test_skipped_fields_filtered_from_literal_proposals(self):
        from tests.test_studio_builder import GuidedStudioTests
        fixture=GuidedStudioTests();fixture.setUp()
        try:
            r=fixture.client.post('/api/studio/builder/extract',json={'text':'Name: Skipped Name; Skills: Python, SQL','document':{},'skipped_sections':['basics','skills']})
            self.assertEqual(r.status_code,200);self.assertEqual(r.json['proposals'],[])
        finally:fixture.tearDown()
    def test_unsaved_compare_is_read_only(self):
        ref={'resume_id':self.item['id'],'version_id':1}
        el=self.doc['elements'][0]
        pending={**ref,'operations':[{'tool':'set_element_style','element_id':el['id'],'style':{'italic':True}}]}
        result=self.store.compare(ref,pending)
        self.assertTrue(any(c['kind']=='style' and c['key']=='italic' for c in result['changes']))
        self.assertEqual(self.store.get(self.item['id']),self.doc)
    def test_continuations_survive_free_mode_and_unrelated_edits(self):
        from studio_documents import render_studio_document
        target=next(e for e in self.doc['elements'] if e['field_path']=='basics.summary')
        text=('Built Python services with the team. '*140).strip()
        doc,_,_=apply_operations(self.doc,[{'tool':'replace_text','element_id':target['id'],'text':text},{'tool':'set_element_style','element_id':target['id'],'style':{'font_size':24}},{'tool':'set_mode','mode':'free'}])
        self.assertGreater(len(next(e for e in doc['elements'] if e['id']==target['id'])['flow_fragments']),1)
        doc,_,_=apply_operations(doc,[{'tool':'set_element_visibility','element_id':doc['elements'][0]['id'],'visible':False}])
        self.assertGreater(len(next(e for e in doc['elements'] if e['id']==target['id'])['flow_fragments']),1)
        self.assertEqual(render_studio_document(doc,'pdf')['validation']['missing_element_ids'],[])

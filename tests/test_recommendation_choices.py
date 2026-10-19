"""Persistent decisions, isolation, fresh evidence and preference-only CV context."""

import tests  # Isolate telemetry before importing monitored application code.
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import web_app
from recommendation_choices import RecommendationChoices, apply_choices, preference_context

CV = 'a' * 32
OTHER_CV = 'b' * 32


class ChoiceStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = RecommendationChoices(self.root)

    def tearDown(self): self.tmp.cleanup()

    def item(self, name='Docker', **values):
        return {'kind': 'skill', 'name': name, 'source_cv_id': CV, **values}

    def test_persistence_dedup_status_change_and_undo(self):
        first = self.store.decide(self.item(), 'accepted')
        second = self.store.decide(self.item('  DOCKER  '), 'rejected')
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(first['created_at'], second['created_at'])
        fresh = RecommendationChoices(self.root)
        self.assertEqual(len(fresh.list()), 1)
        self.assertEqual(fresh.list()[0]['status'], 'rejected')
        fresh.remove(first['id'])
        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)

    def test_cv_and_account_isolation(self):
        self.store.decide(self.item(), 'accepted')
        self.store.decide(self.item(source_cv_id=OTHER_CV), 'rejected')
        self.assertEqual(len(self.store.list(CV)), 1)
        self.assertEqual(self.store.list(CV)[0]['status'], 'accepted')
        self.assertEqual(RecommendationChoices(self.root / 'other').list(), [])

    def test_two_projects_for_same_skill_keep_separate_decisions(self):
        first = self.store.decide(self.item('First project', kind='project', target_skill='Docker'), 'accepted')
        second = self.store.decide(self.item('Second project', kind='project', target_skill='Docker'), 'rejected')
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(len(self.store.list()), 2)
        selected = apply_choices([{'kind':'skill','name':'docker'}], self.store.list(), accepted_only=True)
        self.assertEqual(len(selected), 1)

    def test_validation_and_capacity(self):
        for value in [self.item(kind=[]), self.item(name=' '), self.item(source_cv_id='../other')]:
            with self.assertRaises(ValueError): self.store.decide(value, 'accepted')
        with patch('recommendation_choices.MAX_CHOICES', 1):
            self.store.decide(self.item(), 'accepted')
            self.store.decide(self.item(), 'rejected')
            with self.assertRaises(ValueError): self.store.decide(self.item('Python'), 'accepted')
        with self.assertRaises(ValueError): self.store.remove('../other')
        with self.assertRaises(KeyError): self.store.remove('c' * 32)

    def test_fresh_priorities_are_filtered_without_trusting_stored_evidence(self):
        choices = [self.store.decide(self.item(), 'accepted'), self.store.decide(self.item('AWS'), 'rejected')]
        priorities = [{'kind':'skill','name':'docker','support':{'supporting_jobs':3}}, {'kind':'skill','name':'AWS'}, {'kind':'skill','name':'python'}]
        selected = apply_choices(priorities, choices)
        self.assertEqual([p['name'] for p in selected], ['docker'])
        self.assertEqual(selected[0]['support']['supporting_jobs'], 3)
        self.assertEqual(apply_choices(priorities, [], accepted_only=True), [])
        self.assertEqual(len(apply_choices(priorities, [choices[1]])), 2)
        context = preference_context(choices)
        self.assertEqual([p['name'] for p in context['accepted']], ['Docker'])
        self.assertIn('not evidence', context['meaning'])
        self.assertNotIn('support', context['accepted'][0])


class ChoiceEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = {'id':'choice-user','name':'Choice User','email':'choice@example.test'}
        self.support = {'source':'observed_postings','supporting_jobs':3,'sample_jobs':5,'level':'moderate'}
        self.report = {'sample':{'positions':['Engineer'],'locations':[],'days':90}, 'skill_demand':[{'skill':'Docker','support':self.support}]}
        self.profile = {'cv_id':CV,'cv_name':'Original CV','skills':[]}
        self.patches = [patch.object(web_app,'USER_SPACES', Path(self.tmp.name)),
                        patch.object(web_app,'get_current_user',side_effect=lambda:self.user),
                        patch.object(web_app,'_candidate_context',side_effect=lambda *args:self.profile),
                        patch.object(web_app,'_cv_library'),
                        patch.object(web_app,'_recommendation_report',return_value=self.report)]
        for p in self.patches: p.start()
        self.client = web_app.app.test_client()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def save(self, **values):
        return self.client.post('/api/recommendations/choices',json={'kind':'skill','name':'Docker','status':'accepted','positions':['Engineer'],'cv_id':CV, **values})

    def test_roundtrip_uses_server_support_and_rejection_is_reversible(self):
        response = self.save(support={'supporting_jobs':999})
        self.assertEqual(response.status_code,200)
        item = response.json['item']
        self.assertEqual(item['support']['supporting_jobs'],3)
        self.assertTrue(item['preference_only'])
        self.assertEqual(item['source_cv_id'],CV)
        response = self.save(status='rejected')
        self.assertEqual(response.json['item']['id'],item['id'])
        self.assertEqual(self.client.get('/api/recommendations/choices').json['items'][0]['status'],'rejected')
        self.assertEqual(self.client.delete('/api/recommendations/choices/'+item['id']).json['items'],[])

    def test_catalog_acceptance_never_fabricates_market_support(self):
        response = self.save(kind='certification',name='Unobserved cert')
        self.assertEqual(response.status_code,200)
        self.assertNotEqual(response.json['item']['support']['source'],'observed_postings')

    def test_project_support_is_based_on_related_skill(self):
        response = self.save(kind='project', name='Build a container project', target_skill='Docker')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['item']['support']['supporting_jobs'], 3)
        self.assertEqual(response.json['item']['target_skill'], 'Docker')

    def test_account_isolation_and_invalid_inputs(self):
        item = self.save().json['item']
        self.user = {'id':'other-user','name':'Other','email':'other@example.test'}
        self.assertEqual(self.client.get('/api/recommendations/choices').json['items'],[])
        self.assertEqual(self.client.delete('/api/recommendations/choices/'+item['id']).status_code,404)
        for value in [{'kind':[]},{'name':''},{'status':'unknown'},{'label':[]},{'source':[]}]:
            self.assertEqual(self.save(**value).status_code,400,value)

    def test_stale_cv_context_does_not_save_under_different_cv(self):
        self.assertEqual(self.save(cv_id=None).status_code,409)
        self.assertEqual(self.client.get('/api/recommendations/choices').json['items'],[])

    def test_accepted_choices_reach_review_as_preferences(self):
        self.save()
        service = MagicMock()
        service.review_cv.return_value = {'ok':False,'error':'mock'}
        with patch.object(web_app,'_cv_workflow_context',return_value=(self.profile,[{'id':'ev','text':'Recorded experience'}])), patch.object(web_app,'_ai_service',return_value=service), patch.object(web_app,'_ai_workflow_response',return_value={'ok':False}):
            self.assertEqual(self.client.post('/api/cv/review',json={}).status_code,200)
        context = service.review_cv.call_args.kwargs['recommendation_context']
        self.assertEqual(context['accepted'][0]['name'],'Docker')
        self.assertIn('not evidence',context['meaning'])


if __name__ == '__main__': unittest.main()

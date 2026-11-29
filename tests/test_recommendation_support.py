"""Observed recommendation evidence and honest CV generation, without provider charges."""

import tests  # Isolate telemetry before importing monitored application code.
import copy
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import web_app
from market_insights import MarketCorpus
from recommendation_support import draft_priorities

NOW = datetime(2026, 10, 18, 12, tzinfo=timezone.utc)
PROFILE = {'name': 'Alice', 'title': 'Python Developer', 'skills': ['Python'], 'target_roles': ['Python Developer'],
           'cv_id': 'cv-test', 'cv_name': 'Original CV'}
EVIDENCE = [{'id': 'ev-work', 'section': 'experience', 'text': 'Built Python APIs at Acme.'}]
DATA = {'headline': 'Python Developer', 'summary': {'text': 'Built Python APIs at Acme.', 'evidence_ids': ['ev-work']},
        'skills': ['Python'], 'sections': [{'heading': 'Experience', 'items': [{'text': 'Built Python APIs at Acme.', 'evidence_ids': ['ev-work']}]}],
        'missing_information': ['Evidence of Docker experience'], 'cautions': ['Review facts.']}


def jobs(count, description='Python and Docker are required.', companies=3, dated=True):
    return [{'id': str(i), 'title': 'Senior Python Developer' if i % 2 else 'Python Developer',
        'company': f'Employer {i % companies}', 'location': 'Riyadh',
        'description': description(i) if callable(description) else description,
        'posted_at': NOW.isoformat() if dated else '', 'url': f'https://example.test/jobs/{i}', 'portal': 'fixture'} for i in range(count)]


class RecommendationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.corpus = MarketCorpus(Path(self.tmp.name) / 'market.sqlite3')

    def tearDown(self): self.tmp.cleanup()

    def report(self, **options):
        return self.corpus.report(positions=['Python Developer'], skills=['Python'], certifications=[], now=NOW, **options)

    def test_single_posting_is_a_limited_signal(self):
        self.corpus.record_jobs(jobs(1), fetched_at=NOW)
        report = self.report()
        row = next(row for row in report['recommendations'] if row['name'] == 'docker')
        self.assertEqual(row['support']['level'], 'limited')
        self.assertEqual(row['priority'], 'watchlist')
        self.assertEqual(row['support']['company_count'], 1)
        self.assertFalse(row['support']['eligible_for_cv_targeting'])
        self.assertEqual(draft_priorities(report), [])

    def test_repeated_support_excludes_negation_and_exposes_titles_quotes(self):
        self.corpus.record_jobs(jobs(5, lambda i: 'Python is required. Docker is required.' if i < 3 else 'Python is required. Docker is not required.'), fetched_at=NOW)
        report = self.report()
        row = next(row for row in report['recommendations'] if row['name'] == 'docker')
        support = row['support']
        self.assertEqual(support['supporting_jobs'], 3)
        self.assertEqual(support['sample_jobs'], 5)
        self.assertEqual(support['percent'], 60)
        self.assertEqual(support['negated_jobs'], 2)
        self.assertEqual(support['company_count'], 3)
        self.assertEqual(support['title_count'], 2)
        self.assertEqual(support['level'], 'moderate')
        self.assertTrue(support['eligible_for_cv_targeting'])
        self.assertTrue(all(ex['classification'] != 'not_required' for ex in support['examples']))
        self.assertEqual(len(support['examples']), 3)
        self.assertTrue(all(ex['url'].startswith('https://') and 'required' in ex['snippet'] for ex in support['examples']))

    def test_retrieval_and_portal_duplicates_do_not_inflate_support(self):
        source = jobs(1)
        self.corpus.record_jobs(source, fetched_at=NOW)
        self.corpus.record_jobs(source, fetched_at=NOW)
        self.corpus.record_jobs(source, source='second-portal', fetched_at=NOW)
        report = self.report()
        self.assertEqual(report['sample']['denominator'], 1)
        support = report['skill_demand'][0]['support']
        self.assertEqual(support['supporting_jobs'], 1)
        self.assertEqual(len(support['portals']), 2)

    def test_many_postings_from_one_employer_do_not_meet_threshold(self):
        self.corpus.record_jobs(jobs(8, companies=1), fetched_at=NOW)
        self.assertTrue(all(not row['support']['eligible_for_cv_targeting'] for row in self.report()['skill_demand']))

    def test_strong_support_requires_dates_and_description_quality(self):
        self.corpus.record_jobs(jobs(20, companies=5), fetched_at=NOW)
        support = self.report()['skill_demand'][0]['support']
        self.assertEqual(support['level'], 'strong')
        self.assertEqual(support['known_publication_dates'], 20)
        self.assertEqual(support['observed_or_published_last_30_days'], 20)

    def test_unknown_publication_dates_limit_strength(self):
        self.corpus.record_jobs(jobs(20, companies=5, dated=False), fetched_at=NOW)
        support = self.report()['skill_demand'][0]['support']
        self.assertEqual(support['level'], 'moderate')
        self.assertEqual(support['known_publication_dates'], 0)
        self.assertTrue(any('unknown' in item for item in support['reasons']))

    def test_candidate_specific_report_is_not_reused_for_another_profile(self):
        self.corpus.record_jobs(jobs(5, 'Python required. CPA preferred.'), fetched_at=NOW)
        before = self.report()
        after = self.corpus.report(positions=['Python Developer'], skills=['Python'], certifications=['CPA'], now=NOW)
        self.assertTrue(any(row['name'] == 'CPA' for row in before['recommendations']))
        self.assertFalse(any(row['name'] == 'CPA' for row in after['recommendations']))

    def test_only_negated_mentions_never_become_cv_priorities(self):
        self.corpus.record_jobs(jobs(5, 'Python required. Docker is not required.'), fetched_at=NOW)
        self.assertNotIn('docker', [item['name'] for item in draft_priorities(self.report())])


class RecommendationDraftEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.corpus = MarketCorpus(self.root / 'market.sqlite3')
        self.user = {'id': 'candidate-a', 'name': 'Alice', 'email': 'alice@example.test'}
        self.service = MagicMock()
        self.service.status.return_value = {'enabled': True}
        self.service.tailor_cv.return_value = {'ok': True, 'data': copy.deepcopy(DATA), 'cached': False}
        self.profile = copy.deepcopy(PROFILE)
        self.patches = [patch.object(web_app, 'USER_SPACES', self.root / 'users'),
            patch.object(web_app, 'get_current_user', side_effect=lambda: self.user),
            patch.object(web_app, '_market_corpus', return_value=self.corpus),
            patch.object(web_app, '_cv_workflow_context', side_effect=lambda *args: (self.profile, EVIDENCE)),
            patch.object(web_app, '_ai_service', return_value=self.service)]
        for item in self.patches: item.start()
        self.client = web_app.app.test_client()

    def tearDown(self):
        for item in reversed(self.patches): item.stop()
        self.tmp.cleanup()

    def create(self, **options):
        return self.client.post('/api/cv/drafts/from-recommendations', json={'positions': ['Python Developer'], 'language': 'en', **options})

    def test_saved_acceptance_limits_priorities_but_never_adds_skills(self):
        self.profile['cv_id'] = 'a' * 32
        self.corpus.record_jobs(jobs(5))
        store = web_app._recommendation_choices(self.user)
        store.decide({'kind':'skill','name':'Docker','source_cv_id':self.profile['cv_id']}, 'accepted')
        response = self.create(use_accepted_only=True)
        self.assertEqual(response.status_code, 200)
        context = self.service.tailor_cv.call_args.kwargs['recommendation_context']
        self.assertEqual([item['name'] for item in context['priorities']], ['docker'])
        self.assertEqual(response.json['draft']['data']['skills'], ['Python'])
        self.assertTrue(response.json['draft']['recommendation_basis']['accepted_selection_ids'])
        self.assertEqual(context['priorities'][0]['supporting_jobs'], 5)

    def test_no_accepted_or_only_unobserved_selection_does_not_call_model(self):
        self.profile['cv_id'] = 'a' * 32
        self.corpus.record_jobs(jobs(5))
        self.assertEqual(self.create(use_accepted_only=True).status_code, 422)
        store = web_app._recommendation_choices(self.user)
        store.decide({'kind':'certification','name':'Unobserved','source_cv_id':self.profile['cv_id']}, 'accepted')
        self.assertEqual(self.create(use_accepted_only=True).status_code, 422)
        self.service.tailor_cv.assert_not_called()

    def test_saved_rejection_excludes_priority(self):
        self.profile['cv_id'] = 'a' * 32
        self.corpus.record_jobs(jobs(5))
        web_app._recommendation_choices(self.user).decide({'kind':'skill','name':'Docker','source_cv_id':self.profile['cv_id']}, 'rejected')
        self.assertEqual(self.create().status_code, 200)
        context = self.service.tailor_cv.call_args.kwargs['recommendation_context']
        self.assertNotIn('docker', [item['name'] for item in context['priorities']])

    def test_small_or_forged_sample_never_calls_model(self):
        self.corpus.record_jobs(jobs(1))
        response = self.create(priorities=[{'name': 'Docker', 'supporting_jobs': 1000}], report={'sample': {'jobs': 1000}})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json['code'], 'INSUFFICIENT_MARKET_EVIDENCE')
        self.service.tailor_cv.assert_not_called()

    def test_generation_uses_server_evidence_and_persists_auditable_basis(self):
        self.corpus.record_jobs(jobs(5))
        response = self.create()
        self.assertEqual(response.status_code, 200, response.json)
        draft = response.json['draft']
        self.assertNotIn('Docker', draft['data']['skills'])
        self.assertEqual(draft['source_cv_id'], 'cv-test')
        basis = draft['recommendation_basis']
        self.assertEqual(basis['sample']['denominator'], 5)
        self.assertEqual(basis['coverage']['recorded_before'], 1)
        self.assertEqual(basis['coverage']['mentioned_in_draft'], 1)
        missing = next(row for row in basis['priorities'] if row['name'] == 'docker')
        self.assertFalse(missing['candidate_recorded'])
        self.assertFalse(missing['included_in_draft'])
        context = self.service.tailor_cv.call_args.kwargs['recommendation_context']
        self.assertEqual(context['sample_jobs'], 5)
        saved = self.client.get('/api/cv/drafts/' + draft['id']).json['draft']
        self.assertEqual(saved['recommendation_basis'], basis)
        exported = self.client.get('/api/cv/drafts/' + draft['id'] + '/download?format=md')
        self.assertEqual(exported.status_code, 200)
        self.assertNotIn('Docker', exported.data.decode())

    def test_real_service_validation_and_store_work_together_without_provider_calls(self):
        from ai_service import AIConfig, AIService
        import json
        self.corpus.record_jobs(jobs(5))
        service = AIService(self.root / 'ai-test.sqlite3', config=AIConfig(api_key='fixture-key'))
        result = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(DATA)}}],
                  "usage": {"prompt_tokens": 100, "completion_tokens": 80, "cost": 0.0001}}
        with patch.object(web_app, '_ai_service', return_value=service), patch.object(service, '_post', return_value=result) as post:
            response = self.create()
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['ok'], response.json)
        self.assertIn('draft', response.json)
        self.assertEqual(post.call_count, 1)
        python = next(item for item in response.json['draft']['recommendation_basis']['priorities'] if item['name'] == 'python')
        self.assertEqual(python['candidate_evidence_ids'], ['ev-work'])

    def test_unsupported_model_skill_is_not_saved(self):
        self.corpus.record_jobs(jobs(5))
        self.service.tailor_cv.return_value['data']['skills'].append('Docker')
        response = self.create()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json['code'], 'UNSUPPORTED_CV_CLAIM')
        self.assertEqual(self.client.get('/api/cv/drafts').json['drafts'], [])

    def test_model_failure_never_fabricates_local_experience(self):
        self.corpus.record_jobs(jobs(5))
        self.service.tailor_cv.return_value = {'ok': False, 'code': 'not_configured', 'error': 'No provider', 'data': None}
        response = self.create()
        self.assertFalse(response.json['ok'])
        self.assertNotIn('draft', response.json)

    def test_invalid_scopes_are_rejected_before_model(self):
        for options in [{'positions': 'Python'}, {'positions': ['Python'] * 5}, {'locations': [{}]}, {'days': True}, {'days': 0}]:
            with self.subTest(options=options): self.assertEqual(self.create(**options).status_code, 400)
        self.service.tailor_cv.assert_not_called()

    def test_unknown_selected_cv_is_not_replaced_by_profile(self):
        self.assertEqual(self.create(cv_id='a' * 32).status_code, 404)
        self.service.tailor_cv.assert_not_called()

    def test_private_draft_basis_is_isolated_between_users(self):
        self.corpus.record_jobs(jobs(5))
        draft = self.create().json['draft']
        self.user = {'id': 'candidate-b', 'name': 'Bob', 'email': 'bob@example.test'}
        self.assertEqual(self.client.get('/api/cv/drafts/' + draft['id']).status_code, 404)

    def test_confirmed_new_skill_can_be_used_after_profile_update(self):
        self.corpus.record_jobs(jobs(5))
        self.profile['skills'].append('Docker')
        self.service.tailor_cv.return_value['data']['skills'].append('Docker')
        result = self.create().json['draft']
        self.assertEqual(result['recommendation_basis']['coverage']['recorded_before'], 2)
        self.assertEqual(result['recommendation_basis']['coverage']['mentioned_in_draft'], 2)


if __name__ == '__main__': unittest.main()

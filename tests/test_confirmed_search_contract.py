"""Regression coverage for confirmed CV revisions and search result contracts."""
import tests
import io
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, Mock

import web_app
from cv_library import CVLibraryError
from job_archive import JobArchive
from resume_career import confirmed_profile
from resume_model import make_evidence
from resume_store import ResumeStore
from salary_filter import normalize_salary, salary_matches


class ConfirmedSearchContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.user = {"id": "confirmed-candidate", "email": "candidate@example.com", "name": "Candidate"}
        self.archive = JobArchive(self.root / "archive.sqlite3")
        for patcher in (patch.object(web_app, "USER_SPACES", self.root / "users"),
                        patch.object(web_app, "get_current_user", return_value=self.user),
                        patch.object(web_app, "_job_archive", return_value=self.archive),
                        patch.object(web_app, "MARKET_DB", self.root / "market.sqlite3")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = web_app.app.test_client()
        self.job = {"id": "job-one", "title": "Python Engineer", "company": "Acme", "location": "Riyadh",
                    "description": "Python and SQL required", "skills": ["python", "sql"],
                    "portal": "freehire", "url": "https://example.com/jobs/one"}

    def upload(self):
        with patch.object(web_app, "_ai_enrich_cv", side_effect=lambda user, parsed, text: parsed):
            response = self.client.post('/api/cv', data={"cv": (io.BytesIO(
                b"Candidate\nPython Engineer\nSummary: Built Python APIs for Acme.\nSkills: Python, Docker\nExperience: 3 years building APIs."), "cv.txt")})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def confirm(self, cv):
        response = self.client.post(f'/api/cvs/{cv["id"]}/confirm', json={"confirmed": True, "revision": cv["revision"]})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def search(self, jobs=None, **options):
        with patch.object(web_app, '_search_portal', return_value=(jobs if jobs is not None else [self.job], [], 0, 1)) as search:
            response = self.client.post('/api/search', json={"portal": "freehire", "queries": ["Engineer"], "use_ai": False,
                                                            "match_location": False, **options})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json, search

    def test_upload_requires_explicit_confirmation_and_exposes_review_path(self):
        data = self.upload()
        self.assertEqual(data['cv']['confirmation_status'], 'pending_confirmation')
        self.assertNotIn('python', web_app._candidate_context(self.user)['skills'])
        review = self.client.get(data['confirmation_url'])
        self.assertEqual(review.status_code, 200)
        self.assertTrue(review.json['document']['skills'])
        self.assertTrue(all(e['status'] == 'extracted_unconfirmed' for e in review.json['document']['evidence']))
        self.assertEqual(self.client.post(data['confirmation_url'], json={"revision": 1}).status_code, 400)
        self.confirm(data['cv'])
        profile = web_app._candidate_context(self.user)
        self.assertIn('python', profile['skills'])
        self.assertEqual(profile['cv_revision'], 1)

    def test_context_uses_confirmed_bridge_and_ignores_raw_and_stale_profile(self):
        data = self.upload()
        self.confirm(data['cv'])
        web_app.save_profile(self.user, {"skills": ["invented"], "experience": "Unconfirmed work", "profile_source": "manual_edit"})
        with patch('resume_career.confirmed_profile', wraps=confirmed_profile) as bridge:
            profile = web_app._candidate_context(self.user)
        bridge.assert_called_once()
        self.assertNotIn('invented', profile['skills'])
        self.assertNotEqual(profile.get('experience'), 'Unconfirmed work')

    def test_fact_edits_invalidate_confirmation_and_reject_stale_confirmation(self):
        cv = self.upload()['cv']
        self.confirm(cv)
        response = self.client.post('/api/profile', json={"skills": ["python", "java"]})
        self.assertEqual(response.status_code, 200, response.json)
        current = web_app._cv_library(self.user).get()
        self.assertTrue(current['needs_reconfirmation'])
        self.assertEqual(current['confirmation_status'], 'pending_confirmation')
        self.assertIsNone(current['confirmed_revision'])
        self.assertEqual(self.client.post(f'/api/cvs/{cv["id"]}/confirm', json={"confirmed": True, "revision": 1}).status_code, 409)
        self.assertNotIn('java', web_app._candidate_context(self.user)['skills'])
        self.confirm(current)
        self.assertIn('java', web_app._candidate_context(self.user)['skills'])

    def test_target_city_salary_and_rename_do_not_invalidate_cv_facts(self):
        cv = self.upload()['cv']
        self.confirm(cv)
        self.client.patch(f'/api/cvs/{cv["id"]}', json={"name": "New name", "target_roles": ["Engineer"]})
        self.client.post('/api/profile', json={"minimum_salary": {"amount": 10000, "currency": "SAR", "period": "month"},
                                              "desired_locations": ["Riyadh"]})
        current = web_app._cv_library(self.user).get()
        self.assertEqual(current['confirmed_revision'], 1)
        self.assertEqual(current['confirmation_status'], 'confirmed')

    def test_pending_cv_cannot_generate_cover_letter_or_tailoring(self):
        self.upload()
        for url, body in (('/api/generate-cover-letter', {"job": self.job}), ('/api/cv/drafts', {})):
            with self.subTest(url=url), patch.object(web_app, '_ai_service') as service:
                response = self.client.post(url, json=body)
                self.assertEqual(response.status_code, 422, response.json)
                self.assertEqual(response.json['code'], 'CV_CONFIRMATION_REQUIRED')
                service.assert_not_called()

    def test_cover_letter_and_saved_draft_record_same_confirmed_revision(self):
        cv = self.upload()['cv']
        self.confirm(cv)
        service = Mock()
        service.status.return_value = {"enabled": False}
        service.cover_letter.return_value = {"ok": False}
        service.tailor_cv.return_value = {"ok": False}
        with patch.object(web_app, '_ai_service', return_value=service):
            letter = self.client.post('/api/generate-cover-letter', json={"job": self.job, "semantic": False})
            draft = self.client.post('/api/cv/drafts', json={"target_role": "Python Engineer"})
        self.assertEqual(letter.status_code, 200, letter.json)
        self.assertEqual(draft.status_code, 200, draft.json)
        for result in (letter.json, draft.json['draft']):
            self.assertEqual(result['source_cv_id'], cv['id'])
            self.assertEqual(result['source_cv_revision'], 1)
        self.client.post('/api/profile', json={"skills": ["java"]})
        saved = self.client.get('/api/cv/drafts/' + draft.json['draft']['id']).json['draft']
        self.assertEqual(saved['source_cv_revision'], 1)

    def test_salary_profile_and_override_support_currency_period_and_unknown(self):
        floor = {"amount": 10000, "currency": "SAR", "period": "month"}
        self.assertEqual(self.client.post('/api/profile', json={"minimum_salary": floor}).status_code, 200)
        jobs = [dict(self.job, id='low', salary='SAR 90000/year'),
                dict(self.job, id='high', salary='SAR 144000/year'),
                dict(self.job, id='unknown'), dict(self.job, id='foreign', salary='USD 5000/year')]
        # Distinct URLs prevent the existing identity deduplication from merging the fixtures.
        jobs = [dict(j, url='https://example.com/jobs/' + j['id']) for j in jobs]
        data, _ = self.search(jobs)
        self.assertEqual({j['id'] for j in data['results']}, {'high', 'unknown', 'foreign'})
        unknown = next(j for j in data['results'] if j['id'] == 'unknown')
        self.assertEqual(unknown['salary_status'], 'غير معلوم')
        self.assertEqual(len(self.search(jobs, minimum_salary=None)[0]['results']), 4)

    def test_invalid_salary_is_rejected_by_profile_and_search(self):
        for value in (-1, True, {"amount": 100, "currency": "SAR", "period": "fortnight"},
                      {"amount": "NaN", "currency": "SAR", "period": "month"}):
            with self.subTest(value=value):
                self.assertEqual(self.client.post('/api/profile', json={"minimum_salary": value}).status_code, 400)
                self.assertEqual(self.client.post('/api/search', json={"minimum_salary": value}).status_code, 400)

    def test_saudi_mode_keeps_selected_cities_and_filters_other_cities(self):
        data, source = self.search([self.job, dict(self.job, id='jeddah', location='Jeddah'),
                                    dict(self.job, id='dubai', location='Dubai')], portal='freehire_sa', locations=['Riyadh'])
        self.assertEqual(source.call_args.args[2], ['Riyadh'])
        self.assertEqual(data['meta']['locations_used'], ['Riyadh'])
        self.assertEqual([j['id'] for j in data['results']], ['job-one'])

    def test_saudi_mode_expands_only_without_city(self):
        data, source = self.search(portal='linkedin_sa')
        self.assertEqual(source.call_args.args[2], ['Saudi Arabia'])
        self.assertEqual(data['meta']['locations_used'], ['Saudi Arabia'])

    def test_duplicate_expired_and_unseen_for_thirty_days_are_excluded(self):
        old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
        self.archive.record([dict(self.job, id='archived-duplicate')])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET is_duplicate=1")
        rows = [self.job, dict(self.job, id='duplicate', is_duplicate=1), dict(self.job, id='archived-duplicate'),
                dict(self.job, id='expired', deadline='2000-01-01'), dict(self.job, id='closed', status='closed'),
                dict(self.job, id='old', last_seen_at=old)]
        data, _ = self.search(rows)
        self.assertEqual([j['id'] for j in data['results']], ['job-one'])
        self.assertEqual(self.archive.search_flags()['archived-duplicate']['is_duplicate'], 1)

    def test_search_updates_verification_once_per_observation_without_removing_rows(self):
        self.archive.record([dict(self.job, id='historical')])
        first, _ = self.search()
        flags = self.archive.search_flags()
        self.assertTrue(flags['job-one']['last_verified_at'])
        self.assertEqual(first['results'][0]['last_verified_at'], flags['job-one']['last_verified_at'])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET last_verified_at='2000-01-01' WHERE job_id='job-one'")
        self.search()
        with self.archive._connect() as con:
            row = con.execute("SELECT seen_count,last_verified_at FROM jobs WHERE job_id='job-one'").fetchone()
            self.assertEqual(row['seen_count'], 2)
            self.assertNotEqual(row['last_verified_at'], '2000-01-01')
            self.assertEqual(con.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)

    def test_successful_detail_visit_updates_verification_failed_visit_does_not(self):
        self.archive.record([self.job])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET last_verified_at='2000-01-01'")
        with patch.object(web_app, 'run_detail', side_effect=RuntimeError('unavailable')):
            self.client.post('/api/jobs/detail', json={"job": self.job})
        self.assertEqual(self.archive.search_flags()['job-one']['last_verified_at'], '2000-01-01')
        with patch.object(web_app, 'run_detail', return_value={"description": "Successful posting visit"}):
            response = self.client.post('/api/jobs/detail', json={"job": self.job})
        self.assertTrue(response.json['available'])
        self.assertNotEqual(self.archive.search_flags()['job-one']['last_verified_at'], '2000-01-01')

    def test_card_reason_and_gap_are_from_local_match_without_ai(self):
        web_app.save_profile(self.user, {"skills": ['python']})
        fit = web_app.evaluate_job_match(self.job['title'], self.job['company'], self.job['description'],
                                       self.job['skills'], web_app._candidate_context(self.user), job_location='Riyadh')
        with patch.object(web_app, '_ai_service', side_effect=AssertionError('AI must not run')):
            job = self.search()[0]['results'][0]
        self.assertEqual(job['match_reason'], fit['strengths'][0])
        self.assertEqual(job['top_gap'], fit['gaps'][0])
        source = Path(web_app.__file__).read_text()
        for label in ('سبب الملاءمة:', 'أهم فجوة:', 'آخر تحقق:'):
            self.assertIn(label, source)

    def test_confirmed_languages_keep_the_existing_string_list_interface(self):
        self.upload()
        self.client.post('/api/profile', json={"languages": ["English", "Arabic"], "achievements": "Delivered reliable APIs"})
        self.confirm(web_app._cv_library(self.user).get())
        context = web_app._candidate_context(self.user)
        self.assertEqual(context['languages'], ['English', 'Arabic'])
        self.assertEqual(context['achievements'], 'Delivered reliable APIs')

    def test_identity_fact_change_also_requires_reconfirmation(self):
        cv = self.upload()['cv']
        self.confirm(cv)
        self.client.post('/api/profile', json={"phone": "+966500001234"})
        self.assertTrue(web_app._cv_library(self.user).get()['needs_reconfirmation'])
        self.assertNotIn('phone', web_app._candidate_context(self.user))

    def test_bookmarked_cards_get_local_reason_gap_and_last_verification(self):
        self.archive.record([self.job])
        self.client.post('/api/bookmarks', json={"job": self.job})
        response = self.client.get('/api/bookmarks')
        self.assertEqual(response.status_code, 200)
        job = response.json['bookmarks'][0]
        self.assertTrue(job['match_reason'])
        self.assertTrue(job['top_gap'])
        self.assertEqual(job['last_verified_at'], self.archive.search_flags()['job-one']['last_verified_at'])

    def test_saudi_mode_preserves_two_selected_cities(self):
        jeddah = dict(self.job, id='jeddah', location='Jeddah', url='https://example.com/jeddah')
        data, source = self.search([self.job, jeddah], portal='freehire_sa', locations=['Riyadh', 'Jeddah'])
        self.assertEqual(source.call_args.args[2], ['Riyadh', 'Jeddah'])
        self.assertEqual(len(data['results']), 2)

    def test_new_observation_revives_stale_archive_record(self):
        self.archive.record([self.job])
        with self.archive._connect() as con:
            con.execute("UPDATE jobs SET last_seen_at='2000-01-01',last_verified_at='2000-01-01'")
        data, _ = self.search()
        self.assertEqual(len(data['results']), 1)
        self.assertNotEqual(self.archive.search_flags()['job-one']['last_seen_at'], '2000-01-01')

    def test_confirmation_is_private_to_owning_user(self):
        cv = self.upload()['cv']
        with patch.object(web_app, 'get_current_user', return_value={**self.user, 'id': 'other-user'}):
            response = self.client.get(f'/api/cvs/{cv["id"]}/confirm')
        self.assertEqual(response.status_code, 404)


class ArchiveAndResumeRevisionTests(unittest.TestCase):
    def test_archive_additive_migration_preserves_old_row(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old.sqlite3'
            archive = JobArchive(path)
            archive.record([{"id": "old", "title": "Engineer"}])
            with archive._connect() as con:
                con.execute('ALTER TABLE jobs DROP COLUMN last_verified_at')
                before = dict(con.execute('SELECT * FROM jobs').fetchone())
            JobArchive(path)
            JobArchive(path)
            with sqlite3.connect(path) as con:
                con.row_factory = sqlite3.Row
                row = dict(con.execute('SELECT * FROM jobs').fetchone())
            self.assertIsNone(row.pop('last_verified_at'))
            self.assertEqual(row, before)

    def test_structured_resume_fact_edit_requires_reconfirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ResumeStore(Path(tmp), 'candidate')
            doc = {"basics": {"summary": "Old"}, "skills": [{"name": "Python"}]}
            doc['evidence'] = make_evidence(doc, 'verified', 'user')
            item = store.create(doc)
            doc['basics']['summary'] = 'New'
            saved = store.update(item['id'], doc, 1)
            self.assertEqual(saved['confirmation_status'], 'pending_confirmation')
            self.assertTrue(saved['needs_reconfirmation'])
            self.assertNotIn('summary', confirmed_profile(saved['document']))

    def test_deleting_a_fact_invalidates_structured_revision_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ResumeStore(Path(tmp), 'candidate')
            doc = {"basics": {"summary": "Old"}}
            doc['evidence'] = make_evidence(doc, 'verified', 'user')
            item = store.create(doc)
            saved = store.update(item['id'], {}, 1)
            self.assertEqual(saved['confirmation_status'], 'pending_confirmation')
            self.assertTrue(saved['needs_reconfirmation'])

    def test_salary_range_comparison_and_period_conversion(self):
        floor = normalize_salary({"amount": 120000, "currency": "SAR", "period": "year"})
        self.assertFalse(salary_matches({"salary": {"min": 5000, "max": 9000, "currency": "SAR", "period": "month"}}, floor))
        self.assertTrue(salary_matches({"salary": 'SAR 9000–12000/month'}, floor))
        self.assertTrue(salary_matches({"salary": 'Negotiable'}, floor))

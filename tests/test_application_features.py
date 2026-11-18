"""Synthetic-user contracts for deterministic packages, submissions and digests."""
import tests
import copy
import io
import json
import tempfile
import time
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from application_packages import ApplicationPackages
from cv_library import CVLibraryError
from resume_documents import DocumentError
from resume_model import validate_resume, make_evidence
from tracker_store import TrackerStore, TrackerError
from user_job_digest import UserJobDigest, matching_jobs, digest_token
from telegram_alerts import TelegramDeliveryError


class PackagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ApplicationPackages(self.tmp.name)
        doc = validate_resume({'basics': {'name':'Candidate', 'summary':'Built Python APIs.'},
            'work':[{'position':'Analyst', 'name':'OldCo', 'highlights':['Created reports.']},
                    {'position':'Engineer', 'name':'NewCo', 'highlights':['Built Python APIs.']}],
            'skills':[{'name':'Python'}], 'section_order':['education','work','summary','skills']})
        doc['evidence'] = make_evidence(doc, 'verified', 'user')
        self.cv = {'id':'a'*32, 'revision':2, 'confirmed_revision':2,
                   'confirmation_status':'confirmed', 'confirmed_document':doc}
        self.job = {'job_id':'job-1', 'title':'Engineer', 'company':'Employer', 'description':'Python required'}

    def test_bundle_pins_both_documents_and_diff_to_same_facts(self):
        item = self.store.create(self.cv, self.job)
        self.assertEqual(item['cv_revision'], 2)
        self.assertEqual(item['job_id'], 'job-1')
        self.assertEqual(item['resume']['work'][0]['name'], 'NewCo')
        self.assertIn('Built Python APIs.', item['cover_letter']['basics']['summary'])
        self.assertEqual(item['changes']['added_facts'], [])
        self.assertTrue(item['diff'])
        self.cv['confirmed_document']['basics']['summary'] = 'Changed after generation'
        with zipfile.ZipFile(io.BytesIO(self.store.export(item['id'], 'docx'))) as bundle:
            self.assertEqual(set(bundle.namelist()), {'resume.docx','cover_letter.docx','diff.txt','manifest.json'})
            self.assertEqual(json.loads(bundle.read('manifest.json'))['cv_revision'], 2)

    def test_pending_stale_and_conflicting_facts_are_rejected(self):
        for changes in ({'confirmation_status':'pending_confirmation'}, {'confirmed_revision':1}, {'needs_reconfirmation':True}):
            with self.subTest(changes=changes), self.assertRaises(CVLibraryError):
                self.store.create({**self.cv, **changes}, self.job)
        cv = copy.deepcopy(self.cv)
        cv['confirmed_document']['work'][0].update(startDate='2025',endDate='2020')
        with self.assertRaises(CVLibraryError):
            self.store.create(cv, self.job)

    def test_unconfirmed_claim_injection_is_rejected(self):
        item = self.store.create(self.cv, self.job)
        path = self.store.directory / (item['id'] + '.json')
        item['cover_letter']['basics']['summary'] += ' Earned PMP and led 500 staff.'
        path.write_text(json.dumps(item))
        with self.assertRaises(CVLibraryError) as caught:
            self.store.export(item['id'])
        self.assertEqual(caught.exception.code, 'UNSUPPORTED_CLAIM')

    def test_each_export_is_checked_and_reason_returned(self):
        item = self.store.create(self.cv, self.job)
        from application_packages import render_document
        for fail_on in (1, 2):
            calls = []
            def render(doc, **kwargs):
                calls.append(doc)
                if len(calls) == fail_on:
                    raise DocumentError('missing confirmed fact', 500, 'ARTIFACT_VALIDATION_FAILED')
                return render_document(doc, **kwargs)
            with patch('application_packages.render_document', side_effect=render), self.assertRaises(CVLibraryError) as caught:
                self.store.export(item['id'], 'txt')
            self.assertIn('missing confirmed fact', str(caught.exception))
            self.assertEqual(caught.exception.status, 422)

    def test_long_confirmed_excerpts_are_never_cut_into_new_claims(self):
        self.cv['confirmed_document']['basics']['summary'] = 'x' * 6000
        item = self.store.create(self.cv, self.job)
        self.assertLessEqual(len(item['cover_letter']['basics']['summary']), 6000)
        self.assertIn('Built Python APIs.', item['cover_letter']['basics']['summary'])
        self.store.export(item['id'], 'txt')

    def test_private_package_lookup_and_traversal(self):
        item = self.store.create(self.cv, self.job)
        with tempfile.TemporaryDirectory() as other:
            with self.assertRaises(CVLibraryError):
                ApplicationPackages(other).get(item['id'])
        with self.assertRaises(CVLibraryError):
            self.store.get('../anything')


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = TrackerStore(Path(self.tmp.name)/'tracker.csv', ['company','role','status','date','source'])
        self.store.add({'company':'Employer','role':'Engineer','status':'drafted','date':'2020-01-01','job_id':'job-1'})

    def test_submission_replaces_draft_date_and_adds_seven_day_reminder(self):
        today = datetime.now(timezone.utc).date()
        item = self.store.update(0, {'status':'submitted'})
        self.assertEqual(item['date'], today.isoformat())
        self.assertEqual(item['submitted_at'], today.isoformat())
        self.assertEqual(item['drafted_at'], '2020-01-01')
        self.assertEqual(item['follow_up_at'], (today+timedelta(days=7)).isoformat())
        repeated = self.store.update(0, {'status':'submitted'})
        self.assertEqual(repeated, item)

    def test_actual_submission_date_and_no_draft_submission_metadata(self):
        self.assertFalse(self.store.snapshot()[0][0]['submitted_at'])
        item = self.store.update(0, {'status':'submitted','submitted_at':'2024-02-01'})
        self.assertEqual(item['follow_up_at'], '2024-02-08')
        with self.assertRaises(TrackerError):
            self.store.update(0, {'status':'drafted'})

    def test_duplicate_job_submission_is_atomic_even_with_different_cv(self):
        self.store.add({'company':'Employer','role':'Engineer','status':'drafted','job_id':'job-1'})
        def submit(i):
            try:
                self.store.update(i, {'status':'submitted'})
                return True
            except TrackerError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(submit, (0,1))), 1)

    def test_future_date_and_draft_date_injection_rejected(self):
        for changes in ({'status':'submitted','submitted_at':'9999-01-01'},
                        {'status':'drafted','submitted_at':'2024-02-01'}):
            with self.assertRaises(TrackerError):
                self.store.update(0, changes)

    def test_editing_legacy_applied_record_keeps_actual_sent_date(self):
        # Simulate the existing CSV schema before submission timestamps existed.
        self.store.path.write_text('company,role,status,date,source\nEmployer,Engineer,applied,2024-02-01,\n')
        item = self.store.update(0, {'role':'Engineer'})
        self.assertEqual(item['submitted_at'], '2024-02-01')
        self.assertEqual(item['date'], '2024-02-01')
        self.assertEqual(item['follow_up_at'], '2024-02-08')

    def test_applied_alias_uses_submission_date(self):
        self.assertNotEqual(self.store.update(0, {'status':'applied'})['date'], '2020-01-01')


class DigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = UserJobDigest(Path(self.tmp.name)/'digest.sqlite3')
        self.jobs = [{'title':f'Engineer {i}', 'company':'Employer', 'description':'Python required',
                      'url':f'https://example.org/{i}'} for i in range(9)]
        self.profile = {'skills':['Python'], 'summary':'PRIVATE_CV', 'email':'secret@example.org'}

    def link(self, user='user', chat=123):
        link = self.store.begin_link(user, lambda *_: {'username':'ExampleBot'})
        nonce = link['url'].split('=')[1]
        update = {'message':{'chat':{'id':chat,'type':'private'}, 'from':{'id':chat},
                             'date':int(time.time()),'text':'/start '+nonce}}
        self.store.complete_link(user, lambda *_: [update])

    def test_secure_link_requires_telegram_private_start_and_single_use(self):
        self.store.begin_link('user', lambda *_: {'username':'ExampleBot'})
        with self.assertRaises(ValueError):
            self.store.complete_link('user', lambda *_: [])
        self.assertFalse(self.store.status('user')['subscribed'])
        self.link()
        self.assertTrue(self.store.status('user')['linked'])
        self.assertTrue(self.store.complete_link('user', lambda *_: [])['linked'])
        with self.assertRaises(ValueError):
            self.link('other', 123)

    def test_confirm_consumes_shared_queue_without_losing_other_accounts(self):
        updates = []
        for index, user in enumerate(('one','two')):
            link = self.store.begin_link(user, lambda *_: {'username':'ExampleBot'})
            updates.append({'update_id':index+10, 'message':{'date':int(time.time()),
                'chat':{'id':index+100,'type':'private'}, 'text':'/start ' + link['url'].split('=')[1]}})
        self.store.complete_link('one', lambda *_: updates)
        self.assertTrue(self.store.status('two')['subscribed'])
        with self.store.connect() as con:
            self.assertEqual(con.execute('SELECT offset FROM digest_cursor').fetchone()[0], 12)

    def test_daily_digest_max_five_no_cv_data_no_duplicate_or_unlinked_send(self):
        sent = []
        send = lambda method, payload: sent.append(payload)
        self.store.deliver(self.jobs, lambda _: self.profile, send)
        self.assertEqual(sent, [])
        self.link()
        self.assertEqual(self.store.deliver(self.jobs, lambda _: self.profile, send)['sent'], 1)
        self.store.deliver(self.jobs, lambda _: self.profile, send)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]['text'].count('https://'), 5)
        self.assertNotIn('PRIVATE_CV', sent[0]['text'])
        self.assertNotIn('secret@example.org', sent[0]['text'])
        self.assertEqual(set(sent[0]), {'chat_id','text','link_preview_options'})

    def test_unsubscribe_and_no_matches_send_nothing(self):
        self.link()
        sent = []
        self.store.deliver(self.jobs, lambda _: {'skills':['Java']}, lambda *args: sent.append(args))
        self.store.unsubscribe('user')
        self.store.deliver(self.jobs, lambda _: self.profile, lambda *args: sent.append(args))
        self.assertEqual(sent, [])

    def test_global_ceiling_200_attempts_even_on_failure(self):
        self.link()
        day = datetime.now(timezone.utc).date().isoformat()
        with self.store.connect() as con:
            con.executemany('INSERT INTO digest_attempts VALUES(?,?,?)', [(day,str(i),'failed') for i in range(199)])
        def fail(*args):
            raise TelegramDeliveryError(500)
        self.assertEqual(self.store.deliver(self.jobs, lambda _: self.profile, fail)['failed'], 1)
        self.link('second', 456)
        self.assertEqual(self.store.deliver(self.jobs, lambda _: self.profile, fail)['failed'], 0)
        with self.store.connect() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM digest_attempts').fetchone()[0], 200)

    def test_concurrent_runs_send_once(self):
        self.link()
        sent = []
        def run(_):
            return self.store.deliver(self.jobs, lambda _: self.profile, lambda *args: sent.append(args))
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run, range(2)))
        self.assertEqual(len(sent), 1)

    def test_unicode_message_stays_within_telegram_limit_and_preserves_urls(self):
        self.link()
        jobs = [{**job, 'title':'😀' * 180 + str(i), 'company':'😀' * 120,
                 'url':job['url'] + 'x' * 450} for i, job in enumerate(self.jobs)]
        sent = []
        self.store.deliver(jobs, lambda _: self.profile, lambda _, payload: sent.append(payload))
        self.assertLessEqual(len(sent[0]['text'].encode('utf-16-le')), 7800)
        self.assertIn(jobs[0]['url'], sent[0]['text'])

    def test_location_or_language_gate_can_exclude_otherwise_matching_jobs(self):
        self.assertEqual(matching_jobs(self.jobs, self.profile, eligible=lambda *_: False), [])

    def test_expired_link_and_group_start_do_not_subscribe(self):
        link = self.store.begin_link('user', lambda *_: {'username':'ExampleBot'})
        message = {'message':{'date':int(time.time()), 'chat':{'id':123,'type':'group'},
                              'text':'/start ' + link['url'].split('=')[1]}}
        with self.assertRaises(ValueError):
            self.store.complete_link('user', lambda *_: [message])
        with self.store.connect() as con:
            con.execute('UPDATE digest_accounts SET expires=0')
        with self.assertRaises(ValueError):
            self.store.complete_link('user', lambda *_: [])
        self.assertFalse(self.store.status('user')['subscribed'])

    def test_token_env_and_file_without_exposing_other_secrets(self):
        with patch.dict('os.environ', {'BOT_TOKEN':'env-token', 'PLATFORM_BOT_TOKEN':''}):
            self.assertEqual(digest_token(), 'env-token')
        with patch.dict('os.environ', {'BOT_TOKEN':'', 'PLATFORM_BOT_TOKEN':''}), patch('user_job_digest.__file__', str(Path(self.tmp.name)/'user_job_digest.py')), patch('user_job_digest.Path.home', return_value=Path(self.tmp.name)):
            folder = Path(self.tmp.name)/'downloader'
            folder.mkdir()
            (folder/'.env').write_text('OTHER_SECRET=not-read\nBOT_TOKEN="file-token"\n')
            self.assertEqual(digest_token(), 'file-token')


class FeatureRouteTests(unittest.TestCase):
    def setUp(self):
        import web_app
        self.web = web_app
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.user = {'id':'feature-user', 'name':'Candidate','email':'candidate@example.org'}
        for patcher in (patch.object(web_app, 'USER_SPACES', Path(self.tmp.name)/'users'),
                        patch.object(web_app, 'get_current_user', return_value=self.user),
                        patch.dict('os.environ', {'JOB_ARCHIVE_DB':str(Path(self.tmp.name)/'jobs.sqlite3'),
                                                 'USER_JOB_DIGEST_DB':str(Path(self.tmp.name)/'digest.sqlite3')})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = web_app.app.test_client()

    def test_submit_button_contract_and_reminder_in_platform(self):
        self.client.post('/api/tracker', json={'company':'Employer','role':'Engineer','date':'2020-01-01'})
        response = self.client.post('/api/tracker/0/submit', json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['application']['status'], 'submitted')
        tracker = self.client.get('/api/tracker').json
        self.assertEqual(len(tracker['reminders']), 1)
        self.assertEqual(tracker['stats']['applied'], 1)
        self.assertNotEqual(tracker['applications'][0]['date'], '2020-01-01')

    def test_package_requires_own_confirmed_cv_and_archived_job(self):
        lib = self.web._cv_library(self.user)
        cv = lib.add(blob=b'%PDF-1.4 mock', extension='.pdf', text='Python APIs',
                     parsed={'name':'Candidate','summary':'Built Python APIs.','skills':['Python']}, filename='cv.pdf')
        self.web._job_archive().record([{'id':'job-1','title':'Engineer','company':'Employer','description':'Python required'}])
        payload = {'cv_id':cv['id'],'job_id':'job-1'}
        self.assertEqual(self.client.post('/api/application-packages', json=payload).status_code, 422)
        lib.confirm(cv['id'], cv['revision'], True)
        with patch.object(self.web, '_ai_service', side_effect=AssertionError('AI must not run')):
            result = self.client.post('/api/application-packages', json=payload)
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(self.client.get(result.json['export_url']).status_code, 200)
        self.assertEqual(self.client.post('/api/application-packages', json={**payload,'cv_id':'b'*32}).status_code, 404)
        self.assertEqual(self.client.post('/api/application-packages', json={**payload,'job_id':'missing'}).status_code, 404)

    def test_telegram_optout_is_authenticated_and_csrf_guarded(self):
        self.assertFalse(self.client.get('/api/telegram-digest').json['linked'])
        self.assertEqual(self.client.delete('/api/telegram-digest', headers={'Origin':'https://evil.example'}).status_code, 403)
        self.assertEqual(self.client.delete('/api/telegram-digest').status_code, 200)
        with patch.object(self.web, 'get_current_user', return_value=None):
            self.assertEqual(self.client.get('/api/telegram-digest').status_code, 401)

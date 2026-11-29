
import tests  # Isolate telemetry before importing monitored application code.
import json
import subprocess
import unittest
from unittest.mock import patch
import job_clouds
import web_app


class JobCloudTests(unittest.TestCase):
    def setUp(self):
        job_clouds._render.cache_clear()
        self.client = web_app.app.test_client()
        self.user = {'id':'cloud-test','email':'cloud@example.test','name':'Cloud Test','is_admin':False}

    def test_requires_login(self):
        with patch.object(web_app, 'get_current_user', return_value=None):
            response=self.client.post('/api/jobs/cloud', json={'job':{'description':'Python'}})
        self.assertEqual(response.status_code,401)

    def test_invalid_job_text_is_rejected(self):
        with patch.object(web_app, 'get_current_user', return_value=self.user):
            for payload in [[], {'job':[]}, {'job':{'description':[]}}, {'job':{'title':{}}}]:
                self.assertEqual(self.client.post('/api/jobs/cloud', json=payload).status_code,400)

    def test_response_is_private_and_generation_is_optional(self):
        with patch.object(web_app, 'get_current_user', return_value=self.user), patch.object(web_app,'cloud_for_job',return_value={'available':False}):
            response=self.client.post('/api/jobs/cloud', json={'job':{'title':'Role','description':'Build APIs'}})
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response.headers['Cache-Control'])
        self.assertFalse(response.json['available'])

    def test_no_description_does_not_start_worker(self):
        with patch.object(job_clouds.subprocess,'run') as run:
            self.assertEqual(job_clouds.cloud_for_job({}),{'available':False})
            run.assert_not_called()

    def test_only_bounded_job_text_enters_worker_and_success_is_cached(self):
        output=json.dumps({'light':'data:image/png;base64,AA==','dark':'data:image/png;base64,AA==','keywords':['Python']})
        with patch.object(job_clouds.Path,'is_file',return_value=True), patch.object(job_clouds.subprocess,'run',return_value=subprocess.CompletedProcess([],0,output,'')) as run:
            job={'title':'Role','description':'a'*20000,'email':'private@example.test','profile':{'name':'Private'}}
            self.assertTrue(job_clouds.cloud_for_job(job)['available'])
            self.assertTrue(job_clouds.cloud_for_job(job)['available'])
            self.assertEqual(run.call_count,1)
            payload=json.loads(run.call_args.kwargs['input'])
            self.assertEqual(len(payload['description']),16000)
            self.assertEqual(set(payload),{'description','identity'})
            self.assertNotIn('private@example.test',run.call_args.kwargs['input'])
            self.assertFalse(run.call_args.kwargs.get('shell',False))

    def test_temporary_failure_is_not_cached(self):
        with patch.object(job_clouds.Path,'is_file',return_value=True), patch.object(job_clouds.subprocess,'run',side_effect=subprocess.TimeoutExpired('worker',12)) as run:
            for _ in range(2):
                self.assertFalse(job_clouds.cloud_for_job({'description':'Build APIs'})['available'])
            self.assertEqual(run.call_count,2)

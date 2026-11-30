import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app


class UXV2ShellTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        spaces = patch.object(web_app, 'USER_SPACES', Path(self.tmp.name))
        spaces.start()
        self.addCleanup(spaces.stop)
        self.client = web_app.app.test_client()
        self.user = {'id': 'v2-test', 'name': 'Test', 'email': 'test@example.com', 'is_admin': False}
        self.paths = ['/app/home', '/app/jobs', '/app/jobs?tab=recommended', '/app/jobs?tab=all',
                      '/app/jobs?tab=saved', '/app/resumes', '/app/applications', '/app/career',
                      *['/app/career?sub=' + sub for sub in ('overview', 'skills', 'roadmap', 'paths', 'market', 'salary')],
                      '/app/profile', '/app/settings']

    def test_authenticated_pages_and_shell(self):
        with patch.object(web_app, 'get_current_user', return_value=self.user):
            self.assertEqual(self.client.get('/app').status_code, 302)
            for path in self.paths:
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    html = response.get_data(as_text=True)
                    for name in ('home', 'jobs', 'resumes', 'applications', 'career'):
                        self.assertIn('href="/app/' + name + '"', html)
                    self.assertIn('id="v2-palette"', html)
                    self.assertIn('id="v2-command-search"', html)
            self.assertEqual(self.client.get('/app/admin').status_code, 403)
        with patch.object(web_app, 'get_current_user', return_value={**self.user, 'is_admin': True}):
            self.assertEqual(self.client.get('/app/admin').status_code, 200)

    def test_visitors_are_redirected(self):
        with patch.object(web_app, 'get_current_user', return_value=None):
            for path in ['/app', *self.paths, '/app/admin']:
                with self.subTest(path=path):
                    self.assertEqual(self.client.get(path).status_code, 302)

    def test_legacy_paths_remain_available(self):
        with patch.object(web_app, 'get_current_user', return_value=self.user):
            for path in ('/jobs.html', '/preview/search', '/resume-studio', '/resume-studio/visual'):
                with self.subTest(path=path):
                    self.assertNotEqual(self.client.get(path).status_code, 404)


if __name__ == '__main__':
    unittest.main()

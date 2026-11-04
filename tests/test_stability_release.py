"""Release consistency and diagnostic regressions established in the live audit."""
import tests
import hashlib
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from system_watchdog import database_probe


class StabilityReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.user = {"id": "release-test", "email": "release@example.test", "name": "Release Test"}
        for patcher in (patch.object(web_app, "USER_SPACES", Path(self.tmp.name)),
                        patch.object(web_app, "get_current_user", return_value=self.user)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = web_app.app.test_client()

    def test_all_three_html_entries_use_the_running_asset_release(self):
        version = self.client.get('/health/version').json
        self.assertEqual(version['source_hash'], hashlib.sha256(Path(web_app.__file__).read_bytes()).hexdigest()[:16])
        self.assertEqual(len(version['runtime_hash']), 20)
        for route in ('/', '/resume-studio', '/resume-studio/visual'):
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            assets = re.findall(r'(?:src|href)=["\'](/static/[^"\']+)', html)
            self.assertGreaterEqual(len(assets), 3)
            for asset in assets:
                self.assertIn('v=' + version['runtime_hash'], asset, (route, asset))
                fetched = self.client.get(asset)
                self.assertEqual(fetched.status_code, 200, asset)
                fetched.close()

    def test_invalid_search_options_tell_the_user_which_option_to_fix(self):
        for payload, detail in (({'portal': 'unknown'}, 'Unknown job portal'),
                                ({'limit': 99}, 'Invalid result limit'),
                                ({'sort': 'random'}, 'Invalid result order')):
            response = self.client.post('/api/search', json=payload)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json['code'], 'INVALID_SEARCH_OPTIONS')
            self.assertIn(detail, response.json['error'])
            self.assertNotIn('traceback', response.json)

    def test_database_timeout_is_distinct_from_corruption(self):
        path = Path(self.tmp.name) / 'sample.sqlite3'
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE sample (value TEXT)')
            con.executemany('INSERT INTO sample VALUES (?)', [('preserved',)] * 10000)
        self.assertEqual(database_probe(path), (True, {'result': 'ok'}))
        healthy_bytes = path.read_bytes()
        ok, detail = database_probe(path, budget_seconds=-1)
        self.assertFalse(ok)
        self.assertEqual(detail['reason'], 'integrity_check_timeout')
        self.assertEqual(path.read_bytes(), healthy_bytes)
        path.write_bytes(b'not a sqlite database')
        self.assertEqual(database_probe(path)[1]['reason'], 'database_read_failure')


if __name__ == '__main__':
    unittest.main()

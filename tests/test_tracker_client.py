"""Exercise tracker browser conflict recovery without network or a live account."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required for browser-logic checks")
class TrackerClientTests(unittest.TestCase):
    def functions(self, names):
        source = (Path(__file__).resolve().parents[1] / "web_app.py").read_text(encoding="utf-8")
        return "\n".join(re.search(r"    async function " + name + r"\(.*?\n    }\n", source, re.S)[0]
                         for name in names)

    def run_script(self, script):
        result = subprocess.run(["node", "-e", script], text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_conflicting_edits_and_deletions_refresh_and_explain_in_both_languages(self):
        self.run_script("""
const assert = require('node:assert/strict');
let currentUser = {id:'candidate-a'}, trackerOwner = 'candidate-a', trackerRevision = 'old-version';
let isArabic = false, reloads = 0, notices = [];
const getAuthHeaders = () => ({'Content-Type':'application/json'});
const showToast = message => notices.push(message);
const confirm = () => true;
const loadTracker = async () => { reloads++; };
const apiFetch = async (_url, options) => {
  assert.equal(options.headers['If-Match'], '"old-version"');
  const error = new Error('stale'); error.status = 409; error.code = 'TRACKER_CHANGED'; throw error;
};
""" + self.functions(["updateAppStatus", "deleteTrackerApp", "reloadChangedTracker"]) + """
(async () => {
  await updateAppStatus(1, 'hired');
  assert.equal(reloads, 1); assert.match(notices[0], /refreshed list/);
  isArabic = true; await deleteTrackerApp(1);
  assert.equal(reloads, 2); assert.match(notices[1], /أعد المحاولة/);
})().catch(error => { console.error(error); process.exit(1); });
""")

    def test_late_snapshot_cannot_render_after_account_switch(self):
        self.run_script("""
const assert = require('node:assert/strict');
let currentUser = {id:'candidate-a'}, trackerLoadSequence = 0, trackerRevision = '', trackerOwner = null;
let allTrackerApps = [], isArabic = false, finish;
const getAuthHeaders = () => ({});
const showToast = () => { throw new Error('Unexpected cross-account toast'); };
const document = {getElementById: () => { throw new Error('Cross-account DOM mutation'); }};
const filterTrackerTable = () => { throw new Error('Cross-account rendering'); };
const apiFetch = () => new Promise(resolve => { finish = resolve; });
""" + self.functions(["loadTracker"]) + """
(async () => {
  const pending = loadTracker(); currentUser = {id:'candidate-b'};
  finish({ok:true, json:async () => ({applications:[{company:'Private A'}],revision:'version-a'})});
  await pending;
  assert.deepEqual(allTrackerApps, []); assert.equal(trackerRevision, ''); assert.equal(trackerOwner, null);
})().catch(error => { console.error(error); process.exit(1); });
""")


if __name__ == "__main__":
    unittest.main()

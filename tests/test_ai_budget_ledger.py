"""Phase-0/1 safety tests: budget caps, concurrency, per-task ledger.

No network calls are made: _claim/_reserve paths are exercised directly.
"""
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class BudgetAndLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # نحفظ البيئة ونستعيدها: لا reload لأي وحدة، لأن ذلك يخلق نسخة ثانية
        # من الفئات ويُفسد اختبارات الوحدات الأخرى في نفس التشغيل.
        self._saved = {k: os.environ.get(k) for k in (
            "AI_GLOBAL_BUDGET_DB", "AI_LEDGER_DB",
            "AI_GLOBAL_DAILY_USD_LIMIT", "AI_GLOBAL_MONTHLY_USD_LIMIT")}
        os.environ["AI_GLOBAL_BUDGET_DB"] = str(Path(self.tmp.name) / "budget.sqlite3")
        os.environ["AI_LEDGER_DB"] = str(Path(self.tmp.name) / "ledger.sqlite3")
        os.environ["AI_GLOBAL_DAILY_USD_LIMIT"] = "0.10"
        os.environ["AI_GLOBAL_MONTHLY_USD_LIMIT"] = "3.00"
        import ai_ledger
        import ai_service
        self.svc_mod = ai_service
        self.ledger = ai_ledger
        self.config = ai_service.AIConfig.from_env(provider="gemini")
        # deterministic caps for tests
        self.config = ai_service.replace(self.config, daily_usd=0.10, daily_calls=50,
                                          daily_tokens=100000, max_call_usd=0.05) \
            if hasattr(ai_service, "replace") else self.config

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def _service(self, daily_usd=0.10, max_call=0.05):
        mod = self.svc_mod
        svc = mod.AIService(db_path=Path(self.tmp.name) / "user.sqlite3", spec_root=Path("/tmp"), config=self.config)
        import dataclasses as _dc
        svc._config = lambda: _dc.replace(self.config, daily_usd=daily_usd, max_call_usd=max_call)
        return svc

    def test_per_call_cap_refuses_and_records(self):
        svc = self._service(max_call=0.01)
        with self.assertRaises(self.svc_mod.AIError) as ctx:
            svc._claim("u1", "k1", svc._config(), 1000, int(0.02 * 1e9), task="evaluate")
        self.assertEqual(ctx.exception.code, "budget")
        rows = sqlite3.connect(os.environ["AI_LEDGER_DB"]).execute(
            "SELECT SUM(refused) FROM ai_task_usage").fetchone()[0]
        self.assertEqual(rows, 1)

    def test_daily_cap_refuses_second_call(self):
        svc = self._service(daily_usd=0.03, max_call=0.05)
        svc._claim("u1", "k1", svc._config(), 10, int(0.02 * 1e9), task="evaluate")
        with self.assertRaises(self.svc_mod.AIError):
            svc._claim("u1", "k2", svc._config(), 10, int(0.02 * 1e9), task="evaluate")

    def test_concurrent_claims_never_exceed_daily_cap(self):
        svc = self._service(daily_usd=0.10, max_call=0.05)
        ok = []
        lock = threading.Lock()

        def worker(i):
            try:
                svc._claim("u1", f"k{i}", svc._config(), 10, int(0.03 * 1e9), task="evaluate")
                with lock:
                    ok.append(i)
            except Exception:
                pass

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        # 0.10 / 0.03 = 3 at most، وواحد على الأقل يجب أن ينجح (اختبار لا يمرّ بالصمت)
        self.assertGreaterEqual(len(ok), 1, "no reservation succeeded — admission likely broken")
        self.assertLessEqual(len(ok), 3, f"cap exceeded: {len(ok)} reservations")
        spent = sqlite3.connect(Path(self.tmp.name) / "user.sqlite3").execute(
            "SELECT SUM(nanousd) FROM ai_usage").fetchone()[0] or 0
        self.assertLessEqual(spent, int(0.10 * 1e9) + 1)

    def test_cached_hit_is_counted_without_cost(self):
        svc = self._service()
        con = sqlite3.connect(Path(self.tmp.name) / "user.sqlite3")
        con.execute("CREATE TABLE IF NOT EXISTS ai_cache(user_id TEXT, cache_key TEXT, data TEXT, expires REAL)")
        con.execute("INSERT INTO ai_cache VALUES('u1','kc','{\"ok\":true}', 9999999999)")
        con.commit(); con.close()
        cached, owner, day = svc._claim("u1", "kc", svc._config(), 10, 5, task="review_cv")
        self.assertIsNotNone(cached)
        self.assertIsNone(owner)
        row = sqlite3.connect(os.environ["AI_LEDGER_DB"]).execute(
            "SELECT cached, usd_nano FROM ai_task_usage WHERE task='review_cv'").fetchone()
        self.assertEqual(row[0], 1)
        self.assertEqual(row[1], 0)

    def test_ledger_summary_shape_and_privacy(self):
        self.ledger.record(os.environ["AI_LEDGER_DB"], day="2026-11-18", task="evaluate",
                           model="gemini-3.8-flash", user_id="u1", calls=2, in_tokens=900,
                           out_tokens=300, usd_nano=4_000_000)
        s = self.ledger.summary(os.environ["AI_LEDGER_DB"], month="2026-11", day="2026-11-18",
                                limit_usd=0.10, month_limit_usd=3.0)
        self.assertTrue(s["available"])
        self.assertAlmostEqual(s["spent_month_usd"], 0.004, places=4)
        self.assertEqual(s["by_task"][0]["task"], "evaluate")
        cols = [r[1] for r in sqlite3.connect(os.environ["AI_LEDGER_DB"]).execute("PRAGMA table_info(ai_task_usage)")]
        for forbidden in ("prompt", "text", "content", "email", "cv", "api_key"):
            self.assertNotIn(forbidden, " ".join(cols).lower())

    def test_uncertain_attempt_stays_charged(self):
        svc = self._service()
        cached, owner, day = svc._claim("u1", "k1", svc._config(), 10, int(0.01 * 1e9), task="evaluate")
        self.assertIsNotNone(owner)
        # no finish() call: simulates a crash mid-request
        spent = sqlite3.connect(Path(self.tmp.name) / "user.sqlite3").execute(
            "SELECT SUM(nanousd) FROM ai_usage").fetchone()[0]
        self.assertGreaterEqual(spent or 0, int(0.01 * 1e9))


if __name__ == "__main__":
    unittest.main()

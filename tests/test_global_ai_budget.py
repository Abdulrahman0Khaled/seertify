from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock

import global_ai_budget as budget


class GlobalBudgetTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env = patch.dict(os.environ, {"AI_GLOBAL_BUDGET_DB": str(Path(root.name)/"global.sqlite3"),
            "AI_GLOBAL_DAILY_USD_LIMIT": "0.05", "AI_GLOBAL_MONTHLY_USD_LIMIT": "0.05"})
        env.start()
        self.addCleanup(env.stop)

    def test_parallel_reservations_cannot_overspend(self):
        def attempt(i):
            try:
                budget.reserve(str(i), 10_000_000)
                return 1
            except budget.GlobalBudgetExceeded:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt,range(20))),5)
        self.assertEqual(budget.status()["monthly_reserved_usd"],0.05)

    def test_replay_does_not_double_count_but_changed_amount_is_rejected(self):
        budget.reserve("request",10_000_000)
        budget.reserve("request",10_000_000)
        with self.assertRaises(budget.GlobalBudgetExceeded):
            budget.reserve("request",1)
        self.assertEqual(budget.status()["daily_reserved_usd"],0.01)

    def test_invalid_configuration_fails_closed(self):
        for value in ["NaN","Infinity","-1","invalid"]:
            with self.subTest(value=value),patch.dict(os.environ,{"AI_GLOBAL_DAILY_USD_LIMIT":value}):
                with self.assertRaises(budget.GlobalBudgetExceeded):
                    budget.reserve("request",1)

    def test_separate_users_and_retries_share_the_application_budget(self):
        from ai_service import AIService, AIConfig, AIError
        with tempfile.TemporaryDirectory() as root:
            monitor=Mock()
            monitor.admit.return_value=0
            config=AIConfig(api_key="synthetic",daily_usd=1)
            first=AIService(db_path=Path(root)/"alice.sqlite3",monitor=monitor)
            second=AIService(db_path=Path(root)/"bob.sqlite3",monitor=monitor)
            first._claim("alice","first",config,10,30_000_000)
            second._claim("bob","second",config,10,20_000_000)
            with self.assertRaises(AIError):
                first._reserve_retry("alice",first._day(),config,10,1)
            self.assertEqual(budget.status()["daily_reserved_usd"],0.05)

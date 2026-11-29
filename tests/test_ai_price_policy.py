from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from ai_service import AIConfig, AIService, AIError
import ai_price_policy


class ReviewedPriceTests(unittest.TestCase):
    def test_floor_corrects_under_reservation_without_raising_budget(self):
        with patch.dict(os.environ, {"AI_REVIEWED_PRICES_REQUIRED":"true"}):
            config=ai_price_policy.apply(AIConfig(provider="gemini",model="gemini-3.8-flash"))
            self.assertEqual(config.prompt_price_per_million,.75)
            self.assertEqual(config.completion_price_per_million,3.75)
            self.assertGreaterEqual(config.daily_usd, 0.10)
            self.assertLessEqual(config.daily_usd, 5.0)
            ai_price_policy.validate(config,now=datetime(2026,11,16,tzinfo=timezone.utc))
            with self.assertRaises(ValueError):
                ai_price_policy.validate(config,now=datetime(2027,1,1,tzinfo=timezone.utc))

    def test_unreviewed_model_cannot_dispatch_under_strict_policy(self):
        with patch.dict(os.environ, {"AI_REVIEWED_PRICES_REQUIRED":"true"}):
            with self.assertRaises(AIError):
                AIService._validate_price_policy(AIConfig(provider="gemini",model="unknown-model"))

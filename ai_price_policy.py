"""Reviewed text-only price floors. No model calls or automatic price discovery."""
from dataclasses import replace
from datetime import datetime, timezone
import os

# Standard Gemini 3.8 Flash, verified 2026-11-16 against the official pricing
# page. Includes thought tokens. Expire instead of carrying promotional prices
# across the provider's announced change on 2027-01-01.
VALID_UNTIL = datetime(2027, 1, 1, tzinfo=timezone.utc)
SOURCE = "https://ai.google.dev/gemini-api/docs/pricing#gemini-3.8-flash"


def strict():
    return os.environ.get("AI_REVIEWED_PRICES_REQUIRED", "").lower() in {"1", "true", "yes"}


def apply(config):
    if strict() and config.provider == "gemini" and config.model == "gemini-3.8-flash":
        return replace(config, prompt_price_per_million=max(.75, config.prompt_price_per_million),
                       completion_price_per_million=max(3.75, config.completion_price_per_million))
    return config


def validate(config, *, now=None):
    if not strict():
        return
    if config.provider == "openrouter":
        # Existing transport sends explicit routing price caps and forbids
        # request fees. This does not cover a separate OpenRouter client.
        return
    now = now or datetime.now(timezone.utc)
    if (config.provider != "gemini" or config.model != "gemini-3.8-flash"
            or not datetime(2026,11,16,tzinfo=timezone.utc) <= now < VALID_UNTIL
            or config.prompt_price_per_million < .75
            or config.completion_price_per_million < 3.75):
        raise ValueError("Model pricing requires review")

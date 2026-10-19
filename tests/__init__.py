"""Keep automated test telemetry and credentials separate from the live platform.

Modules exercising monitored code also import this package before application
imports, so discovery without ``-t .`` receives the same isolation.
"""
import os
import tempfile
from pathlib import Path

_runtime = tempfile.TemporaryDirectory(prefix="ai-job-search-tests-")
os.environ.update({
    "OBSERVABILITY_DB": str(Path(_runtime.name) / "observability/events.sqlite3"),
    "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_OWNER_CHAT_ID": "",
    "OWNER_ALERT_WEBHOOK_URL": "", "OWNER_ALERT_WEBHOOK_TOKEN": "",
    "OWNER_ALERT_CHANNEL": "webhook", "WATCHDOG_ENABLED": "false",
    "OPENROUTER_API_KEY": "", "GEMINI_API_KEY": "", "OWNER_ALERTS_START_AT": "0",
    "MARKET_DB": str(Path(_runtime.name) / "market.sqlite3"),
    "CAREER_INTELLIGENCE_DB": str(Path(_runtime.name) / "career.sqlite3"),
    "JOB_ARCHIVE_DB": str(Path(_runtime.name) / "archive.sqlite3"),
    "USER_SPACES": str(Path(_runtime.name) / "users"),
    "PORTAL_PROXY_ENABLED": "false",
    "PORTAL_HTTP_CACHE_DIR": str(Path(_runtime.name) / "portal-http-cache"),
    "AUTH_STATE_DIR": str(Path(_runtime.name) / "auth"),
})

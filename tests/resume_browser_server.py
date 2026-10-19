"""Isolated local Flask host for the Resume Studio Playwright journey."""
from __future__ import annotations

import os
import sys
import tempfile
import atexit
import signal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tests  # Isolate notifications, AI credentials and telemetry before web_app.

_temporary = tempfile.TemporaryDirectory(prefix="resume-studio-browser-")
DATA = Path(_temporary.name)
atexit.register(_temporary.cleanup)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
os.environ["USER_SPACES"] = str(DATA / "users")
os.environ["JOB_ARCHIVE_DB"] = str(DATA / "job_archive.sqlite3")
os.environ["MARKET_DB"] = str(DATA / "market.sqlite3")
os.environ["AUTH_STATE_DIR"] = str(DATA / "auth")
os.environ["SECRET_KEY"] = "resume-studio-browser-test-only"
os.environ["SESSION_COOKIE_SECURE"] = "false"
os.environ["AI_ENABLED"] = "false"

import web_app  # noqa: E402

USER = {"id": "resume-e2e-alice", "email": "alice@example.test", "name": "Alice Test",
        "is_admin": False, "is_owner": False}
web_app.get_current_user = lambda: dict(USER)
web_app.app.config.update(TESTING=True, MAX_CONTENT_LENGTH=6 * 1024 * 1024)

if os.environ.get("RESUME_BROWSER_MOCK_OCR") == "true":
    # Explicit offline provider fixture: no SDK/network path or real credential.
    import json
    from ai_service import AIConfig, AIService
    from tests.test_resume_ingestion import pdf_with_pages

    class FixtureOCR(AIService):
        def _post(self, config, payload):
            mapping = json.loads(payload["messages"][1]["content"][1]["text"])["page_mapping"]
            answer = {"pages": [{"page_number": item["original_page"], "text":
                "Maya Salem\nSoftware Engineer\nmaya@example.test\nExperience\nBuilt Python APIs"}
                for item in mapping], "warnings": []}
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]}

    os.environ.update({"RESUME_OCR_ENABLED": "true", "RESUME_OCR_MODEL": "google/gemini-3.8-flash"})
    fixture_service = FixtureOCR(DATA / "users" / USER["id"] / "ai.sqlite3", config=AIConfig(
        provider="openrouter", model="google/gemini-3.8-flash", api_key="offline-browser-fixture",
        daily_usd=1.0, daily_tokens=200_000))
    web_app._ai_service = lambda user: fixture_service
    fixture_dir = ROOT / ".runtime/resume-verification"
    fixture_dir.mkdir(parents=True, exist_ok=True)
    (fixture_dir / "synthetic-scan.pdf").write_bytes(pdf_with_pages(["", ""]))

# Use the existing shared job archive and its normal ingestion method.
web_app._job_archive().record([{
    "id": "resume-studio-e2e-backend",
    "title": "Backend Engineer",
    "company": "Example Hiring Co",
    "location": "Remote",
    "description": "Build backend services with Python, SQL, REST APIs and reliable testing. Collaborate with product teams and maintain production systems.",
    "url": "https://example.test/jobs/backend",
    "skills": ["Python", "SQL", "REST"],
    "portal": "browser-fixture",
}], query_text="resume browser fixture")

port = int(sys.argv[1]) if len(sys.argv) > 1 else 5129
print(f"READY http://127.0.0.1:{port} {DATA}", flush=True)
web_app.app.run(host="127.0.0.1", port=port, threaded=True, debug=False, use_reloader=False)

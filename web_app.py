#!/usr/bin/env python3
"""
Seertify - Multi-User Web Application with Keycloak Authentication
Features:
  - Keycloak OpenID Connect authentication & role-based access
  - Public registration via a restricted Keycloak service account
  - Dedicated admin portal to create and manage users via Keycloak Admin REST API
  - Strict multi-tenant isolation: each user has completely isolated data
    (profile.json, job_search_tracker.csv, cover letters) in user_spaces/<user_id>/
  - Multi-portal job searching (Freehire, LinkedIn, Jobindex, Jobnet, Jobdanmark, Jobbank)
  - Algorithmic Job Fit Evaluation (04-job-evaluation.md)
  - AI Cover Letter Generator
  - Salary Benchmark Lookup (salary_lookup.py)
"""

import os
import sys
import gzip
import hashlib
import csv
import json
import re
import shutil
import subprocess
import tempfile
import html
import secrets
import sqlite3
import time
import threading
import fcntl
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
from functools import wraps
import requests
import jwt
from jwt import PyJWKClient
from flask import Flask, abort, redirect, url_for, request, jsonify, render_template_string, session, g, Response, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename
from typing import Any, Dict, List, Optional

# Internal failures are logged server-side; clients get a stable, non-revealing
# message instead of a raw exception string (which can leak paths or internals).
logger = logging.getLogger("ai_job_search.web")
INTERNAL_ERROR = "An internal error occurred. Please try again."

from cv_parser import (
    ALLOWED_CV_EXTENSIONS,
    CVExtractionError,
    build_suggested_queries,
    canonical_skill,
    extract_skills,
    parse_cv,
    split_sections,
    _SKILL_PATTERNS,
)
from cv_library import CVLibrary, CVLibraryError, CV_MATCHING_FIELDS, CV_FACT_FIELDS, CV_LIST_FIELDS, MAX_TEXT_CHARS, display_filename, validate_docx_archive
from market_insights import MarketCorpus, resume_evaluation
from career_engine import build_career_graph
from market_taxonomy import (
    classify_token_window_modality,
    extract_certifications_from_text,
    resolve_role_family,
)

from app_config import load_environment
from cv_extraction_guard import CVExtractionLimit, extract_text
from source_worker import search_source
from operational_events import degraded, source_warning, search_recovery
from web_observability import install as install_observability, observe_user, is_owner

from job_archive import CERTIFICATES, JobArchive, required_years
from salary_filter import normalize_salary, salary_value, salary_matches
import bayt_search
import jadarat_search
import tanqeeb_search
from personalization import (
    PreferenceStore, compact_job, job_identity, normalize_queries, safe_url,
    suggested_positions,
)
from search_sources import build_commands, run_searches, run_detail, PORTALS
from tracker_store import TrackerError, TrackerStore
from job_clouds import cloud_for_job

load_environment(Path(__file__).resolve().parent / ".env")

ROOT = Path(__file__).resolve().parent
BRAND_ASSETS = {
    "app-icon.svg": ROOT / "logo" / "seertify-app-icon.svg",
    "primary.svg": ROOT / "logo" / "seertify-primary.svg",
    "symbol.svg": ROOT / "logo" / "SVG" / "seertify-symbol.svg",
    "wordmark.svg": ROOT / "logo" / "SVG" / "seertify-wordmark.svg",
    "wordmark-white.svg": ROOT / "logo" / "SVG" / "seertify-wordmark-white.svg",
}
APP_STARTED_AT = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _build_identity():
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                  text=True, timeout=2, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True,
                                    text=True, timeout=2, check=True).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        revision, dirty = "unknown", None
    source_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    # Tie server code, templates and shipped UI assets to the same release.
    # Dependencies and user data must never enter this public fingerprint.
    sources = list(ROOT.glob("*.py")) + list((ROOT / "templates").glob("*.html"))
    sources.extend(BRAND_ASSETS.values())
    sources += [p for p in (ROOT / "static").rglob("*")
                if p.suffix in {".js", ".css"} and
                not {"node_modules", "vendor", "src"}.intersection(p.relative_to(ROOT).parts)]
    digest = hashlib.sha256()
    for path in sorted(sources):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes())
    runtime_hash = digest.hexdigest()[:20]
    return {"build_id": os.environ.get("APP_BUILD_ID") or f"{revision[:12]}-{runtime_hash}",
            "source_hash": source_hash, "runtime_hash": runtime_hash,
            "git_revision": revision, "working_tree_dirty_at_start": dirty, "started_at": APP_STARTED_AT}

BUILD_IDENTITY = _build_identity()
USER_SPACES = Path(os.environ.get("USER_SPACES", str(ROOT / "user_spaces")))
USER_SPACES.mkdir(parents=True, exist_ok=True)
SALARY_DATA = ROOT / "salary_data.json"
MARKET_DB = Path(os.environ.get("MARKET_DB", str(ROOT / ".runtime" / "market_corpus.sqlite3")))


_SHARED_MARKET_CORPUS = None
_WARM_THREAD = None
_WARM_ROLES = (
    "Data Scientist", "Backend Engineer", "Software Engineer", "Data Analyst",
    "Cloud Architect", "DevOps Engineer", "Product Manager", "Security Analyst",
)


def _warm_market_corpus_background() -> None:
    """تسخين فهرس السوق خارج مسار الطلب.

    كان التسخين يُنفَّذ داخل أول طلب، فيدفع المستخدم ثمن ثمانية أدوار متتالية
    (~٥٧ ثانية مقيسة). الآن يبدأ في خيط خلفي عند الإقلاع، فيجد أول طلب قرصًا دافئًا.
    """
    global _WARM_THREAD
    if _WARM_THREAD is not None:
        return
    if os.environ.get("SEERTIFY_WARM_INPROC") != "1":
        return

    def _run():
        try:
            corpus = _market_corpus(blocking=False)
            from career_engine import _fetch_market_demand
            for role in _WARM_ROLES:
                try:
                    _fetch_market_demand(role, market_corpus=corpus)
                except Exception:
                    continue
        except Exception:
            pass

    _WARM_THREAD = threading.Thread(target=_run, name="market-warm", daemon=True)
    _WARM_THREAD.start()


def _market_corpus(blocking: bool = True):
    global _SHARED_MARKET_CORPUS
    if _SHARED_MARKET_CORPUS is None:
        _SHARED_MARKET_CORPUS = MarketCorpus(MARKET_DB)
        if blocking:
            _warm_market_corpus_background()
    return _SHARED_MARKET_CORPUS


KEYCLOAK_URL = os.environ.get("KEYCLOAK_URL", "http://127.0.0.1:8080")
KEYCLOAK_REALM = os.environ.get("KEYCLOAK_REALM", "ai-job-search")
KEYCLOAK_CLIENT_ID = os.environ.get("KEYCLOAK_CLIENT_ID", "job-search-app")
KEYCLOAK_CLIENT_SECRET = os.environ.get("KEYCLOAK_CLIENT_SECRET", "")
KEYCLOAK_ISSUER_URL = os.environ.get(
    "KEYCLOAK_ISSUER_URL", f"{KEYCLOAK_URL.rstrip('/')}/realms/{KEYCLOAK_REALM}"
)
KEYCLOAK_ADMIN_USER = os.environ.get("KEYCLOAK_ADMIN_USER")
KEYCLOAK_ADMIN_PASS = os.environ.get("KEYCLOAK_ADMIN_PASS")
KEYCLOAK_SIGNUP_CLIENT_ID = os.environ.get("KEYCLOAK_SIGNUP_CLIENT_ID", "")
KEYCLOAK_SIGNUP_CLIENT_SECRET = os.environ.get("KEYCLOAK_SIGNUP_CLIENT_SECRET", "")

MAX_CV_BYTES = 5 * 1024 * 1024
AUTH_STATE_DIR = Path(os.environ.get("AUTH_STATE_DIR", str(ROOT / ".runtime" / "auth")))


def _private_auth_directory(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    return directory


def _application_secret():
    """Keep one random signing key across restarts when none is configured."""
    configured = os.environ.get("SECRET_KEY")
    if configured:
        return configured
    directory = _private_auth_directory(AUTH_STATE_DIR)
    lock_path = directory / "secret.lock"
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        secret_path = directory / "secret.key"
        if not secret_path.exists():
            descriptor = os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "w") as secret_file:
                secret_file.write(secrets.token_hex(32))
                secret_file.flush()
                os.fsync(secret_file.fileno())
        secret_path.chmod(0o600)
        return secret_path.read_text(encoding="ascii").strip()

app = Flask(__name__)

# Resend event webhook (Svix-signed). No-op until RESEND_WEBHOOK_SECRET is set.
from email_webhook import register_email_webhook  # noqa: E402

register_email_webhook(app)

@app.context_processor
def _release_asset_version():
    return {"asset_version": BUILD_IDENTITY["runtime_hash"]}

@app.get("/health/version")
def health_version():
    response = jsonify(BUILD_IDENTITY)
    response.headers["Cache-Control"] = "no-store"
    return response
app.secret_key = _application_secret()
app.config["MAX_CONTENT_LENGTH"] = MAX_CV_BYTES + 64 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() in {"1", "true", "yes"}
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=max(1, int(os.environ.get("AUTH_SESSION_DAYS", "30"))))
app.config["AUTH_REFRESH_EARLY_SECONDS"] = max(0, int(os.environ.get("AUTH_REFRESH_EARLY_SECONDS", "60")))

# Keycloak realm signing keys (cached). Every access token is verified against
# these, so the user id ("sub") that scopes a workspace cannot be forged.
_JWKS_CLIENT = PyJWKClient(
    f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/certs",
    cache_jwk_set=True,
    lifespan=3600,
)

# Keycloak user ids are UUIDs; anything else is rejected before it can be
# used as a directory name under user_spaces/.
_SAFE_USER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{43}$")


class _AuthSessionStore:
    """Private, persistent token storage shared by workers on this server.

    The browser receives an opaque random id only. A per-session flock covers
    read, refresh and write, including the provider call, so rotated refresh
    tokens cannot be consumed twice by concurrent tabs or worker processes.
    """

    def __init__(self, directory):
        self.directory = _private_auth_directory(Path(directory))
        self.database = self.directory / "sessions.sqlite3"
        descriptor = os.open(self.database, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(descriptor)
        self.database.chmod(0o600)
        with self.connection() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS auth_sessions "
                "(session_id TEXT PRIMARY KEY, data TEXT NOT NULL, expires_at REAL NOT NULL)"
            )

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.database, timeout=15)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @contextmanager
    def locked(self, session_id):
        if not _SAFE_SESSION_ID.fullmatch(str(session_id or "")):
            raise ValueError("Invalid authentication session")
        descriptor = os.open(self.directory / f"{session_id}.lock", os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(descriptor, "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def load(self, session_id):
        with self.connection() as connection:
            row = connection.execute(
                "SELECT data FROM auth_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, session_id, credentials):
        with self.connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO auth_sessions VALUES (?, ?, ?)",
                (session_id, json.dumps(credentials), credentials["session_expires_at"]),
            )

    def delete(self, session_id):
        with self.connection() as connection:
            connection.execute("DELETE FROM auth_sessions WHERE session_id = ?", (session_id,))

    def remove_expired(self):
        with self.connection() as connection:
            connection.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (time.time(),))


_AUTH_STORE = _AuthSessionStore(AUTH_STATE_DIR)

TRACKER_COLUMNS = [
    "date", "company", "sector", "role", "role_type", "channel",
    "status", "contact_person", "fit_rating", "notes",
    "cv_file", "cover_letter_file", "source", "deadline",
    "job_id", "drafted_at", "submitted_at", "follow_up_at"
]

# --- Keycloak Admin API Helper ---
def get_keycloak_admin_token():
    if not KEYCLOAK_ADMIN_USER or not KEYCLOAK_ADMIN_PASS:
        logger.error("Set KEYCLOAK_ADMIN_USER and KEYCLOAK_ADMIN_PASS in the environment or local .env.")
        return None
    try:
        res = requests.post(
            f"{KEYCLOAK_URL}/realms/master/protocol/openid-connect/token",
            data={
                "client_id": "admin-cli",
                "grant_type": "password",
                "username": KEYCLOAK_ADMIN_USER,
                "password": KEYCLOAK_ADMIN_PASS
            },
            timeout=10
        )
        if res.status_code == 200:
            return res.json().get("access_token")
    except Exception as e:
        print(f"Error fetching admin token: {e}", file=sys.stderr)
    return None


# --- User Workspace Management (Multi-Tenant Isolation) ---
def get_user_workspace(user_id, user_email="user@example.com", user_name="User"):
    """
    Returns (user_dir, tracker_csv_path, profile_json_path) strictly scoped
    to the given user_id. Creates isolated files if they do not exist yet.
    """
    if not _SAFE_USER_ID.match(str(user_id or "")):
        raise ValueError("Invalid user id")
    user_dir = USER_SPACES / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    tracker_csv = user_dir / "job_search_tracker.csv"
    profile_json = user_dir / "profile.json"

    TrackerStore(tracker_csv, TRACKER_COLUMNS).initialize()

    if not profile_json.is_file():
        default_profile = {
            "name": user_name,
            "title": "",
            "email": user_email,
            "phone": "",
            "location": "Remote / Worldwide",
            "summary": "",
            "skills": [],
            "experience_years": 0,
            "education": ""
        }
        with open(profile_json, "w", encoding="utf-8") as f:
            json.dump(default_profile, f, indent=2, ensure_ascii=False)

    return user_dir, tracker_csv, profile_json


# --- Auth Middleware / Decorators ---
AUTHORIZED_AI_ADMIN = "abdulrahman4khaled@gmail.com"


def decode_keycloak_token(token):
    """
    Verify a Keycloak access token (RS256 signature against the realm's JWKS,
    expiry, and that it was issued to this app's client) and return its claims.
    Raises jwt.PyJWTError on any failure.
    """
    signing_key = _JWKS_CLIENT.get_signing_key_from_jwt(token)
    payload = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        issuer=KEYCLOAK_ISSUER_URL,
        options={"verify_aud": False, "require": ["exp", "sub", "iss", "azp"]},
        leeway=30,
    )
    if payload.get("azp") != KEYCLOAK_CLIENT_ID:
        raise jwt.InvalidTokenError("Token was issued to a different client")
    return payload


def _user_from_payload(payload):
    roles = payload.get("realm_access", {}).get("roles", [])
    is_admin = "admin" in roles
    return {
        "id": payload.get("sub"),
        "email": payload.get("email") or payload.get("preferred_username"),
        "name": payload.get("name") or payload.get("given_name") or payload.get("preferred_username"),
        "roles": roles,
        "is_admin": is_admin,
        "is_owner": is_admin and str(payload.get("email") or payload.get("preferred_username") or "").strip().casefold() == os.environ.get("PLATFORM_OWNER_EMAIL", AUTHORIZED_AI_ADMIN).strip().casefold(),
    }


def get_current_user():
    # Browser cookies refer to server-side credentials and remain usable after
    # a previously returned bearer token expires. API clients may still send
    # a independently verified bearer token without a browser session.
    if session.get("auth_session_id"):
        credentials = _session_credentials()
        if credentials:
            return credentials["user"]
        return None

    # Old client-side token cookies are intentionally discarded on upgrade.
    # Refresh tokens must never remain in Flask's readable signed-cookie data.
    if "token" in session or "refresh_token" in session:
        session.clear()
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None

    try:
        payload = decode_keycloak_token(auth_header.split(" ", 1)[1].strip())
    except jwt.ExpiredSignatureError:
        g.auth_error = "TOKEN_EXPIRED"
        return None
    except jwt.PyJWKClientError:
        g.auth_error = "AUTH_UNAVAILABLE"
        return None
    except Exception:
        g.auth_error = "INVALID_TOKEN"
        return None

    user = _user_from_payload(payload)
    if not _SAFE_USER_ID.match(str(user["id"] or "")):
        g.auth_error = "INVALID_TOKEN"
        return None
    return user


def _unauthorized():
    code = getattr(g, "auth_error", None) or "UNAUTHORIZED"
    if code == "AUTH_UNAVAILABLE":
        return jsonify({"error": "Authentication service is temporarily unavailable. Please retry.", "code": code}), 503
    if (request.method in {"GET", "HEAD"} and not request.path.startswith("/api/")
            and (request.path == "/app" or request.path.startswith("/app/")
                 or any(mime == "text/html" and quality > 0 for mime, quality in request.accept_mimetypes))):
        target = request.full_path if request.query_string else request.path
        return redirect(url_for("index", app="1", next=target))
    return jsonify({"error": "Unauthorized. Please log in.", "code": code}), 401


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        observe_user(user)
        if not user:
            return _unauthorized()
        return f(*args, user=user, **kwargs)
    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        observe_user(user)
        if not user:
            return _unauthorized()
        if not user.get("is_admin"):
            return jsonify({"error": "Forbidden. Admin privileges required.", "code": "FORBIDDEN"}), 403
        return f(*args, user=user, **kwargs)
    return decorated_function


# --- Keycloak Authentication Endpoints ---
def _keycloak_token_request(form):
    token_url = f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/token"
    data = {"client_id": KEYCLOAK_CLIENT_ID, **form}
    if KEYCLOAK_CLIENT_SECRET:
        data["client_secret"] = KEYCLOAK_CLIENT_SECRET
    return requests.post(token_url, data=data, timeout=10)


def _verified_credentials(token_data, previous=None):
    access_token = token_data.get("access_token")
    payload = decode_keycloak_token(access_token)
    user_info = _user_from_payload(payload)
    if not _SAFE_USER_ID.fullmatch(str(user_info["id"] or "")):
        raise jwt.InvalidTokenError("Invalid token subject")
    if previous and previous["user"]["id"] != user_info["id"]:
        raise jwt.InvalidTokenError("Refresh changed token subject")
    now = time.time()
    refresh_expires_at = (previous or {}).get("refresh_expires_at")
    if token_data.get("refresh_expires_in") is not None:
        lifetime = float(token_data["refresh_expires_in"])
        refresh_expires_at = now + lifetime if lifetime > 0 else None
    return {
        "access_token": access_token,
        "refresh_token": token_data.get("refresh_token") or (previous or {}).get("refresh_token"),
        "expires_at": float(payload["exp"]),
        "refresh_expires_at": refresh_expires_at,
        "session_expires_at": (previous or {}).get("session_expires_at") or now + app.permanent_session_lifetime.total_seconds(),
        "last_refresh_at": now,
        "user": user_info,
    }


def _discard_session(session_id, code="SESSION_EXPIRED"):
    # Callers hold the session's lock while discarding server-side credentials.
    _AUTH_STORE.delete(session_id)
    session.clear()
    g.auth_error = code


def _session_credentials(force_refresh=False):
    session_id = session.get("auth_session_id")
    if not _SAFE_SESSION_ID.fullmatch(str(session_id or "")):
        session.clear()
        g.auth_error = "NO_SESSION"
        return None
    with _AUTH_STORE.locked(session_id):
        credentials = _AUTH_STORE.load(session_id)
        # A missing or malformed record is treated as no session at all. Raw key
        # lookups here would otherwise surface as an unhandled 500 on a corrupt row.
        if not credentials:
            _discard_session(session_id)
            return None
        try:
            stored_session_expiry = float(credentials["session_expires_at"])
        except (KeyError, TypeError, ValueError):
            _discard_session(session_id, "INVALID_SESSION_RECORD")
            return None
        if stored_session_expiry <= time.time():
            _discard_session(session_id)
            return None
        # Preserve a provider's rotated refresh token if a temporary JWKS
        # failure prevented verifying its accompanying access token.
        if credentials.get("pending_token_data"):
            try:
                credentials = _verified_credentials(credentials["pending_token_data"], previous=credentials)
                _AUTH_STORE.save(session_id, credentials)
            except jwt.PyJWKClientError:
                g.auth_error = "AUTH_UNAVAILABLE"
                return None
            except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
                _discard_session(session_id, "INVALID_TOKEN")
                return None
        # Every field read below must tolerate a partially written record: a raw
        # lookup would raise KeyError and surface as an unhandled 500.
        try:
            access_token = credentials["access_token"]
            stored_user_id = credentials["user"]["id"]
            expires_at = float(credentials["expires_at"])
        except (KeyError, TypeError, ValueError):
            _discard_session(session_id, "INVALID_SESSION_RECORD")
            return None

        token_valid = False
        try:
            payload = decode_keycloak_token(access_token)
            user = _user_from_payload(payload)
            if user["id"] != stored_user_id:
                raise jwt.InvalidTokenError("Session subject changed")
            credentials["user"] = user
            token_valid = expires_at > time.time()
        except jwt.ExpiredSignatureError:
            pass
        except jwt.PyJWKClientError:
            g.auth_error = "AUTH_UNAVAILABLE"
            return None
        except jwt.PyJWTError:
            _discard_session(session_id, "INVALID_TOKEN")
            return None

        now = time.time()
        # A second worker rereads the rotated token after acquiring this lock.
        # Requests arriving within five seconds share that fresh result.
        last_refresh_at = credentials.get("last_refresh_at")
        recently_refreshed = bool(isinstance(last_refresh_at, (int, float)) and (now - last_refresh_at) < 5)
        needs_refresh = force_refresh or expires_at <= now + app.config["AUTH_REFRESH_EARLY_SECONDS"]
        if token_valid and (not needs_refresh or recently_refreshed):
            g.auth_credentials = credentials
            return credentials

        refresh_expiry = credentials.get("refresh_expires_at")
        if not credentials.get("refresh_token") or (refresh_expiry and refresh_expiry <= now):
            if token_valid:
                g.auth_credentials = credentials
                return credentials
            _discard_session(session_id)
            return None

        try:
            res = _keycloak_token_request({
                "grant_type": "refresh_token", "refresh_token": credentials["refresh_token"]
            })
            if res.status_code in (400, 401, 403):
                _discard_session(session_id)
                return None
            if res.status_code != 200:
                raise requests.RequestException("Authentication provider unavailable")
            token_data = res.json()
        except (requests.RequestException, ValueError):
            # A temporary provider outage does not destroy a recoverable
            # refresh session; still-valid access tokens remain usable.
            if token_valid:
                g.auth_credentials = credentials
                return credentials
            g.auth_error = "AUTH_UNAVAILABLE"
            return None

        try:
            refreshed = _verified_credentials(token_data, previous=credentials)
        except jwt.PyJWKClientError:
            credentials["pending_token_data"] = token_data
            _AUTH_STORE.save(session_id, credentials)
            g.auth_error = "AUTH_UNAVAILABLE"
            return None
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            _discard_session(session_id, "INVALID_TOKEN")
            return None
        _AUTH_STORE.save(session_id, refreshed)
        g.auth_credentials = refreshed
        return refreshed


def _revoke_browser_session(notify_provider=False):
    session_id = session.get("auth_session_id")
    if _SAFE_SESSION_ID.fullmatch(str(session_id or "")):
        with _AUTH_STORE.locked(session_id):
            credentials = _AUTH_STORE.load(session_id)
            _AUTH_STORE.delete(session_id)
            if notify_provider and credentials and credentials.get("refresh_token"):
                data = {"client_id": KEYCLOAK_CLIENT_ID, "refresh_token": credentials["refresh_token"]}
                if KEYCLOAK_CLIENT_SECRET:
                    data["client_secret"] = KEYCLOAK_CLIENT_SECRET
                try:
                    requests.post(
                        f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/logout",
                        data=data, timeout=5,
                    )
                except requests.RequestException:
                    pass
    session.clear()


def _start_session(token_data):
    """Verify a fresh token and put credentials behind an opaque cookie id."""
    credentials = _verified_credentials(token_data)
    user_info = credentials["user"]
    # Ensure user workspace exists
    get_user_workspace(user_info["id"], user_info["email"], user_info["name"])
    _revoke_browser_session()
    session_id = secrets.token_urlsafe(32)
    _AUTH_STORE.remove_expired()
    _AUTH_STORE.save(session_id, credentials)
    session["auth_session_id"] = session_id
    session.permanent = True
    g.auth_credentials = credentials
    return credentials["access_token"], user_info


def _auth_expiry_metadata():
    credentials = getattr(g, "auth_credentials", None) or {}
    return {key: credentials.get(key) for key in ("expires_at", "session_expires_at")}


@app.after_request
def _apply_performance_and_security_headers(response):
    if request.path.startswith("/api/auth/") or request.path == "/api/signup":
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    elif request.endpoint in {"brand_asset", "favicon"}:
        response.headers["Cache-Control"] = "no-cache" if response.status_code < 400 else "no-store"
    elif request.path.startswith("/static/"):
        query = request.query_string.decode("utf-8", errors="ignore")
        if "v=" in query or request.path.endswith((".woff2", ".woff", ".ttf", ".svg", ".png", ".jpg", ".ico")):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400"
    elif request.path == "/health/version":
        response.headers["Cache-Control"] = "no-store"
    elif not request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"

    accept_encoding = request.headers.get("Accept-Encoding", "")
    if "gzip" in accept_encoding.lower() and 200 <= response.status_code < 300:
        content_type = response.headers.get("Content-Type", "").lower()
        compressible = (
            "text/html",
            "text/css",
            "text/javascript",
            "application/javascript",
            "application/json",
            "image/svg+xml",
            "text/plain",
            "text/xml",
        )
        if any(content_type.startswith(ct) for ct in compressible) and "Content-Encoding" not in response.headers:
            if response.direct_passthrough:
                response.direct_passthrough = False
            data = response.get_data()
            if len(data) > 500:
                compressed = gzip.compress(data, compresslevel=6)
                response.set_data(compressed)
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Content-Length"] = len(compressed)
                response.headers["Vary"] = "Accept-Encoding"
    return response


from signup_routes import register_signup

register_signup(app, keycloak_url=KEYCLOAK_URL, realm=KEYCLOAK_REALM,
                client_id=KEYCLOAK_SIGNUP_CLIENT_ID, client_secret=KEYCLOAK_SIGNUP_CLIENT_SECRET)


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.json or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Email and password are required"}), 400
    username = data.get("username") or data.get("email") or ""
    password = data.get("password", "")

    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        return jsonify({"error": "Email and password are required"}), 400
    username = username.strip().lower()

    try:
        res = _keycloak_token_request({
            "grant_type": "password",
            "username": username,
            "password": password
        })
        if res.status_code >= 500 or res.status_code == 429:
            return jsonify({"error": "Authentication service is temporarily unavailable.", "code": "AUTH_UNAVAILABLE"}), 503
        if res.status_code != 200:
            err_msg = "Invalid email or password"
            try:
                err_data = res.json()
                if "error_description" in err_data:
                    err_msg = err_data["error_description"]
            except Exception:
                pass
            return jsonify({"error": err_msg}), 401

        access_token, user_info = _start_session(res.json())
        return jsonify({
            "success": True,
            "token": access_token,
            "user": user_info,
            **_auth_expiry_metadata(),
        })
    except (requests.RequestException, jwt.PyJWKClientError):
        return jsonify({"error": "Authentication service is temporarily unavailable.", "code": "AUTH_UNAVAILABLE"}), 503
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        return jsonify({"error": "Authentication provider returned an invalid token.", "code": "INVALID_TOKEN"}), 502


@app.route("/api/auth/refresh", methods=["POST"])
def auth_refresh():
    credentials = _session_credentials(force_refresh=True)
    if not credentials:
        return _unauthorized()
    return jsonify({"success": True, "token": credentials["access_token"], "user": credentials["user"], **_auth_expiry_metadata()})


@app.route("/api/auth/me")
def auth_me():
    user = get_current_user()
    if not user:
        response, status = _unauthorized()
        body = response.get_json()
        body["authenticated"] = False
        return jsonify(body), status
    return jsonify({
        "authenticated": True,
        "user": user,
        **_auth_expiry_metadata(),
    })


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    # Delete local credentials even when Keycloak cannot be reached.
    _revoke_browser_session(notify_provider=True)
    return jsonify({"success": True})


# --- Admin AI Provider Management (Restricted to Abdulrahman4Khaled@gmail.com) ---
AI_PROVIDER_STATE_FILE = ROOT / ".runtime" / "ai_provider.json"


def get_active_ai_provider():
    env_provider = os.environ.get("AI_PROVIDER", "").strip().lower()
    if env_provider in ("gemini", "openrouter"):
        return env_provider
    try:
        if AI_PROVIDER_STATE_FILE.is_file():
            data = json.loads(AI_PROVIDER_STATE_FILE.read_text(encoding="utf-8"))
            provider = data.get("provider", "").strip().lower()
            if provider in ("gemini", "openrouter"):
                return provider
    except Exception:
        pass
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return "gemini"
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return "openrouter"
    return "gemini"


def set_active_ai_provider(provider):
    if provider not in ("gemini", "openrouter"):
        raise ValueError("Invalid provider")
    AI_PROVIDER_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    AI_PROVIDER_STATE_FILE.write_text(json.dumps({"provider": provider, "updated_at": time.time()}), encoding="utf-8")


@app.route("/api/admin/ai/costs", methods=["GET"])
@admin_required
def admin_ai_costs(user):
    """تكلفة الذكاء الاصطناعي: الإجمالي، لكل ميزة، لكل مستخدم، ونسبة الكاش.

    أرقام فقط — لا نصوص سير ولا مطالبات ولا أسرار. كل رقم مقيس من سجل الاستخدام.
    """
    import datetime as _dt
    import ai_ledger
    now = _dt.datetime.now(_dt.timezone.utc)
    db_path = os.environ.get("AI_LEDGER_DB") or str(ROOT / ".runtime" / "ai-ledger.sqlite3")
    try:
        data = ai_ledger.summary(
            db_path,
            month=now.strftime("%Y-%m"),
            day=now.strftime("%Y-%m-%d"),
            limit_usd=float(os.environ.get("AI_GLOBAL_DAILY_USD_LIMIT", "0.10")),
            month_limit_usd=float(os.environ.get("AI_GLOBAL_MONTHLY_USD_LIMIT", "3.00")),
        )
    except Exception:
        data = {"available": False}
    data["measured_vs_estimated"] = "measured (provider-reported usage when available; reserved amount otherwise)"
    return jsonify(data)


@app.route("/admin/ai-costs", methods=["GET"])
@admin_required
def admin_ai_costs_page(user):
    """لوحة تكلفة الذكاء الاصطناعي — صفحة مستقلة، محمية بدور الإدارة."""
    import datetime as _dt
    import ai_ledger
    now = _dt.datetime.now(_dt.timezone.utc)
    data = ai_ledger.summary(
        os.environ.get("AI_LEDGER_DB") or str(ROOT / ".runtime" / "ai-ledger.sqlite3"),
        month=now.strftime("%Y-%m"), day=now.strftime("%Y-%m-%d"),
        limit_usd=float(os.environ.get("AI_GLOBAL_DAILY_USD_LIMIT", "0.10")),
        month_limit_usd=float(os.environ.get("AI_GLOBAL_MONTHLY_USD_LIMIT", "3.00")),
    )
    rows = "".join(
        f"<tr><td>{t['task']}</td><td>{t['calls']}</td><td>{t['cached']}</td>"
        f"<td>{t['failed']}</td><td>{t['refused']}</td><td>${t['usd']:.4f}</td></tr>"
        for t in data.get("by_task", [])) or "<tr><td colspan='6'>لا استخدام مسجّل بعد</td></tr>"
    html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>تكلفة الذكاء الاصطناعي</title>
<style>
body{{font-family:Tajawal,system-ui,sans-serif;background:#F5F0E4;color:#13100E;margin:0;padding:32px}}
h1{{font-size:26px;margin:0 0 6px}} .sub{{color:#6B665F;margin:0 0 24px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-bottom:26px}}
.card{{background:#FFFDF7;border:2px solid #13100E;border-radius:14px;padding:16px 18px;box-shadow:5px 5px 0 #C9FF4E}}
.card b{{display:block;font-size:24px;margin-top:6px}} .card span{{font-size:12px;color:#6B665F}}
table{{width:100%;border-collapse:collapse;background:#FFFDF7;border:2px solid #13100E;border-radius:14px;overflow:hidden}}
th,td{{padding:10px 12px;border-bottom:1px solid #E4DCCB;text-align:right;font-size:13px}}
th{{background:#13100E;color:#FFFDF7}}
</style></head><body>
<h1>تكلفة الذكاء الاصطناعي</h1>
<p class="sub">أرقام مقيسة من سجل الاستخدام — لا نصوص سير ولا مطالبات. آخر تحديث: {data.get("generated_at","")}</p>
<div class="grid">
<div class="card"><span>إنفاق الشهر</span><b>${data.get("spent_month_usd",0):.4f}</b><span>من ${data.get("month_limit_usd",3):.2f}</span></div>
<div class="card"><span>المتبقي هذا الشهر</span><b>${data.get("remaining_month_usd",0):.4f}</b></div>
<div class="card"><span>إنفاق اليوم</span><b>${data.get("spent_today_usd",0):.4f}</b><span>الحد ${data.get("day_limit_usd",0.1):.2f}</span></div>
<div class="card"><span>نسبة الكاش</span><b>{data.get("cache_hit_ratio",0)*100:.0f}%</b><span>{data.get("cache_hits",0)} من {data.get("calls_month",0)}</span></div>
<div class="card"><span>تكلفة المستخدم النشط</span><b>${data.get("cost_per_active_user_usd",0):.4f}</b><span>{data.get("active_users_month",0)} مستخدماً</span></div>
<div class="card"><span>رفض لنقص الرصيد</span><b>{data.get("refused_budget",0)}</b></div>
</div>
<table><thead><tr><th>الميزة</th><th>نداءات</th><th>كاش</th><th>فشل</th><th>مرفوض</th><th>التكلفة</th></tr></thead>
<tbody>{rows}</tbody></table>
</body></html>"""
    return Response(html, mimetype="text/html")


@app.route("/api/admin/ai/provider", methods=["GET"])
@admin_required
def admin_get_ai_provider(user):
    user_email = (user.get("email") or "").strip().lower()
    is_authorized = (user_email == AUTHORIZED_AI_ADMIN)
    active_provider = get_active_ai_provider()
    has_gemini = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    has_openrouter = bool(os.environ.get("OPENROUTER_API_KEY", "").strip())
    gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    openrouter_model = os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash")
    return jsonify({
        "provider": active_provider,
        "is_authorized_ai_admin": is_authorized,
        "authorized_admin_email": AUTHORIZED_AI_ADMIN,
        "providers": {
            "gemini": {"configured": has_gemini, "model": gemini_model, "label": "Google Gemini (gemini-3.8-flash)"},
            "openrouter": {"configured": has_openrouter, "model": openrouter_model, "label": "OpenRouter (DeepSeek Flash)"}
        }
    })


@app.route("/api/admin/ai/provider", methods=["POST"])
@admin_required
def admin_set_ai_provider(user):
    user_email = (user.get("email") or "").strip().lower()
    if user_email != AUTHORIZED_AI_ADMIN:
        return jsonify({
            "error": "عذراً، تغيير مزود الـ API متاح حصرياً لحساب المشرف: " + AUTHORIZED_AI_ADMIN,
            "code": "UNAUTHORIZED_ADMIN"
        }), 403

    payload = request.get_json(silent=True) or {}
    provider = payload.get("provider", "").strip().lower()
    if provider not in ("gemini", "openrouter"):
        return jsonify({"error": "المزود غير صالح. الخيارات المتاحة: gemini أو openrouter"}), 400

    set_active_ai_provider(provider)
    logger.info("Admin %s switched active AI provider to %s", user_email, provider)
    return jsonify({
        "success": True,
        "provider": provider,
        "message": f"تم التبديل بنجاح إلى مزود الذكاء الاصطناعي: {provider}"
    })


# --- Admin User Management Endpoints (Keycloak Admin REST API) ---
@app.route("/api/admin/users", methods=["GET"])
@admin_required
def admin_list_users(user):
    admin_token = get_keycloak_admin_token()
    if not admin_token:
        return jsonify({"error": "Failed to obtain Keycloak admin token"}), 500


    try:
        res = requests.get(
            f"{KEYCLOAK_URL}/admin/realms/{KEYCLOAK_REALM}/users",
            headers={"Authorization": f"Bearer {admin_token}"},
            timeout=10
        )
        if res.status_code != 200:
            return jsonify({"error": "Failed to list users from Keycloak"}), 500

        users_list = []
        for u in res.json():
            users_list.append({
                "id": u.get("id"),
                "username": u.get("username"),
                "email": u.get("email"),
                "firstName": u.get("firstName") or "",
                "lastName": u.get("lastName") or "",
                "enabled": u.get("enabled", True),
                "createdTimestamp": u.get("createdTimestamp")
            })
        return jsonify({"users": users_list})
    except Exception:
        logger.exception("admin: failed to list users")
        return jsonify({"error": INTERNAL_ERROR}), 500


@app.route("/api/admin/users", methods=["POST"])
@admin_required
def admin_create_user(user):
    data = request.json or {}
    email = (data.get("email") or "").strip().lower()
    first_name = (data.get("firstName") or "").strip()
    last_name = (data.get("lastName") or "").strip()
    password = data.get("password", "").strip()

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    admin_token = get_keycloak_admin_token()
    if not admin_token:
        return jsonify({"error": "Failed to obtain Keycloak admin token"}), 500

    new_user_payload = {
        "username": email,
        "email": email,
        "firstName": first_name or email.split("@")[0],
        "lastName": last_name or "",
        "enabled": True,
        "emailVerified": True,
        "credentials": [
            {
                "type": "password",
                "value": password,
                "temporary": False
            }
        ]
    }

    try:
        headers = {"Authorization": f"Bearer {admin_token}", "Content-Type": "application/json"}
        res = requests.post(
            f"{KEYCLOAK_URL}/admin/realms/{KEYCLOAK_REALM}/users",
            json=new_user_payload,
            headers=headers,
            timeout=10
        )
        if res.status_code not in (201, 204):
            err_msg = res.text
            try:
                err_msg = res.json().get("errorMessage", res.text)
            except Exception:
                pass
            return jsonify({"error": f"Keycloak error: {err_msg}"}), 400

        # Retrieve newly created user to return and initialize workspace
        search_res = requests.get(
            f"{KEYCLOAK_URL}/admin/realms/{KEYCLOAK_REALM}/users?username={email}",
            headers=headers,
            timeout=10
        )
        created_user = {}
        if search_res.status_code == 200 and search_res.json():
            created_user = search_res.json()[0]
            get_user_workspace(created_user["id"], email, f"{first_name} {last_name}".strip())

        return jsonify({"success": True, "user": created_user})
    except Exception:
        logger.exception("admin: failed to create user")
        return jsonify({"error": INTERNAL_ERROR}), 500


@app.route("/api/admin/users/<user_id>", methods=["DELETE"])
@admin_required
def admin_delete_user(user_id, user):
    if not _SAFE_USER_ID.match(user_id or ""):
        return jsonify({"error": "Invalid user id"}), 400
    if user_id == user["id"]:
        return jsonify({"error": "You cannot delete your own account"}), 400

    admin_token = get_keycloak_admin_token()
    if not admin_token:
        return jsonify({"error": "Failed to obtain Keycloak admin token"}), 500

    try:
        res = requests.delete(
            f"{KEYCLOAK_URL}/admin/realms/{KEYCLOAK_REALM}/users/{user_id}",
            headers={"Authorization": f"Bearer {admin_token}"},
            timeout=10
        )
        if res.status_code not in (200, 204):
            return jsonify({"error": "Failed to delete user in Keycloak"}), 400

        # Delete user workspace directory
        user_space = USER_SPACES / str(user_id)
        if user_space.is_dir():
            shutil.rmtree(user_space, ignore_errors=True)

        return jsonify({"success": True})
    except Exception:
        logger.exception("admin: failed to delete user %s", user_id)
        return jsonify({"error": INTERNAL_ERROR}), 500


# --- Per-user JSON helpers ---
PROFILE_EDITABLE_FIELDS = {
    "name", "title", "phone", "location", "summary", "skills",
    "experience_years", "education", "languages", "seniority",
    "target_roles", "desired_locations", "work_authorization", "deal_breakers",
    "experience", "projects", "achievements", "certifications",
    "completed_milestone_skills", "experience_entries",
    "structured_certifications", "structured_projects",
    "minimum_salary",
}


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as error:
        degraded("/api/profile", error, code="PROFILE_READ_FAILED")
        raise OSError("The saved profile could not be read") from error


def _write_json(path, data):
    """Atomic write so a crash mid-save never leaves a half-written file."""
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=Path(path).parent, prefix=".save-", suffix=".tmp", delete=False, encoding="utf-8") as output:
            temp_path = Path(output.name)
            json.dump(data, output, indent=2, ensure_ascii=False, allow_nan=False)
        os.replace(temp_path, path)
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)


def load_profile(user):
    _, _, profile_json = get_user_workspace(user["id"], user["email"], user["name"])
    profile = _read_json(profile_json, {}) or {}
    if not isinstance(profile, dict):
        profile = {}
    skills = profile.get("skills", [])
    if isinstance(skills, str):
        skills = skills.split(",")
    profile["skills"] = [skill.strip().lower()[:80] for skill in skills[:60] if isinstance(skill, str) and skill.strip()] if isinstance(skills, list) else []
    for key in ("name", "title", "location", "summary", "education"):
        if key in profile and not isinstance(profile[key], str):
            profile[key] = ""
    if not isinstance(profile.get("languages", []), list):
        profile["languages"] = []
    return profile


def save_profile(user, profile):
    _, _, profile_json = get_user_workspace(user["id"], user["email"], user["name"])
    profile["email"] = user["email"]
    _write_json(profile_json, profile)
    return profile


def get_user_cv_dir(user, create=True):
    """The CV folder of *this* user only: user_spaces/<user_id>/cv/."""
    user_dir, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
    cv_dir = user_dir / "cv"
    if create:
        cv_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        cv_dir.chmod(0o700)
    return cv_dir


def _cv_library(user):
    return CVLibrary(get_user_cv_dir(user))


def _candidate_cv(user, cv_id=None):
    return _cv_library(user).get(cv_id)


def load_cv_data(user, cv_id=None):
    """Backwards-compatible parsed metadata for the selected original CV."""
    return _candidate_cv(user, cv_id)


def apply_cv_to_profile(profile, parsed):
    """Replace CV-specific facts; missing facts must not come from another CV."""
    profile = dict(profile or {})
    for key in CV_MATCHING_FIELDS:
        if key == "experience_years":
            profile[key] = parsed.get(key)
        elif key in CV_LIST_FIELDS:
            profile[key] = list(parsed.get(key) or [])[:40]
        else:
            profile[key] = parsed.get(key) or ""
    if parsed.get("location"):
        if not profile.get("location") or profile.get("location") in ("Remote / Worldwide", "Remote", "Worldwide"):
            profile["location"] = parsed["location"]
    if parsed.get("phone") and not profile.get("phone"):
        profile["phone"] = parsed["phone"]
    if parsed.get("name") and not profile.get("name"):
        profile["name"] = parsed["name"]

    # ── الكيانات المهيكلة لمنظومة الذكاء المهني (CI-103 & REM-113) ──
    profile["experience_entries"] = list(parsed.get("experience_entries") or [])
    profile["structured_projects"] = list(parsed.get("projects") or [])
    profile["structured_certifications"] = list(parsed.get("certifications") or [])
    cert_names = [
        c["name"] if isinstance(c, dict) and c.get("name") else str(c)
        for c in (parsed.get("certifications") or [])
        if c
    ]
    profile["certifications"] = cert_names
    profile["skill_counts"] = dict(parsed.get("skill_counts") or {})
    profile["extraction_quality"] = parsed.get("extraction_quality") or {}
    profile["ai_enrichment"] = parsed.get("ai") or {}

    profile["profile_source"] = "cv"
    profile["cv_updated_at"] = datetime.now().isoformat(timespec="seconds")
    profile["career_graph"] = build_career_graph(profile, parsed)
    return profile



@app.errorhandler(CVLibraryError)
def handle_cv_library_error(error):
    return jsonify({"error": str(error), "code": error.code}), error.status


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(_e):
    return jsonify({"error": f"File too large. Maximum size is {MAX_CV_BYTES // (1024 * 1024)} MB.", "code": "PAYLOAD_TOO_LARGE", "max_file_bytes": MAX_CV_BYTES}), 413


# --- Isolated Profile Endpoints ---
@app.route("/api/profile", methods=["GET", "POST"])
@login_required
def api_profile(user):
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"error": "Profile must be an object"}), 400
        try:
            if "minimum_salary" in data:
                data["minimum_salary"] = normalize_salary(data["minimum_salary"])
            if "experience_years" in data:
                if isinstance(data["experience_years"], bool):
                    raise ValueError("Experience must be a number")
                years = float(data["experience_years"] or 0)
                if not 0 <= years <= 80:
                    raise ValueError("Experience must be between 0 and 80 years")
                data["experience_years"] = years if data["experience_years"] is not None else None
            if "target_roles" in data:
                data["target_roles"] = normalize_queries(data["target_roles"])
            for key in ("desired_locations", "languages", "deal_breakers", "certifications"):
                if key in data:
                    values = data[key]
                    if isinstance(values, str):
                        values = [v.strip() for v in re.split(r"[,،;\n]", values) if v.strip()]
                    if not isinstance(values, list) or len(values) > 20:
                        raise ValueError(f"{key} must be a list of up to 20 items")
                    data[key] = [str(v)[:200] for v in values]
            for key in ("name", "title", "phone", "location", "summary", "education", "seniority", "experience", "projects", "achievements"):
                if key in data and not isinstance(data[key], str):
                    raise ValueError(f"{key} must be text")
                if key in data and len(data[key]) > (6000 if key in ("summary", "education", "experience", "projects", "achievements") else 240):
                    raise ValueError(f"{key} is too long")
            if "skills" in data:
                values = data["skills"]
                if isinstance(values, str):
                    values = [s.strip() for s in re.split(r"[,،;\n]", values) if s.strip()]
                if not isinstance(values, list) or len(values) > 60 or any(not isinstance(s, str) or len(s) > 80 for s in values):
                    raise ValueError("Skills must be a list of up to 60 names")
                data["skills"] = values
            if "work_authorization" in data and not isinstance(data["work_authorization"], (str, dict)):
                raise ValueError("Work authorization must be text or an object")
        except (ValueError, TypeError) as exc:
            app.logger.warning("api_profile validation error: %s", exc)
            return jsonify({"error": f"Invalid profile fields: {exc}"}), 400
        if isinstance(data.get("skills"), str):
            data["skills"] = data["skills"].split(",")
        if isinstance(data.get("skills"), list):
            data["skills"] = [str(s).strip().lower() for s in data["skills"] if str(s).strip()]
        profile = load_profile(user)
        edited_fields = set(profile.get("user_edited_fields") or [])
        for k, v in data.items():
            if k in PROFILE_EDITABLE_FIELDS:
                profile[k] = v
                edited_fields.add(k)
        profile["user_edited_fields"] = sorted(list(edited_fields))
        profile["profile_source"] = "manual_edit"
        if "certifications" in data:
            profile["structured_certifications"] = [{"name": c} for c in (profile.get("certifications") or [])]
        from career_engine import build_career_graph
        profile["career_graph"] = build_career_graph(profile)
        save_profile(user, profile)
        library = _cv_library(user)
        listing = library.listing()
        active_id = listing.get("active_cv_id") if isinstance(listing, dict) else None
        active_cv = library.get(active_id) if active_id else None
        if active_cv:
            changes = {k: profile[k] for k in data if k in CV_FACT_FIELDS}
            if "certifications" in data:
                changes["structured_certifications"] = profile["structured_certifications"]
            library.save_profile(active_cv["id"], changes)
        return jsonify({"success": True, "profile": profile})

    return jsonify(load_profile(user))


# --- Isolated CV Endpoints (upload / status / delete) ---
_CV_MAGIC = {".pdf": b"%PDF", ".docx": b"PK"}


def _active_cv_assessment(store, cv):
    if not cv:
        return None
    summaries = [store.setting("cv_assessment")]
    if store.setting("onboarding_done", False):
        summaries.append(store.setting("onboarding_assessment"))
    return next((summary for summary in summaries if summary and
                 summary["cv_id"] == cv["id"] and summary["revision"] == cv["revision"]), None)


@app.route("/api/cv", methods=["GET"])
@login_required
def api_cv_get(user):
    library = _cv_library(user)
    status = library.listing()
    cv = next((item for item in status["cvs"] if item["id"] == status["active_cv_id"]), None)
    assessment = _active_cv_assessment(_preference_store(user), cv) if cv else None
    return jsonify({"has_cv": bool(cv), "cv": cv, "assessment": assessment, **status})


@app.route("/api/cvs", methods=["GET"])
@login_required
def api_cvs_get(user):
    return jsonify(_cv_library(user).listing())


@app.route("/api/cv", methods=["POST"])
@login_required
def api_cv_upload(user):
    upload = request.files.get("cv")
    if not upload or not upload.filename:
        return jsonify({"error": "No file uploaded. Choose a CV file first."}), 400

    # Display name only: storage paths never include a client-supplied filename.
    display_name = display_filename(upload.filename)
    ext = Path(display_name).suffix.lower()
    if ext not in ALLOWED_CV_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_CV_EXTENSIONS))
        return jsonify({"error": f"Unsupported file type. Allowed: {allowed}"}), 400

    blob = upload.read(MAX_CV_BYTES + 1)
    if not blob:
        return jsonify({"error": "The uploaded file is empty."}), 400
    if len(blob) > MAX_CV_BYTES:
        return handle_too_large(None)
    magic = _CV_MAGIC.get(ext)
    if magic and not blob.startswith(magic):
        return jsonify({"error": f"The file content does not look like a valid {ext} file."}), 400

    name = request.form.get("name")
    target_roles = request.form.get("target_roles", "")
    if target_roles.lstrip().startswith("["):
        try:
            target_roles = json.loads(target_roles)
        except ValueError:
            return jsonify({"error": "Target roles must be a JSON list or comma-separated text."}), 400
    activate_value = request.form.get("activate", "true").lower().strip()
    if activate_value not in {"true", "false", "1", "0"}:
        return jsonify({"error": "Activate must be true or false."}), 400
    activate = activate_value in {"true", "1"}
    cv_dir = get_user_cv_dir(user)
    descriptor, staging_name = tempfile.mkstemp(prefix=".upload-", suffix=ext, dir=cv_dir)
    staging = Path(staging_name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(blob)
        if ext == ".docx":
            validate_docx_archive(staging)
        text = extract_text(staging)
        if len(text) > MAX_TEXT_CHARS:
            raise CVExtractionError("The extracted CV exceeds the allowed document length.")
    except CVExtractionLimit as error:
        return jsonify({"error": str(error), "code": error.code}), 429 if error.code == "CV_EXTRACTION_BUSY" else 422
    except CVExtractionError as e:
        return jsonify({"error": str(e)}), 422
    except Exception as e:
        return jsonify({"error": f"Could not read the file: {e}"}), 422
    finally:
        staging.unlink(missing_ok=True)

    parsed = parse_cv(text)
    if parsed["text_chars"] < 80 and not parsed["skills"]:
        return jsonify({
            "error": "No readable text was found in this file. If it is a scanned/image PDF, "
                     "upload a text-based PDF or a DOCX instead."
        }), 422

    # تحليل ذكي بالسيرة بالذكاء الاصطناعي (اختياري: يتدهور بهدوء عند الفشل)
    parsed = _ai_enrich_cv(user, parsed, text)

    library = _cv_library(user)
    cv_meta = library.add(blob=blob, extension=ext, text=text, parsed=parsed,
                          filename=display_name, name=name, target_roles=target_roles, activate=activate)
    if cv_meta["is_active"]:
        profile = save_profile(user, _candidate_context(user, cv_meta["id"]))
    else:
        profile = _candidate_context(user)
    return jsonify({"success": True, "cv": cv_meta, "profile": profile,
                    "confirmation_url": f"/api/cvs/{cv_meta['id']}/confirm", **library.listing()})


@app.route("/api/cv", methods=["DELETE"])
@login_required
def api_cv_delete(user):
    return _delete_original_cv(user)


def _delete_original_cv(user, cv_id=None):
    library = _cv_library(user)
    deleted = library.delete(cv_id)
    if deleted and deleted["was_active"]:
        profile = _candidate_context(user) if deleted["active_cv_id"] else _clear_active_cv_profile(user)
        save_profile(user, profile)
    else:
        profile = _candidate_context(user)
    return jsonify({"success": True, "profile": profile, **(deleted or {}), **library.listing()})


def _clear_active_cv_profile(user):
    profile = load_profile(user)
    if profile.get("profile_source") == "cv" or profile.get("cv_id"):
        profile = apply_cv_to_profile(profile, {})
    for key in ("profile_source", "cv_updated_at", "cv_id", "cv_name"):
        profile.pop(key, None)
    return profile


@app.route("/api/cvs/<cv_id>/activate", methods=["POST"])
@login_required
def api_cvs_activate(user, cv_id):
    library = _cv_library(user)
    cv = library.activate(cv_id)
    profile = save_profile(user, _candidate_context(user, cv_id))
    return jsonify({"success": True, "cv": cv, "profile": profile, **library.listing()})


@app.route("/api/cvs/<cv_id>", methods=["PATCH", "DELETE"])
@login_required
def api_cvs_modify(user, cv_id):
    if request.method == "DELETE":
        return _delete_original_cv(user, cv_id)
    library = _cv_library(user)
    cv = library.update(cv_id, request.get_json(silent=True))
    if cv["is_active"]:
        save_profile(user, _candidate_context(user, cv_id))
    return jsonify({"success": True, "cv": cv, **library.listing()})


@app.route("/api/cvs/<cv_id>/confirm", methods=["GET", "POST"])
@login_required
def api_cvs_confirm(user, cv_id):
    library = _cv_library(user)
    if request.method == "GET":
        return jsonify(cv=library.get(cv_id), document=library.review_document(cv_id))
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Confirmation must be an object"), 400
    cv = library.confirm(cv_id, data.get("revision"), data.get("confirmed"))
    profile = _candidate_context(user)
    if cv["is_active"]:
        save_profile(user, profile)
    return jsonify(success=True, cv=cv, profile=profile, **library.listing())


@app.route("/api/cvs/<cv_id>/download", methods=["GET"])
@login_required
def api_cvs_download(user, cv_id):
    source, filename = _cv_library(user).source(cv_id)
    mime = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(source.suffix, "text/plain; charset=utf-8")
    response = send_file(source, mimetype=mime, as_attachment=True, download_name=filename,
                         conditional=False, etag=False)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "sandbox"
    return response


# --- Isolated Application Tracker Endpoints ---
def _preference_store(user):
    workspace, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
    return PreferenceStore(workspace)


def _ai_service(user):
    from ai_service import AIService, AIConfig
    workspace, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
    provider = get_active_ai_provider()
    config = AIConfig.from_env(provider=provider)
    return AIService(db_path=workspace / "ai.sqlite3", spec_root=ROOT, config=config)


def _ai_enrich_cv(user, parsed, text):
    """يُثري نتيجة المحلّل الحتمي بتحليل الموديل لسيرة المستخدم.

    المحلّل يعرف 233 مهارة بالمطابقة لكنه لا يفهم السياق: لا يفصل الأدوات،
    ولا يستنتج المجال أو القطاعات، ولا يقترح مسمّيات وظيفية، ويُسقط ما لا يعرفه.
    ندمج مخرجات الموديل مع الحتمي (اتحاد المهارات + العنوان المهني الأصدق).
    اختياري دائماً: أي فشل (ميزانية/شبكة/تعطيل) يُبقي نتيجة المحلّل كما هي.
    """
    try:
        workspace, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
        from ai_service import AIService, AIConfig  # noqa: PLC0415

        provider = get_active_ai_provider()
        config = AIConfig.from_env(provider=provider)
        service = AIService(db_path=workspace / "ai.sqlite3", spec_root=ROOT, config=config)

        if not service.status(user["id"]).get("enabled"):
            return parsed
        result = service.extract_cv(user["id"], text, language="ar")
    except Exception as exc:  # noqa: BLE001 - الإثراء لا يُسقط رفع السيرة أبداً
        parsed.setdefault("warnings", []).append(f"AI enrichment skipped ({type(exc).__name__})")
        return parsed

    if not result.get("ok"):
        parsed.setdefault("warnings", []).append(f"AI enrichment unavailable ({result.get('code')})")
        return parsed

    data = result.get("data") or {}
    skills = list(parsed.get("skills") or [])
    seen = {s.casefold() for s in skills}
    for raw in list(data.get("skills") or []) + list(data.get("tools") or []):
        name = canonical_skill(str(raw))
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            skills.append(name)

    parsed["skills"] = skills
    if data.get("title"):
        # تحليل الموديل أصدق من مطابقة نمط: يعرف المهنة من السياق لا من سطر العنوان.
        parsed["title"] = str(data["title"])[:320]
    if data.get("seniority") in ("junior", "middle", "senior", "lead"):
        parsed["seniority"] = data["seniority"]
    parsed["ai"] = {
        "field": str(data.get("field") or "")[:320],
        "tools": [str(t)[:320] for t in (data.get("tools") or [])][:20],
        "industries": [str(i)[:320] for i in (data.get("industries") or [])][:6],
        "positions": [str(p)[:320] for p in (data.get("search_positions") or [])][:4],
        "strengths": [str(s)[:320] for s in (data.get("strengths") or [])][:8],
        "cautions": [str(c)[:320] for c in (data.get("cautions") or [])][:8],
    }
    parsed["skills_source"] = "dictionary+ai"
    # مواضع الموديل هي أفضل استعلامات بحث (أسماء مهنية إنجليزية معيارية)،
    # تُقدَّم على ما يستخرجه بناء الجملة من المهارات والعنوان.
    ai_positions = [str(p)[:120] for p in (data.get("search_positions") or []) if str(p).strip()]
    parsed["suggested_queries"] = list(dict.fromkeys(
        ai_positions + build_suggested_queries(parsed.get("title", ""), skills)))[:8]
    return parsed


def _candidate_context(user, cv_id=None):
    profile = dict(load_profile(user))
    library = _cv_library(user)
    cv = library.get(cv_id)
    if not cv:
        profile["career_graph"] = build_career_graph(profile)
        return profile
    from resume_career import confirmed_profile
    combined = dict(profile)
    # Saved profiles may contain an older automatically extracted CV. Clear
    # qualifications before adding only facts from the confirmed revision.
    for field in CV_FACT_FIELDS - {"target_roles"}:
        combined.pop(field, None)
    current = (cv.get("confirmation_status") == "confirmed" and
               cv.get("confirmed_revision") == cv.get("revision", 1))
    facts = confirmed_profile(cv["confirmed_document"]) if current else {}
    combined.update(facts)
    if isinstance(combined.get("languages"), list):
        combined["languages"] = [" — ".join(str(row.get(k)) for k in ("language", "fluency") if row.get(k))
                                 if isinstance(row, dict) else row for row in combined["languages"]]
    combined.setdefault("name", user["name"])
    combined.setdefault("email", user["email"])
    combined.setdefault("skills", [])
    combined["target_roles"] = profile.get("target_roles") or cv.get("target_roles", [])
    combined["cv_id"] = cv["id"]
    combined["cv_revision"] = cv.get("confirmed_revision") if current else None
    combined["cv_confirmation_status"] = cv.get("confirmation_status", "pending_confirmation")
    combined["cv_name"] = cv["name"]
    combined["cv_updated_at"] = cv["uploaded_at"]
    combined["career_graph"] = build_career_graph(combined)
    return combined



def _ai_meta(result=None, enabled=False):
    result = result or {}
    return {"enabled": enabled, "used": bool(result.get("ok")), "cached": bool(result.get("cached")),
            "code": result.get("code", "LOCAL"), "error": result.get("error"), "usage": result.get("usage", {})}


@app.route("/api/preferences", methods=["GET", "POST"])
@login_required
def api_preferences(user):
    store = _preference_store(user)
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Preferences must be an object"}), 400
        try:
            store.update(data)
            if data.get("reset_history") is True:
                # Cached search plans must not retain forgotten behavioral interests.
                _ai_service(user).clear_cache(user["id"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    prefs = store.preferences()
    prefs["suggested_queries"] = suggested_positions(load_profile(user), load_cv_data(user), store.memory())
    return jsonify(prefs)


@app.route("/api/bookmarks", methods=["GET", "POST"])
@login_required
def api_bookmarks(user):
    store = _preference_store(user)
    if request.method == "POST":
        data = request.get_json(silent=True)
        try:
            job = data.get("job", data) if isinstance(data, dict) else data
            bookmark = store.bookmark(job)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"success": True, "bookmark": bookmark})
    jobs = store.bookmarks()
    profile = _candidate_context(user)
    try:
        flags = _job_archive().search_flags()
    except Exception:
        flags = {}
    for job in jobs:
        fit = evaluate_job_match(job.get("title", ""), job.get("company", ""), job.get("description", ""),
                                 job.get("skills", []), profile, job_location=job.get("location", ""))
        job["match_reason"] = next(iter(fit["strengths"]), "لا تتوفر حقائق كافية لتحديد الملاءمة")
        job["top_gap"] = next(iter(fit["gaps"]), "لا توجد فجوة محددة من المعلومات المتاحة")
        job["last_verified_at"] = flags.get(str(job.get("job_id") or job["id"]), {}).get("last_verified_at")
    return jsonify({"bookmarks": jobs})


@app.route("/api/bookmarks/<bookmark_id>", methods=["DELETE"])
@login_required
def api_bookmark_delete(bookmark_id, user):
    removed = _preference_store(user).remove_bookmark(bookmark_id)
    return jsonify({"success": removed}), 200 if removed else 404


@app.route("/privacy.html")
def privacy_page():
    page = (ROOT / "static" / "legal" / "privacy.html").read_text(encoding="utf-8")
    return page, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/terms.html")
def terms_page():
    page = (ROOT / "static" / "legal" / "terms.html").read_text(encoding="utf-8")
    return page, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/api/onboarding", methods=["GET", "POST"])
@login_required
def api_onboarding(user):
    """تأهيل أول استخدام: مرحلة المستخدم وهدفه، ثم هدفه الوظيفي."""
    store = _preference_store(user)
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "بيانات غير صالحة"}), 400
        try:
            store.set_career(
                str(data.get("stage", "")),
                str(data.get("goal", "")),
                target_titles=data.get("target_titles"),
                target_location=data.get("target_location"),
                work_mode=str(data.get("work_mode", "")),
                goals=data.get("goals"),
                other_goal=data.get("other_goal", ""),
                target_locations=data.get("target_locations"),
                work_modes=data.get("work_modes"),
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
    state = store.career()
    if request.method == "POST":
        profile_updates = {}
        if data.get("target_titles") is not None:
            profile_updates["target_roles"] = state["target_titles"]
        if data.get("target_locations") is not None or isinstance(data.get("target_location"), str):
            profile_updates["desired_locations"] = state["target_locations"]
        if profile_updates:
            save_profile(user, {**load_profile(user), **profile_updates})
    if state["done"]:
        assessment = _active_cv_assessment(store, _cv_library(user).get())
        if assessment:
            state["assessment"] = assessment
    return jsonify(state)


@app.route("/api/next-steps/<step>", methods=["PUT"])
@login_required
def api_next_step(user, step):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid next-step preference"}), 400
    try:
        _preference_store(user).set_next_step_ignored(step, data.get("ignored"))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"ignored": data["ignored"]})


@app.route("/api/account/deletion", methods=["GET", "POST", "DELETE"])
@login_required
def api_account_deletion(user):
    """حذف الحساب بفترة سماح ٣٠ يوماً، مع إمكانية الاستعادة قبل المحو."""
    import account_lifecycle as lifecycle

    try:
        if request.method == "POST":
            return jsonify(lifecycle.request_deletion(user["id"], user.get("email", "")))
        if request.method == "DELETE":
            return jsonify(lifecycle.cancel_deletion(user["id"]))
        return jsonify(lifecycle.status(user["id"]))
    except lifecycle.LifecycleError as error:
        return jsonify({"error": str(error)}), 409


@app.route("/api/activity", methods=["POST"])
@login_required
def api_activity(user):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Activity must be an object"}), 400
    try:
        _preference_store(user).record(data.get("type"), job=data.get("job"), queries=data.get("queries"))
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True})


@app.route("/api/jobs/detail", methods=["POST"])
@login_required
def api_job_detail(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Job options must be an object")
        job = compact_job(payload.get("job", payload))
        portal = job.get("portal", "")
        identity = job["job_id"]
        details = run_detail(ROOT, portal, identity)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as error:
        degraded("/api/jobs/detail", error, code="JOB_DETAIL_UNAVAILABLE", status=getattr(error, "status", 504 if isinstance(error, subprocess.TimeoutExpired) else 502))
        return jsonify({"job": job, "available": False, "warning": "تعذّر عرض التفاصيل حالياً. يمكنك فتح الإعلان الأصلي أو التواصل مع مدير المنصة للمساعدة."})
    body = details.get("description") or details.get("body") or ""
    body = re.sub(r"<(?:script|style)\b[^>]*>[\s\S]*?</(?:script|style)>", "", str(body), flags=re.I)
    body = re.sub(r"</(?:p|li|div|h[1-6])>|<br\s*/?>", "\n", body, flags=re.I)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body)).strip()
    if body:
        try:
            job["last_verified_at"] = _job_archive().mark_verified(identity)
        except Exception as exc:
            app.logger.warning("job verification write failed: %s", type(exc).__name__)
        job["description"] = body[:15000] + "\n[Posting excerpt: middle omitted]\n" + body[-15000:] if len(body) > 30000 else body
    # The public source supplies the body; no supplied job URL is fetched.
    job["id"] = identity
    original = payload.get("job", payload)
    if isinstance(original, dict):
        for field in ("fit_score", "fit_band", "fit_band_ar", "badge_color", "matched_skills", "bookmarked", "bookmark_id"):
            if field in original:
                job[field] = original[field]
    return jsonify({"job": job, "available": bool(body)})


@app.route("/api/ai/status")
@login_required
def api_ai_status(user):
    return jsonify(_ai_service(user).status(user["id"]))


# --- Isolated Application Tracker Endpoints ---
@app.errorhandler(TrackerError)
def handle_tracker_error(error):
    return jsonify({"error": str(error), "code": error.code}), error.status


@app.route("/api/tracker", methods=["GET"])
@login_required
def api_tracker_get(user):
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    try:
        rows, revision = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    except OSError:
        logger.exception("tracker: failed to read tracker csv for %s", user.get("id"))
        return jsonify({"error": INTERNAL_ERROR, "applications": []}), 500

    stats = {
        "total": len(rows),
        "drafted": 0,
        "applied": 0,
        "interview": 0,
        "offer": 0,
        "hired": 0,
        "rejected": 0,
        "unknown": 0
    }
    for r in rows:
        st = (r.get("status") or "").strip().lower()
        if st in ("drafted",):
            stats["drafted"] += 1
        elif st in ("submitted", "applied", "active"):
            stats["applied"] += 1
        elif st in ("interview",):
            stats["interview"] += 1
        elif st in ("offer",):
            stats["offer"] += 1
        elif st in ("hired",):
            stats["hired"] += 1
        elif st in ("rejected", "no_response", "no response", "withdrawn", "offer_declined", "offer declined"):
            stats["rejected"] += 1
        else:
            # Preserve historical values, but never recast an unknown value as rejection.
            stats["unknown"] += 1

    reminders = [{"application_id": row["_id"], "company": row["company"], "role": row["role"],
                  "due_at": row["follow_up_at"]} for row in rows if row.get("follow_up_at") and
                 row.get("status") in {"submitted", "applied", "active"}]
    response = jsonify({"applications": rows, "stats": stats, "revision": revision, "reminders": reminders})
    response.set_etag(revision)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/tracker", methods=["POST"])
@login_required
def api_tracker_add(user):
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Application fields must be an object"}), 400
    if any(not isinstance(value, str) for key, value in data.items() if key in TRACKER_COLUMNS):
        return jsonify({"error": "Application fields must be text"}), 400
    company = data.get("company", "").strip()
    role = data.get("role", "").strip()
    if not company or not role:
        return jsonify({"error": "Company and role are required"}), 400

    new_row = {
        "date": data.get("date") or datetime.now().strftime("%Y-%m-%d"),
        "company": company,
        "sector": data.get("sector") or "Technology",
        "role": role,
        "role_type": data.get("role_type") or "full_time",
        "channel": data.get("channel") or "portal",
        "status": data.get("status") or "drafted",
        "contact_person": data.get("contact_person") or "",
        "fit_rating": data.get("fit_rating") or "Good Fit",
        "notes": data.get("notes") or "",
        "cv_file": data.get("cv_file") or "",
        "cover_letter_file": data.get("cover_letter_file") or "",
        "source": data.get("source") or "",
        "deadline": data.get("deadline") or "",
        "job_id": data.get("job_id") or "",
        "submitted_at": data.get("submitted_at") or ""
    }

    added = TrackerStore(tracker_csv, TRACKER_COLUMNS).add(
        new_row, request.headers.get("Idempotency-Key", ""), idempotency_payload=data)
    return jsonify({"success": True, "application": added})


@app.route("/api/tracker/<int:index>", methods=["PUT"])
@login_required
def api_tracker_update(index, user):
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    data = request.get_json(silent=True)
    target = TrackerStore(tracker_csv, TRACKER_COLUMNS).update(index, data, request.headers.get("If-Match"))

    return jsonify({"success": True, "application": target})


@app.route("/api/tracker/<int:index>", methods=["DELETE"])
@login_required
def api_tracker_delete(index, user):
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    removed = TrackerStore(tracker_csv, TRACKER_COLUMNS).delete(index, request.headers.get("If-Match"))

    return jsonify({"success": True, "deleted": removed})


COUNTRY_TO_ISO = {
    "saudi arabia": "sa", "saudi": "sa", "ksa": "sa", "السعودية": "sa", "المملكة العربية السعودية": "sa",
    "riyadh": "sa", "الرياض": "sa", "jeddah": "sa", "جدة": "sa", "dammam": "sa", "الدمام": "sa", "khobar": "sa", "الخبر": "sa",
    "makkah": "sa", "مكة": "sa", "medina": "sa", "المدينة": "sa",
    "denmark": "dk", "danmark": "dk", "الدنمارك": "dk", "copenhagen": "dk", "aarhus": "dk", "odense": "dk", "aalborg": "dk",
    "united arab emirates": "ae", "uae": "ae", "الإمارات": "ae", "dubai": "ae", "دبي": "ae", "abu dhabi": "ae", "أبوظبي": "ae",
    "egypt": "eg", "مصر": "eg", "cairo": "eg", "القاهرة": "eg", "alexandria": "eg", "الإسكندرية": "eg",
    "qatar": "qa", "قطر": "qa", "doha": "qa", "الدوحة": "qa",
    "kuwait": "kw", "الكويت": "kw",
    "bahrain": "bh", "البحرين": "bh",
    "oman": "om", "عمان": "om", "سلطنة عمان": "om",
    "united kingdom": "gb", "uk": "gb", "britain": "gb", "london": "gb", "بريطانيا": "gb",
    "united states": "us", "usa": "us", "أمريكا": "us", "germany": "de", "ألمانيا": "de",
    "netherlands": "nl", "هولندا": "nl", "sweden": "se", "السويد": "se", "norway": "no", "النرويج": "no"
}

ISO_TO_COUNTRY_NAME = {
    "sa": "Saudi Arabia",
    "ae": "United Arab Emirates",
    "eg": "Egypt",
    "qa": "Qatar",
    "kw": "Kuwait",
    "bh": "Bahrain",
    "om": "Oman",
    "dk": "Denmark",
    "gb": "United Kingdom",
    "us": "United States",
    "de": "Germany",
    "nl": "Netherlands",
    "se": "Sweden",
    "no": "Norway"
}

ARABIC_CITY_TO_EN = {
    "الرياض": "Riyadh", "جدة": "Jeddah", "الدمام": "Dammam", "الخبر": "Khobar",
    "مكة": "Mecca", "المدينة": "Medina", "دبي": "Dubai", "أبوظبي": "Abu Dhabi",
    "ابوظبي": "Abu Dhabi", "القاهرة": "Cairo", "الإسكندرية": "Alexandria",
    "الدوحة": "Doha", "المنامة": "Manama", "مسقط": "Muscat", "الكويت": "Kuwait",
    "عمان": "Amman", "بيروت": "Beirut", "كوبنهاغن": "Copenhagen", "آرهوس": "Aarhus",
    "أودنسه": "Odense", "ألبورغ": "Aalborg", "لندن": "London", "برلين": "Berlin",
    "ميونخ": "Munich", "باريس": "Paris", "أمستردام": "Amsterdam"
}

REMOTE_INDICATORS = [
    "remote", "worldwide", "anywhere", "global", "عن بعد", "عن بُعد",
    "عالمي", "الكل", "أي مكان", "اي مكان"
]

def resolve_country_iso(loc_str):
    """Maps free-text location or country names to ISO-3166 2-letter codes for APIs."""
    if not loc_str:
        return None
    cleaned = loc_str.strip().lower()
    if cleaned in COUNTRY_TO_ISO:
        return COUNTRY_TO_ISO[cleaned]
    for key, iso in COUNTRY_TO_ISO.items():
        if key in cleaned:
            return iso
    return None

def parse_search_location(raw_loc, remote_pref=""):
    """
    Parses a user or profile location string into structured search parameters:
    (country_iso, city_en, effective_remote, is_pure_remote)
    """
    if not raw_loc:
        return None, None, remote_pref, False

    raw_clean = raw_loc.strip()
    low = raw_clean.lower()

    # Detect remote intention
    has_remote_kw = any(k in low for k in REMOTE_INDICATORS)
    effective_remote = remote_pref
    if has_remote_kw and remote_pref not in ("onsite", "hybrid"):
        effective_remote = "remote"

    # Strip remote terms to check for remaining geographical terms
    cleaned_geo = low
    for k in REMOTE_INDICATORS:
        cleaned_geo = re.sub(rf"\b{re.escape(k)}\b", " ", cleaned_geo, flags=re.I)
    cleaned_geo = re.sub(r"[/|•·–—,\s]+", " ", cleaned_geo).strip()

    is_pure_remote = has_remote_kw and len(cleaned_geo) <= 2
    if is_pure_remote:
        return None, None, effective_remote, True

    # Find country ISO
    country_iso = resolve_country_iso(raw_clean)

    # Find English city if recognized
    city_en = None
    for ar_city, en_city in ARABIC_CITY_TO_EN.items():
        if ar_city in raw_clean:
            city_en = en_city
            break

    if not city_en:
        for en in ["Riyadh", "Jeddah", "Dammam", "Khobar", "Dubai", "Abu Dhabi", "Cairo", "Doha", "Copenhagen", "Aarhus", "Odense", "London", "Berlin", "Munich", "Paris", "Amsterdam", "New York"]:
            if en.lower() in low:
                city_en = en
                break

    # If no country ISO was found, but a city was found with a known country mapping
    if not country_iso and city_en:
        country_iso = resolve_country_iso(city_en.lower())

    # If still no country and no recognized city, but cleaned_geo has an unrecognized city
    if not country_iso and not city_en and len(cleaned_geo) > 2 and not has_remote_kw:
        city_en = cleaned_geo.title()

    return country_iso, city_en, effective_remote, False


CITY_SYNONYMS = {
    "riyadh": ["riyadh", "الرياض", "ar riyāḑ", "ar riyadh"],
    "jeddah": ["jeddah", "جدة", "jiddah"],
    "dammam": ["dammam", "الدمام"],
    "khobar": ["khobar", "الخبر", "al khobar", "al-khobar"],
    "mecca": ["mecca", "makkah", "مكة", "مكه", "مكة المكرمة"],
    "medina": ["medina", "madinah", "المدينة", "المدينة المنورة"],
    "taif": ["taif", "الطائف"],
    "tabuk": ["tabuk", "تبوك"],
    "jubail": ["jubail", "الجبيل", "al jubail"],
    "yanbu": ["yanbu", "ينبع"],
    "abha": ["abha", "أبها", "ابها"],
    "dhahran": ["dhahran", "الظهران"],
    "dubai": ["dubai", "دبي"],
    "abu dhabi": ["abu dhabi", "أبوظبي", "ابوظبي", "أبو ظبي"],
    "cairo": ["cairo", "القاهرة"],
    "alexandria": ["alexandria", "الإسكندرية", "الاسكندرية"],
    "doha": ["doha", "الدوحة"],
    "kuwait": ["kuwait", "الكويت"],
    "manama": ["manama", "المنامة"],
    "muscat": ["muscat", "مسقط"],
    "amman": ["amman", "عمان"],
    "copenhagen": ["copenhagen", "københavn", "كوبنهاغن"],
    "aarhus": ["aarhus", "århus", "آرهوس"],
    "odense": ["odense", "أودنسه"],
    "aalborg": ["aalborg", "ألبورغ"],
    "london": ["london", "لندن"],
    "berlin": ["berlin", "برلين"],
    "munich": ["munich", "münchen", "ميونخ", "ميونيخ"],
    "paris": ["paris", "باريس"],
    "amsterdam": ["amsterdam", "أمستردام"],
    "new york": ["new york", "نيويورك"]
}

COUNTRY_SYNONYMS = {
    "sa": ["saudi arabia", "saudi", "ksa", "السعودية", "المملكة العربية السعودية"],
    "ae": ["united arab emirates", "uae", "الإمارات", "الامارات"],
    "eg": ["egypt", "مصر"],
    "qa": ["qatar", "قطر"],
    "kw": ["kuwait", "الكويت"],
    "bh": ["bahrain", "البحرين"],
    "om": ["oman", "سلطنة عمان"],
    "jo": ["jordan", "الأردن", "الاردن"],
    "dk": ["denmark", "danmark", "الدنمارك"],
    "gb": ["united kingdom", "uk", "britain", "بريطانيا", "المملكة المتحدة"],
    "us": ["united states", "usa", "أمريكا", "الولايات المتحدة"],
    "de": ["germany", "deutschland", "ألمانيا"],
    "nl": ["netherlands", "هولندا"],
    "se": ["sweden", "السويد"],
    "no": ["norway", "النرويج"]
}

def resolve_target_city_root(target):
    t = (target or "").strip().lower()
    for root, syns in CITY_SYNONYMS.items():
        if t == root or t in syns:
            return root
    # Check parts if separated like "Riyadh, Saudi Arabia" or "الرياض، السعودية"
    parts = [p.strip() for p in re.split(r"[,/|•-]", t) if p.strip()]
    if len(parts) > 1:
        for p in parts:
            for root, syns in CITY_SYNONYMS.items():
                if p == root or p in syns:
                    return root
    return None

def resolve_target_country_iso(target):
    t = (target or "").strip().lower()
    for iso, syns in COUNTRY_SYNONYMS.items():
        if t == iso or any(s in t for s in syns):
            return iso
    return None

def check_job_matches_locations(job_loc, job_work_mode, selected_locations):
    """
    Strict filter: returns True only if job matches at least one of selected_locations.
    If a specific city is selected, only jobs explicitly located in that city will pass.
    """
    if not selected_locations:
        return True

    loc_clean = (job_loc or "").lower().strip()
    work_mode_clean = (job_work_mode or "").lower().strip()
    is_job_remote = "remote" in work_mode_clean or "remote" in loc_clean or "عن بعد" in loc_clean or "عن بُعد" in loc_clean

    for target in selected_locations:
        t = (target or "").strip().lower()
        if not t:
            continue

        # 1. Target is Remote
        if any(rem in t for rem in ["remote", "عن بعد", "عن بُعد", "worldwide", "anywhere", "عالمي"]):
            if is_job_remote:
                return True
            continue

        # 2. Target is a City -> STRICT match against city synonyms only
        city_root = resolve_target_city_root(t)
        if city_root:
            synonyms = CITY_SYNONYMS[city_root]
            if any(syn in loc_clean for syn in synonyms):
                return True
            continue  # Crucial: If target is a city, do NOT fall back to matching the whole country!

        # 3. Target is a Country (Whole country level)
        country_iso = resolve_target_country_iso(t)
        if country_iso:
            country_syns = COUNTRY_SYNONYMS.get(country_iso, [])
            if any(syn in loc_clean for syn in country_syns):
                return True
            job_country_iso = resolve_country_iso(loc_clean)
            if job_country_iso and job_country_iso == country_iso:
                return True
            continue

        # 4. Fallback for custom user-typed city/keyword
        if t in loc_clean:
            return True

    return False


# --- توحيد أسماء الجهات والتقارب معها (حتمي · بلا أي استدعاء ذكاء) ---
# الغرض: البحث بالجهة، وفلترتها، وزيادة تقارب الجهات التي قدّم المستخدم عليها
# أكثر من مرة. كل ذلك من بيانات محفوظة، فيمكن التحقق من كل رقم.
_COMPANY_NOISE_RE = re.compile(
    r"\b(co\.?|company|corp(?:oration)?|inc\.?|llc|ltd\.?|limited|plc|group|holdings?|"
    r"establishment|enterprises?|شركة|مؤسسة|مجموعة|ش\.ذ\.م\.م)\b\.?",
    re.IGNORECASE,
)
_APPLIED_STATUSES = {"applied", "active", "interview", "interviewing", "offer", "assessment", "screening"}
_SAVED_STATUSES = {"drafted", "saved", "bookmarked", "wishlist", "interested", "follow-up"}


def company_key(name: str) -> str:
    """مفتاح موحّد لاسم الجهة: بلا حالة أحرف ولا لواحق قانونية ولا ترقيم.

    يجعل «Panda Retail Company» و«panda retail» مفتاحاً واحداً.
    """
    value = str(name or "").lower()
    value = re.sub(r"[^\w\u0600-\u06FF\s&.+-]", " ", value)
    value = _COMPANY_NOISE_RE.sub(" ", value)
    value = re.sub(r"\b(unknown|confidential|غير معروف|سري)\b", " ", value)
    return re.sub(r"\s+", " ", value).strip(" .-&+,")


def company_matches(job_company: str, wanted: str) -> bool:
    """هل هذا الإعلان لجهة المستخدم المطلوبة؟ مطابقة على حدود الكلمات.

    تُطابق «alfanar» مع «alfanar Electric» ولا تُطابق «panda» مع «Pandagram».
    """
    left, right = company_key(job_company), company_key(wanted)
    if not left or not right or len(right) < 3:
        return False
    if left == right:
        return True
    left_words, right_words = set(left.split()), set(right.split())
    if right_words <= left_words or left_words <= right_words:
        return True
    # اسم مختصر داخل اسم أطول بحدّ كلمة
    return re.search(rf"(?<!\w){re.escape(right)}(?!\w)", left) is not None \
        or re.search(rf"(?<!\w){re.escape(left)}(?!\w)", right) is not None


def company_affinity(tracker_csv) -> dict[str, dict[str, int]]:
    """تقارب المستخدم مع كل جهة من سجلّه: تقديم متكرر ⇒ تقارب أعلى.

    يُحسب من متتبّع التقديمات (job_search_tracker.csv) — تقديمات وحفظ.
    لا نموذج ولا تخمين: كل رقم يُعاد حسابه من صفوف المستخدم نفسه.
    """
    affinity: dict[str, dict[str, int]] = {}
    try:
        rows, _revision = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    except Exception:  # noqa: BLE001 - لا يُسقط البحث بسبب سجلّ تالف
        return affinity
    for row in rows or []:
        key = company_key(row.get("company") or "")
        if not key:
            continue
        status = str(row.get("status") or "").strip().lower()
        entry = affinity.setdefault(key, {"applied": 0, "saved": 0})
        if status in _APPLIED_STATUSES:
            entry["applied"] += 1
        elif status in _SAVED_STATUSES:
            entry["saved"] += 1

    # دمج صيغ الجهة نفسها: «Alfanar» و«alfanar Electric» جهة واحدة، وتشتيتهما
    # كانت تُشتّت التقارب وتُظهر «قدّمت 3» لصيغة و«0» لأخرى.
    merged: dict[str, dict[str, int]] = {}
    for key, entry in affinity.items():
        target = next((known for known in merged if company_matches(key, known)), None)
        if target is None:
            merged[key] = dict(entry)
        else:
            merged[target]["applied"] += entry["applied"]
            merged[target]["saved"] += entry["saved"]
    return merged


def affinity_for(job_company: str, affinity: dict[str, dict[str, int]]) -> dict[str, int] | None:
    """يبحث عن تقارب الجهة بمطابقة مرنة (أسماء الجهات تُكتب بصيغ مختلفة)."""
    if not affinity:
        return None
    key = company_key(job_company)
    if not key:
        return None
    direct = affinity.get(key)
    if direct:
        return direct
    for known, entry in affinity.items():
        if company_matches(job_company, known):
            return entry
    return None


def evaluate_job_match(title, company, desc, job_skills, profile, job_location=""):
    """Rank local text overlap while keeping unsupported dimensions unknown.

    The legacy total is a heuristic for ordering results, not a complete
    canonical assessment or a hiring probability. Its assumptions are exposed
    separately so incomplete evidence cannot masquerade as a measured match.
    """
    candidate_skills = {canonical_skill(str(skill)) for skill in profile.get("skills", []) if skill}
    if "career_graph" in profile and isinstance(profile["career_graph"], dict):
        for item in profile["career_graph"].get("skill_matrix", []):
            if isinstance(item, dict) and "skill" in item:
                candidate_skills.add(canonical_skill(str(item["skill"])))
            elif isinstance(item, str):
                candidate_skills.add(canonical_skill(item))

    # Candidate certifications (for licensing/cert gates)
    cand_certs = set()
    for c in profile.get("certifications", []):
        if isinstance(c, str):
            cand_certs.add(c.lower().strip())
        elif isinstance(c, dict) and "name" in c:
            cand_certs.add(str(c["name"]).lower().strip())
    for sc in profile.get("structured_certifications", []):
        if isinstance(sc, dict) and "name" in sc:
            cand_certs.add(str(sc["name"]).lower().strip())
    if "career_graph" in profile and isinstance(profile["career_graph"], dict):
        for cgc in profile["career_graph"].get("certifications", []):
            if isinstance(cgc, dict):
                c_name = str(cgc.get("name") or cgc.get("canonical") or "").lower().strip()
                if c_name:
                    cand_certs.add(c_name)
            elif isinstance(cgc, str) and cgc.strip():
                cand_certs.add(cgc.lower().strip())

    experience_known = False
    try:
        raw_experience = profile.get("experience_years")
        cand_exp = float(raw_experience) if raw_experience not in (None, "") else 0
        experience_known = not isinstance(raw_experience, bool) and raw_experience not in (None, "") and 0 <= cand_exp <= 80
        if not experience_known:
            cand_exp = 0
    except (ValueError, TypeError):
        cand_exp = 0
    cand_title = (profile.get("title") or "").lower()
    cand_location = (profile.get("location") or "").lower()

    text = f"{title}\n{desc}".lower()

    # Modality and weighting for detected requirements
    skill_weights = {}
    skill_modality = {}

    # 1. Job skills explicitly passed in
    for s in (job_skills or []):
        if isinstance(s, str) and s.strip():
            cs = canonical_skill(s)
            pat = _SKILL_PATTERNS.get(cs) or _SKILL_PATTERNS.get(s.lower())
            m = pat.search(text) if pat else re.search(r"\b" + re.escape(s.lower()) + r"\b", text)
            if m:
                mod, _ = classify_token_window_modality(text, (m.start(), m.end()))
            else:
                mod = "unspecified"
            if mod == "not_required":
                continue
            weight = 0.4 if mod == "preferred" else 1.0
            skill_weights[cs] = weight
            skill_modality[cs] = mod

    # 2. Multi-sector taxonomy skills extracted from text (across all 18 sectors)
    extracted_taxonomy_skills = extract_skills(text)
    for sk in extracted_taxonomy_skills.keys():
        cs = canonical_skill(sk)
        if cs in skill_modality:
            continue
        pat = _SKILL_PATTERNS.get(cs) or _SKILL_PATTERNS.get(sk)
        m = pat.search(text) if pat else None
        if m:
            mod, _ = classify_token_window_modality(text, (m.start(), m.end()))
        else:
            mod = "unspecified"
        if mod == "not_required":
            continue
        weight = 0.4 if mod == "preferred" else 1.0
        skill_weights[cs] = weight
        skill_modality[cs] = mod

    # 3. Multi-sector professional certifications extracted from text
    cert_weights = {}
    cert_modality = {}
    cert_is_gate = {}
    extracted_certs = extract_certifications_from_text(text)
    for cert in extracted_certs:
        c_canon = cert["canonical"]
        status = cert["status"]
        if status == "not_required":
            continue
        c_weight = 0.4 if status == "preferred" else 1.0
        cert_weights[c_canon] = c_weight
        cert_modality[c_canon] = status
        if cert.get("is_license_gate") or status == "hard_gate":
            cert_is_gate[c_canon] = True

    matched_skills = []
    missing_required = []
    missing_preferred = []
    gate_warnings = []

    weighted_matched = 0.0
    total_weight = 0.0

    for sk, w in skill_weights.items():
        total_weight += w
        if sk in candidate_skills:
            matched_skills.append(sk)
            weighted_matched += w
        else:
            if skill_modality[sk] in ("required", "hard_gate", "unspecified"):
                missing_required.append(sk)
            else:
                missing_preferred.append(sk)

    for c_canon, cw in cert_weights.items():
        total_weight += cw
        has_cert = any(c_canon.lower() == cc or c_canon.lower() in cc or cc in c_canon.lower() for cc in cand_certs)
        if has_cert:
            matched_skills.append(c_canon)
            weighted_matched += cw
        else:
            if cert_modality[c_canon] in ("required", "hard_gate", "unspecified"):
                missing_required.append(c_canon)
                if cert_is_gate.get(c_canon):
                    gate_warnings.append(f"متطلب ترخيص إلزامي غير متوفر: {c_canon}")
            else:
                missing_preferred.append(c_canon)

    missing_skills = sorted(list(set(missing_required + missing_preferred)))

    if total_weight > 0:
        tech_ratio = weighted_matched / total_weight
        tech_score = min(100, int(tech_ratio * 100))
    elif candidate_skills:
        for cs in candidate_skills:
            if len(cs) > 2 and re.search(r"\b" + re.escape(cs) + r"\b", text):
                matched_skills.append(cs)
        if matched_skills:
            tech_ratio = len(matched_skills) / max(1, min(len(candidate_skills), 8))
            tech_score = min(100, int(tech_ratio * 100))
        else:
            tech_score = 15
    else:
        tech_score = 0

    exp_score = 60 if cand_exp else 25
    if re.search(r"\b(lead|principal|staff|director|head of)\b", title.lower()):
        exp_score = 40 if cand_exp < 5 else 90
    elif re.search(r"\b(senior|sr\.?)\b", title.lower()):
        exp_score = 50 if cand_exp < 3 else 95
    elif re.search(r"\b(junior|jr\.?|intern|trainee|entry)\b", title.lower()):
        exp_score = 65 if cand_exp > 5 else 95

    # Check experience gate
    if experience_known:
        req_exp = required_years(f"{title}\n{desc}")
        if req_exp is not None and req_exp - cand_exp >= 3:
            gate_warnings.append(f"فارق سنوات الخبرة: الإعلان يتطلب {req_exp} سنوات وخبرتك الحالية {int(cand_exp)} سنوات")
        elif re.search(r"\b(lead|principal|staff|director|head of)\b", title.lower()) and cand_exp < 3:
            gate_warnings.append("المسمى الوظيفي يتطلب دوراً قيادياً بخبرة أعلى")

    # Career title overlap across all sectors (de-biased)
    career_score = 40
    title_words = set(re.findall(r"\w{3,}", title.lower()))
    cand_words = set(re.findall(r"\w{3,}", cand_title))
    overlap = title_words.intersection(cand_words)
    if overlap:
        career_score = min(100, 70 + len(overlap) * 15)
    cand_family = resolve_role_family(cand_title)
    job_family = resolve_role_family(title)
    if cand_family and job_family:
        if cand_family.canonical == job_family.canonical:
            career_score = max(career_score, 80)
        elif job_family.canonical in cand_family.adjacent_families:
            career_score = max(career_score, 65)
    elif any(kw in title.lower() for kw in ["software", "developer", "engineer", "data", "programmer", "tech"]):
        if any(kw in cand_title for kw in ["software", "developer", "engineer", "data", "programmer", "tech"]):
            career_score = max(career_score, 75)

    # ── توافق القطاع والجهة السابقة (من السيرة المستخرجة) ──
    cand_industries = [str(i).strip().lower() for i in (profile.get("industries") or []) if i]
    cand_companies = [str(c).strip().lower() for c in (profile.get("companies") or []) if c]
    employer_match = False
    sector_match = False
    job_employer = (company or "").strip().lower()
    if cand_companies and job_employer and len(job_employer) >= 4:
        employer_match = any(
            previous and len(previous) >= 4 and (previous in job_employer or job_employer in previous)
            for previous in cand_companies
        )
    if cand_industries:
        haystack = f"{title}\n{company}\n{desc}".lower()
        for industry in cand_industries:
            head = re.split(r"\s*/\s*", industry)[0].strip()
            if len(head) >= 4 and head in haystack:
                sector_match = True
                break
    if employer_match:
        career_score = min(100, career_score + 20)
    elif sector_match:
        career_score = min(100, career_score + 15)

    # Location match scoring (bonus/penalty)
    location_score = 60
    job_loc_clean = (job_location or "").lower()
    loc_match = False
    if cand_location:
        cand_loc_parts = [p.strip().lower() for p in re.split(r"[,/|•-]", cand_location) if len(p.strip()) > 2]
        is_remote_candidate = any(kw in cand_location for kw in ["remote", "عن بعد", "worldwide"])
        is_remote_job = "remote" in job_loc_clean or "remote" in text or "عن بعد" in job_loc_clean
        
        # Check country ISO or name match
        cand_iso = resolve_country_iso(cand_location)
        job_iso = resolve_country_iso(job_loc_clean)

        if cand_iso and job_iso and cand_iso == job_iso:
            location_score = 100
            loc_match = True
        elif any(part in job_loc_clean for part in cand_loc_parts):
            location_score = 100
            loc_match = True
        elif is_remote_candidate and is_remote_job:
            location_score = 95
            loc_match = True
        elif is_remote_job:
            location_score = 85
            loc_match = True
        else:
            location_score = 20
            loc_match = False
    else:
        location_score = 70

    behavior_score = 50
    total_score = round(tech_score * 0.30 + exp_score * 0.25 + behavior_score * 0.15 + career_score * 0.30)
    total_score = max(0, min(100, total_score))

    # AUD-111 & REM-110: Mandatory statutory license / hard gate missing caps score to <= 58
    has_missing_license_gate = any("متطلب ترخيص إلزامي غير متوفر" in w for w in gate_warnings)
    if has_missing_license_gate and total_score is not None:
        total_score = min(total_score, 58)
    unknown_dimensions = ["behavioral"]
    if not candidate_skills or not (skill_weights or cert_weights):
        unknown_dimensions.append("technical")
    if not experience_known or not re.search(
            r"\b(lead|principal|staff|director|head of|senior|sr\.?|junior|jr\.?|intern|trainee|entry)\b", title.lower()):
        unknown_dimensions.append("experience")
    if not cand_title or not title.strip():
        unknown_dimensions.append("career")
    candidate_known = bool(candidate_skills or cand_title or experience_known)
    posting_known = bool(title.strip() or desc.strip() or skill_weights or cert_weights)
    if not candidate_known or not posting_known:
        total_score = None

    if total_score is None:
        fit_band, fit_band_ar, badge_color = "Needs review", "يحتاج مراجعة", "slate"
    elif total_score >= 75:
        fit_band, fit_band_ar, badge_color = "Strong Fit", "توافق قوي جداً", "emerald"
    elif total_score >= 60:
        fit_band, fit_band_ar, badge_color = "Good Fit", "توافق جيد", "blue"
    elif total_score >= 45:
        fit_band, fit_band_ar, badge_color = "Moderate Fit", "توافق متوسط", "amber"
    elif total_score >= 30:
        fit_band, fit_band_ar, badge_color = "Weak Fit", "توافق ضعيف", "orange"
    else:
        fit_band, fit_band_ar, badge_color = "Poor Fit", "غير متوافق", "rose"

    strengths = []
    if matched_skills:
        strengths.append(f"تطابق في المهارات والمتطلبات الأساسية: {', '.join(matched_skills[:6])}")
    if exp_score >= 80 and "experience" not in unknown_dimensions:
        strengths.append(f"مستوى الخبرة مناسب للدور الوظيفي ({cand_exp} سنوات خبرة)")
    if career_score >= 75:
        strengths.append("المسمى الوظيفي متوافق مع مسارك المهني الحالي")
    if employer_match:
        strengths.append(f"عملت سابقاً في جهة بهذا الاسم ({company}) — تعرف بيئة العمل ومتطلباتها")
    elif sector_match:
        strengths.append("الوظيفة في قطاع تعرفه من خبرتك السابقة")
    if loc_match and cand_location:
        strengths.append(f"موقع الوظيفة متوافق مع موقعك المفضل ({profile.get('location', '')})")

    gaps = []
    if gate_warnings:
        gaps.extend(gate_warnings)
    if missing_required:
        gaps.append(f"متطلبات أساسية غير متوفرة في ملفك: {', '.join(missing_required[:5])}")
    elif missing_skills:
        gaps.append(f"مهارات مذكورة في الإعلان غير متوفرة في ملفك: {', '.join(missing_skills[:5])}")
    if missing_preferred:
        gaps.append(f"مهارات إضافية مفضلة: {', '.join(missing_preferred[:4])}")
    if exp_score < 60 and "experience" not in unknown_dimensions:
        gaps.append("المستوى الوظيفي يتطلب خبرة إضافية أو مسؤوليات قيادية أعلى")
    if not loc_match and job_loc_clean and cand_location and "remote" not in job_loc_clean:
        gaps.append(f"موقع الوظيفة ({job_location}) يختلف عن موقعك المحدد ({profile.get('location', '')})")

    recommendations = [
        f"ركز في خطاب التقديم على مهاراتك في: {', '.join(matched_skills[:4]) if matched_skills else 'المهارات التخصصية'}",
        "قدم أمثلة محددة بصيغة STAR (الموقف، المهمة، الإجراء، النتيجة) لمشاريعك السابقة",
        "إذا كانت هناك متطلبات غير مألوفة، اذكر قدرتك على التعلم السريع مع أمثلة لأدوات تعلمتها مؤخراً"
    ]

    return {
        "score": total_score,
        "fit_band": fit_band,
        "fit_band_ar": fit_band_ar,
        "badge_color": badge_color,
        "tech_score": None if "technical" in unknown_dimensions else tech_score,
        "exp_score": None if "experience" in unknown_dimensions else exp_score,
        "career_score": None if "career" in unknown_dimensions else career_score,
        "location_score": location_score if cand_location and job_loc_clean else None,
        "matched_skills": sorted(matched_skills),
        "missing_skills": sorted(missing_skills),
        "missing_required": sorted(missing_required),
        "missing_preferred": sorted(missing_preferred),
        "gate_warnings": gate_warnings,
        "matched_employer": employer_match or None,
        "matched_sector": sector_match or None,
        "behavior_score": None,
        "method": "local_estimate",
        "score_kind": "heuristic_ranking",
        "confidence": "low",
        "unknown_dimensions": unknown_dimensions,
        "limitations": [
            "Local ordering uses skill/title overlap and seniority heuristics, including defaults for missing evidence; it is not a hiring probability.",
            "Behavioral and company culture fit cannot be established by local keyword matching.",
            "An unknown dimension means evidence is missing, not that the candidate lacks the capability.",
        ],
        "strengths": strengths,
        "gaps": gaps,
        "recommendations": recommendations
    }


# --- Job Search API (Multi-Portal, Multi-Position, Personalized) ---
def _job_archive():
    """أرشيف الوظائف الدائم (مستوى المنصة لا مستوى المستخدم)."""
    return JobArchive(Path(os.environ.get("JOB_ARCHIVE_DB", str(ROOT / "job_archive.sqlite3"))))


def _ai_rank_results(user, jobs, profile, language="ar", top=6, batch=2):
    """يرتّب نتائج البحث بالذكاء الاصطناعي: تقييم حقيقي لأعلى النتائج.

    الترتيب المحلي يعتمد على تطابق الكلمات، وهو أفضل من لا شيء لكنه لا يقرأ
    الوصف ولا يفهم المتطلبات. هنا نُرسل أعلى النتائج إلى الموديل ليقيّمها
    بالمصفوفة المعيارية ويعيد: درجة + نقاط قوة + فجوات + توصية لكل وظيفة،
    ثم نُعيد الترتيب.

    **دفعات صغيرة**: طلب واحد لست وظائف ضخمة الوصف يُنتج رداً يتجاوز حدود
    المزوّد فيُقطع الطلب كاملاً بلا نتيجة (upstream_limit). لذلك نُقيّم
    دفعتين دفعتين وندمج — كل طلب صغير وموثوق، وأي دفعة تفشل تبقى بترتيبها
    المحلي بلا أن تُسقط البقية.

    يتدهور بهدوء: أي فشل يُبقي الترتيب المحلي كما هو.
    """
    if not jobs:
        return jobs, {"enabled": False, "reason": "no_results"}
    try:
        service = _ai_service(user)
        if not service.status(user["id"]).get("enabled"):
            return jobs, {"enabled": False, "reason": "disabled"}
    except Exception as exc:  # noqa: BLE001 - الترتيب الذكي لا يُسقط البحث
        return jobs, {"enabled": False, "reason": type(exc).__name__}

    head = []
    for job in jobs[:top]:
        trimmed = dict(job)
        description = str(trimmed.get("description") or trimmed.get("desc") or "")
        # وصف أطول يُبطئ التقييم ويستهلك الميزانية بلا فائدة للترتيب:
        # أول 1200 حرف تحمل المسمّى والمتطلبات الأساسية.
        if len(description) > 1200:
            trimmed["description"] = description[:1200]
        head.append(trimmed)

    rows: dict[str, dict] = {}
    codes: list[str] = []
    charged_tokens = 0
    for start in range(0, len(head), max(1, batch)):
        chunk = head[start:start + max(1, batch)]
        try:
            result = service.evaluate(user["id"], profile, chunk, language=language)
        except Exception as exc:  # noqa: BLE001
            codes.append(type(exc).__name__)
            continue
        if not isinstance(result, dict) or not result.get("ok") or not isinstance(result.get("data"), dict):
            codes.append(str((result or {}).get("code") or "invalid_response") if isinstance(result, dict) else "invalid_response")
            continue
        usage = result.get("usage")
        if isinstance(usage, dict) and isinstance(usage.get("tokens"), int):
            charged_tokens += usage["tokens"]
        for row in (result["data"].get("evaluations") or []):
            if isinstance(row, dict) and row.get("job_id") is not None:
                rows[str(row["job_id"])] = row

    if not rows:
        return jobs, {"enabled": True, "ok": False, "code": codes[0] if codes else "no_rows"}

    def _texts(value, limit=6):
        if not isinstance(value, (list, tuple)):
            return []
        return [str(item)[:400] for item in value if isinstance(item, (str, int, float))][:limit]

    ranked = []
    for job in jobs[:top]:
        row = rows.get(str(job.get("id")))
        if isinstance(row, dict):
            score = row.get("score")
            # لا نُمرّر إلا قيماً قابلة للتسلسل: أي شكل غير متوقع يُتجاهل بهدوء.
            if isinstance(score, int) and 0 <= score <= 100:
                job["ai_score"] = score
            job["ai_band"] = str(row.get("fit_band") or "")[:120]
            job["ai_band_ar"] = str(row.get("fit_band_ar") or "")[:120]
            job["ai_recommendation"] = str(row.get("recommendation") or "")[:1200]
            job["ai_strengths"] = _texts(row.get("strengths"))
            job["ai_gaps"] = _texts(row.get("gaps"))
            job["ai_confidence"] = str(row.get("confidence") or "")[:40]
            job["ai_gates"] = {key: str(row.get(key) or "UNKNOWN")[:20]
                               for key in ("eligibility_gate", "language_gate", "location_gate")}
        ranked.append(job)

    # المُقيَّم فعلياً أولاً بترتيب الموديل، وغير المُقيَّم يبقى بترتيبه المحلي.
    ranked.sort(key=lambda j: (j.get("ai_score") if isinstance(j.get("ai_score"), int) else -1), reverse=True)
    meta = {"enabled": True, "ok": True, "evaluated": len(ranked),
            "model_ranked": sum(1 for j in ranked if isinstance(j.get("ai_score"), int)),
            "batch_size": max(1, batch)}
    if charged_tokens:
        meta["tokens"] = charged_tokens
    if codes:
        meta["partial_failures"] = codes[:4]
    return ranked + list(jobs[top:]), meta


# Separate from the CLI pool: coordinators wait for CLI tasks in that pool.
_PORTAL_POOL = ThreadPoolExecutor(max_workers=9, thread_name_prefix="search-source")
_PORTAL_SLOTS = threading.BoundedSemaphore(18)
SEARCH_PORTALS = ("tanqeeb", "bayt", "jadarat", "freehire", "linkedin",
                  "jobindex", "jobnet", "jobdanmark", "jobbank")


def _search_portal(portal, queries, locations, remote, seniority, limit, page):
    adapters = {"tanqeeb": tanqeeb_search, "bayt": bayt_search, "jadarat": jadarat_search}
    if portal in adapters:
        results, warnings, hits = search_source(portal, queries, limit=limit)
        calls = len(queries or [""])
    else:
        commands = build_commands(ROOT, portal, queries, locations, remote, seniority, limit, page,
                                  parse_search_location, ISO_TO_COUNTRY_NAME)
        results, warnings, hits = run_searches(ROOT, commands)
        calls = len(commands)
    for warning in warnings:
        diagnostic = source_warning(warning, portal)
        from observability import get_monitor
        get_monitor().event("search.failure", source=diagnostic.get("provider", portal), code=diagnostic["code"],
            status=diagnostic.get("status", 502), action=diagnostic.get("action", ""),
            problem=True, data={"operation": "portal_search", "diagnostic": diagnostic})
    return ([{**item, "portal": portal} for item in results],
            [source_warning(warning, portal, public=True) for warning in warnings], hits, calls)


def _search_all_portals(queries, locations, remote, seniority, limit, page):
    results, warnings, hits, calls = [], [], 0, 0
    futures = {}
    for portal in SEARCH_PORTALS:
        if not _PORTAL_SLOTS.acquire(blocking=False):
            warnings.append(source_warning({"code": "SEARCH_BUSY"}, portal, public=True))
            continue
        try:
            future = _PORTAL_POOL.submit(_search_portal, portal, queries, locations, remote, seniority, limit, page)
        except Exception:
            _PORTAL_SLOTS.release()
            raise
        future.add_done_callback(lambda _: _PORTAL_SLOTS.release())
        futures[portal] = future
    deadline = time.monotonic() + 140
    # Stable source order also makes duplicate selection deterministic.
    for portal, future in futures.items():
        try:
            found, errors, cached, count = future.result(timeout=max(0, deadline - time.monotonic()))
            results.extend(found)
            warnings.extend(errors)
            hits += cached
            calls += count
        except Exception as error:
            future.cancel()
            degraded("/api/search", error, feature=portal, code="SOURCE_ERROR")
            warnings.append(source_warning({"code": "SOURCE_ERROR"}, portal, public=True))
    return results, warnings, hits, calls


def _job_is_expired(item, *, now=None):
    """Apply expiry and freshness policy in the platform reference timezone."""
    zone = ZoneInfo("Asia/Riyadh")
    now = (now or datetime.now(zone)).astimezone(zone)
    today = now.date()
    deadline = item.get("deadline") or item.get("valid_until") or item.get("expires_at")
    if isinstance(deadline, str) and deadline.strip():
        value = deadline.strip().replace("Z", "+00:00")
        try:
            if len(value) == 10:
                if date.fromisoformat(value) < today:
                    return True
            else:
                parsed = datetime.fromisoformat(value)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=zone)
                if parsed.astimezone(zone) < now:
                    return True
        except ValueError:
            pass
    if item.get("expired") is True or str(item.get("status") or "").lower() in {"expired", "closed", "removed"}:
        return True
    last_seen = item.get("last_seen_at")
    if last_seen:
        try:
            seen = datetime.fromisoformat(str(last_seen).replace("Z", "+00:00"))
            if seen.tzinfo is None:
                seen = seen.replace(tzinfo=zone)
            if seen < now - timedelta(days=30):
                return True
        except ValueError:
            pass
    posted = str(item.get("date") or item.get("postedDate") or item.get("publishDate") or "")[:10]
    try:
        if posted and date.fromisoformat(posted) < today - timedelta(days=45):
            return True
    except ValueError:
        pass
    return False


def _effective_search_sort(requested, tailored):
    if requested not in {"auto", "newest", "relevance"}:
        raise ValueError("Invalid result order")
    return requested if requested != "auto" else ("relevance" if tailored else "newest")


def _sort_search_results(jobs, mode):
    if mode == "relevance":
        return sorted(jobs, key=lambda item: (item.get("rank_score", item.get("fit_score") or 0),
                                               item.get("fit_score") or 0, item.get("id", "")), reverse=True)
    if mode == "newest":
        return sorted(jobs, key=lambda item: (item.get("date") or "", item.get("id", "")), reverse=True)
    raise ValueError("Invalid result order")


@app.route("/api/search", methods=["POST"])
@login_required
def api_search(user):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Search options must be an object", "code": "INVALID_SEARCH_OPTIONS", "results": []}), 400
    try:
        portal = str(payload.get("portal") or "all").strip().lower()
        # ── أوضاع السعودية: نفس المصدر بتركيز سعودي إلزامي ──────────────
        # freehire يفهرس وظائف سعودية (بفلتر البلد) وLinkedIn كذلك (بفلتر
        # المدينة)، فبدل بناء كاشط جديد لكل بوابة نجعل التغطية السعودية
        # خياراً صريحاً بضغطة واحدة.
        saudi_only = False
        if portal in ("tanqeeb", "tanqeeb_sa", "bayt", "bayt_sa", "jadarat", "jadarat_sa"):
            # تنقيب · Bayt · جدارات: تُجلب مباشرة عبر البروكسي المحلي عند تفعيله.
            saudi_only = True
            if portal == "bayt_sa":
                portal = "bayt"
            elif portal == "jadarat_sa":
                portal = "jadarat"
        elif portal in ("freehire_sa", "linkedin_sa"):
            saudi_only = True
            portal = "linkedin" if portal == "linkedin_sa" else "freehire"
        if portal not in PORTALS and portal not in ("all", "tanqeeb", "bayt", "jadarat"):
            raise ValueError("Unknown job portal")
        queries = normalize_queries(payload.get("queries", payload.get("positions", payload.get("query", ""))))
        limit = int(payload.get("limit", 15))
        page = int(payload.get("page", 1))
        minimum = int(payload.get("min_match_score", 0))
        requested_sort = str(payload.get("sort") or "auto").strip().lower()
        if requested_sort not in {"auto", "newest", "relevance"}:
            raise ValueError("Invalid result order")
        if not 1 <= limit <= 50 or not 1 <= page <= 100 or not 0 <= minimum <= 100:
            raise ValueError("Invalid result limit, page or match score")
        remote = str(payload.get("remote") or "").strip().lower()
        seniority = str(payload.get("seniority") or "").strip().lower()
        if remote not in ("", "remote", "hybrid", "onsite"):
            raise ValueError("Invalid work mode")
        if seniority not in ("", "junior", "middle", "senior", "lead"):
            raise ValueError("Invalid seniority")
        locations = payload.get("locations") or []
        if isinstance(locations, str):
            locations = [locations]
        if not locations and payload.get("location"):
            # Preserve a city-country pair as one location. Multi-select uses the array.
            locations = [str(payload["location"])]
        if not isinstance(locations, list) or len(locations) > 4 or any(not isinstance(x, str) or len(x) > 160 for x in locations):
            raise ValueError("Select up to four locations")
        locations = list(dict.fromkeys(x.strip() for x in locations if x.strip()))
        if saudi_only and not locations:
            # السعودية كاملة بلا حصر بمدينة: بحث واحد على مستوى الدولة يعيد
            # إعلانات من الرياض وجدة والمدينة والدمام… (مُختبر فعلياً على
            # المصدرين). وعميل البحث يستطيع تضييق المدينة من حقل الموقع إن أراد.
            locations = ["Saudi Arabia"]
        salary_floor = normalize_salary(payload.get("minimum_salary", load_profile(user).get("minimum_salary")))
        explicit_queries, explicit_locations = list(queries), list(locations)
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc), "code": "INVALID_SEARCH_OPTIONS", "results": []}), 400

    profile = _candidate_context(user)
    cv = load_cv_data(user)
    store = _preference_store(user)
    memory = store.memory()
    personalized = payload.get("personalized") is True
    # فلتر الجهة: يعمل لكل مستخدم (بحثاً أو حصراً على جهة بعينها)
    company_filter = str(payload.get("company") or "").strip()
    # تقارب الجهات من سجلّ التقديمات — يُحسب مرة واحدة لكل بحث
    affinity: dict[str, dict[str, int]] = {}
    if personalized:
        try:
            _udir, tracker_csv, _pj = get_user_workspace(user["id"], user["email"], user["name"])
            affinity = company_affinity(tracker_csv)
        except Exception:  # noqa: BLE001 - التقارب تحسين، لا يُسقط البحث
            affinity = {}
    tailored = payload.get("cv_tailored") is True or personalized
    effective_sort = _effective_search_sort(requested_sort, tailored)
    query_source = "explicit"
    intelligence = _ai_meta()
    if not queries:
        queries = suggested_positions(profile, cv, memory)
        query_source = "profile_and_history" if memory["history_count"] else "profile"
    # ── تخطيط البحث بالذكاء الاصطناعي: مُفعّل افتراضياً لكل مستخدم ──────────
    # كان يعمل فقط عند تفعيل «التخصيص» يدوياً، فأكثر المستخدمين كانوا يبحثون
    # بعناوين مستخرجة حرفياً من السيرة (ضعيفة وغير قابلة للبحث). الآن يعمل
    # تلقائياً: صفر تكلفة إضافية للبحث المتكرر بسبب التخزين المؤقت 24 ساعة.
    if not explicit_queries and queries and payload.get("use_ai", True) is not False:
        service = _ai_service(user)
        if service.status(user["id"]).get("enabled"):
            result = service.search_plan(user["id"], _candidate_context(user), positions=queries,
                                         behavior={k: v for k, v in memory.items() if k in ("roles", "skills")},
                                         language=payload.get("language", "ar"))
            intelligence = _ai_meta(result, enabled=True)
            if result.get("ok"):
                try:
                    planned = normalize_queries(result["data"]["positions"])
                    if planned:
                        # الأدوار الهدف المصرّح بها تبقى دائماً في البحث.
                        targets = normalize_queries(profile.get("target_roles") or [])
                        queries = list(dict.fromkeys(targets + planned))[:4]
                        query_source = "ai_profile_and_history"
                except (KeyError, TypeError, ValueError):
                    pass
    if personalized and not queries:
        return jsonify({"error": "Add your CV, a target position or profile skills to personalize the search.",
                        "code": "PROFILE_REQUIRED", "results": []}), 422
    # ── الافتراضي الجغرافي لكل بحث ──────────────────────────────────────
    # كان مشروطاً بـ"التخصيص" وحده، فكان أي مستخدم لا يفعّله يبحث عالمياً
    # ويحصل على إعلانات في أمريكا والفلبين لا يستطيع التقديم عليها. الآن:
    # بلد المستخدم (من ملفه أو سيرته) يُستخدم افتراضياً لكل بحث، ما لم يحدّد
    # المستخدم موقعاً بنفسه أو يعطّل مطابقة الموقع صراحةً.
    if not locations and payload.get("match_location", payload.get("match_location_preference", True)) is not False:
        desired = profile.get("desired_locations") or []
        if isinstance(desired, str):
            desired = [desired]
        locations = (desired or memory.get("locations") or [profile.get("location", "")])[:4]
        locations = [loc for loc in locations if isinstance(loc, str) and loc.strip()]
    if tailored and not seniority and payload.get("use_profile_seniority", True) is not False:
        preferred = profile.get("seniority") or (cv or {}).get("parsed", {}).get("seniority")
        if preferred in ("junior", "middle", "senior", "lead"):
            seniority = preferred
    try:
        if portal == "all":
            raw_results, warnings, cache_hits, source_calls = _search_all_portals(
                queries, locations, remote, seniority, limit, page)
        else:
            raw_results, warnings, cache_hits, source_calls = _search_portal(
                portal, queries, locations, remote, seniority, limit, page)
    except ValueError as exc:
        return jsonify({"error": str(exc), "results": []}), 400
    saved_ids = {j["id"] for j in store.bookmarks()}
    dismissed = set(memory.get("dismissed", []))
    standardized, seen = [], {}
    archive_flags = {}
    try:
        archive = _job_archive()
        archive_flags = archive.search_flags()

    except Exception as exc:
        app.logger.warning("job archive write failed: %s", type(exc).__name__)
    for item in raw_results:
        title = str(item.get("title") or item.get("jobTitle") or "Untitled Position")[:240]
        company = str(item.get("company") or item.get("employer") or "Unknown Company")[:240]
        desc = str(item.get("description") or "")
        if len(desc) > 30000:
            desc = desc[:15000] + "\n[Posting excerpt: middle omitted]\n" + desc[-15000:]
        location = str(item.get("location") or item.get("city") or "Unspecified")[:240]
        skills = item.get("skills") if isinstance(item.get("skills"), list) else []
        mode = str(item.get("work_mode") or ("remote" if "remote" in location.lower() else "")).lower()
        if locations and not check_job_matches_locations(location, mode, locations):
            continue
        if remote and mode and remote != mode:
            continue
        if company_filter and not company_matches(company, company_filter):
            continue
        deadline = item.get("deadline") or item.get("valid_until") or item.get("expires_at")
        if saudi_only and not check_job_matches_locations(location, mode, ["Saudi Arabia"]):
            continue
        if _job_is_expired(item) or str(item.get("is_duplicate", 0)) == "1":
            continue
        archived = archive_flags.get(str(item.get("id") or item.get("jobAdId") or ""), {})
        if archived.get("is_duplicate") == 1 or _job_is_expired({"deadline": archived.get("deadline")}):
            continue
        if not salary_matches(item, salary_floor):
            continue
        fit = evaluate_job_match(title, company, desc, skills, profile, job_location=location)
        if fit["score"] < minimum:
            continue
        job = {"id": str(item.get("id") or item.get("jobAdId") or item.get("slug") or ""),
               "title": title, "company": company, "description": desc, "location": location,
               "skills": skills, "work_mode": mode or None, "portal": item.get("portal", portal),
               "url": safe_url(item.get("url") or item.get("link")),
               "company_logo": safe_url(item.get("company_logo") or item.get("logo_url") or item.get("companyLogo")),
               "date": str(item.get("date") or item.get("postedDate") or item.get("publishDate") or "")[:10],
               "deadline": deadline or None, "fit_score": fit["score"],
               "fit_band": fit["fit_band"], "fit_band_ar": fit["fit_band_ar"],
               "badge_color": fit["badge_color"], "matched_skills": fit["matched_skills"],
               "match_reason": next(iter(fit["strengths"]), "لا تتوفر حقائق كافية لتحديد الملاءمة"),
               "top_gap": next(iter(fit["gaps"]), "لا توجد فجوة محددة من المعلومات المتاحة"),
               "last_verified_at": item.get("last_verified_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "salary": item.get("salary") or salary_value(item), "salary_currency": item.get("salary_currency"),
               "salary_period": item.get("salary_period"),
               "salary_status": "known" if salary_value(item) else "غير معلوم",
               "matched_queries": [item.get("search_query", "")]}
        identity = job_identity(job)
        if personalized and identity in dismissed:
            continue
        if identity in seen:
            earlier = seen[identity]
            earlier["matched_queries"] = sorted(set(earlier["matched_queries"] + job["matched_queries"]))
            continue
        job["id"] = job["id"] or identity
        job["bookmark_id"] = identity
        job["bookmarked"] = identity in saved_ids
        interest = 0
        if personalized:
            # Interests affect ordering, never qualifications or the displayed fit score.
            job_text = (title + " " + company).casefold()
            interest = min(5, sum(2 for role in memory["roles"] if role.casefold() in job_text))
        job["preference_boost"] = interest
        seen[identity] = job
        standardized.append(job)
    if standardized:
        try:
            _market_corpus().record_jobs(standardized, source="" if portal == "all" else portal)
        except Exception:
            pass
    # ── ترتيب ذكي حتمي: فوري وبلا تكلفة ──────────────────────────────
    # لا نعتمد على الموديل لترتيب النتائج (كان يضيف دقائق ويُبطئ كل بحث).
    # الترتيب هنا يقوم على إشارات محسوبة محلياً وفوراً:
    #   • تطابق المهارات والمسمّى (يُحسب في fit_score)
    #   • سنوات الخبرة مقابل ما يطلبه الإعلان صراحةً
    #   • الشهادات المطلوبة مقابل شهادات المستخدم
    #   • القرب من أدوار تفاعل معها سابقاً (تقديم/حفظ/متابعة)
    # الذكاء الاصطناعي يبقى متاحاً كتحسين اختياري عند الطلب (ai_rank=true).
    profile_years = profile.get("experience_years")
    cand_certs = {str(cert).strip().lower() for cert in (profile.get("certifications") or []) if str(cert).strip()}
    known_roles = [str(role).strip().lower() for role in (memory.get("roles") or []) if str(role).strip()]
    for job in standardized:
        boost = 0
        title = str(job.get("title") or "")
        text = f"{title} {job.get('description') or ''}"
        needed = required_years(text)
        if isinstance(profile_years, (int, float)) and needed:
            if profile_years >= needed:
                boost += 8
            elif profile_years >= needed - 2:
                boost += 3
            else:
                boost -= 6
        wanted = {name for pattern, name in CERTIFICATES if re.search(pattern, text, re.IGNORECASE)}
        if wanted and cand_certs:
            boost += min(10, 5 * len(cand_certs & {name.lower() for name in wanted}))
        if known_roles:
            lowered = title.lower()
            if any(role in lowered for role in known_roles):
                boost += 6
        # ── تقارب الجهة: تقديم متكرر أو حفظ متكرر ⇒ ترتيب أعلى لوظائفها ──
        # إشارة حتمية من سجلّ المستخدم نفسه (لا ذكاء، ولا تُغيّر درجة الملاءمة
        # المعروضة — تُغيّر الترتيب فقط، مثل بقية إشارات الترتيب المحلي).
        entry = affinity_for(job.get("company") or "", affinity)
        if entry:
            applied_n = int(entry.get("applied") or 0)
            saved_n = int(entry.get("saved") or 0)
            if applied_n or saved_n:
                boost += min(14, 5 * applied_n + 2 * saved_n)
                job["company_applications"] = applied_n
                job["company_saves"] = saved_n
        job["rank_boost"] = boost
        job["rank_score"] = (job.get("fit_score") or 0) + boost
    # ── محرك الترتيب المحلي (FTS5 + قواعد أهلية) ────────────────────
    # SEARCH_RANKER=fts يفعّل الترتيب المقاس (nDCG 0.546 مقابل 0.377)،
    # والرجوع = إزالة المتغير وإعادة التشغيل.
    # «auto» يعني ترتيباً ذكياً افتراضياً؛ الترتيب الزمني يبقى فقط عند طلبه صراحةً.
    if standardized and str(os.environ.get("SEARCH_RANKER", "")).lower() in {"fts", "v2"} \
            and requested_sort in {"auto", "relevance"}:
        try:
            import search_engine
            ranked = search_engine.rank(
                standardized, list(queries or []),
                locations=locations, remote=remote, max_results=None,
            )
            # لا رجوع إلى قائمة ما قبل البوابة: إن استبعد الترتيب كل شيء فذلك حكم صريح.
            standardized = ranked
            effective_sort = "relevance"
        except Exception as exc:  # noqa: BLE001 - الترتيب لا يُسقط البحث أبداً
            app.logger.warning("search ranker fallback: %s: %s", type(exc).__name__, exc)
            standardized = _sort_search_results(standardized, effective_sort)
    else:
        standardized = _sort_search_results(standardized, effective_sort)

    total = len(standardized)
    # تحسين اختياري بالموديل (أبطأ): يُطلَب صراحةً فقط حتى لا يُبطئ كل بحث
    if standardized and payload.get("ai_rank") is True:
        standardized, rank_meta = _ai_rank_results(user, standardized, profile, payload.get("language", "ar"))
        intelligence = dict(intelligence or {})
        intelligence["ranking"] = rank_meta
        if effective_sort == "newest":
            standardized = _sort_search_results(standardized, "newest")
    # Record one observation per source result, including jobs hidden by personal
    # filters, while preserving the evaluated fields used by archive analysis.
    try:
        evaluated = {job["id"]: job for job in standardized}
        observations = {}
        for item in raw_results:
            if _job_is_expired(item):
                continue
            identity = str(item.get("id") or item.get("jobAdId") or item.get("slug") or item.get("job_id") or "")
            record = {**item, **evaluated.get(identity, {})}
            record["id"] = identity or job_identity(item)
            observations[identity or job_identity(item)] = record
        archive.record(list(observations.values()), query_text=" | ".join(queries or []))
        verified = archive.search_flags()
        for job in standardized:
            job["last_verified_at"] = verified.get(job["id"], {}).get("last_verified_at")
    except Exception as exc:
        app.logger.warning("job archive write failed: %s", type(exc).__name__)
    standardized = standardized[:limit]

    if explicit_queries or explicit_locations:
        # Generated suggestions are never counted as the user's own positive intent.
        store.record("search", queries=explicit_queries, filters={"locations": explicit_locations, "remote": remote,
                     "seniority": seniority, "portal": portal, "company": company_filter,
                     "result_count": total, "partial_source_failures": len(warnings)})
    response = {"portal": portal, "results": standardized, "cv_tailored": tailored, "sort": effective_sort,
                "personalized": personalized, "ai": intelligence,
                "meta": {"total": total, "returned": len(standardized), "page": page,
                         "queries_used": queries, "query_source": query_source,
                         "locations_used": locations, "warnings": warnings,
                         "recovery": search_recovery(warnings, queries),
                         "company_filter": company_filter or None,
                         "portals_searched": list(SEARCH_PORTALS) if portal == "all" else [portal],
                         "source_calls": source_calls, "source_cache_hits": cache_hits}}
    if not raw_results and warnings:
        response["error"] = "Job sources are temporarily unavailable. Please try again."
        return jsonify(response), 503
    return jsonify(response)


# --- Grounded Job Analysis and Application Assistance ---
def _request_job(payload):
    source = payload.get("job", payload)
    job = compact_job(source)
    if isinstance(source.get("description"), str):
        raw_description = source["description"]
        if len(raw_description) > 30000:
            job["description"] = raw_description[:15000] + "\n[Posting excerpt: middle omitted]\n" + raw_description[-15000:]
        else:
            job["description"] = raw_description
    if not job.get("title"):
        raise ValueError("Job title is required")
    job["id"] = job["job_id"] or job_identity(job)
    # A supplied failure can make assistance more conservative; it never grants a pass.
    if isinstance(source.get("evaluation"), dict):
        failures = {key: "FAIL" for key in ("eligibility_gate", "language_gate", "location_gate") if source["evaluation"].get(key) == "FAIL"}
        if failures:
            job["evaluation"] = failures
    return job


def _local_gates(job, profile):
    gates = {"eligibility_gate": "UNKNOWN", "language_gate": "UNKNOWN", "location_gate": "UNKNOWN"}
    desired = profile.get("desired_locations") or []
    if isinstance(desired, str):
        desired = [desired]
    if desired and job.get("location") and job["location"] != "Unspecified":
        gates["location_gate"] = "PASS" if check_job_matches_locations(job["location"], job.get("work_mode", ""), desired) else "FAIL"
    text = re.sub(r"<[^>]+>", " ", job.get("description", "")).lower()
    languages = " ".join(str(x).casefold() for x in profile.get("languages", []))
    required = []
    for name, aliases in {"english": ["english", "الإنجليزية", "الانجليزية"],
                          "arabic": ["arabic", "العربية"], "danish": ["danish", "dansk"],
                          "german": ["german", "deutsch"], "french": ["french", "français"]}.items():
        names = "(?:" + "|".join(re.escape(a) for a in aliases) + ")"
        before = r"(?:must (?:speak|know)|fluent in|fluency in|proficien(?:t|cy) in|required language[: ]+)\s+" + names
        after = names + r"\s+(?:language\s+)?(?:is\s+)?(?:required|mandatory|essential)"
        if re.search(before, text) or re.search(after, text):
            required.append(any(alias in languages for alias in aliases))
    if required and languages.strip():
        gates["language_gate"] = "PASS" if all(required) else "FAIL"
    if isinstance(job.get("evaluation"), dict):
        gates.update({key: "FAIL" for key in gates if job["evaluation"].get(key) == "FAIL"})
    return gates


def _fit_labels(score):
    for threshold, band, ar, color in ((75, "Strong Fit", "توافق قوي جداً", "emerald"),
                                      (60, "Good Fit", "توافق جيد", "blue"),
                                      (45, "Moderate Fit", "توافق متوسط", "amber"),
                                      (30, "Weak Fit", "توافق ضعيف", "orange"),
                                      (0, "Poor Fit", "غير متوافق", "rose")):
        if score >= threshold:
            return {"fit_band": band, "fit_band_ar": ar, "badge_color": color}


def _v2_evaluation_context(user):
    profile = _candidate_context(user)
    if _cv_library(user).get():
        return profile
    store = _cv_draft_store(user)
    for item in store.list():
        draft = store.get(item["id"])
        text = draft.get("body_markdown", "").strip()
        if text:
            from cv_parser import parse_cv
            parsed = parse_cv(text)
            profile.update({key: parsed[key] for key in ("skills", "experience_years", "title", "certifications", "languages") if key in parsed})
            profile["cv_draft_id"] = draft["id"]
            profile["career_graph"] = build_career_graph(profile)
            break
    return profile


def _v2_has_cv(user):
    return bool(_cv_library(user).listing()["cvs"] or any(d.get("preview", "").strip() for d in _cv_draft_store(user).list()))


def _evaluate_for_user(user, job, language="ar", semantic=True, v2=False):
    profile = _v2_evaluation_context(user) if v2 else _candidate_context(user)
    fit = evaluate_job_match(job["title"], job.get("company", ""), job.get("description", ""),
                             job.get("skills", []), profile, job_location=job.get("location", ""))
    gates = _local_gates(job, profile)
    fit.update(gates)
    fit["score_source"] = "local_estimate"
    service = _ai_service(user)
    enabled = service.status(user["id"]).get("enabled", False)
    result = None
    if semantic and enabled:
        result = service.evaluate(user["id"], profile, [job], language=language)
        if result.get("ok"):
            evaluation = result["data"]["evaluations"][0]
            # Deterministic explicit restrictions cannot be reversed by model output.
            evaluation = {**evaluation, **{key: "FAIL" for key, value in gates.items() if value == "FAIL"}}
            fit["semantic"] = evaluation
            scores = evaluation.get("scores", {})
            failed = any(evaluation.get(key) == "FAIL" for key in gates)
            score = 0 if failed else evaluation.get("score")
            if score is not None:
                fit.update({"score": score, **_fit_labels(score)})
                fit["score_source"] = "requirement_gate" if failed else "ai_semantic"
            else:
                fit.update({"score": None, "fit_band": "Needs review", "fit_band_ar": "يحتاج مراجعة", "badge_color": "slate"})
                fit["score_source"] = "insufficient_evidence"
            fit.update({"tech_score": scores.get("technical"),
                        "exp_score": scores.get("experience"),
                        "behavior_score": scores.get("behavioral"),
                        "career_score": scores.get("career"),
                        "strengths": evaluation.get("strengths", []), "gaps": evaluation.get("gaps", []),
                        "recommendations": [evaluation.get("recommendation", "")],
                        "method": "ai_semantic", "score_kind": "evidence_assessment", "confidence": evaluation.get("confidence", "low") if score is not None else "low",
                        "limitations": ["AI assessments use the supplied evidence and are not hiring probabilities."] +
                                        (["Some assessment dimensions lack sufficient evidence; the total is unknown."] if score is None else []),
                        "unknown_dimensions": [key for key, value in scores.items() if value is None]})
            fit.update({key: evaluation.get(key, value) for key, value in gates.items()})
    if any(fit.get(key) == "FAIL" for key in gates):
        fit.update({"score": 0, **_fit_labels(0)})
        fit["score_source"] = "requirement_gate"
        fit["gaps"] = list(fit["gaps"]) + ["A required language or explicit location preference is not met."]
    fit["ai"] = _ai_meta(result, enabled)
    return fit


@app.route("/api/jobs/cloud", methods=["POST"])
@login_required
def api_job_cloud(user):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("job"), dict):
        return jsonify({"error": "A job object is required"}), 400
    job = payload["job"]
    if any(key in job and not isinstance(job[key], str) for key in ("title", "description")):
        return jsonify({"error": "Invalid job text"}), 400
    response = jsonify(cloud_for_job(job))
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/api/evaluate", methods=["POST"])
@login_required
def api_evaluate(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Evaluation options must be an object")
        job = _request_job(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    fit = _evaluate_for_user(user, job, language=payload.get("language", "ar"), semantic=payload.get("semantic", True) is not False, v2=payload.get("v2") is True)
    return jsonify(fit)


def _local_cover_letter(profile, job, language):
    # A transparent starter draft using only confirmed fields, with no invented results.
    skills = [str(skill) for skill in profile.get("skills", []) if canonical_skill(str(skill)) in
              {canonical_skill(str(s)) for s in job.get("skills", [])}][:5]
    role, company = job["title"], job.get("company") or "Hiring Team"
    if language == "ar":
        body = f"إلى فريق التوظيف في {company}،\n\nأتقدم لشغل وظيفة {role}."
        if profile.get("title"):
            body += f" مساري الحالي هو {profile['title']}."
        if skills:
            body += " تشمل مهاراتي المرتبطة بالإعلان: " + "، ".join(skills) + "."
        body += "\n\n[أضف مثالًا حقيقيًا من خبرتك يوضح المهمة التي أنجزتها ونتيجتها، وكيف يرتبط بهذا الدور.]\n\nيسعدني مناقشة متطلبات الوظيفة وخبرتي في مقابلة.\n\nمع التحية،"
    else:
        body = f"Dear Hiring Team at {company},\n\nI am applying for the {role} position."
        if profile.get("title"):
            body += f" My current professional focus is {profile['title']}."
        if skills:
            body += " My skills relevant to this posting include " + ", ".join(skills) + "."
        body += "\n\n[Add a real example of your work, its outcome, and how it relates to this role.]\n\nI would welcome a conversation about the role and my experience.\n\nSincerely,"
    return body


@app.route("/api/generate-cover-letter", methods=["POST"])
@login_required
def api_cover_letter(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Application options must be an object")
        job = _request_job(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    language = payload.get("language", "en")
    profile = _candidate_context(user)
    if profile.get("cv_id") and profile.get("cv_revision") is None:
        return jsonify(error="Review and confirm this CV revision first.", code="CV_CONFIRMATION_REQUIRED"), 422
    # Fit evaluation precedes drafting and hard failures cannot be hidden.
    evaluation = _evaluate_for_user(user, job, language, semantic=payload.get("semantic", True) is not False)
    gates = {key: evaluation.get(key, "UNKNOWN") for key in ("eligibility_gate", "language_gate", "location_gate")}
    if "FAIL" in gates.values():
        return jsonify({"error": "A mandatory requirement is not met. Review the fit analysis before drafting.",
                        "code": "REQUIREMENTS_NOT_MET", "evaluation": evaluation}), 422
    job["evaluation"] = {**gates, "score": evaluation["score"], "gaps": evaluation["gaps"]}
    service = _ai_service(user)
    result = service.cover_letter(user["id"], profile, job, language=language)
    ai = _ai_meta(result, service.status(user["id"]).get("enabled", False))
    draft = result["data"] if result.get("ok") else {"body": _local_cover_letter(profile, job, language),
            "subject": f"{job['title']} — {job.get('company', '')}",
            "cautions": ["Starter draft: complete the bracketed example with real evidence before sending."]}
    # Append identity locally; it is never sent to the external model.
    body = draft["body"] + "\n" + (profile.get("name") or user["name"])
    contacts = [value for value in (profile.get("email"), profile.get("phone")) if value]
    if contacts:
        body += "\n" + " | ".join(contacts)
    return jsonify({"cover_letter": body, "subject": draft.get("subject", ""), "cautions": draft.get("cautions", []),
                    "ai": ai, "evaluation": evaluation, "source_cv_id": profile.get("cv_id"),
                    "source_cv_revision": profile.get("cv_revision")})


@app.route("/api/interview", methods=["POST"])
@login_required
def api_interview(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Interview options must be an object")
        job = _request_job(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    service = _ai_service(user)
    result = service.interview(user["id"], _candidate_context(user), job, language=payload.get("language", "ar"))
    return jsonify({**result, "ai": _ai_meta(result, service.status(user["id"]).get("enabled", False))})


@app.route("/api/career-insights", methods=["POST"])
@login_required
def api_career_insights(user):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Options must be an object"}), 400

    profile = _candidate_context(user)
    target_role = payload.get("target_role") or (profile.get("target_roles") or [""])[0] or profile.get("title", "")
    language = payload.get("language", "ar")

    from career_engine import build_career_graph, categorize_gaps, compute_role_readiness, recommend_certifications_and_projects
    cg = profile.get("career_graph") or build_career_graph(profile)
    corpus = _market_corpus()

    gap_analysis = categorize_gaps(cg, target_role, market_corpus=corpus)
    readiness = compute_role_readiness(cg, target_role, market_corpus=corpus)
    recs = recommend_certifications_and_projects(cg, target_role, market_corpus=corpus)
    tracker_summary = {"total": 0, "drafted": 0, "applied": 0, "interview": 0,
                       "offer": 0, "hired": 0, "rejected": 0, "unknown": 0}
    try:
        _, tracker_csv, _ = get_user_workspace(user["id"], user.get("email", ""), user.get("name", ""))
        rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
        tracker_summary["total"] = len(rows)
        for row in rows:
            status = str(row.get("status") or "").strip().lower()
            bucket = "applied" if status == "active" else status
            if bucket in tracker_summary and bucket != "total":
                tracker_summary[bucket] += 1
            elif status in {"no_response", "no response", "withdrawn", "offer_declined", "offer declined"}:
                tracker_summary["rejected"] += 1
            else:
                tracker_summary["unknown"] += 1
    except (OSError, ValueError):
        # Career analysis remains useful without tracker storage; report an empty summary.
        app.logger.warning("career insights: tracker summary unavailable", exc_info=True)

    service = _ai_service(user)
    memory = _preference_store(user).memory()
    ai_result = service.career_insight(
        user["id"],
        profile,
        behavior={
            "roles": memory.get("roles", [target_role]),
            "skills": memory.get("skills", []),
            "target_role": target_role,
            "readiness_score": readiness["readiness_score"],
            "top_gaps": [g["name"] for g in gap_analysis.get("top_priorities", [])[:5]],
            "tracker_summary": tracker_summary,
        },
        language=language,
    )

    response = {
        **ai_result,
        "target_role": target_role,
        "role_readiness": readiness,
        "gap_analysis": gap_analysis,
        "recommendations": recs,
        "tracker_summary": tracker_summary,
        "ai": _ai_meta(ai_result, service.status(user["id"]).get("enabled", False)),
    }
    return jsonify(response)


# --- CV Review, Grounded Drafts, Comparison and Search Refinement ---
def _cv_workflow_context(user, cv_id=None):
    from cv_evidence import build_cv_evidence
    profile = _candidate_context(user, cv_id)
    raw = ""  # Evidence is drawn exclusively from confirmed structured facts.
    if profile.get("cv_id") and profile.get("cv_revision") is None:
        raise CVLibraryError("Review and confirm this CV revision before generating documents.", 422, "CV_CONFIRMATION_REQUIRED")
    evidence = build_cv_evidence(profile, raw)
    return profile, evidence


def _cv_draft_store(user):
    from cv_drafts import CVDraftStore
    workspace, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
    return CVDraftStore(workspace)


def _recommendation_choices(user):
    from recommendation_choices import RecommendationChoices
    workspace, _, _ = get_user_workspace(user["id"], user["email"], user["name"])
    return RecommendationChoices(workspace)


def _saved_recommendation_context(user, profile):
    from recommendation_choices import preference_context
    return preference_context(_recommendation_choices(user).list(profile.get("cv_id") or ""))


def _ai_workflow_response(user, result):
    enabled = _ai_service(user).status(user["id"]).get("enabled", False)
    return {**result, "ai": _ai_meta(result, enabled)}


def _optional_target_job(payload):
    return _request_job({"job": payload["job"]}) if payload.get("job") is not None else None


@app.route("/api/cv/review", methods=["POST"])
@login_required
def api_cv_review(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Review options must be an object")
        job = _optional_target_job(payload)
        profile, evidence = _cv_workflow_context(user)
        if not evidence:
            return jsonify({"error": "Upload a CV or add confirmed experience and skills to your profile first.", "code": "PROFILE_REQUIRED"}), 422
    except CVLibraryError as exc:
        return jsonify(error=str(exc), code=exc.code), exc.status
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    accepted = _saved_recommendation_context(user, profile)
    result = _ai_service(user).review_cv(user["id"], profile, evidence=evidence, job=job, language=payload.get("language", "ar"),
        **({"recommendation_context": accepted} if accepted else {}))
    return jsonify(_ai_workflow_response(user, result))


@app.route("/api/cv/assess", methods=["POST"])
@login_required
def api_cv_assess(user):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Assessment options must be an object"}), 400
    library = _cv_library(user)
    status = library.listing()
    cv_id = payload.get("cv_id") or status.get("active_cv_id")
    if not cv_id:
        return jsonify({"error": "Upload and select a CV first to run assessment.", "code": "NO_CV"}), 422

    cv = library.get(cv_id)
    if not cv:
        return jsonify({"error": "CV not found in library.", "code": "CV_NOT_FOUND"}), 404

    try:
        raw_text = library.text(cv_id)
    except Exception:
        raw_text = ""
    profile = _candidate_context(user, cv_id)
    parsed = cv.get("parsed") or {}

    target_job = None
    if payload.get("job"):
        try:
            target_job = _optional_target_job(payload)
        except Exception:
            target_job = payload.get("job")

    # Completeness is a local CV check. Scanning the entire public market when
    # a CV has no target roles made this button exceed the proxy deadline.
    # Market analysis remains available through /api/market/insights.
    evaluation = resume_evaluation(profile, parsed, raw_text, target_job=target_job)
    summary = None
    if not target_job and evaluation["score"] is not None:
        summary = {
            "cv_id": cv_id, "revision": cv["revision"], "score": evaluation["score"],
            "maximum": evaluation["maximum"], "has_issues": bool(evaluation["issues"]),
        }
        key = "onboarding_assessment" if payload.get("onboarding") is True else "cv_assessment"
        _preference_store(user).set_setting(key, summary)
    return jsonify({
        "ok": True,
        "data": evaluation,
        "cv": cv,
        "assessment": summary,
    })


@app.route("/api/market/insights", methods=["POST"])
@login_required
def api_market_insights(user):
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Market insights options must be an object"}), 400
    try:
        days = int(payload.get("days", 90))
        if not 1 <= days <= 365:
            days = 90
    except (ValueError, TypeError):
        days = 90

    positions = payload.get("positions") or []
    if isinstance(positions, str):
        positions = [p.strip() for p in re.split(r"[,،;\n]", positions) if p.strip()]
    locations = payload.get("locations") or []
    if isinstance(locations, str):
        locations = [l.strip() for l in re.split(r"[,،;\n]", locations) if l.strip()]

    profile = _candidate_context(user)
    if not positions and profile.get("target_roles"):
        positions = profile.get("target_roles")
    if not locations and profile.get("desired_locations"):
        locations = profile.get("desired_locations")

    def matcher(job, locs):
        if not locs:
            return True
        job_loc = str(job.get("location") or "")
        job_mode = str(job.get("work_mode") or "")
        return check_job_matches_locations(job_loc, job_mode, locs)

    corpus = _market_corpus()
    report = corpus.report(
        positions=positions,
        locations=locations,
        skills=profile.get("skills"),
        certifications=profile.get("certifications"),
        days=days,
        location_matcher=matcher,
    )

    use_ai = payload.get("use_ai") is True
    ai_plan = None
    intelligence = _ai_meta()
    if use_ai:
        service = _ai_service(user)
        if service.status(user["id"]).get("enabled"):
            rec_skills = [r["name"] for r in report.get("recommendations", [])[:6] if r.get("kind") == "skill"]
            result = service.career_insight(
                user["id"],
                profile,
                behavior={"roles": positions or profile.get("target_roles", []),
                          "skills": rec_skills or profile.get("skills", [])[:6]},
                language=payload.get("language", "ar")
            )
            intelligence = _ai_meta(result, enabled=True)
            if result.get("ok"):
                ai_plan = result.get("data")

    return jsonify({
        "ok": True,
        "report": report,
        "cv_id": profile.get("cv_id"),
        "ai_plan": ai_plan,
        "ai": intelligence
    })


def _recommendation_report(user, payload, profile):
    def values(key, fallback):
        items = payload.get(key, fallback) or []
        if not isinstance(items, list) or len(items) > 4 or any(not isinstance(item, str) or not item.strip() or len(item) > 150 for item in items):
            raise ValueError(f"{key} must contain at most four nonempty strings")
        return list(dict.fromkeys(item.strip() for item in items))
    positions = values("positions", profile.get("target_roles") or ([profile["title"]] if profile.get("title") else []))
    locations = values("locations", profile.get("desired_locations") or [])
    days = payload.get("days", 90)
    if type(days) is not int or not 1 <= days <= 365:
        raise ValueError("days must be an integer from 1 to 365")
    if not positions:
        raise ValueError("Choose at least one target role")
    return _market_corpus().report(positions=positions, locations=locations, days=days,
        skills=profile.get("skills", []), certifications=profile.get("certifications", []),
        location_matcher=lambda job, locs: not locs or check_job_matches_locations(str(job.get("location") or ""), str(job.get("work_mode") or ""), locs))


@app.route("/api/recommendations/choices", methods=["GET", "POST"])
@login_required
def api_recommendation_choices(user):
    from recommendation_choices import normalized, KINDS
    from recommendation_support import catalog_support
    store = _recommendation_choices(user)
    if request.method == "GET":
        return jsonify({"items": store.list()})
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Recommendation must be an object")
        for key, maximum in (("kind", 30), ("name", 500), ("label", 500), ("source", 100), ("target_skill", 200)):
            if key in payload and (not isinstance(payload[key], str) or not payload[key].strip() or len(payload[key]) > maximum):
                raise ValueError("Invalid recommendation field")
        if payload.get("kind") not in KINDS or not payload.get("name"):
            raise ValueError("Choose a recommendation kind and name")
        profile = _candidate_context(user)
        if payload.get("cv_id") != profile.get("cv_id"):
            return jsonify({"error": "Refresh the selected CV context", "code": "CV_CONTEXT_CHANGED"}), 409
        report = _recommendation_report(user, payload, profile)
        kind, name = payload["kind"], payload["name"].strip()
        target = payload.get("target_skill", name) if kind == "project" else name
        rows = report.get("certification_demand", []) if kind == "certification" else report.get("skill_demand", [])
        column = "certification" if kind == "certification" else "skill"
        support = next((row.get("support") for row in rows if normalized(str(row.get(column, ""))) == normalized(target)), None) or catalog_support()
        item = {"kind": kind, "name": name, "label": payload.get("label", name), "source": payload.get("source", "market"),
            "source_cv_id": profile.get("cv_id") or "", "source_cv_name": profile.get("cv_name", ""),
            "target_skill": payload.get("target_skill"), "support": support, "preference_only": True}
        saved = store.decide(item, payload.get("status"))
        return jsonify({"item": saved, "items": store.list()})
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/recommendations/choices/<choice_id>", methods=["DELETE"])
@login_required
def api_delete_recommendation_choice(user, choice_id):
    try:
        store = _recommendation_choices(user)
        store.remove(choice_id)
        return jsonify({"items": store.list()})
    except KeyError:
        return jsonify({"error": "Recommendation not found"}), 404
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/cv/drafts/from-recommendations", methods=["POST"])
@login_required
def api_cv_from_recommendations(user):
    from recommendation_support import draft_priorities, POLICY_VERSION
    from cv_parser import canonical_skill
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Draft options must be an object"}), 400
    try:
        cv_id = payload.get("cv_id")
        if cv_id is not None and (not isinstance(cv_id, str) or not _cv_library(user).get(cv_id)):
            return jsonify({"error": "Selected CV was not found", "code": "CV_NOT_FOUND"}), 404
        profile, evidence = _cv_workflow_context(user, cv_id)
        if not evidence:
            return jsonify({"error": "أضف سيرتك أو خبرتك الموثقة أولاً.", "code": "PROFILE_REQUIRED"}), 422
        report = _recommendation_report(user, payload, profile)
        priorities = draft_priorities(report)
        from recommendation_choices import apply_choices
        choices = _recommendation_choices(user).list(profile.get("cv_id") or "")
        priorities = apply_choices(priorities, choices, accepted_only=payload.get("use_accepted_only") is True)
        for priority in priorities:
            priority["candidate_evidence_ids"] = [item["id"] for item in evidence if priority["kind"] == "skill"
                and canonical_skill(priority["name"]) in set(extract_skills(item.get("text", "")))]
        if not priorities:
            return jsonify({"error": "العينة غير كافية لتوليد سيرة مبنية على توصيات متكررة. اجمع 5 إعلانات على الأقل؛ يلزم تكرار المتطلب في 3 إعلانات ومن جهتين على الأقل.",
                            "code": "INSUFFICIENT_MARKET_EVIDENCE", "sample": report["sample"]}), 422
        store = _cv_draft_store(user)
        if not store.has_capacity():
            return jsonify({"error": "مكتبة المسودات ممتلئة.", "code": "DRAFT_LIMIT"}), 400
        target_role = report["sample"]["positions"][0]
        context = {"target_roles": report["sample"]["positions"],
            "sample_jobs": report["sample"]["denominator"], "generated_at": report["sample"]["generated_at"],
            "priorities": [{"kind": item["kind"], "name": item["name"],
                "candidate_recorded": item["candidate_recorded"],
                "supporting_jobs": item["support"]["supporting_jobs"],
                "sample_jobs": item["support"]["sample_jobs"], "support_level": item["support"]["level"]} for item in priorities]}
        service = _ai_service(user)
        result = service.tailor_cv(user["id"], profile, evidence=evidence, language=payload.get("language", "ar"), recommendation_context=context)
        response = _ai_workflow_response(user, result)
        if not result.get("ok"):
            return jsonify(response)
        data = result["data"]
        allowed = {str(skill).casefold() for skill in profile.get("skills", [])}
        if any(str(skill).casefold() not in allowed for skill in data.get("skills", [])):
            return jsonify({"error": "تضمنت المسودة مهارة غير موثقة؛ لم تُحفظ.", "code": "UNSUPPORTED_CV_CLAIM"}), 422
        body = "\n".join([data.get("headline", ""), data.get("summary", {}).get("text", ""),
            ", ".join(data.get("skills", []))] + [item.get("text", "") for section in data.get("sections", []) for item in section.get("items", [])])
        output_skills = set(extract_skills(body))
        for item in priorities:
            item["included_in_draft"] = bool(item["candidate_recorded"] and (
                canonical_skill(item["name"]) in output_skills if item["kind"] == "skill" else item["name"].casefold() in body.casefold()))
        basis = {"policy_version": POLICY_VERSION, "sample": report["sample"], "priorities": priorities,
            "accepted_selection_ids": [item["id"] for item in choices if item["status"] == "accepted"],
            "coverage": {"supported_priorities": len(priorities),
                "recorded_before": sum(item["candidate_recorded"] for item in priorities),
                "mentioned_in_draft": sum(item["included_in_draft"] for item in priorities)},
            "limitations": ["Keyword presence is not proof of proficiency, an ATS score or acceptance probability.",
                "Unrecorded requirements remain development or evidence requests, never candidate claims."]}
        response["draft"] = store.create(data, language=payload.get("language", "ar"), evidence=evidence,
            identity={key: profile.get(key, "") for key in ("name", "email", "phone", "location")},
            target_role=target_role, target_pathway="market_recommendations", recommendation_basis=basis,
            source_cv_id=profile.get("cv_id", ""), source_cv_name=profile.get("cv_name", ""),
            source_cv_revision=profile.get("cv_revision"))
        return jsonify(response)
    except CVLibraryError as exc:
        return jsonify({"error": str(exc), "code": exc.code}), exc.status
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/cv/drafts", methods=["GET", "POST"])
@login_required
def api_cv_drafts(user):
    store = _cv_draft_store(user)
    if request.method == "GET":
        return jsonify({"drafts": store.list()})
    if not store.has_capacity():
        return jsonify({"error": "Your draft library is full. Delete an older draft before creating another.", "code": "DRAFT_LIMIT"}), 400
    payload = request.get_json(silent=True)
    try:
        if isinstance(payload, dict) and payload.get("source") == "profile":
            job_id = payload.get("job_id")
            jobs, saved = _v2_corpus_jobs(user) if job_id else ([], {})
            job = next((j for j in jobs + list(saved.values()) if j.get("id") == job_id), None) if job_id else None
            if job_id and not job:
                return jsonify(error="الوظيفة المحددة غير موجودة."), 404
            profile, evidence = _cv_workflow_context(user)
            lines = [str(item.get("text", "")).strip() for item in evidence if isinstance(item, dict) and item.get("text")]
            if not lines:
                return jsonify(error="أضف بيانات مؤكدة إلى ملفك قبل إنشاء مسودة.", code="PROFILE_REQUIRED"), 422
            name = (profile.get("name") or "سيرة ذاتية").strip()
            identity = {key: profile.get(key, "") for key in ("name", "email", "phone", "location")}
            data = {"headline": name, "summary": {"text": "", "evidence_ids": []}, "skills": [], "sections": []}
            draft = store.create(data, job=job, language="ar", identity=identity, name=(f"{name} — {job['title']} — {job.get('company', '')}"[:200] if job else name), source="generated", body_text="\n".join(lines), evidence=evidence)
            return jsonify(ok=True, draft=draft), 201
        if isinstance(payload, dict) and payload.get("source") == "uploaded":
            text = payload.get("text")
            name = payload.get("name")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Extracted text is empty")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Name cannot be empty")
            data = {"headline": name.strip(), "summary": {"text": "", "evidence_ids": []}, "skills": [], "sections": []}
            draft = store.create(data, language="ar", name=name, source="uploaded", body_text=text)
            return jsonify(ok=True, draft=draft), 201
        if not isinstance(payload, dict):
            raise ValueError("Draft options must be an object")
        job = _optional_target_job(payload)
        profile, evidence = _cv_workflow_context(user)
        if not evidence:
            return jsonify({"error": "Upload your CV or complete your profile before creating a grounded draft.", "code": "PROFILE_REQUIRED"}), 422
    except CVLibraryError as exc:
        return jsonify(error=str(exc), code=exc.code), exc.status
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if job:
        local = _evaluate_for_user(user, job, semantic=False)
        gates = {key: local.get(key, "UNKNOWN") for key in ("eligibility_gate", "language_gate", "location_gate")}
        if "FAIL" in gates.values():
            return jsonify({"error": "A mandatory requirement is not met. Review the job fit first.",
                            "code": "REQUIREMENTS_NOT_MET", "evaluation": local}), 422
        job["evaluation"] = gates
    service = _ai_service(user)
    result = service.tailor_cv(user["id"], profile, job=job, evidence=evidence, language=payload.get("language", "ar"))
    response = _ai_workflow_response(user, result)
    if result.get("ok"):
        identity = {key: profile.get(key, "") for key in ("name", "email", "phone", "location")}
        try:
            response["draft"] = store.create(
                result["data"],
                job=job,
                language=payload.get("language", "ar"),
                evidence=evidence,
                identity=identity,
                target_pathway=payload.get("target_pathway", ""),
                target_role=payload.get("target_role", ""),
                source_cv_id=profile.get("cv_id", ""), source_cv_revision=profile.get("cv_revision"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc), "code": "DRAFT_NOT_SAVED", "ai": response["ai"]}), 400
    elif payload.get("target_role") or payload.get("target_pathway"):
        target_role = payload.get("target_role") or (profile.get("target_roles") or [""])[0] or profile.get("title", "Specialist")
        from career_engine import build_career_graph, reframe_transferable_experience
        cg = profile.get("career_graph") or build_career_graph(profile)
        reframed = reframe_transferable_experience(cg, target_role, market_corpus=_market_corpus())
        bullets = [item.get("reframed_bullet_ar") or item.get("reframed_bullet_en") for item in reframed.get("reframed_items", []) if item.get("reframed_bullet_ar") or item.get("reframed_bullet_en")]
        if not bullets:
            bullets = [ev.get("text", "") for ev in (evidence or [])[:5] if ev.get("text")]

        ev_id = evidence[0]["id"] if evidence else ""
        section_items = [{"text": b, "evidence_ids": [ev_id] if ev_id else []} for b in bullets[:4] if b]
        if not section_items and ev_id:
            section_items = [{"text": evidence[0].get("text", "Applied experience"), "evidence_ids": [ev_id]}]

        fallback_data = {
            "headline": f"{profile.get('name', 'Candidate')} - {target_role}",
            "summary": {
                "text": str(profile.get("summary") or f"محترف ذو خبرة يسعى للتقدم نحو دور {target_role}."),
                "evidence_ids": [ev_id] if ev_id else [],
            },
            "skills": [s for s in profile.get("skills", [])[:10]],
            "sections": [
                {
                    "heading": "الخبرات المهنية" if payload.get("language", "ar") == "ar" else "Professional Experience",
                    "items": section_items,
                }
            ],
            "experience": [{"role": target_role, "company": "الخبرة الميدانية", "bullets": bullets[:4]}] if bullets else [],
            "education": profile.get("education") or "",
        }
        identity = {key: profile.get(key, "") for key in ("name", "email", "phone", "location")}
        try:
            response["draft"] = store.create(
                fallback_data,
                job=job,
                language=payload.get("language", "ar"),
                evidence=evidence,
                identity=identity,
                target_pathway=payload.get("target_pathway", "current_fit"),
                target_role=target_role,
                source_cv_id=profile.get("cv_id", ""), source_cv_revision=profile.get("cv_revision"),
            )
            response["ok"] = True
            response["success"] = True
            response["fallback"] = True
        except ValueError as exc:
            return jsonify({"error": str(exc), "code": "DRAFT_NOT_SAVED"}), 400
    return jsonify(response)


@app.route("/api/cv/drafts/<draft_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
@login_required
def api_cv_draft(user, draft_id):
    try:
        store = _cv_draft_store(user)
        if request.method == "DELETE":
            store.delete(draft_id)
            return jsonify({"success": True})
        if request.method == "GET":
            draft = store.get(draft_id)
        elif request.method == "PATCH":
            payload = request.get_json(silent=True)
            draft = store.rename(draft_id, payload.get("name") if isinstance(payload, dict) else None)
        else:
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
                raise ValueError("Edited draft must contain text")
            draft = store.update(draft_id, payload["text"])
    except KeyError:
        return jsonify({"error": "Draft not found"}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"draft": draft})


@app.post("/api/cv/drafts/<draft_id>/ats")
@login_required
def api_cv_draft_ats(user, draft_id):
    from market_insights import resume_evaluation
    try:
        draft = _cv_draft_store(user).get(draft_id)
    except KeyError:
        return jsonify(error="Draft not found"), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    text = draft.get("body_markdown", "")
    if not text.strip():
        return jsonify(error="لا يوجد نص في المسودة للتقييم.", code="TEXT_REQUIRED"), 422
    result = resume_evaluation(draft.get("identity", {}), {}, text)
    return jsonify(score=result["score"], issues=result["issues"][:3], cautions=result["cautions"])


@app.route("/api/cv/drafts/<draft_id>/download")
@login_required
def api_cv_draft_download(user, draft_id):
    try:
        blob, filename, mime = _cv_draft_store(user).download(draft_id, request.args.get("format", "docx"))
    except KeyError:
        return jsonify({"error": "Draft not found"}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    response = Response(blob, content_type=mime)
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _career_store(user=None):
    from career_roadmap import CareerIntelligenceStore
    return CareerIntelligenceStore()


@app.route("/api/cv/drafts/<draft_id>/diff", methods=["GET"])
@login_required
def api_cv_draft_diff(user, draft_id):
    try:
        store = _cv_draft_store(user)
        profile = _candidate_context(user)
        base_text = _cv_library(user).text(profile.get("cv_id")) if profile.get("cv_id") else ""
        diff_res = store.diff(draft_id, base_text=base_text)
        return jsonify({"success": True, **diff_res})
    except KeyError:
        return jsonify({"error": "Draft not found"}), 404
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/cv/elicit-questions", methods=["GET", "POST"])
@login_required
def api_cv_elicit_questions(user):
    payload = request.get_json(silent=True) or {} if request.method == "POST" else {}
    profile = _candidate_context(user)
    target_role = (
        payload.get("target_role")
        or request.args.get("target_role")
        or (profile.get("target_roles") or [""])[0]
        or profile.get("title", "")
    )

    from career_engine import build_career_graph, categorize_gaps
    cg = profile.get("career_graph") or build_career_graph(profile)
    gap_analysis = categorize_gaps(cg, target_role, market_corpus=_market_corpus())

    target_gaps = [g for g in gap_analysis.get("gaps", []) if g["category"] in ("G2", "G3", "G4")][:5]
    questions = []
    for g in target_gaps:
        s_name = g["name"]
        cat = g["category"]
        if cat == "G2":
            q_ar = f"ذكرت مهارة '{s_name}' في قسم المهارات، ولكنها غير مدعومة بنقاط إنجاز في خبرتك. في أي وظيفة أو مشروع مارستها؟ وما هو الأثر أو النتيجة التي حققتها؟"
            q_en = f"You listed '{s_name}' in skills, but it lacks evidence in your experience. In which role or project did you apply it, and what measurable result did you achieve?"
        elif cat == "G4":
            q_ar = f"مهارة '{s_name}' مطلوبة بشدة في هذا الدور ({g.get('demand_percent', 50)}%). هل مارست هذه المهارة مسبقاً؟ إذا كانت الإجابة نعم، اذكر مثالاً عملياً لإضافتها لسيرتك."
            q_en = f"'{s_name}' is highly demanded for this role ({g.get('demand_percent', 50)}%). Have you practiced it? If yes, provide a brief example to substantiate it in your CV."
        else:
            q_ar = f"نقاط خبرتك المتعلقة بـ '{s_name}' تبدو عامة أو روتينية. هل يمكنك تحديد أدوات محددة أو مؤشرات أثر كمي (مثل نسبة تحسين، ميزانية، أو عدد مستخدمين)؟"
            q_en = f"Your experience bullets relating to '{s_name}' appear routine. Can you mention specific tools or quantified outcomes (e.g. % improvement, budget, or user count)?"

        questions.append({
            "gap_category": cat,
            "skill": s_name,
            "prompt_ar": q_ar,
            "prompt_en": q_en,
            "readiness_delta_if_answered": g.get("readiness_delta_if_fixed", 6),
            "demand_percent": g.get("demand_percent", 50.0),
        })

    return jsonify({
        "success": True,
        "target_role": target_role,
        "questions": questions,
        "total_questions": len(questions),
    })


@app.route("/api/cv/elicit-answer", methods=["POST"])
@login_required
def api_cv_elicit_answer(user):
    payload = request.get_json(silent=True) or {}
    skill = str(payload.get("skill") or payload.get("skill_name") or "").strip()
    user_answer = str(payload.get("user_answer") or payload.get("answer") or "").strip()
    gap_cat = str(payload.get("gap_category") or "G2")
    role_title = str(payload.get("role_title") or "")
    company = str(payload.get("company") or "")
    target_role = str(payload.get("target_role") or "")

    if not skill or not user_answer:
        return jsonify({"error": "Skill and user_answer are required"}), 400

    from career_engine import synthesize_cv_bullet, build_career_graph, compute_role_readiness, QUANTIFIED_OUTCOME_RE
    synth = synthesize_cv_bullet(skill, user_answer, company=company, role_title=role_title)

    store = _career_store(user)
    fact = store.save_elicited_fact(
        user["id"],
        skill,
        gap_cat,
        user_answer,
        role_title=role_title,
        company=company,
        synthesized_bullet_ar=synth["bullet_ar"],
        synthesized_bullet_en=synth["bullet_en"],
    )

    profile = _candidate_context(user)
    cg_old = profile.get("career_graph") or build_career_graph(profile)
    effective_role = target_role or profile.get("title", "")
    old_readiness = compute_role_readiness(cg_old, effective_role, market_corpus=_market_corpus())["readiness_score"]

    # Determine honest evidence tier based on quantified outcome presence
    has_quantified = bool(QUANTIFIED_OUTCOME_RE.search(user_answer))
    ev_tier = "verified_impact" if has_quantified else "verified_experience"
    prof_weight = 1.0 if has_quantified else 0.85

    # Persist synthesized bullet to profile experience entries so it survives subsequent profile reloads
    exp_entries = profile.setdefault("experience_entries", [])
    bullet_to_add = synth["bullet_ar"]
    if exp_entries:
        target_entry = exp_entries[0]
        for entry in exp_entries:
            if role_title and (role_title.lower() in str(entry.get("title", "")).lower()):
                target_entry = entry
                break
        bullets = target_entry.setdefault("bullets", [])
        if bullet_to_add not in bullets:
            bullets.append(bullet_to_add)
    else:
        exp_entries.append({
            "title": role_title or effective_role or "الخبرة العملية",
            "company": company or "سياق تطبيقي",
            "bullets": [bullet_to_add],
            "current": True,
            "recency_score": 1.0,
        })

    current_skills = profile.get("skills") or []
    if skill.lower() not in [s.lower() for s in current_skills]:
        profile["skills"] = list(dict.fromkeys(current_skills + [skill.lower()]))

    # Rebuild canonical career graph with the new grounded experience bullet
    cg_new = build_career_graph(profile)
    # Ensure evidence ID is linked in the skill matrix
    for s in cg_new.get("skill_matrix", []):
        if s["skill"].lower() == skill.lower():
            s.setdefault("evidence_ids", []).append(fact["id"])
            if not has_quantified:
                s["evidence_tier"] = "verified_experience"
                s["proficiency_weight"] = 0.85
            break
    profile["career_graph"] = cg_new
    save_profile(user, profile)

    library = _cv_library(user)
    listing = library.listing()
    active_id = listing.get("active_cv_id") if isinstance(listing, dict) else None
    active_cv = library.get(active_id) if active_id else None
    if active_cv:
        library.save_profile(active_cv["id"], {k: profile[k] for k in profile if k in CV_MATCHING_FIELDS})

    new_readiness = compute_role_readiness(cg_new, effective_role, market_corpus=_market_corpus())["readiness_score"]

    return jsonify({
        "success": True,
        "fact_id": fact["id"],
        "synthesized_bullet_ar": synth["bullet_ar"],
        "synthesized_bullet_en": synth["bullet_en"],
        "old_readiness": old_readiness,
        "new_readiness": new_readiness,
        "delta": new_readiness - old_readiness,
    })


@app.route("/api/career/roadmap", methods=["GET"])
@login_required
def api_career_roadmap_get(user):
    store = _career_store(user)
    active = store.get_active_roadmap(user["id"])
    if not active or not active.get("milestones"):
        profile = _candidate_context(user)
        target_role = (profile.get("target_roles") or [""])[0] or profile.get("title", "Professional")
        from career_engine import build_career_graph, categorize_gaps, compute_role_readiness, recommend_certifications_and_projects
        cg = profile.get("career_graph") or build_career_graph(profile)
        corpus = _market_corpus()
        gap_analysis = categorize_gaps(cg, target_role, market_corpus=corpus)
        readiness = compute_role_readiness(cg, target_role, market_corpus=corpus)
        recs = recommend_certifications_and_projects(cg, target_role, market_corpus=corpus)
        active = store.generate_and_save_roadmap(
            user["id"], target_role, readiness["readiness_score"], gap_analysis, recommender_output=recs
        )
    return jsonify({"success": True, "roadmap": active})


@app.route("/api/career/roadmap/generate", methods=["POST"])
@login_required
def api_career_roadmap_generate(user):
    payload = request.get_json(silent=True) or {}
    profile = _candidate_context(user)
    target_role = payload.get("target_role") or (profile.get("target_roles") or [""])[0] or profile.get("title", "Professional")

    from career_engine import build_career_graph, categorize_gaps, compute_role_readiness, recommend_certifications_and_projects
    cg = profile.get("career_graph") or build_career_graph(profile)
    corpus = _market_corpus()
    gap_analysis = categorize_gaps(cg, target_role, market_corpus=corpus)
    readiness = compute_role_readiness(cg, target_role, market_corpus=corpus)
    recs = recommend_certifications_and_projects(cg, target_role, market_corpus=corpus)

    store = _career_store(user)
    roadmap = store.generate_and_save_roadmap(
        user["id"], target_role, readiness["readiness_score"], gap_analysis, recommender_output=recs
    )
    return jsonify({"success": True, "roadmap": roadmap})


@app.route("/api/career/roadmap/milestones/<milestone_id>/status", methods=["POST", "PATCH"])
@app.route("/api/career/roadmap/milestone", methods=["POST", "PATCH"])
@login_required
def api_career_milestone_status(user, milestone_id=None):
    payload = request.get_json(silent=True) or {}
    m_id = milestone_id or payload.get("milestone_id") or payload.get("id")
    if not m_id:
        return jsonify({"error": "Milestone ID required"}), 400
    new_status = payload.get("status", "completed")
    try:
        store = _career_store(user)
        result = store.update_milestone_status(user["id"], m_id, new_status)
        if not result:
            return jsonify({"error": "Unauthorized or milestone not found"}), 403

        profile = load_profile(user)
        closes_gap = str(result.get("closes_gap") or "")
        cat_prefix = ""
        closed_item = ""
        if closes_gap:
            if ":" in closes_gap:
                parts = closes_gap.split(":", 1)
                cat_prefix = parts[0].strip().upper()
                closed_item = parts[1].strip()
            else:
                cat_prefix = "G5"
                closed_item = closes_gap.strip()

        from market_taxonomy import CERTIFICATIONS_CATALOG
        from career_engine import build_career_graph, compute_role_readiness

        norm_item = closed_item.lower()

        if new_status == "completed":
            # G6 preparation milestones must NEVER fabricate statutory licenses into profile["certifications"].
            # Skills acquired through learning milestones are tracked with exact reversal provenance.
            if cat_prefix != "G6" and closed_item:
                skills = profile.get("skills") or []
                milestone_added = set(profile.get("milestone_added_skills") or [])
                if norm_item not in [s.lower() for s in skills]:
                    skills.append(norm_item)
                    milestone_added.add(norm_item)
                profile["skills"] = skills
                profile["milestone_added_skills"] = sorted(list(milestone_added))
                cms = profile.get("completed_milestone_skills") or []
                if norm_item not in [s.lower() for s in cms]:
                    cms.append(norm_item)
                profile["completed_milestone_skills"] = cms
        else:
            # Reverting or skipping: clean reversal restoring prior state
            if closed_item:
                milestone_added = set(profile.get("milestone_added_skills") or [])
                if norm_item in milestone_added:
                    profile["skills"] = [s for s in (profile.get("skills") or []) if s.lower() != norm_item]
                    milestone_added.discard(norm_item)
                    profile["milestone_added_skills"] = sorted(list(milestone_added))
                profile["completed_milestone_skills"] = [
                    s for s in (profile.get("completed_milestone_skills") or [])
                    if s.lower() != norm_item
                ]

        career_graph = build_career_graph(profile)
        profile["career_graph"] = career_graph
        save_profile(user, profile)

        # Sync active CV if present
        try:
            library = _cv_library(user)
            listing = library.listing()
            active_id = listing.get("active_cv_id") if isinstance(listing, dict) else None
            active_cv = library.get(active_id) if active_id else None
            if active_cv:
                library.save_profile(active_cv["id"], {k: profile[k] for k in profile if k in CV_MATCHING_FIELDS})
        except Exception as cv_err:
            app.logger.warning("Failed to sync active CV on milestone status update: %s", cv_err)

        # Compute actual deterministic readiness score
        active_rdmp = store.get_active_roadmap(user["id"])
        target_role = (active_rdmp.get("target_role") if active_rdmp else None) or profile.get("target_role") or "Software Engineer"
        actual_readiness_data = compute_role_readiness(career_graph, target_role, market_corpus=_market_corpus())
        computed_readiness = actual_readiness_data.get("readiness_score", 0)
        actual_readiness = computed_readiness

        # Update career_roadmaps row with actual deterministic readiness
        if active_rdmp:
            with store._connect() as conn:
                conn.execute(
                    "UPDATE career_roadmaps SET current_readiness=?, updated_at=? WHERE id=?",
                    (actual_readiness, datetime.now(timezone.utc).isoformat(), active_rdmp["id"]),
                )

        result["current_readiness"] = actual_readiness
        _HUB_CACHE.pop(str(user["id"]), None)
        cache_file = _hub_cache_file(user["id"])
        if cache_file:
            try:
                cache_file.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not invalidate career hub cache", exc_info=True)
        return jsonify({"success": True, **result})
    except Exception as exc:
        app.logger.exception("api_career_milestone_status error: %s", exc)
        return jsonify({"error": str(exc)}), 400


# ─────────────────────────────────────────────────────────────────────────────
# Career Intelligence Hub Endpoints (CI-303, CI-304, CI-305, CI-401, CI-402, CI-403)
# ─────────────────────────────────────────────────────────────────────────────

def _deterministic_advisor_reply(
    user_message: str,
    target_role: str,
    readiness: dict[str, Any],
    gaps: dict[str, Any],
    saturation: dict[str, Any],
    roadmap: Optional[dict[str, Any]],
    tracker_diag: dict[str, Any],
    language: str = "ar",
) -> dict[str, Any]:
    score = readiness.get("readiness_score", 0)
    fit_band = readiness.get("fit_band", "Needs Review")
    mand_gaps = gaps.get("mandatory_statutory_gaps", [])
    top_g = gaps.get("top_priority_gaps", [])
    top_g_names = [g["name"] for g in top_g[:3]]

    evidence_ids = ["ev-profile"]
    market_facts = [f"مستوى الجاهزية لدور {target_role}: {score}/100 ({fit_band})"]
    actions = []

    if mand_gaps:
        g_name = mand_gaps[0]["name"]
        reply = (
            f"مرحباً بك! بالنظر إلى متطلبات دور '{target_role}' وسوق العمل الحالي، الأولوية القصوى لديك هي استيفاء البوابة الإلزامية "
            f"({g_name}). حتى يتم استيفاء هذه الرخصة أو الاعتماد المهني، ستبقى فرصة تجاوز الفرز الأولي مقيدة. "
            f"أنصحك بالتركيز فوراً على استيفاء متطلبات الترخيص أو التسجيل المهني."
        ) if language == "ar" else (
            f"Welcome! For the role '{target_role}', your top priority is resolving the mandatory statutory gate "
            f"({g_name}). Candidacy remains capped until this credential is met."
        )
        actions.append({"label": f"استيفاء {g_name}", "action_type": "view_gap", "payload": g_name})
    elif saturation.get("is_saturated"):
        reply = (
            f"أهلاً بك! يظهر فحص سيرتك الذاتية وجود {saturation.get('course_count')} دورات وشهادات نظرية مقابل 0 مشاريع تطبيقية موثقة. "
            f"في سوق العمل التقني، تكديس الدورات دون مشاريع عملية يضعف من قوة الإشارة المهنية للمرشح. "
            f"التوصية الذهبية الآن: وجّه طاقتك لبناء مشروع برمجي أو تطبيقي متكامل ونشره على GitHub بدلاً من الحصول على شهادات إضافية."
        ) if language == "ar" else (
            f"Welcome! Your profile exhibits theoretical course saturation ({saturation.get('course_count')} courses vs 0 projects). "
            f"We strongly recommend prioritizing an end-to-end applied proof project over acquiring additional theoretical certificates."
        )
        actions.append({"label": "عرض مشروع موصى به", "action_type": "view_roadmap", "payload": "project_proof"})
    elif score >= 75:
        reply = (
            f"أهلاً بك! مؤشر جاهزيتك لدور '{target_role}' ممتاز ويصل إلى {score}/100 ضمن تصنيف ({fit_band}). "
            f"نقاط قوتك في السوق واضحة ومدعومة بالأدلة. التوصية الحالية هي تخصيص السيرة الذاتية لكل فرصة عمل، "
            f"والتركيز على تقديم طلبات استراتيجية مع الاستعداد لأسئلة المقابلات الموجهة للكفاءات القياسية."
        ) if language == "ar" else (
            f"Welcome! Your readiness for '{target_role}' is strong at {score}/100 ({fit_band}). "
            f"Focus on targeted CV tailoring and STAR-based interview preparation."
        )
        actions.append({"label": "محاكاة دور أعلى", "action_type": "simulate_role", "payload": f"Lead {target_role}"})
        actions.append({"label": "استوديو السيرة", "action_type": "apply_bullet", "payload": "cv_studio"})
    else:
        g_desc = "، ".join(top_g_names) if top_g_names else "المهارات المتطلبة"
        reply = (
            f"أهلاً بك! جاهزيتك الحالية لدور '{target_role}' هي {score}/100 ({fit_band}). "
            f"لرفع جاهزيتك بأسرع وقت، ركز على سد الفجوات ذات الأثر السريع ({g_desc}). "
            f"يمكنك البدء بالإجابة على أسئلة الاستجواب التفاعلي في استوديو السيرة لإثبات ممارستك العملية، "
            f"أو اتباع خطوات خارطة الطريق المقترحة للأيام الـ 14 القادمة."
        ) if language == "ar" else (
            f"Welcome! Your current readiness for '{target_role}' is {score}/100 ({fit_band}). "
            f"To accelerate progression, focus on quick-win gaps: {g_desc}."
        )
        if top_g_names:
            actions.append({"label": f"سد فجوة {top_g_names[0]}", "action_type": "view_gap", "payload": top_g_names[0]})
        actions.append({"label": "عرض خارطة الطريق", "action_type": "view_roadmap", "payload": "active_roadmap"})

    actions.append({"label": "محاكاة دور بديل", "action_type": "simulate_role", "payload": "Data Analyst"})

    return {
        "reply": reply,
        "evidence_ids": evidence_ids,
        "market_facts_used": market_facts,
        "suggested_actions": actions[:4],
        "cautions": ["Deterministic response based on local Career Graph & Market Corpus."],
    }


def api_career_hub_get(user):
    """CI-303: Fast composite career hub state (< 200ms)."""
    profile = _candidate_context(user)
    target_role = (profile.get("target_roles") or [""])[0] or profile.get("title", "Software Engineer")
    corpus = _market_corpus()

    from career_engine import (
        build_career_graph,
        categorize_gaps,
        compute_career_pathways,
        compute_role_readiness,
        detect_certificate_saturation,
        diagnose_application_outcomes,
        recommend_certifications_and_projects,
    )

    cg = profile.get("career_graph") or build_career_graph(profile)
    gaps = categorize_gaps(cg, target_role, market_corpus=corpus)
    readiness = compute_role_readiness(cg, target_role, market_corpus=corpus, gap_analysis=gaps)
    pathways = compute_career_pathways(cg, target_role=target_role, market_corpus=corpus)
    recs = recommend_certifications_and_projects(cg, target_role, market_corpus=corpus)
    saturation = detect_certificate_saturation(cg)

    store = _career_store(user)
    active_roadmap = store.get_active_roadmap(user["id"])
    if not active_roadmap or not active_roadmap.get("milestones"):
        active_roadmap = store.generate_and_save_roadmap(
            user["id"],
            target_role,
            readiness["readiness_score"],
            gaps,
            recommender_output=recs,
            saturation_info=saturation,
        )

    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    try:
        tracker_rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    except Exception:
        tracker_rows = []

    tracker_diag = diagnose_application_outcomes(user["id"], cg, tracker_rows, market_corpus=corpus)

    try:
        drafts = _cv_draft_store(user).list()
    except Exception:
        drafts = []

    summary = {
        "verified_skills_count": len(cg.get("skill_matrix", [])),
        "work_history_count": len(cg.get("work_history", [])),
        "quantified_outcomes_count": sum(1 for w in cg.get("work_history", []) if w.get("quantified_impact")),
        "portfolio_projects_count": len(cg.get("portfolio_projects", [])),
        "education_count": len(cg.get("education_and_certifications", [])),
    }

    return jsonify({
        "success": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_role": target_role,
        "readiness": readiness,
        "gaps": gaps,
        "pathways": pathways,
        "recommendations": recs,
        "saturation": saturation,
        "roadmap": active_roadmap,
        "tracker_diagnostics": tracker_diag,
        "career_graph_summary": summary,
        "drafts": drafts,
    })


# ذاكرة قصيرة لحالة المسار المهني: الحساب يكلّف ٤٥–٥٦ ثانية (قياس حيّ)،
# والنتيجة لا تتغير بين ثانية وأخرى. الضربات المتكررة تُخدم من الذاكرة.
_HUB_CACHE_TTL_SECONDS = 1800
_HUB_CACHE: dict[str, tuple[float, dict]] = {}
_HUB_CACHE_DIR = ROOT / ".runtime" / "hub_cache"


def _hub_cache_file(user_id):
    try:
        _HUB_CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        return _HUB_CACHE_DIR / f"{hashlib.sha256(str(user_id).encode()).hexdigest()[:24]}.json"
    except OSError:
        return None


def _hub_cache_read(user_id):
    path = _hub_cache_file(user_id)
    if not path or not path.is_file():
        return None
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(blob.get("stored_at", 0)) > _HUB_CACHE_TTL_SECONDS:
            return None
        payload = blob.get("payload")
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _hub_cache_write(user_id, payload):
    path = _hub_cache_file(user_id)
    if not path:
        return
    try:
        path.write_text(json.dumps({"stored_at": time.time(), "payload": payload}, ensure_ascii=False),
                        encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


@app.route("/api/career/hub", methods=["GET"])
@login_required
def api_career_hub_cached(user):
    key = str(user["id"])
    now = time.time()
    hit = _HUB_CACHE.get(key)
    if hit and now - hit[0] < _HUB_CACHE_TTL_SECONDS:
        return jsonify(hit[1])
    persisted = _hub_cache_read(key)
    if persisted is not None:
        _HUB_CACHE[key] = (now, persisted)
        return jsonify(persisted)
    response = api_career_hub_get(user)
    try:
        payload = json.loads(response.get_data(as_text=True))
        _HUB_CACHE[key] = (now, payload)
        _hub_cache_write(key, payload)
    except (ValueError, TypeError):
        pass
    return response


@app.route("/api/career/simulate-role", methods=["POST"])
@login_required
def api_career_simulate_role(user):
    """CI-304: Instant 'Am I Ready for Role X?' Simulator."""
    payload = request.get_json(silent=True) or {}
    target_role = (payload.get("target_role") or "").strip()
    location = (payload.get("location") or "").strip()

    profile = _candidate_context(user)
    from career_engine import build_career_graph, simulate_role_readiness

    cg = profile.get("career_graph") or build_career_graph(profile)
    corpus = _market_corpus()
    simulation = simulate_role_readiness(cg, target_role, location=location, market_corpus=corpus)
    return jsonify({"success": True, "simulation": simulation})


@app.route("/api/career/reframe-experience", methods=["POST"])
@login_required
def api_career_reframe_experience(user):
    """CI-305: Transferable Experience-to-Value Reframer."""
    payload = request.get_json(silent=True) or {}
    target_role = (payload.get("target_role") or "").strip()

    profile = _candidate_context(user)
    if not target_role:
        target_role = (profile.get("target_roles") or [""])[0] or profile.get("title", "Software Engineer")

    from career_engine import build_career_graph, reframe_transferable_experience

    cg = profile.get("career_graph") or build_career_graph(profile)
    corpus = _market_corpus()
    reframing = reframe_transferable_experience(cg, target_role, market_corpus=corpus)
    items = reframing.get("reframed_items", [])
    for it in items:
        if "canonical_competency" not in it:
            it["canonical_competency"] = it.get("transferable_competency", target_role)
        if "source_evidence_id" not in it:
            it["source_evidence_id"] = it.get("evidence_id", "ev-exp")
    return jsonify({
        "success": True,
        "reframing": reframing,
        "reframed": {
            "reframed_evidence": items,
            **reframing,
        },
    })


@app.route("/api/career/advisor/chat", methods=["POST"])
@login_required
def api_career_advisor_chat(user):
    """CI-401: Multi-Turn Grounded Career Advisor Chat."""
    payload = request.get_json(silent=True) or {}
    message = (payload.get("message") or "").strip()
    session_id = (payload.get("session_id") or "").strip()
    target_role = (payload.get("target_role") or "").strip()
    language = payload.get("language") or "ar"

    if not message:
        return jsonify({"error": "Message text is required"}), 400

    profile = _candidate_context(user)
    if not target_role:
        target_role = (profile.get("target_roles") or [""])[0] or profile.get("title", "Software Engineer")

    store = _career_store(user)
    if session_id:
        session = store.get_advisor_session(user["id"], session_id)
        if not session:
            with store._connect() as conn:
                other_sess = conn.execute("SELECT user FROM advisor_sessions WHERE id=?", (session_id,)).fetchone()
            if other_sess and other_sess["user"] != user["id"]:
                return jsonify({"error": "Unauthorized access to advisor session", "code": "FORBIDDEN"}), 403
            session = store.get_or_create_advisor_session(user["id"], target_role)
    else:
        session = store.get_or_create_advisor_session(user["id"], target_role)

    session_id = session["id"]

    history = store.append_advisor_message(session_id, "user", message, user=user["id"])

    corpus = _market_corpus()
    from career_engine import (
        build_career_graph,
        categorize_gaps,
        compute_role_readiness,
        detect_certificate_saturation,
        diagnose_application_outcomes,
    )

    cg = profile.get("career_graph") or build_career_graph(profile)
    gaps = categorize_gaps(cg, target_role, market_corpus=corpus)
    readiness = compute_role_readiness(cg, target_role, market_corpus=corpus, gap_analysis=gaps)
    saturation = detect_certificate_saturation(cg)
    active_roadmap = store.get_active_roadmap(user["id"])

    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    try:
        tracker_rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    except Exception:
        tracker_rows = []
    tracker_diag = diagnose_application_outcomes(user["id"], cg, tracker_rows, market_corpus=corpus)

    grounded_context = {
        "target_role": target_role,
        "market_data_source": gaps.get("data_source", "unknown"),
        "observed_sample_size": gaps.get("sample_size", 0) if gaps.get("data_source") == "live_market_corpus" else 0,
        "readiness_score": readiness["readiness_score"],
        "fit_band": readiness["fit_band"],
        "top_gaps": [g["name"] for g in gaps.get("top_priority_gaps", [])[:3]],
        "mandatory_gaps": [g["name"] for g in gaps.get("mandatory_statutory_gaps", [])],
        "is_saturated": saturation.get("is_saturated", False),
        "active_milestones": [m["title_ar"] for m in ((active_roadmap or {}).get("milestones") or []) if m.get("status") == "todo"][:3],
        "tracker_breakdown": tracker_diag.get("status_breakdown", {}),
    }

    ai_success = False
    reply_data = None

    try:
        ai = _ai_service(user)
        ai_resp = ai.career_advisor_chat(
            user["id"],
            profile,
            conversation_history=history,
            grounded_context=grounded_context,
            language=language,
        )
        if ai_resp.get("ok") and ai_resp.get("data"):
            reply_data = ai_resp["data"]
            ai_success = True
    except Exception as exc:
        logger.warning("advisor_chat: AI call failed or unconfigured, falling back: %s", exc)

    if (not ai_success or not reply_data) and payload.get("require_ai") is True:
        return jsonify({"error": "المستشار غير متاح: تعذر الاتصال بمزود الذكاء الاصطناعي أو لم يُضبط." , "code": "AI_UNAVAILABLE"}), 503
    if not ai_success or not reply_data:
        reply_data = _deterministic_advisor_reply(
            message,
            target_role,
            readiness,
            gaps,
            saturation,
            active_roadmap,
            tracker_diag,
            language=language,
        )

    reply_text = reply_data.get("reply", "")
    metadata = {
        "evidence_ids": reply_data.get("evidence_ids", []),
        "market_facts_used": reply_data.get("market_facts_used", []),
        "suggested_actions": reply_data.get("suggested_actions", []),
        "is_ai": ai_success,
    }

    store.append_advisor_message(session_id, "assistant", reply_text, metadata=metadata, user=user["id"])

    def _extract_action_label(item):
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            return item.get("label") or item.get("label_ar") or item.get("title") or item.get("action_ar") or item.get("title_ar") or item.get("action") or str(item)
        return str(item)

    return jsonify({
        "success": True,
        "session_id": session_id,
        "reply": reply_text,
        "evidence_ids": metadata["evidence_ids"],
        "citations": metadata["evidence_ids"],
        "market_facts_used": metadata["market_facts_used"],
        "suggested_actions": metadata["suggested_actions"],
        "actionable_steps": [_extract_action_label(a) for a in metadata["suggested_actions"]],
        "suggested_questions": [_extract_action_label(a) for a in metadata["suggested_actions"]],
        "cautions": reply_data.get("cautions", []),
        "is_ai": ai_success,
    })


@app.route("/api/career/diagnostics", methods=["GET"])
@login_required
def api_career_diagnostics_get(user):
    """CI-402: Application Outcome & Rejection Diagnostics Loop."""
    profile = _candidate_context(user)
    from career_engine import build_career_graph, diagnose_application_outcomes

    cg = profile.get("career_graph") or build_career_graph(profile)
    corpus = _market_corpus()

    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    try:
        tracker_rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    except Exception:
        tracker_rows = []

    diag = diagnose_application_outcomes(user["id"], cg, tracker_rows, market_corpus=corpus)
    return jsonify({"success": True, "diagnostics": diag})


@app.route("/api/jobs/compare", methods=["POST"])
@login_required
def api_compare_jobs(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list) or not 2 <= len(payload["jobs"]) <= 4:
            raise ValueError("Select two to four jobs to compare")
        priorities = payload.get("priorities") or ""
        if not isinstance(priorities, str) or len(priorities) > 1000:
            raise ValueError("Comparison priorities must be at most 1000 characters")
        jobs = [_request_job({"job": raw}) for raw in payload["jobs"]]
        display_jobs = {}
        for job in jobs:
            identity = job_identity(job)
            display_jobs[identity] = {**job, "bookmark_id": identity}
            job.update({"id": identity, "job_id": identity})
        if len({job["id"] for job in jobs}) != len(jobs):
            raise ValueError("Choose distinct jobs to compare")
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    profile = _candidate_context(user)
    service = _ai_service(user)
    result = service.compare_jobs(user["id"], profile, jobs, priorities=priorities, language=payload.get("language", "ar"))
    local_fits = {job["id"]: _evaluate_for_user(user, job, semantic=False) for job in jobs}
    semantic = {row["job_id"]: row for row in result["data"]["comparisons"]} if result.get("ok") else {}
    comparisons = []
    for job in jobs:
        fit = local_fits[job["id"]]
        row = dict(semantic.get(job["id"]) or {})
        local_gates = {key: fit.get(key, "UNKNOWN") for key in ("eligibility_gate", "language_gate", "location_gate")}
        row.update({key: "FAIL" for key, value in local_gates.items() if value == "FAIL"})
        for key, value in local_gates.items():
            row.setdefault(key, value)
        blocked = any(row[key] == "FAIL" for key in local_gates)
        if blocked:
            row["score"] = None
            row["fit_band"] = "Blocked"
            row["score_source"] = "requirement_gate"
            row["scores"] = {key: None for key in ("technical", "experience", "behavioral", "career")}
        elif not semantic:
            row.update({"score": fit["score"], "fit_band": fit["fit_band"], "score_source": "local_estimate",
                        "scores": {"technical": fit["tech_score"], "experience": fit["exp_score"], "behavioral": None, "career": fit["career_score"]}})
        else:
            row["score_source"] = "ai_semantic" if row.get("score") is not None else "insufficient_evidence"
        shown_job = {**display_jobs[job["id"]]}
        shown_job["evaluation"] = {key: row[key] for key in local_gates}
        row.update({"job_id": job["id"], "job": shown_job})
        row.setdefault("strengths", fit["strengths"])
        row.setdefault("gaps", fit["gaps"])
        row.setdefault("tradeoffs", [])
        row.setdefault("best_for", "")
        row.setdefault("confidence", "low")
        comparisons.append(row)
    allowed = {row["job_id"] for row in comparisons if row["fit_band"] != "Blocked"}
    if result.get("ok"):
        order = [identity for identity in result["data"]["recommended_order"] if identity in allowed]
        data = {**result["data"], "comparisons": comparisons, "recommended_order": order}
    else:
        ordered = sorted([row for row in comparisons if row["job_id"] in allowed], key=lambda row: row["score"] or 0, reverse=True)
        arabic = payload.get("language", "ar") == "ar"
        data = {"comparisons": comparisons, "recommended_order": [row["job_id"] for row in ordered],
                "summary": "تعتمد المقارنة الأولية على مهاراتك وخبرتك المسجلة. تحليل المفاضلات التفصيلي يحتاج تفعيل المساعد الذكي." if arabic else "Initial comparison uses confirmed skills and experience. Detailed tradeoffs require AI analysis.",
                "questions_to_resolve": ["تحقق من اللغة المطلوبة والأهلية والراتب وترتيب العمل لكل وظيفة." if arabic else "Confirm required languages, eligibility, compensation and work arrangement from each posting."],
                "cautions": ["الدرجات المعروضة تقديرات محلية أولية." if arabic else "The displayed scores are preliminary local estimates."]}
    return jsonify({"ok": True, "data": data, "cached": bool(result.get("cached")), "ai": _ai_meta(result, service.status(user["id"]).get("enabled", False))})


@app.route("/api/search/refine", methods=["POST"])
@login_required
def api_refine_search(user):
    payload = request.get_json(silent=True)
    try:
        if not isinstance(payload, dict):
            raise ValueError("Search refinement options must be an object")
        text = payload.get("request_text") or ""
        if not isinstance(text, str) or len(text) > 2000:
            raise ValueError("Describe your search in up to 2000 characters")
        positions = normalize_queries(payload.get("positions") or [])
        if not text.strip() and not positions:
            positions = suggested_positions(load_profile(user), load_cv_data(user), _preference_store(user).memory())
        if not text.strip() and not positions:
            raise ValueError("Add a goal, a position or your profile to refine the search")
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    store = _preference_store(user)
    memory = store.memory()
    feedback = {"observed_interests": memory["roles"][:3], "last_search": store.preferences().get("last_search", {})}
    selected = payload.get("filters")
    if isinstance(selected, dict):
        filters = {}
        for key in ("remote", "seniority", "portal"):
            if isinstance(selected.get(key), str):
                filters[key] = selected[key][:100]
        if isinstance(selected.get("locations"), list):
            filters["locations"] = [item[:160] for item in selected["locations"][:4] if isinstance(item, str)]
        feedback["explicit_filters"] = filters
    result = _ai_service(user).refine_search(user["id"], _candidate_context(user), request_text=text, positions=positions,
                                             feedback=feedback, language=payload.get("language", "ar"))
    return jsonify(_ai_workflow_response(user, result))


@app.route("/api/salary", methods=["GET"])
@login_required
def api_salary(user):
    company = request.args.get("company", "").strip()
    cmd = ["python3", str(ROOT / "salary_lookup.py")]
    if company:
        cmd.extend([company, "--json"])
    else:
        cmd.append("--list-all")

    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=10)
        stdout = proc.stdout.strip()
        if proc.returncode:
            if company and not proc.stderr.strip() and stdout.startswith("No results found for '"):
                return jsonify({"matches": []})
            raise RuntimeError("Salary reference tool failed")
        if company:
            data = json.loads(stdout)
            if not isinstance(data, list):
                raise ValueError("Salary reference returned an invalid response")
            try:
                source_metadata = json.loads(SALARY_DATA.read_text(encoding="utf-8")).get("metadata", {})
            except (OSError, ValueError, AttributeError):
                source_metadata = {}
            source_metadata = {key: value for key, value in source_metadata.items()
                               if key in {"source", "index_baseline", "index_label", "baseline_description", "source_url", "as_of"}}
            return jsonify({"matches": data, "metadata": source_metadata, "source_verifiable": False})
        else:
            return jsonify({"output": stdout})
    except Exception:
        logger.exception("salary: lookup failed")
        return jsonify({"error": INTERNAL_ERROR}), 500


@app.get("/static/seertify/<name>")
def brand_asset(name):
    asset = BRAND_ASSETS.get(name)
    if asset is None:
        abort(404)
    return send_file(asset, mimetype="image/svg+xml")


@app.get("/favicon.ico")
@app.get("/static/favicon.svg")
def favicon():
    return brand_asset("app-icon.svg")


# UX v2 is an independent authenticated shell; the existing workspace stays intact.
_V2_TITLES = {"home": "الرئيسية", "jobs": "الوظائف", "resumes": "السير الذاتية",
              "applications": "طلباتي", "career": "المسار المهني", "profile": "الملف الشخصي",
              "settings": "الإعدادات", "admin": "الإدارة"}
_V2_JOB_TABS = [("recommended", "الموصى بها"), ("all", "كل الوظائف"), ("saved", "المحفوظة")]
_V2_CAREER_TABS = [("overview", "نظرة عامة"), ("skills", "المهارات"), ("roadmap", "خطة الطريق"),
                   ("paths", "المسارات"), ("market", "السوق"), ("salary", "الرواتب")]


@app.get("/app")
@login_required
def v2_index(user):
    return redirect(url_for("v2_page", page="home"))


def _v2_home_data(user):
    """Read the user's existing stores without generating plans or calling AI."""
    store = _preference_store(user)
    bookmarks = store.bookmarks()
    cvs = _cv_library(user).listing()["cvs"]
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    rows = sorted(rows, key=lambda row: row.get("drafted_at") or row.get("date") or "", reverse=True)
    roadmap = _career_store(user).get_active_roadmap(user["id"])
    choices = _recommendation_choices(user).list()
    draft_store = _cv_draft_store(user)
    drafts = [draft_store.get(draft["id"]) for draft in draft_store.list() if draft.get("target_pathway") == "market_recommendations"]
    applied_choices = {choice_id for draft in drafts for choice_id in (draft.get("recommendation_basis") or {}).get("accepted_selection_ids", [])}
    has_score = any(str(row.get("fit_rating") or "").strip() for row in rows) or any(j.get("fit_score") is not None for j in bookmarks)
    def old_draft(row):
        if str(row.get("status", "")).lower().strip() != "drafted":
            return False
        try:
            date = datetime.fromisoformat((row.get("drafted_at") or row.get("date") or "").replace("Z", "+00:00"))
            if date.tzinfo is None: date = date.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - date).total_seconds() >= 3 * 86400
        except (ValueError, TypeError):
            return False
    if not cvs: step = ("ارفع سيرتك", "/app/resumes")
    elif not has_score: step = ("قيّم وظيفة", "/app/jobs")
    elif any(old_draft(row) for row in rows): step = ("تابع طلبك", "/app/applications")
    elif any(c.get("status") == "accepted" and c.get("id") not in applied_choices for c in choices): step = ("طبّق توصية", "/app/career?tab=roadmap")
    else: step = ("ابحث عن فرص جديدة", "/app/jobs")
    milestones = (roadmap or {}).get("milestones", [])
    gap = next((m.get("closes_gap", "").split(":", 1)[-1] for m in milestones if m.get("closes_gap") and m.get("status") != "completed"), None)
    return {"step": step, "saved": len(bookmarks), "active": sum(str(r.get("status", "")).strip().lower() in _APPLIED_STATUSES for r in rows),
            "cvs": cvs, "rows": rows[:5], "overdue": any(old_draft(row) for row in rows), "roadmap": roadmap, "gap": gap}


def _v2_corpus_jobs(user):
    """Read the shared public corpus and apply the existing local fit evaluator."""
    corpus = _market_corpus()
    with corpus._connect() as db:
        rows = db.execute("""SELECT j.*, s.portal, s.identity AS source_identity FROM public_jobs j
            LEFT JOIN public_job_sources s ON s.rowid = (SELECT MIN(x.rowid) FROM public_job_sources x WHERE x.job_id=j.id)
            ORDER BY j.last_seen DESC""").fetchall()
    saved = {j['id']: j for j in _preference_store(user).bookmarks()}
    profile = _candidate_context(user)
    jobs = []
    for row in rows:
        job = dict(row)
        job['skills'] = json.loads(job.get('skills') or '[]')
        job['date'] = job.pop('posted_at')[:10]
        source_identity = job.pop('source_identity') or ''
        job['job_id'] = source_identity.split(':', 2)[-1] if source_identity.startswith('source:') else job['id']
        job['bookmark_id'] = job_identity(job)
        job['bookmarked'] = job['bookmark_id'] in saved
        jobs.append(job)
    return jobs, saved


def _v2_jobs_data(user):
    jobs, saved = _v2_corpus_jobs(user)
    # Saved postings can outlive the shared corpus.
    ids = {j['bookmark_id'] for j in jobs}
    for identity, job in saved.items():
        if identity not in ids:
            jobs.append({**job, 'bookmarked': True, 'bookmark_id': identity})
    args = request.args
    titles = [x.casefold() for x in args.getlist('title') if x.strip()]
    locations = [x.casefold() for x in args.getlist('location') if x.strip()]
    q = args.get('q', '').strip().casefold()
    portal = args.get('portal', '').strip().casefold()
    employment = args.get('employment', '').strip().casefold()
    remote = args.get('remote', '').strip().casefold() in ('1', 'true', 'on', 'yes')
    seniority = args.get('seniority', '').strip().casefold()
    if seniority not in ('', 'junior', 'mid', 'senior', 'lead'):
        seniority = ''
    try:
        limit = int(args.get('limit', '60'))
        limit = min(100, max(20, limit))
    except ValueError:
        limit = 60
    try:
        days = int(args.get('days', '0'))
        if days not in (0, 1, 7, 30): days = 0
    except ValueError:
        days = 0
    def matches(j):
        if titles and not any(x in j.get('title', '').casefold() for x in titles): return False
        if locations and not any(x in j.get('location', '').casefold() for x in locations): return False
        if q and q not in ' '.join(str(j.get(k) or '') for k in ('title', 'company', 'description', 'skills')).casefold(): return False
        if portal and portal != str(j.get('portal') or '').casefold(): return False
        if employment:
            patterns = {'full_time': r'\bfull[ -]time\b|دوام كامل', 'part_time': r'\bpart[ -]time\b|دوام جزئي', 'contract': r'\bcontract(?:or)?\b|عقد مؤقت', 'internship': r'\bintern(?:ship)?\b|تدريب تعاوني'}
            if employment not in patterns or not re.search(patterns[employment], j.get('description') or '', re.I): return False
        if remote:
            mode = str(j.get('work_mode') or '').casefold()
            blob = ' '.join(str(j.get(k) or '') for k in ('location', 'title', 'description')).casefold()
            if mode:
                if 'remote' not in mode:
                    return False
            else:
                if not re.search(r'\bremote\b|work from home|عن\s+بُ?عد', blob):
                    return False
                if re.search(r'\b(not|no)\s+remote\b|غير\s+عن\s+بُ?عد', blob):
                    return False
        if seniority:
            title = (j.get('title') or '').casefold()
            groups = {
                'junior': r'\bjunior\b|\bentry[- ]level\b|\bfresh graduate\b|مبتدئ|حديث التخرج',
                'mid': r'\bmid[- ]level\b|\bintermediate\b|متوسط\s+الخبرة',
                'senior': r'\bsenior\b|\bsr\.?\b|خبير|أخصائي أول',
                'lead': r'\blead\b(?!\s*generation)|\bprincipal\b|\bhead of\b|\bmanager\b|مدير|قائد',
            }
            if not re.search(groups[seniority], title):
                return False
        if days:
            try:
                if date.fromisoformat((j.get('date') or '')[:10]) < date.today() - timedelta(days=days): return False
            except ValueError: return False
        return True
    filtered = [j for j in jobs if matches(j)]
    recommended = filtered[:100]
    profile = _candidate_context(user)
    for job in recommended:
        job['fit_score'] = evaluate_job_match(job.get('title', ''), job.get('company', ''), job.get('description', ''), job.get('skills', []), profile, job_location=job.get('location', ''))['score']
    recommended = sorted(recommended, key=lambda j: j.get('fit_score') or 0, reverse=True)
    tab = args.get('tab', 'recommended')
    result = [j for j in filtered if j.get('bookmarked')] if tab == 'saved' else recommended if tab == 'recommended' else filtered
    try: offset = max(0, int(args.get('offset', '0')))
    except ValueError: offset = 0
    return {'results': result[offset:offset + limit], 'total': len(result), 'offset': offset, 'limit': limit, 'counts': {'recommended': len(recommended), 'all': len(filtered), 'saved': sum(bool(j.get('bookmarked')) for j in filtered)},
            'portals': sorted({j.get('portal') for j in jobs if j.get('portal')}), 'has_cv': _v2_has_cv(user)}


@app.get('/app/jobs/<job_id>')
@login_required
def v2_job_detail(job_id, user):
    if request.args.get('format') == 'json':
        jobs, saved = _v2_corpus_jobs(user)
        job = next((j for j in jobs if j['id'] == job_id), None)
        if not job:
            job = next((j for j in saved.values() if j.get('job_id') == job_id or j['id'] == job_id), None)
        if not job:
            return jsonify({'error': 'الوظيفة غير موجودة في المخزون أو المحفوظات'}), 404
        return jsonify({'job': job, 'has_cv': _v2_has_cv(user)})
    return v2_page.__wrapped__('jobs', user) if hasattr(v2_page, '__wrapped__') else v2_page('jobs')


def _v2_same_origin():
    from urllib.parse import urlsplit
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if not origin or request.headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    parsed = urlsplit(origin)
    return parsed.scheme in ("http", "https") and parsed.netloc == request.host and parsed.scheme == request.scheme


@app.post("/api/v2/resumes/preview")
@login_required
def v2_resume_preview(user):
    """Extract a document for review without adding it to any library."""
    from resume_documents import DocumentError, ingest_document
    from urllib.parse import urlsplit

    if not _v2_same_origin():
        return jsonify(error="Cross-site requests are not allowed."), 403
    uploaded = request.files.get("file")
    if not uploaded or not (uploaded.filename or "").lower().endswith((".pdf", ".docx")):
        return jsonify(error="Choose a PDF or DOCX file.", code="INVALID_DOCUMENT"), 400
    try:
        result = ingest_document(uploaded.read(5 * 1024 * 1024 + 1), uploaded.filename)
    except DocumentError as exc:
        return jsonify(error=str(exc), code=exc.code), exc.status
    response = jsonify(document=result["document"], extraction=result["extraction"])
    response.headers["Cache-Control"] = "no-store, private"
    return response


@app.get("/app/applications/<int:index>")
@login_required
def v2_application_detail(index, user):
    _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
    rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
    if index >= len(rows):
        abort(404)
    return v2_page.__wrapped__("applications", user)


@app.route("/api/v2/settings", methods=["GET", "POST"])
@login_required
def v2_settings(user):
    store = _preference_store(user)
    defaults = {"language": "ar", "theme": "auto", "reduce_motion": False}
    if request.method == "POST":
        if not _v2_same_origin():
            return jsonify(error="Cross-site requests are not allowed."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Invalid settings"}), 400
        for key, value in data.items():
            if key not in defaults or (key == "language" and value not in ("ar", "en")) or (key == "theme" and value not in ("light", "dark", "auto")) or (key == "reduce_motion" and not isinstance(value, bool)):
                return jsonify({"error": "Invalid setting: " + key}), 400
        for key, value in data.items():
            store.set_setting("v2_" + key, value)
    return jsonify({key: store.setting("v2_" + key, value) for key, value in defaults.items()})


@app.get("/app/<page>")
@login_required
def v2_page(page, user):
    if page not in _V2_TITLES:
        abort(404)
    if page == "admin" and not user.get("is_admin"):
        abort(403)
    if page == "jobs" and request.args.get("format") == "json":
        return jsonify(_v2_jobs_data(user))
    tabs = _V2_JOB_TABS if page == "jobs" else _V2_CAREER_TABS if page == "career" else []
    param = "tab"
    selected = request.args.get(param, request.args.get("sub", tabs[0][0])) if tabs else None
    if tabs and selected not in dict(tabs):
        selected = tabs[0][0]
    section_title = dict(tabs).get(selected, _V2_TITLES[page])
    message = "عرض البيانات غير متاح في هذه الواجهة بعد."
    if page == "jobs" and selected == "saved":
        count = len(_preference_store(user).bookmarks())
        message = "عدد الوظائف المحفوظة: %s" % count if count else "لا يوجد بعد"
    if page in {"home", "profile"}:
        profile = load_profile(user)
        message = profile.get("title") or profile.get("summary") or "لا يوجد بعد"
    elif page == "applications":
        _, tracker_csv, _ = get_user_workspace(user["id"], user["email"], user["name"])
        rows, _ = TrackerStore(tracker_csv, TRACKER_COLUMNS).snapshot()
        message = "عدد الطلبات المسجلة: %s" % len(rows) if rows else "لا يوجد بعد"
    return render_template_string((ROOT / "templates" / "ux_v2.html").read_text(encoding="utf-8"),
                                  page=page, title=_V2_TITLES[page], user=user, tabs=tabs,
                                  param=param, selected=selected, section_title=section_title, message=message,
                                  home=_v2_home_data(user) if page == "home" else None,
                                  drafts=_cv_draft_store(user).list() if page == "resumes" else [],
                                  v2_settings={k: _preference_store(user).setting("v2_" + k, v) for k, v in {"language": "ar", "theme": "auto", "reduce_motion": False}.items()},
                                  assistant_context=_v2_home_data(user))


@app.get("/jobs.html")
def legacy_jobs_html():
    return redirect(url_for("index", page="search"))


@app.route("/")
@app.get("/preview/<page>")
def index(page=None):
    if page is not None and page not in {"search", "evaluator", "bookmarks", "tracker", "salary", "career", "profile", "admin"}:
        return "Page not found", 404
    # الزائر غير المسجّل يرى صفحة التعريف — لا حساب ولا تسجيل مطلوب
    if page is None and not get_current_user() and request.args.get("app") != "1":
        return send_file(os.path.join(app.static_folder, "landing", "index.html"))
    return render_template_string(HTML_TEMPLATE, orbit_preview_page=page)


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl" class="dark{% if orbit_preview_page %} afaq-design{% endif %}">
<head>
  <link rel="icon" type="image/svg+xml" href="/static/seertify/app-icon.svg?v={{ asset_version }}">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
  <title>سيرتيفاي | Seertify</title>
  <link rel="preload" href="/static/redesign/fonts/plex-arabic-regular.woff2?v={{ asset_version }}" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="/static/redesign/fonts/plex-arabic-semibold.woff2?v={{ asset_version }}" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="/static/ui/vendor/webfonts/fa-solid-900.woff2?v={{ asset_version }}" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="/static/ui/utilities.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/ui/workspace-help.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/ui/vendor/css/fontawesome.css?v={{ asset_version }}">
  <style>
    i[class*="fa-"] { display: inline-block; width: 1em; height: 1em; text-align: center; line-height: 1; vertical-align: -0.125em; }
    .workspace-heading, .horizon-heading-copy { min-height: 120px; }
    body { font-family: 'Plex', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, system-ui, sans-serif; -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
    html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
    body { -webkit-overflow-scrolling: touch; }
    button, a, select, summary, [role="button"], [role="tab"] { -webkit-tap-highlight-color: transparent; }
    @media (max-width: 768px) {
      input:not([type="checkbox"]):not([type="radio"]), select, textarea { font-size: 16px !important; }
    }
    button:disabled { opacity: .55; cursor: wait; }
    .job-card { scroll-margin-top: 10rem; }
    .tab-btn { white-space: nowrap; flex-shrink: 0; }
    @media (max-width: 640px) {
      #appNav > div:first-child { padding-inline: 12px; }
      #appNav > div:first-child > div { min-height: 68px; height: auto; padding-block: 10px; flex-wrap: wrap; }
      #appNav > div:first-child > div > div { gap: 6px; margin: 0; }
      #appNav > div:first-child > div > div > * { margin: 0; }
      #userHeaderBadge { max-width: 100px; padding-inline: 6px; gap: 4px; }
      #userHeaderBadge > i, #headerAdminTag { display: none; }
      #langToggle { padding-inline: 8px; }
      #headerUserName { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    }

    *, *::before, *::after { box-sizing: border-box; }
    .skip-link { position: fixed; inset-block-start: -100px; inset-inline-start: 16px; z-index: 100; background: var(--surface); padding: 12px 20px; border-radius: 12px; }
    .skip-link:not(:focus) { width: 1px; height: 1px; padding: 0; overflow: hidden; clip-path: inset(50%); }
    .skip-link:focus { inset-block-start: 8px; }

    #ownerMonitoringBadge { background: rgba(200, 29, 37, 0.25); color: #ff9c9f; border: 1px solid rgba(255, 90, 95, 0.4); padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; margin-inline-start: auto; }

    .tab-content { min-width: 0; }
    .tab-content > .bg-white, .tab-content > details, .job-card { border-color: var(--line); box-shadow: 0 3px 16px rgb(15 23 42 / 3%); }
    .tab-content :is(input:not([type="checkbox"]):not([type="radio"]), select, textarea) { min-height: 46px; min-width: 0; max-width: 100%; border-color: var(--line); }
    .tab-content textarea { resize: vertical; }
    .tab-content :is(button, a) { touch-action: manipulation; }
    .tab-content :is(button, summary) { min-height: 40px; }
    .tab-content :is(p, h2, h3, a), .job-card { overflow-wrap: anywhere; }
    .tab-content .grid > *, .tab-content .flex > * { min-width: 0; }
    [role="dialog"] { padding: 20px; }
    [role="dialog"] > div { max-height: calc(100dvh - 40px); }
    #toast { max-width: calc(100vw - 32px); overflow-wrap: anywhere; }

    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { scroll-behavior: auto !important; transition: none !important; animation: none !important; } }

    /* Text contrast is consistent across both themes, including dynamic content. */
    .workspace-main .text-slate-400 { color: var(--muted); }
    .dark .workspace-main .text-slate-400, .dark .workspace-main .text-slate-500 { color: var(--muted); }
    .workspace-main [class~="text-[11px]"] { font-size: 12px; }
    .dark .workspace-main .text-red-600:not(.bg-red-50) { color: #fca5a5; }
    #profEmail { color: var(--muted); }
    #workspaceLoading { position: fixed; inset: 0; z-index: 45; display: grid; place-items: center; background: var(--canvas); }
    #workspaceLoading.hidden { display: none; }
    #workspaceLoading > div { text-align: center; padding: 24px; color: var(--muted); }
    /* Touch controls and document upload states. */
    .tab-content :is(button, summary, a), [role="dialog"] :is(button, input, select) { min-height: 44px; }
    .cv-upload-controls { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; align-items: center; }
    #cvFileInput { padding: 8px; min-height: 52px; }
    #cvFileInput::file-selector-button { margin-inline: 0 12px; padding: 10px 14px; border: 0; border-radius: 9px; background: var(--accent); color: white; cursor: pointer; }
    .upload-feedback { padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); font-size: 13px; overflow-wrap: anywhere; }
    .upload-feedback[data-state="error"] { border-color: #fca5a5; color: #b91c1c; background: #fef2f2; }
    .upload-feedback[data-state="success"] { border-color: #6ee7b7; color: #065f46; background: #ecfdf5; }
    .dark .upload-feedback[data-state="error"] { color: #fecaca; background: #450a0a; border-color: #991b1b; }
    .dark .upload-feedback[data-state="success"] { color: #a7f3d0; background: #022c22; border-color: #065f46; }
    #cvUploadSuccessActions { display: flex; gap: 10px; flex-wrap: wrap; margin-block-start: 10px; }
    #cvUploadSuccessActions.hidden { display: none; }
    #cvUploadSuccessActions button { padding: 10px 16px; border-radius: 10px; background: var(--accent); color: white; font-size: 13px; font-weight: 700; }
    #renameCVModal input { width: 100%; min-width: 0; padding: 12px; border-radius: 12px; border: 1px solid var(--line); background: var(--canvas); }
    #renameCVModal label { display: block; margin-block-end: 6px; font-size: 13px; font-weight: 700; }
    @media (max-width: 640px) {
      .cv-upload-controls { grid-template-columns: minmax(0, 1fr); }
      #cvUploadBtn { justify-content: center; min-height: 50px; width: 100%; }
      .cv-section-heading { flex-wrap: wrap; gap: 12px; }
      .cv-section-heading > div { flex-basis: 100%; }
      #trackerControls { flex-direction: column; align-items: stretch; }
      #trackerFilters { min-width: 0; width: 100%; flex-wrap: wrap; }
      #trackerFilters > div { flex-basis: 100%; }
      #trackerStatusFilter { width: 100%; }
      #trackerTable { display: block; text-align: start; }
      #trackerTable thead { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
      #trackerTable tbody { display: grid; gap: 14px; padding: 14px; }
      #trackerTable tr { display: block; border: 1px solid var(--line); border-radius: 14px; padding: 8px; background: var(--surface); }
      #trackerTable td { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 8px; min-width: 0; max-width: none; white-space: normal; overflow-wrap: anywhere; }
      #trackerTable td[data-label]::before { content: attr(data-label); color: var(--muted); font-size: 12px; font-family: 'Cairo', sans-serif; font-weight: 500; flex-shrink: 0; }
      #trackerTable td[colspan] { display: block; text-align: center; }
      #trackerTable select { max-width: 65%; }
      #trackerTable td button { width: 44px; }
      [role="dialog"] :is(input, select, textarea) { font-size: 16px; }
      #content-evaluator .pt-4.flex { flex-wrap: wrap; }
      #content-evaluator .pt-4.flex > button { flex-basis: 100%; justify-content: center; }
    }

    .multi-select-panel { position: absolute; inset-inline: 0; top: 100%; margin-block-start: 6px; z-index: 45; background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: 16px; box-shadow: 0 16px 48px rgb(15 23 42 / 14%); }
    /* عند فتح قائمة المسميات على شاشة صغيرة يتمدّد صف البحث داخل الشريط الثابت
       فيغطي القائمة ويمنع النقر على خياراتها. نجعل الشريط يمرّ مع الصفحة أثناء الفتح. */
    body.picker-open #appNav { position: static; }
    .multi-select-options { max-height: min(280px, 35dvh); overflow-y: auto; overscroll-behavior: contain; }
    .multi-select-option { display: flex; gap: 12px; align-items: center; min-height: 46px; padding: 8px; border-radius: 10px; cursor: pointer; font-size: 13px; overflow-wrap: anywhere; }
    #content-search label:has(input[type="checkbox"], input[type="radio"]) { min-height: 44px; cursor: pointer; }
    .multi-select-option:hover { background: var(--canvas); }
    .multi-select-option input { width: 18px; height: 18px; accent-color: var(--accent); flex-shrink: 0; }
    #rolePreview > span { max-width: 100%; overflow-wrap: anywhere; }
    #rolePreview button { width: 32px; flex-shrink: 0; }
    #locationDropdownTrigger { font-size: 14px; min-height: 46px; }
    @media (max-width: 640px) {
      #rolesDropdownPanel, #locationDropdownPanel { position: fixed; inset-inline: 12px; top: auto; bottom: max(12px, env(safe-area-inset-bottom)); width: auto; max-height: calc(100dvh - 24px); overflow-y: auto; z-index: 45; margin: 0; }
      #rolesDropdownPanel input, #locationDropdownPanel input[type="text"] { font-size: 16px; }
      #locationOptionsList { max-height: 35dvh; overscroll-behavior: contain; }
    }
  </style>
  <link rel="stylesheet" href="/static/ui/horizon-platform.css?v={{ asset_version }}">
  <script src="/static/ui/horizon-platform.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/recommendations.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/recommendation-choices.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/workspace-help.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/owner-monitoring.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/platform-diagnostics.js?v={{ asset_version }}" defer></script>
  {% if orbit_preview_page %}
  <meta name="orbit-preview-page" content="{{ orbit_preview_page }}">
  <link rel="stylesheet" href="/static/ui/afaq-design.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/ui/orbit-refinements.css?v={{ asset_version }}">
  <script src="/static/ui/afaq-design.js?v={{ asset_version }}" defer></script>
  <script src="/static/ui/orbit-pages.js?v={{ asset_version }}" defer></script>
  {% endif %}
  <link rel="stylesheet" href="/static/afq/fonts/tajawal.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/tokens.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/app.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/paper-skin.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/tour.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/onboarding.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/auth.css?v={{ asset_version }}">
  <link rel="stylesheet" href="/static/afq/seertify-logo.css?v={{ asset_version }}">
  <script src="/static/afq/enhance.js?v={{ asset_version }}" defer></script>
  <script src="/static/afq/tour.js?v={{ asset_version }}" defer></script>
  <script src="/static/afq/account.js?v={{ asset_version }}" defer></script>
  <script src="/static/afq/onboarding.js?v={{ asset_version }}" defer></script>
  <script src="/static/afq/auth.js?v={{ asset_version }}" defer></script>
</head>
<body data-workspace-tab="{{ orbit_preview_page or 'search' }}" class="bg-slate-50 dark:bg-slate-900 text-slate-800 dark:text-slate-100 min-h-screen transition-colors duration-200">

  <a href="#mainContent" class="skip-link" data-i18n="skipContent">انتقل إلى المحتوى</a>

  <div id="workspaceLoading" role="status" aria-live="polite"><div><i class="fa-solid fa-circle-notch fa-spin text-3xl text-brand-600 mb-3" aria-hidden="true"></i><p data-i18n="loadingWorkspace">جارٍ تجهيز مساحة عملك…</p></div></div>

  <!-- LOGIN OVERLAY MODAL -->
  <div id="loginOverlay" class="hidden fixed inset-0 z-50 flex items-center justify-center sft-auth" role="dialog" aria-modal="true" aria-labelledby="loginTitle" tabindex="-1">
    <div class="sft-auth__card">

      <aside class="sft-auth__aside" aria-hidden="true">
        <div class="sft-auth__brand seertify-logo seertify-logo--inverse">
          <span class="seertify-logo__wordmark"></span>
        </div>
        <div class="sft-auth__pitch">
          <h3>مسارك المهني،<br><em>بذكاء.</em></h3>
          <p>سيرة تُبنى بالدليل، ووظائف تُرشَّح لخبرتك، وخطاب جاهز — في مكان واحد.</p>
          <ul class="sft-auth__points">
            <li><i class="fa-solid fa-bolt"></i> تقييم سيرتك في ثوانٍ</li>
            <li><i class="fa-solid fa-crosshairs"></i> ترشيح مبني على سبب واضح</li>
            <li><i class="fa-solid fa-lock"></i> بياناتك تبقى لك</li>
          </ul>
        </div>
      </aside>

      <div class="sft-auth__main">
        <div class="sft-auth__head">
          <h2 id="loginTitle" class="sft-auth__title" data-i18n="static_0">تسجيل الدخول</h2>
          <p class="sft-auth__sub" id="sftAuthSub">أكمل من حيث توقفت — ملفك في انتظارك.</p>
        </div>

        <div class="sft-auth__tabs" role="tablist" aria-label="اختيار الدخول أو إنشاء حساب">
          <button type="button" class="sft-auth__tab" data-mode="login" role="tab" aria-selected="true">دخول</button>
          <button type="button" class="sft-auth__tab" data-mode="signup" role="tab" aria-selected="false">حساب جديد</button>
        </div>

        <div id="loginErrorAlert" class="hidden sft-auth__alert" role="alert" aria-live="assertive">
          <i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i>
          <span id="loginErrorText"></span>
        </div>

        <form id="loginForm" onsubmit="handleLogin(event)" novalidate>
          <div class="sft-field">
            <label class="sft-field__label" for="loginEmail">البريد الإلكتروني <span data-i18n="static_2"></span></label>
            <div class="sft-field__box">
              <input type="email" dir="ltr" id="loginEmail" required autocomplete="email" inputmode="email" placeholder="name@example.com" aria-describedby="loginEmailHint">
              <i class="fa-regular fa-envelope sft-field__icon" aria-hidden="true"></i>
            </div>
            <small class="sft-field__hint" id="loginEmailHint"></small>
          </div>

          <div class="sft-field">
            <label class="sft-field__label" for="loginPassword">كلمة المرور <span data-i18n="static_3"></span></label>
            <div class="sft-field__box">
              <input type="password" dir="ltr" id="loginPassword" required autocomplete="current-password" placeholder="اكتب كلمة المرور" aria-describedby="loginPassHint">
              <i class="fa-solid fa-lock sft-field__icon" aria-hidden="true"></i>
            </div>
            <small class="sft-field__hint" id="loginPassHint"></small>
          </div>

          <button type="submit" id="loginSubmitBtn" class="sft-submit">
            <span class="sft-spinner" aria-hidden="true"></span>
            <span data-i18n="static_4">دخول إلى النظام</span>
            <i class="fa-solid fa-arrow-left sft-submit__arrow" aria-hidden="true"></i>
          </button>
        </form>

        <form id="signupForm" onsubmit="handleSignup(event)" class="hidden" novalidate>
          <div class="sft-field">
            <label class="sft-field__label" for="signupName">الاسم الكامل</label>
            <div class="sft-field__box">
              <input id="signupName" autocomplete="name" required maxlength="200" placeholder="كما تحب أن نناديك" aria-describedby="signupNameHint">
              <i class="fa-regular fa-user sft-field__icon" aria-hidden="true"></i>
            </div>
            <small class="sft-field__hint" id="signupNameHint"></small>
          </div>

          <div class="sft-field">
            <label class="sft-field__label" for="signupEmail">البريد الإلكتروني</label>
            <div class="sft-field__box">
              <input id="signupEmail" type="email" dir="ltr" autocomplete="email" inputmode="email" required maxlength="254" placeholder="name@example.com" aria-describedby="signupEmailHint">
              <i class="fa-regular fa-envelope sft-field__icon" aria-hidden="true"></i>
            </div>
            <small class="sft-field__hint" id="signupEmailHint">سنرسل رسالة تحقق — لن نشارك بريدك.</small>
          </div>

          <div class="sft-field">
            <label class="sft-field__label" for="signupPassword">كلمة المرور <span>(٨ أحرف على الأقل)</span></label>
            <div class="sft-field__box">
              <input id="signupPassword" type="password" dir="ltr" autocomplete="new-password" required minlength="8" maxlength="1024" placeholder="اختر كلمة مرور قوية" aria-describedby="signupPassHint">
              <i class="fa-solid fa-lock sft-field__icon" aria-hidden="true"></i>
            </div>
            <small class="sft-field__hint" id="signupPassHint">٨ أحرف على الأقل، ويفضّل رمز أو رقم.</small>
          </div>

          <button type="submit" id="signupSubmitBtn" class="sft-submit">
            <span class="sft-spinner" aria-hidden="true"></span>
            <span>إنشاء الحساب وتسجيل الدخول</span>
            <i class="fa-solid fa-arrow-left sft-submit__arrow" aria-hidden="true"></i>
          </button>
        </form>

        <div class="sft-auth__foot">
          <button id="signupToggle" type="button" onclick="toggleSignup()" aria-controls="signupForm" aria-expanded="false" class="sft-auth__switch">أنشئ حساباً جديداً</button>
        </div>

        <p class="sft-auth__legal">
          بإنشاء حسابك أنت توافق على <a href="/terms.html" target="_blank" rel="noopener">الشروط</a> و<a href="/privacy.html" target="_blank" rel="noopener">سياسة الخصوصية</a>.
        </p>
      </div>
    </div>
  </div>

  <!-- Navigation Bar -->
  <nav id="appNav" class="bg-white dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 sticky top-0 z-40 shadow-sm">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
      <div class="flex items-center justify-between h-16">
        <div class="flex items-center space-x-3 space-x-reverse">
          <img class="seertify-nav-logo" src="/static/seertify/primary.svg?v={{ asset_version }}" width="114" height="40" alt="سيرتيفاي | Seertify">
          <div>
            <span id="aiStatusBadge" class="hidden sm:inline-flex text-xs px-2 py-0.5 ml-1 bg-indigo-100 dark:bg-indigo-900 text-indigo-700 dark:text-indigo-300 rounded-full font-medium" role="status">جاهز للبحث</span>
          </div>
        </div>

        <div class="afq-command"><label for="afqCommandSearch" class="sr-only">ابحث عن مسمى وظيفي</label><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i><input id="afqCommandSearch" type="search" autocomplete="off" placeholder="ابحث عن خطوتك القادمة…" aria-keyshortcuts="Meta+K Control+K"><kbd>⌘ K</kbd></div>
        <div class="afq-command-stats" aria-live="polite"><span><i class="fa-regular fa-bookmark" aria-hidden="true"></i><span data-afq-command-saved>فرصك المحفوظة</span></span><span><i class="fa-solid fa-list-check" aria-hidden="true"></i><span data-afq-command-tracked>طلباتك</span></span></div>
        <!-- Controls: User Badge, Language & Theme -->
        <div class="flex items-center space-x-3 space-x-reverse">
          <!-- Logged-in User Profile Badge -->
          <div id="userHeaderBadge" class="hidden items-center gap-2 px-3 py-1 bg-slate-100 dark:bg-slate-700 rounded-xl text-xs font-semibold">
            <i class="fa-solid fa-circle-user text-brand-600 text-base"></i>
            <span id="headerUserName" class="text-slate-800 dark:text-slate-200"></span>
            <span id="headerAdminTag" class="hidden bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 px-1.5 py-0.5 rounded text-[10px] font-bold">Admin</span>
            <button onclick="handleLogout()" class="text-red-500 hover:text-red-700 mr-1 p-1" title="تسجيل الخروج">
              <i class="fa-solid fa-right-from-bracket"></i>
            </button>
          </div>

          <button id="langToggle" onclick="toggleLanguage()" class="px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-700 transition">
            <i class="fa-solid fa-globe mr-1"></i> <span id="langText">English</span>
          </button>
          <button onclick="toggleDarkMode()" aria-label="تغيير المظهر" class="p-2 rounded-lg border border-slate-300 dark:border-slate-600 hover:bg-slate-100 dark:hover:bg-slate-700 transition text-slate-600 dark:text-slate-300">
            <i id="themeIcon" class="fa-solid fa-moon"></i>
          </button>
        </div>
      </div>
    </div>

    <div class="horizon-breadcrumb"><span data-i18n="horizonWorkspace">مساحتك المهنية</span><span aria-hidden="true"> / </span><span id="horizonBreadcrumb">اكتشف الفرص</span></div>
    <!-- Sub-Nav Tabs -->
    <div id="sectionNav">
      <div class="horizon-sidebar-brand seertify-logo" role="img" aria-label="سيرتيفاي | Seertify"><div class="seertify-logo__wordmark"></div></div>
      <p class="horizon-sidebar-label" data-i18n="horizonWorkspace">مساحتك المهنية</p>
      <div id="mainTabs" role="tablist" aria-label="أقسام المنصة" data-i18n-label="navigationSections" class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex space-x-1 space-x-reverse overflow-x-auto py-2">
        <div class="afq-nav-group" role="presentation"><span class="afq-group-label" data-afq-ar="رئيسي" data-afq-en="Main">رئيسي</span>
        <button onclick="switchTab('search')" id="tab-search" aria-selected="true" class="tab-btn active px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-magnifying-glass"></i>
          <span data-i18n="static_6">البحث عن الوظائف</span>
        </button>
        <button onclick="switchTab('bookmarks')" id="tab-bookmarks" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center gap-2 whitespace-nowrap">
          <i class="fa-regular fa-bookmark"></i><span data-i18n="savedJobs">الوظائف المحفوظة</span>
          <span id="bookmarksBadge" class="text-xs px-2 py-0.5 rounded-full">0</span>
        </button>
        <button onclick="switchTab('tracker')" id="tab-tracker" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-list-check"></i>
          <span data-i18n="static_8">متابعة الطلبات (خاص)</span>
          <span id="trackerBadge" class="text-xs px-2 py-0.5 rounded-full ml-1">0</span>
        </button>
        </div>
        <div class="afq-nav-group" role="presentation"><span class="afq-group-label" data-afq-ar="أدوات" data-afq-en="Tools">أدوات</span>
        <button onclick="switchTab('evaluator')" id="tab-evaluator" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-wand-magic-sparkles"></i>
          <span data-i18n="static_7">تقييم ومطابقة الوظيفة</span>
        </button>
        <button onclick="switchTab('salary')" id="tab-salary" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-money-bill-trend-up"></i>
          <span data-i18n="static_9">استعلام الرواتب</span>
        </button>
        <button onclick="switchTab('career')" id="tab-career" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-compass"></i>
          <span data-i18n="tabCareer">مساري المهني</span>
        </button>
        <a href="/resume-studio/visual" id="resumeStudioLink" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center gap-2">
          <i class="fa-solid fa-file-lines" aria-hidden="true"></i><span>استوديو السيرة · Resume Studio</span>
        </a>
        </div>
        <div class="afq-nav-group" role="presentation"><span class="afq-group-label" data-afq-ar="حساب" data-afq-en="Account">حساب</span>
        <button onclick="switchTab('profile')" id="tab-profile" class="tab-btn px-4 py-2 rounded-lg text-sm font-medium transition flex items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-user-gear"></i>
          <span data-i18n="static_10">الملف الشخصي والمهارات</span>
        </button>
        <button onclick="switchTab('admin')" id="tab-admin" class="tab-btn hidden px-4 py-2 rounded-lg text-sm font-bold transition items-center space-x-2 space-x-reverse">
          <i class="fa-solid fa-shield-halved"></i>
          <span data-i18n="static_11">الإدارة</span>
        </button>
        </div>
      </div>
      <div class="horizon-sidebar-note"><span aria-hidden="true">✳</span><p data-i18n="horizonSidebarNote">خطوتك القادمة، أكثر وضوحاً.</p><small data-i18n="horizonSidebarFoot">ابحث بوعي. اختر بثقة.</small></div>
    </div>
  </nav>

  <!-- Main Content Container -->
  <main id="mainContent" tabindex="-1" class="workspace-main">
    <div class="workspace-heading afq-bento">
      <div class="horizon-heading-copy afq-card afq-hero"><div class="afq-aurora" aria-hidden="true"></div><div class="horizon-kicker"><span></span><span data-i18n="horizonKicker">مساحة لخطوتك القادمة</span></div><h1 id="workspaceTitle">{% if not orbit_preview_page or orbit_preview_page == 'search' %}خبرتك تستحق&#10;فرصة تناسبها.{% else %}فرص كثيرة. مسار يشبهك.{% endif %}</h1><p id="workspaceDescription">{% if not orbit_preview_page or orbit_preview_page == 'search' %}ابحث بكل مرشحاتك، قارن ما يناسبك، وابنِ سيرة تعبّر عنك. خطوتك التالية تبدأ من هنا.{% else %}اجمع فرصك في مكان واحد، وافهم مدى توافقها معك.{% endif %}</p>
        {% if orbit_preview_page %}<div class="orbit-cv-shortcuts"><a id="orbitPrimaryAction" class="orbit-primary-link" href="#searchBasics" data-orbit-ar="ابحث عن وظيفة" data-orbit-en="Find a job">ابحث عن وظيفة</a><a id="orbitSecondaryAction" class="orbit-library-link" href="/resume-studio/visual?design=orbit" data-orbit-ar="بناء السيرة الذاتية" data-orbit-en="Build your resume">بناء السيرة الذاتية</a></div>{% endif %}
        <div class="horizon-heading-foot" data-i18n="horizonHeadingFoot">بحث أذكى. قرارات مدروسة.</div></div>
      {% if orbit_preview_page %}<div id="hero" class="hero orbit-scene-card"><div class="orbit-scene-stage" id="orbit-stage" data-afaq-scene data-scene-theme="auto" aria-hidden="true"><div class="aurora-fallback"></div><canvas id="aurora"></canvas><div class="orbit-scene-grid"></div><canvas id="constellation"></canvas></div><div class="scene-interface"><span class="scene-number" aria-hidden="true">01 — 03</span><span class="orbit-scene-label" data-afaq-ar="من خبرتك، تتشكّل الفرص" data-afaq-en="Experience becomes opportunity">من خبرتك، تتشكّل الفرص</span><div class="word-fallback" aria-hidden="true">سيرتيفاي</div><div class="word-caption"><span id="orbit-caption">من خبرتك تبدأ الاحتمالات.</span></div></div><div class="orbit-scene-footer"><div class="orbit-scene-controls"><button type="button" id="orbitMotion" data-afaq-motion-toggle aria-pressed="false"></button><button type="button" id="replay" data-afaq-replay aria-label="إعادة مشهد الحروف">↺</button><aside class="horizon-compass" aria-label="مسارك المهني" data-i18n-label="horizonCompassLabel"><div class="horizon-compass-top"><span><i></i><span data-i18n="horizonCompassLabel">بوصلة مسارك</span></span><small>YOUR NEXT CHAPTER / 01</small></div><h2 data-i18n="horizonCompassTitle">اختر خطوتك بثقة.</h2><p data-i18n="horizonCompassHelp">التوافق بداية القرار، والتفاصيل تكمله.</p><div class="horizon-stats"><div class="afq-card afq-stat"><i class="fa-regular fa-bookmark" aria-hidden="true"></i><strong id="horizonSavedCount" data-afq-counter>0</strong><span data-i18n="horizonSavedLabel">فرص محفوظة</span><p data-afq-saved-hint>احفظ فرصة من نتائج البحث لتعود إليها وتقارنها لاحقاً.</p></div><div class="afq-card afq-stat"><i class="fa-solid fa-list-check" aria-hidden="true"></i><strong id="horizonTrackedCount" data-afq-counter>0</strong><span data-i18n="horizonTrackedLabel">طلبات تتابعها</span><p data-afq-tracked-hint>أضف أول طلب إلى المتابعة لتعرف موعد خطوتك القادمة.</p></div><span class="horizon-compass-arrow" aria-hidden="true">↙</span></div><div class="horizon-compass-bottom" data-i18n="horizonCompassBottom">مساحتك تجمع البحث والمقارنة والتقديم.</div></aside></div></div></div>{% else %}<aside class="horizon-compass" aria-label="مسارك المهني" data-i18n-label="horizonCompassLabel"><div class="horizon-compass-top"><span><i></i><span data-i18n="horizonCompassLabel">بوصلة مسارك</span></span><small>YOUR NEXT CHAPTER / 01</small></div><h2 data-i18n="horizonCompassTitle">اختر خطوتك بثقة.</h2><p data-i18n="horizonCompassHelp">التوافق بداية القرار، والتفاصيل تكمله.</p><div class="horizon-stats"><div class="afq-card afq-stat"><i class="fa-regular fa-bookmark" aria-hidden="true"></i><strong id="horizonSavedCount" data-afq-counter>0</strong><span data-i18n="horizonSavedLabel">فرص محفوظة</span><p data-afq-saved-hint>احفظ فرصة من نتائج البحث لتعود إليها وتقارنها لاحقاً.</p></div><div class="afq-card afq-stat"><i class="fa-solid fa-list-check" aria-hidden="true"></i><strong id="horizonTrackedCount" data-afq-counter>0</strong><span data-i18n="horizonTrackedLabel">طلبات تتابعها</span><p data-afq-tracked-hint>أضف أول طلب إلى المتابعة لتعرف موعد خطوتك القادمة.</p></div><span class="horizon-compass-arrow" aria-hidden="true">↙</span></div><div class="horizon-compass-bottom" data-i18n="horizonCompassBottom">مساحتك تجمع البحث والمقارنة والتقديم.</div></aside>{% endif %}
      <article class="afq-card afq-activity">
        <div class="afq-card-heading"><h2 data-afq-ar="نشاطك الأخير" data-afq-en="Recent activity">نشاطك الأخير</h2><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i></div>
        <div class="afq-empty"><span class="afq-empty-icon" aria-hidden="true">↗</span><div><h3 data-afq-activity-title>ابدأ بفرصة تستحق اهتمامك</h3><p data-afq-activity-copy>ابحث عن مسمى يناسب خبرتك، ثم احفظ الفرص الواعدة. ستجد حصيلة الحفظ والمتابعة هنا.</p></div></div>
        <button type="button" class="afq-link" data-afq-search data-afq-ar="اكتشف الفرص ←" data-afq-en="Explore opportunities →">اكتشف الفرص ←</button>
      </article>
      <article class="afq-card afq-tasks" aria-labelledby="sftNextTitle">
        <div class="afq-card-heading">
          <h2 id="sftNextTitle" data-afq-ar="خطوتك القادمة" data-afq-en="Your next step">خطوتك القادمة</h2>
          <strong id="sftNextPercent" dir="auto">٠٪</strong>
        </div>
        <progress id="sftNextProgress" max="3" value="0" aria-labelledby="sftNextTitle"></progress>
        <p id="sftNextCount" role="status">٠ من ٣ خطوات مكتملة</p>
        <ul class="afq-step-list">
          <li class="afq-task" data-next-step="cv">
            <div>
              <h3 data-afq-ar="تقييم السيرة الذاتية" data-afq-en="CV assessment">تقييم السيرة الذاتية</h3>
              <span class="afq-step-status">غير مكتملة</span>
              <div id="sftNextAssessment" hidden>
                <p><span data-afq-ar="درجة السيرة" data-afq-en="CV score">درجة السيرة</span> <strong id="sftNextScore" dir="ltr"></strong></p>
                <p id="sftNextHint"></p>
              </div>
            </div>
            <div class="afq-step-actions">
              <button type="button" id="sftNextImprove" class="afq-step-action">ارفع سيرتك</button>
              <button type="button" class="afq-step-ignore" disabled>تجاهل</button>
            </div>
          </li>
          <li class="afq-task" data-next-step="profile">
            <div>
              <h3 data-afq-ar="الخبرة والمهارات" data-afq-en="Experience and skills">الخبرة والمهارات</h3>
              <span class="afq-step-status">غير مكتملة</span>
            </div>
            <div class="afq-step-actions">
              <button type="button" class="afq-step-action" data-afq-profile="profSkills">أضف بياناتك</button>
              <button type="button" class="afq-step-ignore" disabled>تجاهل</button>
            </div>
          </li>
          <li class="afq-task" data-next-step="target">
            <div>
              <h3 data-afq-ar="المسمى والموقع المفضّل" data-afq-en="Target role and preferred location">المسمى والموقع المفضّل</h3>
              <span class="afq-step-status">غير مكتملة</span>
            </div>
            <div class="afq-step-actions">
              <button type="button" class="afq-step-action" data-afq-profile="profTargetRoles">حدّد هدفك</button>
              <button type="button" class="afq-step-ignore" disabled>تجاهل</button>
            </div>
          </li>
        </ul>
      </article>
    </div>
    <dialog id="sftImproveDialog" aria-labelledby="sftImproveHeading">
      <h2 id="sftImproveHeading" data-afq-ar="كيف تريد تطوير سيرتك؟" data-afq-en="How would you like to improve your CV?">كيف تريد تطوير سيرتك؟</h2>
      <button type="button" id="sftImproveQuick" class="sft-cv-choice">
        <strong data-afq-ar="تحسين سريع" data-afq-en="Quick improvement">تحسين سريع</strong>
        <span data-afq-ar="احصل على مقترحات بعد مراجعة معلومات السيرة وتأكيدها." data-afq-en="Get suggestions after reviewing and confirming your CV details.">احصل على مقترحات بعد مراجعة معلومات السيرة وتأكيدها.</span>
      </button>
      <a id="sftImproveStudio" class="sft-cv-choice" href="/resume-studio/visual">
        <strong data-afq-ar="تعديل مخصّص" data-afq-en="Custom editing">تعديل مخصّص</strong>
        <span data-afq-ar="افتح سيرتك في الاستوديو وعدّل المحتوى والتصميم." data-afq-en="Open your CV in the studio to edit its content and design.">افتح سيرتك في الاستوديو وعدّل المحتوى والتصميم.</span>
      </a>
      <form method="dialog"><button data-afq-ar="إغلاق" data-afq-en="Close">إغلاق</button></form>
    </dialog>

    {% if orbit_preview_page %}<div class="orbit-utility-bar" id="orbitUtilityBar"></div>{% endif %}
    <div id="sessionStatus" class="hidden mb-4 p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 text-sm" role="status"></div>

    <aside id="comparisonPanel" class="hidden mb-5 p-5 bg-white dark:bg-slate-800 rounded-2xl border border-brand-200 dark:border-brand-800" aria-labelledby="comparisonTitle">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div><h2 id="comparisonTitle" class="font-bold" data-i18n="compareTitle">قارن الوظائف بملفك</h2><p id="comparisonSelectionCount" class="text-xs text-slate-500 mt-1" role="status"></p></div>
        <button onclick="clearComparison()" class="text-xs text-slate-500 hover:text-red-600" data-i18n="clearSelection">مسح الاختيار</button>
      </div>
      <div id="comparisonChoices" class="flex flex-wrap gap-2 my-3"></div>
      <label for="comparisonPriorities" class="block text-xs font-semibold mb-1" data-i18n="comparePriorities">ما الذي يهمك أكثر؟ (اختياري)</label>
      <input id="comparisonPriorities" maxlength="1000" class="w-full p-2 text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl" placeholder="الملاءمة لخبرتي، فرص التطور، العمل عن بُعد...">
      <div class="flex flex-wrap gap-3 items-center mt-3"><button id="compareJobsBtn" data-ai-request onclick="compareSelectedJobs()" disabled class="px-4 py-2 rounded-xl text-sm font-bold bg-brand-600 text-white disabled:opacity-50" data-i18n="compareAction">قارن الوظائف المختارة</button><p class="text-xs text-slate-500" data-i18n="aiClickOnly">يُطلب التحليل عند الضغط فقط. تعديل المسودات وتنزيلها لا يستهلك النموذج.</p></div>
      <p id="comparisonMethod" class="text-xs text-slate-500 mt-3" role="status"></p>
      <div id="comparisonResults" class="mt-3 overflow-x-auto"></div>
    </aside>

    <!-- 1. JOB SEARCH TAB -->
    <section id="content-search" class="tab-content block">
      <div class="horizon-search-panel bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 mb-6">
        <h2 class="text-lg font-bold text-slate-900 dark:text-white mb-4 flex items-center gap-2">
          <i class="fa-solid fa-filter text-brand-600"></i>
          <span data-i18n="static_12">محرك البحث عن الوظائف متعدد المصادر</span>
        </h2>
        
        <div id="searchBasics" class="grid grid-cols-1 md:grid-cols-4 gap-4 mb-4">
          <div>
            <label for="searchPortal" class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_13">بوابة الوظائف</label>
            <select id="searchPortal" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2.5 text-sm outline-none">
              <option value="all" selected data-i18n="allPortals">جميع البوابات (الافتراضي)</option>
              <option value="tanqeeb">🇸🇦 تنقيب — السعودية (عبر فهرس البحث)</option>
              <option value="bayt">🇸🇦 Bayt — السعودية</option>
              <option value="jadarat">🇸🇦 جدارات — السعودية (وظائف حكومية/رسمية)</option>
              <option value="freehire_sa">🇸🇦 Freehire — السعودية فقط</option>
              <option value="linkedin_sa">🇸🇦 LinkedIn — السعودية فقط</option>
              <option value="freehire" data-i18n="static_14">Freehire (عالمي / تقني / Remote)</option>
              <option value="linkedin" data-i18n="static_15">LinkedIn (عالمي / شامل)</option>
              <option value="jobindex" data-i18n="static_16">Jobindex (الدنمارك Jobindex.dk)</option>
              <option value="jobnet" data-i18n="static_17">Jobnet (بوابة الحكومة الدنماركية)</option>
              <option value="jobdanmark">Jobdanmark.dk</option>
              <option value="jobbank">Akademikernes Jobbank</option>
            </select>
          </div>

          <div class="md:col-span-2 relative" id="rolesDropdownContainer">
            <div class="flex items-center justify-between mb-1 gap-2">
              <label for="rolesDropdownTrigger" data-i18n="rolesLabel" class="block text-xs font-semibold text-slate-600 dark:text-slate-400">المسميات الوظيفية (متعدد)</label>
              <button type="button" id="clearRolesBtn" onclick="clearSearchRoles()" class="hidden text-xs text-brand-600 dark:text-brand-300" data-i18n="static_19">مسح الكل</button>
            </div>
            <input type="hidden" id="searchQuery" value="">
            <button type="button" id="rolesDropdownTrigger" onclick="toggleRolesDropdown(event)" aria-expanded="false" aria-controls="rolesDropdownPanel" aria-describedby="rolesHelp" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2.5 text-sm flex items-center justify-between gap-2">
              <span data-i18n="chooseRoles">اختر مسمى أو أكثر</span><span class="flex items-center gap-2"><span id="selectedRolesCount" class="hidden bg-brand-100 dark:bg-brand-950 text-brand-800 dark:text-brand-300 px-2 rounded-full text-xs">0</span><i class="fa-solid fa-chevron-down text-xs" aria-hidden="true"></i></span>
            </button>
            <div id="rolePreview" class="flex flex-wrap gap-1 mt-2" aria-live="polite"></div>
            <p id="rolesHelp" data-i18n="rolesHelp" class="text-xs text-slate-500 mt-1">اختر أكثر من مسمى من القائمة، أو اكتب مسمى جديداً وأضفه.</p>
            <div id="rolesDropdownPanel" class="hidden multi-select-panel" role="group" aria-labelledby="rolesDropdownTitle">
              <h3 id="rolesDropdownTitle" class="font-bold text-sm mb-3" data-i18n="chooseRoles">اختر مسمى أو أكثر</h3>
              <label for="roleSearchInput" class="sr-only" data-i18n="searchRoles">ابحث أو اكتب مسمى جديداً</label>
              <input id="roleSearchInput" type="text" maxlength="500" autocomplete="off" oninput="renderRoleOptions()" onkeydown="if(event.key==='Enter'){event.preventDefault();addCustomSearchRoles();}" class="w-full px-3 py-2 text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl mb-2">
              <div id="roleOptionsList" class="multi-select-options"></div>
              <button id="addCustomRoleBtn" type="button" onclick="addCustomSearchRoles()" class="hidden my-2 px-3 py-2 w-full text-start text-sm font-semibold rounded-xl bg-brand-50 dark:bg-brand-950 text-brand-700 dark:text-brand-300"><i class="fa-solid fa-plus" aria-hidden="true"></i> <span data-i18n="addTypedRoles">أضف ما كتبته إلى الاختيارات</span></button>
              <p id="rolesSelectionError" class="text-xs text-red-700 dark:text-red-300 my-2" role="alert"></p>
              <div class="flex justify-between items-center gap-2 pt-2 border-t border-slate-200 dark:border-slate-700"><span id="rolesSelectionSummary" class="text-xs text-slate-500" role="status"></span><button id="rolesDoneBtn" type="button" onclick="closeRolesDropdown(true)" class="px-5 py-2 rounded-xl bg-brand-600 text-white text-sm font-bold" data-i18n="selectionDone">تم الاختيار</button></div>
            </div>
          </div>

          <!-- Location Multi-Select Dropdown -->
          <div class="relative" id="locationDropdownContainer">
            <div class="flex items-center justify-between mb-1">
              <label for="locationDropdownTrigger" class="block text-xs font-semibold text-slate-600 dark:text-slate-400" data-i18n="static_18">
                الموقع / المدينة / الدولة (متعدد)
              </label>
              <button type="button" id="clearLocationsBtn" onclick="clearSelectedLocations(event)" class="text-[11px] text-brand-600 dark:text-brand-400 hover:underline hidden" data-i18n="static_19">
                مسح الكل
              </button>
            </div>
            
            <!-- Hidden input for backwards compatibility -->
            <input type="hidden" id="searchLocation" value="">

            <!-- Trigger Box -->
            <button type="button" id="locationDropdownTrigger" onclick="toggleLocationDropdown(event)" aria-expanded="false" aria-controls="locationDropdownPanel" class="w-full min-h-[42px] bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-1.5 text-xs flex items-center justify-between gap-2 cursor-pointer hover:border-brand-500 transition shadow-sm select-none">
              <span data-i18n="chooseLocations">اختر المدن أو الدول</span>
              <span class="flex items-center gap-1.5 flex-shrink-0 text-slate-400">
                <span id="selectedLocationsCountBadge" class="hidden text-[10px] font-bold bg-brand-100 text-brand-800 dark:bg-brand-950 dark:text-brand-300 px-1.5 py-0.5 rounded-full">0</span>
                <i class="fa-solid fa-chevron-down text-xs transition-transform duration-200" id="locationChevron"></i>
              </span>
            </button>
            <div id="selectedLocationsPills" class="flex flex-wrap items-center gap-1.5 max-h-20 overflow-y-auto py-0.5"></div>
            <p class="text-xs text-slate-500 mt-1" data-i18n="locationsHelp">اختر عدة مدن، أو اكتب مدينة أخرى ثم اضغط إضافة.</p>

            <!-- Dropdown Panel -->
            <div id="locationDropdownPanel" class="hidden absolute left-0 right-0 md:left-auto md:w-96 mt-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl p-3 z-50 text-xs">
              <!-- Search box inside dropdown -->
              <div class="relative mb-2.5">
                <input type="text" id="locationSearchInput" oninput="filterLocationOptions()" onkeydown="if(event.key==='Enter'){event.preventDefault();addCustomLocationFromSearch();}" aria-label="ابحث عن مدينة أو دولة" data-i18n-label="searchLocations" placeholder="ابحث عن مدينة أو دولة..." class="w-full bg-slate-100 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-700 rounded-xl pl-3 pr-8 py-2 text-xs outline-none focus:ring-2 focus:ring-brand-500">
                <i class="fa-solid fa-magnifying-glass absolute right-2.5 top-2.5 text-slate-400 text-xs"></i>
              </div>

              <!-- Quick Selection Pills -->
              <div class="flex flex-wrap gap-1 mb-2.5 pb-2 border-b border-slate-100 dark:border-slate-700">
                <span class="text-[10px] text-slate-400 font-semibold w-full mb-0.5" data-i18n="static_20">اختيار سريع:</span>
                <button type="button" onclick="quickToggleLocation('Remote', '🌐 عن بُعد')" class="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-brand-50 hover:text-brand-600 dark:bg-slate-700 dark:hover:bg-brand-950 text-[11px] transition">🌐 عن بُعد</button>
                <button type="button" onclick="quickToggleLocation('Riyadh', '🇸🇦 الرياض')" class="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-brand-50 hover:text-brand-600 dark:bg-slate-700 dark:hover:bg-brand-950 text-[11px] transition">🇸🇦 الرياض</button>
                <button type="button" onclick="quickToggleLocation('Jeddah', '🇸🇦 جدة')" class="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-brand-50 hover:text-brand-600 dark:bg-slate-700 dark:hover:bg-brand-950 text-[11px] transition">🇸🇦 جدة</button>
                <button type="button" onclick="quickToggleLocation('Dammam', '🇸🇦 الدمام')" class="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-brand-50 hover:text-brand-600 dark:bg-slate-700 dark:hover:bg-brand-950 text-[11px] transition">🇸🇦 الدمام</button>
                <button type="button" onclick="quickToggleLocation('Dubai', '🇦🇪 دبي')" class="px-2 py-0.5 rounded-lg bg-slate-100 hover:bg-brand-50 hover:text-brand-600 dark:bg-slate-700 dark:hover:bg-brand-950 text-[11px] transition">🇦🇪 دبي</button>
              </div>

              <!-- Scrollable Option Groups -->
              <div id="locationOptionsList" class="max-h-60 overflow-y-auto space-y-3 pr-1">
                <!-- Group: Remote -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <i class="fa-solid fa-globe text-brand-600"></i>
                    <span>نمط العمل عن بُعد</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="remote عن بعد عالمي worldwide">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Remote" data-label="عن بُعد (Remote)" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">عن بُعد (عالمي / Remote)</span>
                      </div>
                      <span class="text-[10px] text-brand-600 bg-brand-50 dark:bg-brand-950/60 px-1.5 py-0.5 rounded">عالمي</span>
                    </label>
                  </div>
                </div>

                <!-- Group: Saudi Arabia -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <span>🇸🇦 المملكة العربية السعودية</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="saudi arabia السعودية المملكة العربية السعودية ksa">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Saudi Arabia" data-label="السعودية (كافة المناطق)" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">السعودية (كافة المناطق)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="riyadh الرياض">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Riyadh" data-label="الرياض" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">الرياض (Riyadh)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="jeddah جدة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Jeddah" data-label="جدة" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">جدة (Jeddah)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="dammam الدمام">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Dammam" data-label="الدمام" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">الدمام (Dammam)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="khobar الخبر">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Khobar" data-label="الخبر" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">الخبر (Khobar)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="mecca makkah مكة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Mecca" data-label="مكة المكرمة" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">مكة المكرمة (Mecca)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="medina madinah المدينة المنورة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Medina" data-label="المدينة المنورة" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">المدينة المنورة (Medina)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                  </div>
                </div>

                <!-- Group: UAE -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <span>🇦🇪 الإمارات العربية المتحدة</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="uae united arab emirates الإمارات الامارات">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="United Arab Emirates" data-label="الإمارات (كافة المناطق)" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">الإمارات (كافة المناطق)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="dubai دبي">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Dubai" data-label="دبي" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">دبي (Dubai)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="abu dhabi أبوظبي ابوظبي">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Abu Dhabi" data-label="أبوظبي" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">أبوظبي (Abu Dhabi)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                  </div>
                </div>

                <!-- Group: Egypt -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <span>🇪🇬 مصر</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="egypt مصر">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Egypt" data-label="مصر (كافة المناطق)" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">مصر (كافة المناطق)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="cairo القاهرة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Cairo" data-label="القاهرة" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">القاهرة (Cairo)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="alexandria الإسكندرية الاسكندرية">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Alexandria" data-label="الإسكندرية" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">الإسكندرية (Alexandria)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                  </div>
                </div>

                <!-- Group: GCC & Arab -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <span>🌍 دول الخليج والدول العربية</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="qatar doha قطر الدوحة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Qatar" data-label="قطر / الدوحة" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇶🇦 قطر / الدوحة</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="kuwait الكويت">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Kuwait" data-label="الكويت" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇰🇼 الكويت</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="bahrain manama البحرين المنامة">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Bahrain" data-label="البحرين" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇧🇭 البحرين / المنامة</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="oman muscat عمان سلطنة عمان مسقط">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Oman" data-label="سلطنة عمان" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇴🇲 سلطنة عمان / مسقط</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="jordan amman الأردن الاردن عمان">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Amman" data-label="الأردن / عمان" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇯🇴 الأردن / عمان</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                  </div>
                </div>

                <!-- Group: Europe & International -->
                <div>
                  <div class="text-[11px] font-bold text-slate-400 mb-1 flex items-center gap-1">
                    <span>🌐 دول وبوابات عالمية</span>
                  </div>
                  <div class="space-y-0.5">
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="denmark الدنمارك danmark copenhagen كوبنهاغن">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Denmark" data-label="الدنمارك" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇩🇰 الدنمارك (Denmark)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="copenhagen københavn كوبنهاغن">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Copenhagen" data-label="كوبنهاغن" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇩🇰 كوبنهاغن (Copenhagen)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="united kingdom uk britain بريطانيا london لندن">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="London" data-label="لندن / بريطانيا" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇬🇧 بريطانيا / لندن (London)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">مدينة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="germany deutschland ألمانيا برلين berlin">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="Germany" data-label="ألمانيا" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇩🇪 ألمانيا (Germany)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                    <label class="flex items-center justify-between px-2.5 py-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700/60 cursor-pointer transition location-opt-row" data-search="united states usa أمريكا">
                      <div class="flex items-center gap-2">
                        <input type="checkbox" value="United States" data-label="أمريكا" onchange="handleLocationCheckboxChange(this)" class="rounded text-brand-600 focus:ring-brand-500 cursor-pointer location-checkbox">
                        <span class="text-slate-700 dark:text-slate-200 font-medium">🇺🇸 الولايات المتحدة (USA)</span>
                      </div>
                      <span class="text-[10px] text-slate-400">دولة</span>
                    </label>
                  </div>
                </div>
              </div>

              <!-- Button to add custom location if search term didn't match -->
              <div id="addCustomLocationContainer" class="hidden mt-2 pt-2 border-t border-slate-100 dark:border-slate-700">
                <button type="button" id="addCustomLocationBtn" onclick="addCustomLocationFromSearch()" class="w-full text-right py-1.5 px-3 rounded-xl bg-brand-50 hover:bg-brand-100 dark:bg-brand-950/60 text-brand-700 dark:text-brand-300 font-semibold text-xs flex items-center justify-between transition">
                  <span><i class="fa-solid fa-plus text-[10px] ml-1"></i> <span data-i18n="addTypedLocation">أضف الموقع المكتوب</span>: "<strong id='customLocationLabel'></strong>"</span>
                  <span class="text-[10px] bg-brand-200 dark:bg-brand-800 px-1.5 py-0.5 rounded">موقع إضافي</span>
                </button>
              </div>

              <!-- Footer with Apply button -->
              <div class="mt-2.5 pt-2 border-t border-slate-100 dark:border-slate-700 flex items-center justify-between">
                <span id="dropdownSelectedCount" class="text-[11px] text-slate-500">0 محدد</span>
                <button type="button" onclick="closeLocationDropdown(true)" class="bg-brand-600 hover:bg-brand-700 text-white font-bold py-1 px-4 rounded-xl text-xs transition shadow-sm" data-i18n="selectionDone">تم الاختيار</button>
              </div>
            </div>
          </div>
        </div>

        <details id="advancedSearch">
          <summary><i class="fa-solid fa-sliders" aria-hidden="true"></i><span data-i18n="advancedFilters">فلاتر وخيارات إضافية</span></summary>
        <div id="searchFilters" class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-5 gap-4 mb-4">
          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_21">نمط العمل</label>
            <select id="searchRemote" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="" data-i18n="static_22">الكل (All)</option>
              <option value="remote" data-i18n="static_23">عن بُعد (Remote)</option>
              <option value="hybrid" data-i18n="static_24">هجين (Hybrid)</option>
              <option value="onsite" data-i18n="static_25">حضوري (Onsite)</option>
            </select>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1">الجهة (اختياري)</label>
            <input id="searchCompany" type="text" list="companySuggestions" placeholder="اسم الجهة — مثال: alfanar"
                   class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            <datalist id="companySuggestions"></datalist>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_26">المستوى الوظيفي</label>
            <select id="searchSeniority" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="" data-i18n="static_27">الكل</option>
              <option value="junior" data-i18n="static_28">مبتدئ (Junior / Trainee)</option>
              <option value="middle" data-i18n="static_29">متوسط (Mid-level)</option>
              <option value="senior" data-i18n="static_30">خبير (Senior)</option>
              <option value="lead" data-i18n="static_31">قائد فريق (Lead / Principal)</option>
            </select>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_32">فلترة حسب التوافق مع سيرتي</label>
            <select id="searchMinScore" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="0" data-i18n="static_33">جميع النتائج</option>
              <option value="50" data-i18n="static_34">توافق 50%+ (متوسط فأعلى)</option>
              <option value="70" data-i18n="static_35">توافق 70%+ (جيد وقوي)</option>
              <option value="85" data-i18n="static_36">توافق 85%+ (أعلى تطابق)</option>
            </select>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_37">عدد النتائج</label>
            <select id="searchLimit" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="10" data-i18n="static_38">10 وظائف</option>
              <option value="20" selected data-i18n="static_39">20 وظيفة</option>
              <option value="40" data-i18n="static_40">40 وظيفة</option>
            </select>
          </div>

          <div>
            <label for="searchSort" class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="searchSortLabel">ترتيب النتائج</label>
            <select id="searchSort" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="auto" data-i18n="searchSortAuto">تلقائي حسب وضع البحث</option>
              <option value="newest" data-i18n="searchSortNewest">الأحدث أولاً</option>
              <option value="relevance" data-i18n="searchSortRelevance">الأعلى ملاءمة أولاً</option>
            </select>
          </div>


        </div>

        <div class="mb-3 text-xs"><label for="searchCVSelect" class="font-semibold block mb-1" data-i18n="selectedCV">السيرة المستخدمة في البحث والتحليل</label><select id="searchCVSelect" class="cv-context-select w-full sm:w-auto p-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600" onchange="selectCV(this.value)"><option value="">—</option></select><p id="searchCVContextNote" class="mt-1 text-slate-500" role="status"></p></div>
        <!-- Personalization & Mode Toggle Bar -->
        <div class="mb-3 p-3 bg-brand-50 dark:bg-slate-900 rounded-xl border border-brand-200 dark:border-brand-800 flex items-center justify-between flex-wrap gap-3 text-xs">
          <div class="flex items-center gap-4 flex-wrap">
            <span class="font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
              <i class="fa-solid fa-sliders text-brand-600"></i>
              <span data-i18n="static_42">وضع البحث المختار:</span>
            </span>
            <label class="inline-flex items-center gap-1.5 cursor-pointer font-medium text-slate-700 dark:text-slate-300">
              <input type="radio" name="searchModeOption" value="general" onchange="updateSearchModeUI()" class="text-brand-600 focus:ring-brand-500 cursor-pointer">
              <span data-i18n="static_43">بحث عام (شامل كل المواقع بدون فلترة لسيرتك)</span>
            </label>
            <label class="inline-flex items-center gap-1.5 cursor-pointer font-bold text-brand-700 dark:text-brand-300">
              <input type="radio" name="searchModeOption" value="tailored" checked onchange="updateSearchModeUI()" class="text-brand-600 focus:ring-brand-500 cursor-pointer">
              <span data-i18n="static_44">بحث مخصص (مطابقة بالمهارات، الخبرة، والموقع المفضل) ✨</span>
            </label>
          </div>
          <div class="flex items-center gap-3">
            <label class="inline-flex items-center gap-1.5 text-[11px] text-slate-600 dark:text-slate-400 cursor-pointer">
              <input type="checkbox" id="matchLocationPref" checked class="rounded text-brand-600 focus:ring-brand-500">
              <span data-i18n="static_45">تخصيص بحسب موقعي المفضل أيضاً</span>
            </label>
            <button type="button" onclick="quickApplyCVParams()" class="text-[11px] font-semibold text-brand-600 hover:underline flex items-center gap-1">
              <i class="fa-solid fa-arrows-rotate"></i>
              <span data-i18n="static_46">تعبئة تلقائية من سيرتي</span>
            </button>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 dark:border-slate-700/60 text-xs">
          <span class="text-slate-400 font-medium" data-i18n="static_47">كلمات سريعة:</span>
          <button onclick="setQuery('Python', 'Remote')" class="px-2.5 py-1 bg-slate-100 dark:bg-slate-700 hover:bg-brand-100 dark:hover:bg-brand-900 rounded-lg text-slate-600 dark:text-slate-300 transition">Python Remote</button>
          <button onclick="setQuery('Full Stack Developer', 'Remote')" class="px-2.5 py-1 bg-slate-100 dark:bg-slate-700 hover:bg-brand-100 dark:hover:bg-brand-900 rounded-lg text-slate-600 dark:text-slate-300 transition">Full Stack</button>
          <button onclick="setQuery('AI Engineer', '')" class="px-2.5 py-1 bg-slate-100 dark:bg-slate-700 hover:bg-brand-100 dark:hover:bg-brand-900 rounded-lg text-slate-600 dark:text-slate-300 transition">AI Engineer</button>
          <button onclick="setQuery('Data Engineer', '')" class="px-2.5 py-1 bg-slate-100 dark:bg-slate-700 hover:bg-brand-100 dark:hover:bg-brand-900 rounded-lg text-slate-600 dark:text-slate-300 transition">Data Engineer</button>
          <button onclick="setQuery('DevOps', 'Remote')" class="px-2.5 py-1 bg-slate-100 dark:bg-slate-700 hover:bg-brand-100 dark:hover:bg-brand-900 rounded-lg text-slate-600 dark:text-slate-300 transition">DevOps</button>
        </div>
        </details>
          <div class="search-actions">
            <button onclick="performSearch(false)" id="searchGeneralBtn" class="flex-1 bg-slate-100 hover:bg-slate-200 dark:bg-slate-700 dark:hover:bg-slate-600 text-slate-800 dark:text-slate-100 font-semibold py-2.5 px-3 rounded-xl transition flex items-center justify-center gap-1.5 text-xs border border-slate-300 dark:border-slate-600">
              <i class="fa-solid fa-globe"></i>
              <span data-i18n="static_41">بحث عام</span>
            </button>
            <button onclick="performSearch(true)" id="searchTailoredBtn" class="flex-1 bg-brand-600 hover:bg-brand-700 text-white font-bold py-2.5 px-3 rounded-xl shadow-md transition flex items-center justify-center gap-1.5 text-xs">
              <i class="fa-solid fa-wand-magic-sparkles"></i>
              <span data-i18n="personalSearch">بحث حسب ملفي واهتماماتي</span>
            </button>
          </div>
        <div class="mt-3 pt-3 border-t border-slate-100 dark:border-slate-700 flex flex-wrap items-center gap-3 text-xs">
          <button id="discoverForMeBtn" onclick="discoverForMe()" class="bg-brand-50 dark:bg-indigo-950 text-brand-700 dark:text-brand-300 px-4 py-2 rounded-xl font-bold flex items-center gap-2"><i class="fa-solid fa-compass"></i><span data-i18n="discoverForMe">اكتشف وظائف لي دون كتابة</span></button>
          <span id="personalizationHint" class="text-slate-500" role="status"></span>
          <div id="suggestedRoles" class="flex flex-wrap gap-1"></div>
        </div>
        <details class="mt-4 pt-4 border-t border-slate-200 dark:border-slate-700">
          <summary class="text-sm font-bold cursor-pointer text-brand-700 dark:text-brand-300" data-i18n="refineTitle">ساعدني في صياغة بحث أدق</summary>
          <label for="searchIntent" class="block text-xs text-slate-500 my-2" data-i18n="refineHelp">صف ما تبحث عنه، أو اتركه فارغاً لتحسين المسميات الحالية اعتماداً على ملفك. راجع الاقتراحات ثم ابحث.</label>
          <textarea id="searchIntent" maxlength="2000" rows="2" class="w-full p-3 rounded-xl text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea>
          <div class="flex flex-wrap items-center gap-3 mt-2"><button id="refineSearchBtn" data-ai-request disabled onclick="refineSearch()" class="px-4 py-2 bg-brand-50 dark:bg-indigo-950 text-brand-700 dark:text-brand-300 rounded-xl text-sm font-bold disabled:opacity-50" data-i18n="refineAction">اقتراح مسميات بحث أفضل</button><span data-i18n="refinePreserves" class="text-xs text-slate-500">تبقى المواقع والمرشحات ووضع البحث التي اخترتها كما هي.</span></div>
          <div id="searchRefinementBox" class="hidden mt-3 p-3 rounded-xl bg-slate-50 dark:bg-slate-900"><p id="searchRefinementMethod" class="text-xs text-slate-500 mb-2"></p><p id="searchRefinementReason" class="text-sm mb-2"></p><div id="searchRefinementRoles" class="flex flex-wrap gap-2"></div><div id="searchRefinementKeywordsBox" class="hidden mt-3"><p class="text-xs font-semibold mb-2" data-i18n="usefulSearchKeywords">كلمات تساعدك في البحث ومراجعة الإعلانات</p><div id="searchRefinementKeywords" class="flex flex-wrap gap-2"></div><p class="text-xs text-slate-500 mt-2" data-i18n="keywordsHelp">اقتراحات للبحث؛ لا تعني أنك تمتلك هذه المهارات. يُضاف إلى حقل البحث المسميات فقط.</p></div><p id="searchRefinementQuestions" class="text-xs text-slate-500 mt-2"></p><button id="useRefinedRolesBtn" onclick="applyRefinedRoles()" class="mt-3 px-3 py-2 rounded-lg bg-brand-600 text-white text-xs font-bold" data-i18n="useSuggestedRoles">استخدم هذه المسميات ثم ابحث</button></div>
        </details>
      </div>

      <div id="resultsCountBar" class="hidden flex items-center justify-between mb-4">
        <span id="resultsCountText" class="text-sm font-semibold text-slate-600 dark:text-slate-400"></span>
      </div>

      <details id="marketInsightsPanel" class="mb-5 p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
        <summary class="font-bold text-brand-700 dark:text-brand-300 cursor-pointer" data-i18n="marketTitle">ماذا تطلب الوظائف من مهارات وشهادات؟</summary>
        <p class="text-xs text-slate-500 mt-3" data-i18n="marketHelp">حلّل الإعلانات التي جمعتها المنصة. النتائج تصف عينة مرصودة، وليست السوق بأكمله. قارنها بالسيرة المختارة دون اعتبار المعلومات غير المذكورة مهارات لا تمتلكها.</p>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 mt-3"><div><label for="marketPositions" class="block text-xs font-semibold mb-1" data-i18n="marketRoles">المسميات المراد تحليلها (حتى 4)</label><input id="marketPositions" maxlength="500" class="w-full p-2 text-xs bg-slate-50 dark:bg-slate-900 rounded-xl border border-slate-300 dark:border-slate-600"></div><div><label for="marketLocations" class="block text-xs font-semibold mb-1" data-i18n="marketLocations">المواقع (حتى 4)</label><input id="marketLocations" maxlength="500" class="w-full p-2 text-xs bg-slate-50 dark:bg-slate-900 rounded-xl border border-slate-300 dark:border-slate-600"></div><div><label for="marketDays" class="block text-xs font-semibold mb-1" data-i18n="marketPeriod">الإعلانات المرصودة خلال</label><select id="marketDays" class="w-full p-2 text-xs bg-slate-50 dark:bg-slate-900 rounded-xl border border-slate-300 dark:border-slate-600"><option value="30" data-i18n="market30">30 يوماً</option><option value="90" selected data-i18n="market90">90 يوماً</option><option value="180" data-i18n="market180">180 يوماً</option></select></div></div>
        <div class="flex flex-wrap gap-2 mt-3"><button onclick="useSearchMarketFilters()" class="px-3 py-2 text-xs rounded-xl bg-slate-100 dark:bg-slate-700" data-i18n="marketUseSearch">استخدم مسميات البحث ومواقعه</button><button id="marketRefreshBtn" onclick="loadMarketInsights(false)" class="px-3 py-2 text-xs font-bold rounded-xl bg-brand-50 dark:bg-indigo-950 text-brand-700 dark:text-brand-300" data-i18n="marketRefresh">احسب الطلب والفجوات مجاناً</button><button id="marketAIInsightsBtn" data-ai-request disabled onclick="loadMarketInsights(true)" class="px-3 py-2 text-xs rounded-xl bg-brand-600 text-white disabled:opacity-50" data-i18n="marketAI">اقترح خطة تطوير ذكية لهذه العينة</button></div>
        <p id="marketContextLabel" class="text-xs text-slate-500 mt-2" role="status"></p><div id="marketInsightsBox" class="hidden mt-4"><p id="marketInsightsMethod" class="text-xs text-slate-500 mb-3"></p><div id="marketInsightsContent" class="space-y-4 text-sm"></div></div>
      </details>
      <div id="searchResultsGrid" class="horizon-job-feed grid grid-cols-1 gap-5"></div>
    </section>

    <section id="content-bookmarks" class="tab-content hidden">
      <div class="bg-white dark:bg-slate-800 rounded-2xl p-5 mb-5 border border-slate-200 dark:border-slate-700 flex flex-wrap justify-between items-center gap-3">
        <div><h2 class="font-bold text-lg" data-i18n="savedJobs">الوظائف المحفوظة</h2><p class="text-xs text-slate-500 mt-1" data-i18n="savedJobsHelp">احتفظ بالوظائف للعودة إليها لاحقاً. الحفظ لا يسجل تقديم طلب.</p></div>
        <label class="sr-only" for="bookmarkSearch" data-i18n="searchSaved">البحث في المحفوظات</label><input id="bookmarkSearch" oninput="renderBookmarks()" placeholder="البحث في المحفوظات..." class="bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm">
      </div>
      <div id="bookmarksGrid" class="horizon-job-feed grid grid-cols-1 gap-5"></div>
    </section>

    <!-- 2. JOB EVALUATOR & MATCHER TAB -->
    <section id="content-evaluator" class="tab-content hidden">
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div class="lg:col-span-5 bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
          <h2 class="text-lg font-bold text-slate-900 dark:text-white mb-2 flex items-center gap-2">
            <i class="fa-solid fa-wand-magic-sparkles text-brand-600"></i>
            <span data-i18n="static_48">تحليل ومطابقة الوظيفة</span>
          </h2>
          <p class="text-xs text-slate-500 dark:text-slate-400 mb-4" data-i18n="static_49">
            يقيم النظام الوظيفة مع ملفك الشخصي الخاص ويستخرج نقاط القوة ونسب التوافق.
          </p>

          <div class="space-y-4">
            <div><label for="evaluatorCVSelect" class="block text-xs font-semibold mb-1" data-i18n="selectedCV">السيرة المستخدمة في البحث والتحليل</label><select id="evaluatorCVSelect" onchange="selectCV(this.value)" class="cv-context-select w-full p-2 text-sm rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"><option value="">—</option></select></div>
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_50">المسمى الوظيفي</label>
              <input type="text" id="evalJobTitle" placeholder="مثال: Senior Python Engineer" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2.5 text-sm outline-none">
            </div>

            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_51">اسم الشركة</label>
              <input type="text" id="evalCompany" placeholder="مثال: Acme Corp" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2.5 text-sm outline-none">
            </div>

            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_52">الوصف الوظيفي والمتطلبات</label>
              <textarea id="evalJobDesc" rows="9" placeholder="الصق الوصف الوظيفي هنا..." class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm outline-none"></textarea>
              <p id="jobDetailStatus" class="hidden mt-2 text-xs text-slate-500" role="status"></p>
            </div>

            <button onclick="evaluateJob()" id="evalBtn" class="w-full bg-brand-600 hover:bg-brand-700 text-white font-semibold py-3 px-4 rounded-xl shadow-md transition flex items-center justify-center gap-2">
              <i class="fa-solid fa-chart-pie"></i>
              <span data-i18n="static_53">تحليل التوافق الآن</span>
            </button>
            <label class="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400"><input type="checkbox" id="semanticAnalysis" checked class="rounded text-brand-600"><span data-i18n="semanticAnalysis">تحليل ذكي مفصل عند الضغط على التقييم</span></label>
            <p id="aiCapabilityNote" class="text-xs text-slate-500" role="status"></p>
          </div>
        </div>

        <div class="lg:col-span-7 space-y-6">
          <div id="evalEmptyState" class="bg-white dark:bg-slate-800 rounded-2xl p-12 text-center border border-slate-200 dark:border-slate-700">
            <div class="w-16 h-16 mx-auto rounded-full bg-indigo-50 dark:bg-slate-700 flex items-center justify-center text-brand-600 mb-4 text-2xl">
              <i class="fa-solid fa-clipboard-check"></i>
            </div>
            <h3 class="text-base font-bold text-slate-800 dark:text-slate-200 mb-1" data-i18n="static_54">لم يتم إجراء تحليل بعد</h3>
            <p class="text-sm text-slate-500 dark:text-slate-400" data-i18n="static_55">اختر وظيفة من نتائج البحث واضغط على "تقييم"، أو الصق الوصف الوظيفي يدوياً.</p>
          </div>

          <div id="evalResultCard" class="hidden bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 space-y-6">
            <p id="evaluationMethod" class="text-xs text-slate-500" role="status"></p>
            <div class="flex items-center justify-between pb-6 border-b border-slate-100 dark:border-slate-700">
              <div>
                <span id="evalFitBandBadge" class="px-3 py-1 text-xs font-bold rounded-full"></span>
                <h3 id="evalResultJobTitle" class="text-xl font-bold text-slate-900 dark:text-white mt-1"></h3>
                <p id="evalResultCompany" class="text-sm text-slate-500 dark:text-slate-400"></p>
              </div>
              <div class="text-center">
                <div id="evalScoreNumber" class="text-4xl font-extrabold text-brand-600">--</div>
                <div class="text-xs text-slate-400 font-semibold" data-i18n="static_56">نسبة التوافق</div>
              </div>
            </div>

            <div class="grid grid-cols-3 gap-4">
              <div class="bg-slate-50 dark:bg-slate-900/60 p-3 rounded-xl text-center">
                <div class="text-xs text-slate-500 mb-1" data-i18n="static_57">التوافق التقني</div>
                <div id="evalTechScore" class="text-lg font-bold text-slate-800 dark:text-slate-200">0%</div>
              </div>
              <div class="bg-slate-50 dark:bg-slate-900/60 p-3 rounded-xl text-center">
                <div class="text-xs text-slate-500 mb-1" data-i18n="static_58">مستوى الخبرة</div>
                <div id="evalExpScore" class="text-lg font-bold text-slate-800 dark:text-slate-200">0%</div>
              </div>
              <div class="bg-slate-50 dark:bg-slate-900/60 p-3 rounded-xl text-center">
                <div class="text-xs text-slate-500 mb-1" data-i18n="static_59">المسار المهني</div>
                <div id="evalCareerScore" class="text-lg font-bold text-slate-800 dark:text-slate-200">0%</div>
              </div>
            </div>

            <div>
              <h4 class="text-sm font-bold text-emerald-600 dark:text-emerald-400 mb-2 flex items-center gap-2">
                <i class="fa-solid fa-circle-check"></i>
                <span data-i18n="static_60">نقاط القوة والتوافق</span>
              </h4>
              <ul id="evalStrengthsList" class="space-y-1.5 text-xs text-slate-600 dark:text-slate-300"></ul>
            </div>

            <div>
              <h4 class="text-sm font-bold text-amber-600 dark:text-amber-400 mb-2 flex items-center gap-2">
                <i class="fa-solid fa-triangle-exclamation"></i>
                <span data-i18n="static_61">الفجوات أو المتطلبات الناقصة</span>
              </h4>
              <ul id="evalGapsList" class="space-y-1.5 text-xs text-slate-600 dark:text-slate-300"></ul>
            </div>
            <div id="evaluationAdvice" class="hidden text-sm p-3 rounded-xl bg-brand-50 dark:bg-slate-900 whitespace-pre-line"></div>

            <div class="pt-4 border-t border-slate-100 dark:border-slate-700 flex gap-3">
              <button onclick="generateCoverLetter()" id="coverLetterBtn" class="flex-1 bg-brand-600 hover:bg-brand-700 text-white font-semibold py-2.5 px-4 rounded-xl text-sm transition flex items-center justify-center gap-2 shadow-sm">
                <i class="fa-solid fa-file-signature"></i>
                <span data-i18n="static_62">صياغة خطاب تقديم مخصص</span>
              </button>
              <button onclick="createApplicationPackage()" class="px-4 py-2 rounded-xl border">حزمة التقديم</button>
              <button onclick="saveCurrentToTracker()" class="bg-slate-100 dark:bg-slate-700 hover:bg-slate-200 dark:hover:bg-slate-600 text-slate-800 dark:text-slate-200 font-semibold py-2.5 px-4 rounded-xl text-sm transition flex items-center gap-2">
                <i class="fa-solid fa-bookmark"></i>
                <span data-i18n="static_63">حفظ في جدول تتبعي</span>
              </button>
            </div>
            <button onclick="prepareInterview()" id="interviewBtn" class="w-full py-2.5 px-4 rounded-xl border border-brand-300 dark:border-brand-800 text-brand-600 dark:text-brand-300 font-semibold text-sm"><i class="fa-solid fa-comments mr-1"></i><span data-i18n="prepareInterview">حضّر مقابلة لهذه الوظيفة</span></button>

            <div id="coverLetterBox" class="hidden mt-4 p-4 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
              <p id="coverLetterMethod" class="text-xs text-slate-500 mb-2"></p>
              <p id="coverLetterCautions" class="hidden mb-3 p-3 rounded-lg bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 text-xs whitespace-pre-line"></p>
              <div class="flex items-center justify-between mb-2">
                <h5 class="text-xs font-bold text-slate-700 dark:text-slate-300" data-i18n="static_64">مسودة خطاب التقديم</h5>
                <button onclick="copyCoverLetter()" class="text-xs text-brand-600 hover:underline"><i class="fa-regular fa-copy mr-1"></i>نسخ النص</button>
              </div>
              <textarea id="coverLetterText" rows="9" class="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg p-3 text-xs font-mono text-slate-800 dark:text-slate-200 outline-none"></textarea>
            </div>
            <div id="interviewBox" class="hidden p-4 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700"><h4 class="font-bold mb-2" data-i18n="interviewPreparation">تحضير المقابلة</h4><p id="interviewMethod" class="text-xs text-slate-500 mb-3"></p><div id="interviewContent" class="space-y-3 text-sm"></div></div>
          </div>
        </div>
      </div>
    </section>

    <!-- 3. APPLICATIONS TRACKER TAB (ISOLATED) -->
    <section id="content-tracker" class="tab-content hidden">
      <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 mb-6">
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-brand-600">
          <div class="text-xs text-slate-500 font-medium" data-i18n="static_65">إجمالي تقديماتي</div>
          <div id="statTotal" class="text-2xl font-bold text-slate-900 dark:text-white mt-1">0</div>
        </div>
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-slate-400">
          <div class="text-xs text-slate-500 font-medium" data-i18n="static_66">مسودات (Drafted)</div>
          <div id="statDrafted" class="text-2xl font-bold text-slate-900 dark:text-white mt-1">0</div>
        </div>
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-blue-500">
          <div class="text-xs text-slate-500 font-medium">قيد المتابعة (Active)</div>
          <div id="statActive" class="text-2xl font-bold text-blue-600 mt-1">0</div>
        </div>
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-amber-500">
          <div class="text-xs text-slate-500 font-medium">مقابلات (Interview)</div>
          <div id="statInterview" class="text-2xl font-bold text-amber-600 mt-1">0</div>
        </div>
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-purple-500">
          <div class="text-xs text-slate-500 font-medium">عروض (Offer)</div>
          <div id="statOffer" class="text-2xl font-bold text-purple-600 mt-1">0</div>
        </div>
        <div class="bg-white dark:bg-slate-800 p-4 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 border-l-4 border-l-emerald-500">
          <div class="text-xs text-slate-500 font-medium">تم التوظيف (Hired)</div>
          <div id="statHired" class="text-2xl font-bold text-emerald-600 mt-1">0</div>
        </div>
      </div>

      <div id="trackerControls" class="bg-white dark:bg-slate-800 rounded-2xl p-4 shadow-sm border border-slate-200 dark:border-slate-700 mb-6 flex flex-wrap items-center justify-between gap-4">
        <div id="trackerFilters" class="flex items-center gap-3 flex-1 min-w-[280px]">
          <div class="relative flex-1">
            <input type="text" id="trackerSearchInput" oninput="filterTrackerTable()" placeholder="بحث بالشركة أو المسمى الوظيفي..." class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl pl-3 pr-9 py-2 text-sm outline-none">
            <i class="fa-solid fa-magnifying-glass absolute right-3 top-3 text-slate-400"></i>
          </div>
          <select id="trackerStatusFilter" aria-label="حالة الطلب" data-i18n-label="static_72" onchange="filterTrackerTable()" class="bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            <option value="" data-i18n="static_67">جميع الحالات</option>
            <option value="drafted" data-i18n="statusDrafted">Drafted</option>
            <option value="applied" data-i18n="statusApplied">Applied</option>
            <option value="interview" data-i18n="statusInterview">Interview</option>
            <option value="offer" data-i18n="statusOffer">Offer</option>
            <option value="hired" data-i18n="statusHired">Hired</option>
            <option value="rejected" data-i18n="statusRejected">Rejected/Closed</option>
          </select>
        </div>

        <button onclick="openAddTrackerModal()" class="bg-brand-600 hover:bg-brand-700 text-white font-semibold py-2 px-4 rounded-xl text-sm transition flex items-center gap-2 shadow-sm">
          <i class="fa-solid fa-plus"></i>
          <span data-i18n="static_68">إضافة تقديم جديد</span>
        </button>
      </div>

      <div class="bg-white dark:bg-slate-800 rounded-2xl shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden">
        <div class="overflow-x-auto">
          <table id="trackerTable" role="table" class="w-full text-right text-sm">
            <thead class="bg-slate-50 dark:bg-slate-900/60 text-slate-500 dark:text-slate-400 text-xs font-semibold border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th class="py-3.5 px-4" data-i18n="static_69">التاريخ</th>
                <th class="py-3.5 px-4" data-i18n="static_70">الشركة</th>
                <th class="py-3.5 px-4" data-i18n="static_71">الوظيفة</th>
                <th class="py-3.5 px-4" data-i18n="static_72">الحالة</th>
                <th class="py-3.5 px-4">التقييم</th>
                <th class="py-3.5 px-4" data-i18n="static_74">ملاحظات</th>
                <th class="py-3.5 px-4 text-center" data-i18n="static_75">إجراءات</th>
              </tr>
            </thead>
            <tbody role="rowgroup" id="trackerTableBody" class="divide-y divide-slate-100 dark:divide-slate-700/60"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- 4. SALARY LOOKUP TAB -->
    <section id="content-salary" class="tab-content hidden">
      <div class="max-w-3xl mx-auto bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
        <h2 class="text-lg font-bold text-slate-900 dark:text-white mb-2 flex items-center gap-2">
          <i class="fa-solid fa-money-bill-trend-up text-brand-600"></i>
          <span data-i18n="static_76">أداة الاستعلام ومقارنة الرواتب</span>
        </h2>
        <p class="text-xs text-slate-500 dark:text-slate-400 mb-6" data-i18n="static_77">
          المؤشرات المحلية غير موثقة المصدر؛ 100 نقطة أساس في مجموعة البيانات وليست متوسط سوق مثبتًا أو مبلغ راتب.
        </p>

        <div class="flex gap-3 mb-6">
          <input type="text" id="salarySearchInput" placeholder="ادخل اسم الشركة (Novo Nordisk, Microsoft, LEGO, Google...)" class="flex-1 bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-4 py-2.5 text-sm outline-none">
          <button onclick="lookupSalary()" class="bg-brand-600 hover:bg-brand-700 text-white font-semibold px-5 py-2.5 rounded-xl text-sm transition" data-i18n="static_78">
            بحث
          </button>
        </div>

        <div id="salaryResultBox" class="space-y-4"></div>
      </div>
    </section>

    <!-- 4.5 CAREER INTELLIGENCE HUB (CI-303, CI-304, CI-305, CI-401, CI-402, CI-403) -->
    <section id="content-career" class="tab-content hidden">
      <div class="max-w-6xl mx-auto space-y-6">
        <aside class="p-5 rounded-2xl bg-brand-50 dark:bg-slate-800 border border-brand-200 dark:border-slate-700" aria-labelledby="careerGuideTitle">
          <h2 id="careerGuideTitle" class="font-bold" data-i18n="careerGuideTitle">ابدأ من هنا: كيف أستخدم مساري المهني؟</h2>
          <p class="text-sm mt-2" data-i18n="careerGuideIntro">١. راجع سيرتك والوظيفة المستهدفة. ٢. افهم ما يحتاج توثيقاً أو تعلّماً. ٣. نفّذ خطوة من خطة التطوير ثم حدّث التحليل.</p>
          <div class="flex flex-wrap gap-3 mt-3 text-xs font-bold">
            <button onclick="switchTab('profile')" class="px-3 py-2 rounded-lg bg-white dark:bg-slate-700">راجع سيرتي والوظيفة المستهدفة</button>
            <a href="#careerGapAnalysisContainer" class="px-3 py-2 rounded-lg bg-white dark:bg-slate-700">ما الذي أحتاج تحسينه؟</a>
            <a href="#roadmapMilestonesList" class="px-3 py-2 rounded-lg bg-white dark:bg-slate-700">ابدأ خطة التطوير</a>
          </div>
          <details class="mt-4 text-sm">
            <summary class="cursor-pointer font-bold" data-i18n="careerGuideDetails">دليل الأدوات ومعنى النتائج</summary>
            <dl class="grid grid-cols-1 md:grid-cols-2 gap-4 mt-3 text-xs leading-relaxed">
              <div><dt class="font-bold">درجة الجاهزية</dt><dd>تقدير من ١٠٠ يقارن المعلومات المسجلة بمتطلبات الدور. لا يمثل احتمال القبول؛ نقص التوثيق قد يخفضه. راجع مصدر البيانات أسفل الدرجة.</dd></div>
              <div><dt class="font-bold">نقاط القوة وما يحتاج تحسيناً</dt><dd>التصنيفات السبعة: قوة موثقة، مهارة تحتاج دليلاً، إنجاز يحتاج توضيح أثره، خبرة قابلة للنقل، مهارة تحتاج تعلّماً، مؤهل أو ترخيص، وخبرة أعمق. غياب المهارة عن السيرة لا يثبت أنك لا تمتلكها.</dd></div>
              <div><dt class="font-bold">وثّق إنجازاً من خبرتك</dt><dd>عند ظهور الزر، اذكر الموقف والمهمة وما فعلته والنتيجة (STAR). أضف الأرقام التي تستطيع إثباتها فقط، ثم راجع الصياغة قبل حفظها.</dd></div>
              <div><dt class="font-bold">الشهادات والمشاريع</dt><dd>اختر ما يعالج فجوة محددة. المشروع يثبت التطبيق العملي، والشهادة قد تدعم المعرفة أو الأهلية. تنبيه كثرة الشهادات يدعوك لموازنتها بأعمال تطبيقية مسجلة.</dd></div>
              <div><dt class="font-bold">اختبر جاهزيتك لوظيفة أخرى</dt><dd>اكتب مسمى وقارن النتيجة والخطوات المطلوبة. المحاكاة استكشافية؛ لا تغيّر وظيفتك المستهدفة أو سيرتك المحفوظة.</dd></div>
              <div><dt class="font-bold">أبرز صلة خبرتك بالوظيفة</dt><dd>راجع الخبرة الأصلية والصياغة المقترحة لتفهم المهارات القابلة للنقل. إعادة الصياغة لا تمنحك خبرة أو مؤهلاً جديداً.</dd></div>
              <div><dt class="font-bold">أربعة اتجاهات يمكنك مقارنتها</dt><dd>استمرار في تخصصك، انتقال لتخصص قريب، تقدم إلى مسؤولية أعلى، أو وظيفة وسيطة تمهّد للانتقال. مدد الاستعداد تقديرات إرشادية.</dd></div>
              <div><dt class="font-bold">خطة ١٤ / ٤٥ / ٩٠ يوماً</dt><dd>آفاق لتنظيم الأولويات وليست مواعيد مضمونة. سجّل الإكمال بعد تنفيذ المهمة؛ قد يلزم توثيق النتيجة في السيرة حتى يتغير التحليل. إعادة إنشاء الخطة قد تستبدل الخطة النشطة.</dd></div>
              <div><dt class="font-bold">المستشار ونتائج التقديم</dt><dd>اسأل مثلاً: «ما أول خطوة لتحسين جاهزيتي؟». توضح الشارة إن كان الرد ذكياً أو إرشاداً محلياً. تحليل الطلبات يستفيد من الحالات والملاحظات المسجلة ولا يثبت سبب الرفض وحده.</dd></div>
              <div><dt class="font-bold">مسودات السيرة لكل مسار</dt><dd>أنشئ نسخة موجهة، ثم راجع التعديلات ومصادر الادعاءات قبل التنزيل. المسودة مستقلة عن الأصل؛ فحص الإسناد يساعدك على المراجعة ولا يغني عنها.</dd></div>
            </dl>
          </details>
        </aside>
        <p id="careerLoadStatus" class="text-xs text-slate-500" role="status" aria-live="polite"></p>

        <!-- Executive Readiness Header & Health Check -->
        <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
          <div class="flex flex-col md:flex-row items-center justify-between gap-6">
            <div class="flex items-center gap-5">
              <div class="shrink-0 w-24 h-24 flex flex-col items-center justify-center rounded-2xl bg-brand-50 dark:bg-brand-950/40 border border-brand-200 dark:border-brand-800 p-2 text-center">
                <span id="careerReadinessScore" class="text-3xl font-black text-brand-600 dark:text-brand-400 leading-none">--</span>
                <span class="text-xs font-bold text-slate-500 dark:text-slate-400 mt-1.5 select-none" data-i18n="careerReadiness">جاهزية</span>
              </div>
              <div>
                <div class="flex items-center gap-2">
                  <span id="careerFitBand" class="px-3 py-1 rounded-full text-xs font-bold bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-200">جاري التحميل...</span>
                  <span id="careerRoleBadge" class="text-sm font-semibold text-slate-700 dark:text-slate-300">--</span>
                </div>
                <h2 class="text-xl font-bold text-slate-900 dark:text-white mt-1" id="careerReadinessJudgment">جاهزية المسار المهني</h2>
                <p class="text-xs text-slate-500 mt-1" id="careerProfileSummary">تقدير مبني على سيرتك المختارة وبيانات متطلبات الوظائف المتاحة.</p>
              </div>
            </div>
            <div class="flex flex-wrap gap-2">
              <button onclick="refreshCareerHub()" class="px-4 py-2 rounded-xl text-xs font-bold bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-200">
                <i class="fa-solid fa-arrows-rotate mr-1"></i> تحديث التحليل
              </button>
              <button onclick="document.getElementById('simRoleInput').focus()" class="px-4 py-2 rounded-xl text-xs font-bold bg-brand-600 text-white hover:bg-brand-700">
                <i class="fa-solid fa-bolt mr-1"></i> اختبر جاهزيتك لوظيفة أخرى
              </button>
            </div>
          </div>

          <!-- Certificate Saturation Alert (CI-403) -->
          <div id="careerSaturationAlert" class="hidden mt-5 p-4 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-700 flex items-start gap-3">
            <i class="fa-solid fa-triangle-exclamation text-amber-600 mt-0.5 text-lg"></i>
            <div class="flex-1">
              <h4 class="text-sm font-bold text-amber-900 dark:text-amber-200" id="saturationAlertTitle">هل تحتاج تطبيقاً عملياً أكثر من شهادة إضافية؟</h4>
              <p class="text-xs text-amber-800 dark:text-amber-300 mt-1" id="saturationAlertText"></p>
            </div>
          </div>

          <!-- Application Outcome Diagnostic Alert (CI-402) -->
          <div id="careerOutcomeAlert" class="hidden mt-4 p-4 rounded-xl bg-purple-50 dark:bg-purple-950/40 border border-purple-300 dark:border-purple-700 flex items-start gap-3">
            <i class="fa-solid fa-magnifying-glass-chart text-purple-600 mt-0.5 text-lg"></i>
            <div class="flex-1">
              <h4 class="text-sm font-bold text-purple-900 dark:text-purple-200">ماذا نتعلم من نتائج طلباتك؟</h4>
              <p class="text-xs text-purple-800 dark:text-purple-300 mt-1" id="careerOutcomeText"></p>
            </div>
          </div>
        </div>

        <!-- Gap Analysis Component (CI-201, REM-208) -->
        <div id="careerGapAnalysisContainer" class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
          <div class="flex flex-col md:flex-row md:items-center justify-between gap-3 mb-4">
            <div>
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-list-check text-brand-600"></i>
                <span>نقاط قوتك وما يحتاج تحسيناً</span>
              </h3>
              <p class="text-xs text-slate-500 mt-1">ابدأ بما يحتاج توثيقاً في سيرتك، ثم بما يحتاج تعلّماً أو خبرة إضافية. الأرقام بجوار التصنيفات هي عدد العناصر.</p>
            </div>
            <div id="careerGapCountBadges" class="flex flex-wrap gap-1.5 text-xs">
              <!-- Dynamically rendered G1-G7 badges -->
            </div>
          </div>
          <div id="careerGapList" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            <!-- Dynamically rendered top priority gap cards with Elicitation button -->
          </div>
        </div>

        <!-- Recommendations Component: Certifications & Portfolio Projects (CI-202, REM-208) -->
        <div id="careerRecommendationsContainer" class="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <!-- Certifications -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
            <h3 class="font-bold text-base text-slate-900 dark:text-white mb-3 flex items-center gap-2">
              <i class="fa-solid fa-certificate text-brand-600"></i>
              <span>شهادات قد تدعم هدفك</span>
            </h3>
            <div id="careerCertRecommendationsList" class="space-y-3 max-h-96 overflow-y-auto">
              <!-- Dynamically populated certifications with eligibility badges -->
            </div>
          </div>

          <!-- Portfolio Projects -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
            <h3 class="font-bold text-base text-slate-900 dark:text-white mb-3 flex items-center gap-2">
              <i class="fa-solid fa-laptop-code text-brand-600"></i>
              <span>مشاريع تثبت مهاراتك عملياً</span>
            </h3>
            <div id="careerProjectRecommendationsList" class="space-y-3 max-h-96 overflow-y-auto">
              <!-- Dynamically populated portfolio projects -->
            </div>
          </div>
        </div>

        <!-- 4 Subsections Grid -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">

          <!-- 1. Instant Role Simulator (CI-304) -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
            <div class="flex items-center justify-between mb-4">
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-gauge-high text-brand-600"></i>
                <span>اختبر جاهزيتك لوظيفة أخرى</span>
              </h3>
              <span class="text-xs text-slate-400">مقارنة محلية</span>
            </div>
            <div class="space-y-3">
              <div class="flex gap-2">
                <input aria-label="المسمى الوظيفي المراد اختباره" maxlength="150" id="simRoleInput" type="text" placeholder="المسمى الوظيفي المستهدف (مثل: Data Scientist)" class="flex-1 p-2 text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl" />
                <button onclick="runRoleSimulation()" class="px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-xl text-xs font-bold">
                  محاكاة
                </button>
              </div>
              <div id="simResultBox" class="hidden p-4 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-700 space-y-2">
                <!-- Dynamically populated simulation result -->
              </div>
            </div>
          </div>

          <!-- 2. Transferable Experience Reframer (CI-305) -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
            <div class="flex items-center justify-between mb-4">
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-wand-magic-sparkles text-brand-600"></i>
                <span>أبرز صلة خبرتك بالوظيفة</span>
              </h3>
              <span class="text-xs text-slate-400">يعرض مصدر الصياغة</span>
            </div>
            <p class="text-xs text-slate-500 mb-3">اعرض كيف ترتبط خبرتك الحالية بالوظيفة المستهدفة، مع مقارنة الصياغة المقترحة بالنص الأصلي.</p>
            <button id="reframeBtn" onclick="reframeExperience()" class="px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-700 dark:hover:bg-slate-600 text-slate-800 dark:text-slate-200 rounded-xl text-xs font-bold mb-3">
              <i class="fa-solid fa-language mr-1"></i> اعرض الصياغة المقترحة لخبراتي
            </button>
            <div id="reframerResultBox" class="max-h-60 overflow-y-auto space-y-2 text-xs">
              <p class="text-slate-400 text-center py-4">اضغط لعرض الصياغة المقترحة ومصدرها في خبرتك.</p>
            </div>
          </div>

          <!-- 3. Four Career Pathways (CI-301) -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 lg:col-span-2">
            <h3 class="font-bold text-base text-slate-900 dark:text-white mb-3 flex items-center gap-2">
              <i class="fa-solid fa-route text-brand-600"></i>
              <span>أربعة اتجاهات لمسارك المهني</span>
            </h3>
            <div id="careerPathwaysGrid" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              <!-- Dynamically populated pathways -->
            </div>
          </div>

          <!-- 4. Actionable 3-Horizon Roadmap (CI-302) -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
            <div class="flex items-center justify-between mb-3">
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-calendar-check text-brand-600"></i>
                <span>خارطة طريق التطوير (14 / 45 / 90 يوماً)</span>
              </h3>
              <button onclick="generateFreshRoadmap()" class="text-xs text-brand-600 hover:underline">إنشاء خطة محدثة</button>
            </div>
            <div id="roadmapMilestonesList" class="space-y-2 max-h-96 overflow-y-auto">
              <!-- Dynamically populated milestones -->
            </div>
          </div>

          <!-- 5. Grounded Career Advisor (CI-401) -->
          <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 flex flex-col h-[460px]">
            <div class="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-700">
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-comments text-brand-600"></i>
                <span>اسأل مستشارك المهني</span>
              </h3>
              <span id="advisorStatusBadge" class="text-[10px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 font-bold">جاهز</span>
            </div>
            <div id="advisorChatLog" class="flex-1 overflow-y-auto p-3 space-y-3 text-xs">
              <div class="p-3 bg-brand-50 dark:bg-slate-900 rounded-xl text-slate-700 dark:text-slate-300">
                مرحباً بك! أنا مستشارك المهني المسند إلى بيانات سوق العمل وملفك الشخصي. اسألني عن أفضل مسار لك، أو كيف تسد فجواتك، أو جاهزيتك لمسمى وظيفي معين.
              </div>
            </div>
            <div id="advisorActionPills" class="flex flex-wrap gap-1 p-2 border-t border-slate-100 dark:border-slate-700/50">
              <!-- Action pills -->
            </div>
            <div class="p-2 border-t border-slate-200 dark:border-slate-700 flex gap-2">
              <input aria-label="سؤالك للمستشار المهني" maxlength="2000" id="advisorInput" type="text" placeholder="اكتب سؤالك المهني هنا..." onkeydown="if(event.key==='Enter') sendAdvisorMessage()" class="flex-1 p-2 text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl" />
              <button onclick="sendAdvisorMessage()" class="px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-xl text-xs font-bold">
                إرسال
              </button>
            </div>
          </div>

        </div>

        <!-- CV Drafts & Entailment Verification (CI-302, CI-404, REM-208) -->
        <div id="careerCvDraftsContainer" class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div>
              <h3 class="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-file-signature text-brand-600"></i>
                <span>مسودة سيرة لكل مسار</span>
              </h3>
              <p class="text-xs text-slate-500 mt-1">أنشئ مسودة موجهة ثم راجع تغييراتها ومصادر المعلومات قبل استخدامها.</p>
            </div>
            <button onclick="createNewPathDraft()" class="px-3 py-1.5 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-bold self-start sm:self-auto">
              <i class="fa-solid fa-plus mr-1"></i> مسودة سيرة جديدة
            </button>
          </div>
          <div id="careerDraftsList" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            <!-- Dynamically populated drafts with view diff button -->
          </div>
        </div>

      </div>
    </section>

    <!-- 5. CANDIDATE PROFILE TAB (ISOLATED) -->
    <section id="content-profile" class="tab-content hidden">
      <div class="bg-white dark:bg-slate-800 rounded-2xl p-5 border border-slate-200 dark:border-slate-700 mb-5">
        <h3 class="font-bold mb-3" data-i18n="personalizationSettings">التخصيص من نشاطي</h3>
        <label class="flex items-center gap-2 text-sm"><input id="personalizationEnabled" type="checkbox" checked onchange="savePersonalizationPreference()" class="rounded text-brand-600"><span data-i18n="learnFromActivity">تعلم اهتماماتي من الوظائف التي أشاهدها وأحفظها وأتقدم لها</span></label>
        <div class="flex flex-wrap items-center gap-3 mt-3 text-xs"><span id="historySummary" class="text-slate-500"></span><button onclick="resetPersonalizationHistory()" class="text-red-600 hover:underline" data-i18n="resetHistory">مسح سجل التخصيص</button></div>
      </div>
      <div class="max-w-3xl mx-auto bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700">
        <h2 class="text-lg font-bold text-slate-900 dark:text-white mb-2 flex items-center gap-2">
          <i class="fa-solid fa-user-gear text-brand-600"></i>
          <span>الملف الشخصي والمهارات (خاص بحسابك فقط)</span>
        </h2>
        <p class="text-xs text-slate-500 dark:text-slate-400 mb-6">
          تُحفظ هذه التخصيصات والمهارات وسيرتك الذاتية بشكل معزول تماماً ومحمي داخل حسابك الشخصي (لا يمكن لأي مستخدم آخر رؤيتها أو التأثير عليها).
        </p>

        <!-- CV Upload & Analysis Card -->
        <div class="mb-8 p-5 bg-brand-50 dark:bg-slate-900 rounded-2xl border border-brand-200 dark:border-brand-800">
          <div class="cv-section-heading flex items-start justify-between gap-4 mb-3">
            <div>
              <h3 class="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <i class="fa-solid fa-file-pdf text-brand-600"></i>
                <span>تخصيص الوظائف والبحث بواسطة السيرة الذاتية (CV)</span>
              </h3>
              <p class="text-xs text-slate-600 dark:text-slate-400 mt-1">
                ارفع سيرتك لاستخراج معلوماتها وتخصيص البحث محلياً. يمكنك طلب مراجعة ذكية أو مسودة جديدة عند الحاجة.
              </p>
            </div>
            <span class="inline-flex items-center gap-1 text-[11px] font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 px-2.5 py-1 rounded-full whitespace-nowrap">
              <i class="fa-solid fa-shield-halved"></i>
              <span>خاص بحسابك</span>
            </span>
          </div>

          <!-- Privacy Clarification Banner -->
          <div class="mb-4 p-3 bg-white/70 dark:bg-slate-800/70 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 flex items-center gap-2.5">
            <i class="fa-solid fa-lock text-emerald-600 text-sm"></i>
            <div>
              <strong>سيرتك وملفك خاصان بحسابك.</strong>
              عند طلب تحليل ذكي، تُرسل المعلومات اللازمة للتحليل إلى مزود النموذج. تُحفظ المسودة منفصلة عن سيرتك الأصلية لتراجعها وتعدلها.
            </div>
          </div>

          <!-- Active CV Status (shown if CV uploaded) -->
          <div class="mb-4 p-3 rounded-xl bg-white dark:bg-slate-800 space-y-2">
            <label for="profileCVSelect" class="block text-xs font-bold" data-i18n="cvLibrary">مكتبة سيرتي — اختر السيرة المستخدمة</label>
            <select id="profileCVSelect" class="cv-context-select w-full p-2 text-sm rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900" onchange="selectCV(this.value)"><option value="">—</option></select>
            <p class="text-xs text-slate-500" data-i18n="cvContextHelp">اختر سيرة لكل مسار مهني. البحث والتقييم والمسودات تستخدم السيرة المختارة، وتبقى بقية السير محفوظة.</p>
            <div class="flex flex-wrap gap-2"><button id="renameCVBtn" onclick="renameSelectedCV()" class="px-3 py-2 text-xs rounded-lg bg-slate-100 dark:bg-slate-700" data-i18n="renameCV">عدّل اسم السيرة ومسارها</button><button id="downloadOriginalCVBtn" onclick="downloadOriginalCV()" class="px-3 py-2 text-xs rounded-lg bg-slate-100 dark:bg-slate-700" data-i18n="downloadOriginalCV">نزّل السيرة الأصلية</button></div>
            <button id="confirmCVBtn" type="button" onclick="reviewSelectedCV()" class="px-3 py-2 text-sm rounded-lg border">مراجعة حقائق السيرة وتأكيدها</button>
            <div class="border rounded-xl p-3 my-3">
              <p>نشرة تيليجرام اليومية: حتى 5 وظائف مطابقة فقط، دون بيانات السيرة.</p>
              <span id="telegramDigestStatus"></span>
              <button type="button" onclick="telegramDigestAction('link')" class="p-2 border rounded">ربط تيليجرام</button>
              <button type="button" onclick="telegramDigestAction('confirm')" class="p-2 border rounded">تأكيد الربط</button>
              <button type="button" onclick="telegramDigestAction('unsubscribe')" class="p-2 border rounded">إلغاء الاشتراك</button>
              <a id="telegramDigestLink" target="_blank" rel="noopener noreferrer" hidden>افتح تيليجرام واضغط Start</a>
            </div>
            <dialog id="cvConfirmationDialog" class="p-6 rounded-xl max-w-2xl"><h3>تأكيد حقائق السيرة</h3><p>راجع المعلومات المعروضة قبل اعتماد هذه النسخة.</p><pre id="cvConfirmationFacts" class="whitespace-pre-wrap text-sm max-h-96 overflow-auto"></pre><button type="button" onclick="confirmSelectedCV()">أؤكد صحة هذه المعلومات</button><button type="button" onclick="document.getElementById('cvConfirmationDialog').close()">إلغاء</button></dialog>
            <p id="cvContextStatus" class="text-xs text-brand-700 dark:text-brand-300" role="status"></p>
          </div>
          <div id="cvActiveStatusBox" class="hidden mb-4 p-4 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700">
            <div class="flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-100 dark:border-slate-700/60">
              <div class="flex items-center gap-3">
                <div class="w-10 h-10 rounded-xl bg-brand-100 dark:bg-brand-900/50 text-brand-600 flex items-center justify-center text-lg">
                  <i class="fa-solid fa-file-circle-check"></i>
                </div>
                <div>
                  <h4 id="cvFilename" class="text-sm font-bold text-slate-900 dark:text-white"></h4>
                  <div class="text-[11px] text-slate-500 flex items-center gap-2 mt-0.5">
                    <span id="cvUploadDate"></span>
                    <span>•</span>
                    <span id="cvFileSize"></span>
                  </div>
                </div>
              </div>
              <div class="flex items-center gap-2">
                <button onclick="applyCVSearchKeywords()" class="px-3 py-1.5 text-xs font-semibold bg-brand-600 hover:bg-brand-700 text-white rounded-lg transition flex items-center gap-1 shadow-sm">
                  <i class="fa-solid fa-magnifying-glass"></i>
                  <span>البحث بوظائف سيرتي</span>
                </button>
                <button onclick="deleteUserCV()" class="px-3 py-1.5 text-xs font-semibold bg-red-50 hover:bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300 rounded-lg transition flex items-center gap-1">
                  <i class="fa-regular fa-trash-can"></i>
                  <span>حذف السيرة</span>
                </button>
              </div>
            </div>

            <!-- CV Extracted Highlights -->
            <div class="pt-3 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div class="p-2 bg-slate-50 dark:bg-slate-900/50 rounded-lg">
                <span class="text-slate-400 block text-[10px]">المسمى المستخرج:</span>
                <span id="cvExtractedTitle" class="font-bold text-slate-800 dark:text-slate-200">—</span>
              </div>
              <div class="p-2 bg-slate-50 dark:bg-slate-900/50 rounded-lg">
                <span class="text-slate-400 block text-[10px]">سنوات الخبرة المقدرة:</span>
                <span id="cvExtractedExp" class="font-bold text-slate-800 dark:text-slate-200">—</span>
              </div>
              <div class="p-2 bg-slate-50 dark:bg-slate-900/50 rounded-lg">
                <span class="text-slate-400 block text-[10px]">المستوى الوظيفي:</span>
                <span id="cvExtractedSeniority" class="font-bold text-slate-800 dark:text-slate-200 capitalize">—</span>
              </div>
            </div>

            <!-- Suggested Queries from CV -->
            <div id="cvQueriesContainer" class="mt-3 pt-3 border-t border-slate-100 dark:border-slate-700/60">
              <span class="text-[11px] font-semibold text-slate-500 block mb-1.5">كلمات بحث مقترحة ومستخرجة من سيرتك:</span>
              <div id="cvQueriesList" class="flex flex-wrap gap-1.5"></div>
            </div>
          </div>

          <!-- File Upload Input Area -->
          <div class="space-y-3">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3"><div><label for="cvUploadName" class="block text-xs font-semibold mb-1" data-i18n="cvName">اسم السيرة (اختياري)</label><input id="cvUploadName" maxlength="100" class="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-800 text-xs" placeholder="Data engineer / مدير مشروع"></div><div><label for="cvUploadRoles" class="block text-xs font-semibold mb-1" data-i18n="cvRoles">مسميات هذه السيرة (اختياري، حتى 4)</label><input id="cvUploadRoles" maxlength="500" class="w-full px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-800 text-xs" placeholder="Data Engineer, Analytics Engineer"></div></div>
            <label class="flex gap-2 items-center text-xs"><input id="cvActivateUpload" type="checkbox" checked class="rounded text-brand-600"><span data-i18n="cvActivateUpload">استخدم السيرة الجديدة بعد رفعها</span></label>
            <label for="cvFileInput" class="block text-xs font-semibold" data-i18n="chooseCVFile">ملف السيرة الذاتية</label>
            <div class="cv-upload-controls">
              <input type="file" id="cvFileInput" aria-describedby="cvUploadHelp cvUploadFeedback" onchange="cvFileChanged()" accept=".pdf,.docx,.txt,.md,.tex,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain" class="block w-full text-xs text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-brand-600 file:text-white hover:file:bg-brand-700 cursor-pointer border border-slate-300 dark:border-slate-600 rounded-xl bg-white dark:bg-slate-800">
              <button onclick="uploadCV()" id="cvUploadBtn" class="bg-brand-600 hover:bg-brand-700 text-white font-semibold py-2 px-5 rounded-xl text-xs transition shadow-sm flex items-center gap-1.5 whitespace-nowrap">
                <i class="fa-solid fa-cloud-arrow-up"></i>
                <span data-i18n="static_86">رفع وتحليل السيرة</span>
              </button>
            </div>
            <p id="cvUploadHelp" class="text-xs text-slate-500" data-i18n="cvUploadHelp">PDF، DOCX، TXT، MD، TEX — حتى 5 ميجابايت. اختر ملفاً يحتوي على نص قابل للقراءة.</p>
            <div id="cvUploadFeedback" class="upload-feedback hidden" role="status" aria-live="polite"></div>
            <div id="cvUploadSuccessActions" class="hidden"><button type="button" onclick="searchFromUploadedCV()" data-i18n="cvSearchNext">ابحث باستخدام سيرتي المختارة</button></div>
            <p class="text-xs text-slate-500" data-i18n="cvAddHelp">كل رفع يضيف سيرة جديدة؛ لا يستبدل الملفات السابقة.</p>
          </div>
          <div class="mt-5 pt-4 border-t border-brand-200 dark:border-brand-800 space-y-3">
            <h4 class="font-bold text-sm" data-i18n="cvAssistant">مساعد السيرة الذاتية</h4>
            <label class="flex items-center gap-2 text-xs"><input id="cvUseSelectedJob" type="checkbox" onchange="renderCVTarget()" class="rounded text-brand-600"><span data-i18n="cvTargetSelected">خصص للوظيفة الموجودة في التقييم</span></label>
            <p id="cvTargetLabel" class="text-xs text-slate-500" role="status"></p>
            <div class="flex flex-wrap gap-2"><button id="reviewCVBtn" data-ai-request disabled onclick="reviewCV()" class="px-4 py-2 text-xs font-bold bg-white dark:bg-slate-800 border border-brand-200 dark:border-brand-800 rounded-xl disabled:opacity-50" data-i18n="reviewCV">راجع سيرتي واقترح تحسينات</button><button id="generateCVBtn" data-ai-request disabled onclick="generateCVDraft()" class="px-4 py-2 text-xs font-bold bg-brand-600 text-white rounded-xl disabled:opacity-50" data-i18n="generateCV">أنشئ مسودة سيرة من معلوماتي</button></div>
            <p id="cvAIAvailability" class="text-xs text-slate-500" role="status"></p>
            <p class="text-xs text-slate-500" data-i18n="cvDraftHelp">المسودة تستخدم معلوماتك المثبتة وتحتاج مراجعتك. تبقى السيرة الأصلية محفوظة، وتظهر المعلومات الناقصة لتكملها.</p>
            <div id="cvReviewBox" class="hidden p-4 rounded-xl bg-white dark:bg-slate-800"><p id="cvReviewMethod" class="text-xs text-slate-500 mb-2"></p><div id="cvReviewContent" class="space-y-3 text-sm"></div></div>
            <div class="pt-3 border-t border-brand-200 dark:border-brand-800"><button id="assessCVBtn" onclick="assessCV()" class="px-4 py-2 text-xs font-bold bg-white dark:bg-slate-800 rounded-xl border border-brand-200 dark:border-brand-800" data-i18n="assessCV">قيّم اكتمال سيرتي مجاناً</button><p class="text-xs text-slate-500 mt-2" data-i18n="assessmentHelp">فحص محلي للمعلومات ووضوح النص والكلمات المذكورة؛ ليس ضمان قبول أو محاكاة لنظام ATS. يستخدم الوظيفة المختارة عند تفعيل التخصيص.</p><div id="cvAssessmentBox" class="hidden mt-3 p-4 rounded-xl bg-white dark:bg-slate-800"><div id="cvAssessmentContent" class="space-y-3 text-sm"></div></div></div>
            <div class="pt-3"><label for="cvDraftSelect" class="block text-xs font-bold mb-1" data-i18n="savedCVDrafts">مسودات سيرتي المحفوظة</label><div class="flex gap-2"><select id="cvDraftSelect" onchange="openSavedCVDraft()" class="flex-1 p-2 text-xs rounded-xl bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-600"><option value="">—</option></select><button onclick="loadCVDrafts()" class="px-3 py-2 text-xs rounded-xl bg-white dark:bg-slate-800" data-i18n="refreshDrafts">تحديث</button></div></div>
            <div id="cvDraftBox" class="hidden p-4 bg-white dark:bg-slate-800 rounded-xl space-y-3">
              <p id="cvDraftStatus" class="text-xs font-semibold text-amber-700 dark:text-amber-300" role="status"></p><p id="cvDraftMethod" class="text-xs text-slate-500"></p><div id="cvDraftCautions" class="text-xs space-y-2"></div>
              <label for="cvDraftEditor" class="block text-xs font-bold" data-i18n="editCVDraft">راجع المسودة وعدّلها قبل استخدامها</label><textarea id="cvDraftEditor" rows="16" dir="auto" oninput="markCVDraftEdited()" class="w-full p-3 rounded-xl text-sm font-mono bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea>
              <div class="flex flex-wrap gap-2"><button id="saveCVDraftBtn" onclick="saveCVDraft()" class="px-3 py-2 bg-brand-600 text-white rounded-xl text-xs font-bold" data-i18n="saveDraft">احفظ تعديلاتي</button><button id="downloadCVDocxBtn" onclick="downloadCVDraft('docx')" class="px-3 py-2 bg-slate-100 dark:bg-slate-700 rounded-xl text-xs font-bold">DOCX ↓</button><button id="downloadCVMarkdownBtn" onclick="downloadCVDraft('md')" class="px-3 py-2 bg-slate-100 dark:bg-slate-700 rounded-xl text-xs font-bold">Markdown ↓</button><button id="deleteCVDraftBtn" onclick="deleteCVDraft()" class="px-3 py-2 text-red-600 rounded-xl text-xs" data-i18n="deleteDraft">احذف هذه المسودة</button></div>
            </div>
          </div>
        </div>

        <form id="profileForm" onsubmit="saveProfile(event)" class="space-y-4">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_79" for="profName">الاسم الكامل</label>
              <input type="text" id="profName" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            </div>
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_80" for="profTitle">المسمى المهني المستهدف</label>
              <input type="text" id="profTitle" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            </div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div><label for="profTargetRoles" data-i18n="targetRoles" class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1">المسميات التي أبحث عنها (حتى 4)</label><textarea id="profTargetRoles" rows="2" placeholder="AI Engineer, Data Engineer" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm"></textarea></div>
            <div><label for="profDesiredLocations" data-i18n="desiredLocations" class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1">المواقع المفضلة (كل موقع في سطر)</label><textarea id="profDesiredLocations" rows="2" placeholder="Riyadh&#10;Remote" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm"></textarea></div>
          </div>
          <div><label for="profLanguages" data-i18n="languagesLabel" class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1">اللغات ومستواك فيها (كل لغة في سطر)</label><textarea id="profLanguages" rows="2" placeholder="Arabic: native&#10;English: professional" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm"></textarea></div>

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_2" for="profEmail">البريد الإلكتروني</label>
              <input type="email" id="profEmail" readonly class="w-full bg-slate-100 dark:bg-slate-800 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm text-slate-500 outline-none">
            </div>
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_81" for="profPhone">رقم الهاتف</label>
              <input type="text" id="profPhone" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            </div>
            <div>
              <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_82" for="profExp">سنوات الخبرة</label>
              <input type="number" id="profExp" min="0" max="80" step="0.5" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
            </div>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_83">المهارات التقنية (مفصولة بفواصل)</label>
            <textarea id="profSkills" rows="3" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm outline-none" placeholder="python, react, docker, sql, fastapi, git, aws..."></textarea>
          </div>

          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_84" for="profSummary">نبذة عن مسارك المهني</label>
            <textarea id="profSummary" rows="3" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-sm outline-none"></textarea>
          </div>

          <details class="p-4 rounded-xl border border-slate-200 dark:border-slate-700">
            <summary class="font-bold text-sm cursor-pointer" data-i18n="profileEvidence">خبراتي وأمثلة إنجازاتي (اختياري)</summary>
            <p class="text-xs text-slate-500 mt-2" data-i18n="profileEvidenceHelp">أضف الحقائق التي ترغب باستخدامها في سيرتك إذا لم تكن موجودة في الملف المرفوع. لا حاجة لتكرارها. احفظ الملف قبل طلب المسودة.</p>
            <div class="space-y-3 mt-3">
              <div><label for="profMinimumSalary">الحد الأدنى للراتب</label><input id="profMinimumSalary" type="number" min="0" step="any" class="w-full p-2 border rounded-xl"><label for="profSalaryCurrency">العملة</label><input id="profSalaryCurrency" maxlength="3" value="SAR" class="p-2 border rounded-xl"><label for="profSalaryPeriod">الدورية</label><select id="profSalaryPeriod"><option value="month">شهري</option><option value="year">سنوي</option><option value="week">أسبوعي</option><option value="day">يومي</option><option value="hour">بالساعة</option></select></div>
              <div><label for="profExperience" class="block text-xs font-semibold mb-1" data-i18n="experienceFacts">الخبرات الفعلية: المسمى، الشركة، التواريخ، المسؤوليات</label><textarea id="profExperience" maxlength="6000" rows="4" class="w-full p-3 rounded-xl text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea></div>
              <div><label for="profProjects" class="block text-xs font-semibold mb-1" data-i18n="projectFacts">مشروعات نفذتها ودورك فيها</label><textarea id="profProjects" maxlength="6000" rows="3" class="w-full p-3 rounded-xl text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea></div>
              <div><label for="profAchievements" class="block text-xs font-semibold mb-1" data-i18n="achievementFacts">إنجازات ونتائج يمكنك تأكيدها</label><textarea id="profAchievements" maxlength="6000" rows="3" class="w-full p-3 rounded-xl text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea></div>
              <div><label for="profCertifications" class="block text-xs font-semibold mb-1" data-i18n="certificationFacts">الشهادات المكتملة (كل شهادة في سطر)</label><textarea id="profCertifications" maxlength="6000" rows="2" class="w-full p-3 rounded-xl text-sm bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600"></textarea></div>
            </div>
          </details>

          <div class="pt-2 flex justify-end">
            <button type="submit" class="bg-brand-600 hover:bg-brand-700 text-white font-semibold py-2.5 px-6 rounded-xl text-sm transition shadow-md" data-i18n="static_85">
              حفظ الملف الشخصي
            </button>
          </div>
        </form>
        <div class="mt-6 pt-5 border-t border-slate-200 dark:border-slate-700">
          <button id="careerInsightsBtn" onclick="loadCareerInsights()" class="px-4 py-2.5 rounded-xl bg-brand-50 dark:bg-indigo-950 text-brand-700 dark:text-brand-300 text-sm font-bold"><i class="fa-solid fa-route mr-1"></i><span data-i18n="careerPlan">خطة تطويري</span></button>
          <p class="text-xs text-slate-500 mt-2" data-i18n="careerPlanHelp">احفظ ملفك ثم اطلب خطة للمهارات والخطوات التالية بناءً على خبرتك واهتماماتك.</p>
          <div id="careerInsightsBox" class="hidden mt-4 p-4 rounded-xl bg-slate-50 dark:bg-slate-900"><p id="careerInsightsMethod" class="text-xs text-slate-500 mb-3"></p><div id="careerInsightsContent" class="space-y-3 text-sm"></div></div>
        </div>
      </div>
    </section>

    <!-- 6. ADMIN & SYSTEM MANAGEMENT TAB (ADMIN ONLY) -->
    <section id="content-admin" class="tab-content hidden">
      <div id="ownerMonitoringPanel" class="hidden bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 mb-6">
        <div class="flex flex-wrap items-center justify-between gap-3"><h2 class="text-lg font-bold">مراقبة النظام وتنبيهات المالك</h2><button id="ownerMonitoringRefresh" type="button" class="px-4 py-2 rounded-xl border text-sm">تحديث</button></div>
        <p id="ownerMonitoringSummary" class="text-sm my-3" role="status" aria-live="polite"></p>
        <p id="ownerMonitoringDelivery" class="text-xs text-slate-500 mb-3"></p>
        <p class="text-xs text-slate-500 mb-3">الأعطال الحرجة لها أولوية. تُجمع بقية التنبيهات، وتبقى تفاصيل كل الأحداث هنا دون إرسال رسالة لكل تكرار.</p>
        <button id="ownerMonitoringRetry" type="button" class="hidden border rounded-lg px-3 py-2 text-xs mb-3">إعادة إرسال التنبيهات المتعثرة</button>
        <div id="ownerMonitoringHealth" class="rounded-xl border p-3 my-3" role="status" aria-live="polite"></div>
        <label class="text-sm">حالة المشكلة <select id="ownerMonitoringState" class="border rounded-lg p-2 dark:bg-slate-900"><option value="">جميع الحالات</option><option value="open">مفتوحة</option><option value="acknowledged">قيد المتابعة</option><option value="resolved">تمت المعالجة</option></select></label>
        <div id="ownerMonitoringIncidents" class="space-y-3 mt-4"></div>
        <details class="mt-5 border-t pt-4"><summary class="cursor-pointer font-bold">سجل الطلبات والمدخلات والمخرجات</summary>
          <div class="flex flex-wrap gap-2 my-3"><input id="ownerMonitoringTrace" aria-label="الرقم المرجعي للطلب" placeholder="الرقم المرجعي للطلب (اختياري)" class="border rounded-lg p-2 text-sm dark:bg-slate-900 grow" dir="ltr"><button id="ownerMonitoringLoadEvents" type="button" class="border rounded-lg px-3 py-2 text-sm">عرض السجل</button></div>
          <pre id="ownerMonitoringEvents" class="text-xs bg-slate-50 dark:bg-slate-900 p-3 rounded-xl max-h-96 overflow-auto whitespace-pre-wrap break-all" dir="ltr"></pre><button id="ownerMonitoringMoreEvents" type="button" class="hidden border rounded-lg px-3 py-2 text-sm mt-2">سجلات أقدم</button>
        </details>
      </div>
      <!-- AI Engine Management Card (Admin-only, Switchable by Abdulrahman4Khaled@gmail.com) -->
      <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 mb-6">
        <div class="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-100 dark:border-slate-700">
          <div>
            <h2 class="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <i class="fa-solid fa-microchip text-teal-600 dark:text-teal-400"></i>
              <span data-i18n="adminAIEngineTitle">محرك الذكاء الاصطناعي (AI Provider API)</span>
            </h2>
            <p class="text-xs text-slate-500 dark:text-slate-400 mt-1" data-i18n="adminAIEngineDesc">
              التبديل بين API الجديد (Google Gemini 3.8 Flash) والمزود السابق (OpenRouter DeepSeek). التحكم متاح حصرياً للمشرف: <strong class="text-teal-700 dark:text-teal-300 font-mono">Abdulrahman4Khaled@gmail.com</strong>
            </p>
          </div>
          <div id="aiProviderBadge" class="text-xs px-3 py-1.5 rounded-full font-bold bg-teal-50 text-teal-800 dark:bg-teal-950 dark:text-teal-200 border border-teal-200 dark:border-teal-800">
            جاري التحقق...
          </div>
        </div>

        <div class="mt-5 grid grid-cols-1 md:grid-cols-2 gap-4" id="aiProviderCards">
          <!-- Gemini Card -->
          <div id="providerCard-gemini" class="p-5 rounded-xl border-2 border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-900/40 relative flex flex-col justify-between transition">
            <div>
              <div class="flex items-center justify-between mb-2">
                <span class="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
                  <i class="fa-brands fa-google text-blue-500 text-base"></i>
                  Google Gemini (الجديد)
                </span>
                <span id="geminiActiveTag" class="hidden text-[11px] bg-teal-100 dark:bg-teal-950/80 text-teal-800 dark:text-teal-200 border border-teal-300 dark:border-teal-700 font-bold px-2.5 py-0.5 rounded-full">المحرك النشط حالياً</span>
              </div>
              <p class="text-xs text-slate-500 dark:text-slate-400 mb-2">
                النموذج: <code class="font-mono text-teal-700 dark:text-teal-300 font-bold">gemini-3.8-flash</code>
              </p>
              <p class="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                يعمل عبر Google GenAI Interactions API الرسمية. عالي السرعة والدقة في صياغة السير والمطابقة وتحليل متطلبات السوق.
              </p>
            </div>
            <div class="mt-4 pt-3 border-t border-slate-200/60 dark:border-slate-700/60 flex items-center justify-between">
              <span id="geminiStatusText" class="text-xs font-semibold text-slate-400">مُهيّأ بالخادم</span>
              <button id="btnSwitchGemini" onclick="switchAIProvider('gemini')" class="bg-brand-600 hover:bg-brand-700 text-white text-xs font-bold py-2 px-4 rounded-xl transition shadow-sm">
                تفعيل Gemini
              </button>
            </div>
          </div>

          <!-- OpenRouter Card -->
          <div id="providerCard-openrouter" class="p-5 rounded-xl border-2 border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-900/40 relative flex flex-col justify-between transition">
            <div>
              <div class="flex items-center justify-between mb-2">
                <span class="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
                  <i class="fa-solid fa-server text-slate-500 text-base"></i>
                  OpenRouter (القديم)
                </span>
                <span id="openrouterActiveTag" class="hidden text-[11px] bg-teal-100 dark:bg-teal-950/80 text-teal-800 dark:text-teal-200 border border-teal-300 dark:border-teal-700 font-bold px-2.5 py-0.5 rounded-full">المحرك النشط حالياً</span>
              </div>
              <p class="text-xs text-slate-500 dark:text-slate-400 mb-2">
                النموذج: <code class="font-mono text-slate-700 dark:text-slate-300 font-bold">deepseek/deepseek-v4.1-flash</code>
              </p>
              <p class="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                يعمل عبر مزود OpenRouter API السحابي القديم. متاح كخيار بديل عند الرغبة.
              </p>
            </div>
            <div class="mt-4 pt-3 border-t border-slate-200/60 dark:border-slate-700/60 flex items-center justify-between">
              <span id="openrouterStatusText" class="text-xs font-semibold text-slate-400">مُهيّأ بالخادم</span>
              <button id="btnSwitchOpenrouter" onclick="switchAIProvider('openrouter')" class="bg-brand-600 hover:bg-brand-700 text-white text-xs font-bold py-2 px-4 rounded-xl transition shadow-sm">
                تفعيل OpenRouter
              </button>
            </div>
          </div>
        </div>

        <div id="aiProviderPermissionNotice" class="hidden mt-4 p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-300 flex items-center gap-2">
          <i class="fa-solid fa-lock text-sm"></i>
          <span>التبديل بين المزودين مقصور حصرياً على حساب المشرف: <strong class="font-mono">Abdulrahman4Khaled@gmail.com</strong></span>
        </div>
      </div>

      <!-- User Accounts Management Card -->
      <div class="bg-white dark:bg-slate-800 rounded-2xl p-6 shadow-sm border border-slate-200 dark:border-slate-700 mb-6">
        <div class="flex flex-wrap items-center justify-between gap-4 pb-6 border-b border-slate-100 dark:border-slate-700">
          <div>
            <h3 class="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <i class="fa-solid fa-users-gear text-brand-600"></i>
              <span data-i18n="horizonUsersTitle">إدارة المستخدمين والحسابات</span>
            </h3>
            <p class="text-xs text-slate-500 dark:text-slate-400 mt-1" data-i18n="adminUsersDesc">
              أنت المسؤول الوحيد المخول بإنشاء وإدارة الحسابات. التسجيل العام معطل بالكامل.
            </p>
          </div>
          <button onclick="openCreateUserModal()" class="bg-brand-600 hover:bg-brand-700 text-white font-semibold py-2.5 px-4 rounded-xl text-sm transition flex items-center gap-2 shadow-md">
            <i class="fa-solid fa-user-plus"></i>
            <span data-i18n="static_97">إنشاء حساب جديد</span>
          </button>
        </div>

        <!-- Users Table -->
        <div class="overflow-x-auto mt-4">
          <table class="w-full text-right text-sm">
            <thead class="bg-slate-50 dark:bg-slate-900/60 text-slate-500 dark:text-slate-400 text-xs font-semibold border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th class="py-3.5 px-4" data-i18n="static_104">الاسم</th>
                <th class="py-3.5 px-4" data-i18n="static_105">البريد الإلكتروني / اسم المستخدم</th>
                <th class="py-3.5 px-4" data-i18n="static_106">تاريخ الإنشاء</th>
                <th class="py-3.5 px-4" data-i18n="static_72">الحالة</th>
                <th class="py-3.5 px-4 text-center" data-i18n="static_75">إجراءات</th>
              </tr>
            </thead>
            <tbody id="adminUsersTableBody" class="divide-y divide-slate-100 dark:divide-slate-700/60"></tbody>
          </table>
        </div>
      </div>
    </section>

    <footer class="horizon-footer"><span data-i18n="horizonFooter">سيرتيفاي · مساحة لمستقبلك المهني</span><span>NEXT CHAPTER ↗</span></footer>
  </main>

  <!-- Job Details Modal -->
  <div id="detailModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="modalTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-2xl w-full max-h-[85vh] flex flex-col shadow-2xl border border-slate-200 dark:border-slate-700">
      <div class="p-6 border-b border-slate-100 dark:border-slate-700 flex items-start justify-between">
        <div>
          <h3 id="modalTitle" class="text-lg font-bold text-slate-900 dark:text-white"></h3>
          <p id="modalSubtitle" class="text-xs text-slate-500 mt-1"></p>
        </div>
        <button onclick="closeModal()" aria-label="إغلاق" data-i18n-label="static_90" class="text-slate-400 hover:text-slate-600 p-1"><i class="fa-solid fa-xmark text-lg"></i></button>
      </div>
      <div class="p-6 overflow-y-auto flex-1 text-sm text-slate-700 dark:text-slate-300 whitespace-pre-line leading-relaxed" id="modalBody"></div>
      <div class="p-4 border-t border-slate-100 dark:border-slate-700 flex flex-wrap gap-3 items-center justify-between">
        <a id="modalApplyLink" href="#" target="_blank" rel="noopener noreferrer" onclick="recordActivity('apply', currentModalJob)" class="text-xs text-brand-600 font-semibold hover:underline flex items-center gap-1">
          <span data-i18n="static_88">التقديم على الموقع الأصلي</span>
          <i class="fa-solid fa-arrow-up-right-from-square"></i>
        </a>
        <div class="flex flex-wrap gap-2">
          <button onclick="toggleBookmark(currentModalJob)" id="modalBookmarkBtn" class="bg-slate-100 dark:bg-slate-700 text-brand-600 dark:text-brand-300 text-xs font-semibold py-2 px-3.5 rounded-lg" data-i18n="saveJob">حفظ الوظيفة</button>
          <button onclick="evaluateFromModal()" class="bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold py-2 px-3.5 rounded-lg transition" data-i18n="static_89">تحليل التوافق</button>
          <button onclick="closeModal()" class="bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-300 text-xs font-semibold py-2 px-3.5 rounded-lg" data-i18n="static_90">إغلاق</button>
        </div>
      </div>
    </div>
  </div>

  <div id="renameCVModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="renameCVTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-md w-full overflow-y-auto p-6 shadow-2xl">
      <h2 id="renameCVTitle" class="text-lg font-bold mb-5" data-i18n="renameCV">عدّل اسم السيرة ومسارها</h2>
      <form onsubmit="saveCVDetails(event)" class="space-y-4">
        <div><label for="renameCVName" data-i18n="cvName">اسم السيرة</label><input id="renameCVName" required maxlength="100"></div>
        <div><label for="renameCVRoles" data-i18n="cvRoles">مسميات هذه السيرة (حتى 4)</label><input id="renameCVRoles" maxlength="500"></div>
        <p id="renameCVError" class="text-sm text-red-600 dark:text-red-300" role="alert"></p>
        <div class="flex flex-wrap justify-end gap-3"><button type="button" onclick="hideDialog('renameCVModal')" class="px-4 py-2 rounded-xl bg-slate-100 dark:bg-slate-700" data-i18n="static_95">إلغاء</button><button id="saveCVDetailsBtn" type="submit" class="px-4 py-2 rounded-xl bg-brand-600 text-white" data-i18n="saveDraft">احفظ تعديلاتي</button></div>
      </form>
    </div>
  </div>

  <!-- Add Tracker Modal -->
  <div id="addTrackerModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="addTrackerTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-md w-full max-h-[90vh] overflow-y-auto p-6 shadow-2xl border border-slate-200 dark:border-slate-700">
      <h3 id="addTrackerTitle" class="text-base font-bold text-slate-900 dark:text-white mb-4" data-i18n="static_91">إضافة طلب توظيف للتتبع</h3>
      <form onsubmit="submitNewTracker(event)" class="space-y-3">
        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_92" for="addTrackCompany">اسم الشركة *</label>
          <input type="text" id="addTrackCompany" required class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_93" for="addTrackRole">المسمى الوظيفي *</label>
          <input type="text" id="addTrackRole" required class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_72" for="addTrackStatus">الحالة</label>
            <select id="addTrackStatus" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="drafted" selected data-i18n="statusDrafted">Drafted</option>
              <option value="applied" data-i18n="statusApplied">Applied</option>
              <option value="interview" data-i18n="statusInterview">Interview</option>
              <option value="offer" data-i18n="statusOffer">Offer</option>
              <option value="hired" data-i18n="statusHired">Hired</option>
              <option value="rejected" data-i18n="statusRejected">Rejected</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" for="addTrackFit">التقييم</label>
            <select id="addTrackFit" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
              <option value="" selected data-i18n="notEvaluated">لم يتم التقييم</option>
              <option value="Strong Fit" data-i18n="fitStrong">Strong Fit</option>
              <option value="Good Fit" data-i18n="fitGood">Good Fit</option>
              <option value="Moderate Fit" data-i18n="fitModerate">Moderate Fit</option>
            </select>
          </div>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_94" for="addTrackSource">رابط الوظيفة</label>
          <input type="url" id="addTrackSource" placeholder="https://..." class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_74" for="addTrackNotes">ملاحظات</label>
          <textarea id="addTrackNotes" rows="2" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-2 text-sm outline-none"></textarea>
        </div>
        <div class="pt-3 flex gap-2 justify-end">
          <button type="button" onclick="closeAddTrackerModal()" class="px-4 py-2 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300" data-i18n="static_95">إلغاء</button>
          <button type="submit" class="px-4 py-2 text-xs font-semibold rounded-lg bg-brand-600 hover:bg-brand-700 text-white" data-i18n="static_96">إضافة</button>
        </div>
      </form>
    </div>
  </div>

  <!-- Create User Modal (Admin Only) -->
  <div id="createUserModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="createUserTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-md w-full max-h-[90vh] overflow-y-auto p-6 shadow-2xl border border-slate-200 dark:border-slate-700">
      <h3 id="createUserTitle" class="text-base font-bold text-slate-900 dark:text-white mb-2 flex items-center gap-2">
        <i class="fa-solid fa-user-plus text-amber-600"></i>
        <span>إنشاء حساب مستخدم جديد</span>
      </h3>
      <p class="text-xs text-slate-500 mb-4">سيُنشأ للمستخدم حساب ومساحة خاصة لسيرته وطلباته.</p>
      
      <form onsubmit="submitCreateUser(event)" class="space-y-3">
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_98">الاسم الأول *</label>
            <input type="text" id="newFirstName" required class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_100">اسم العائلة</label>
            <input type="text" id="newLastName" class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
          </div>
        </div>

        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_101">البريد الإلكتروني *</label>
          <input type="email" id="newEmail" required class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
        </div>

        <div>
          <label class="block text-xs font-semibold text-slate-600 dark:text-slate-400 mb-1" data-i18n="static_102">كلمة المرور *</label>
          <input type="password" id="newPassword" required class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl px-3 py-2 text-sm outline-none">
        </div>

        <div class="pt-3 flex gap-2 justify-end">
          <button type="button" onclick="closeCreateUserModal()" class="px-4 py-2 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300" data-i18n="static_95">إلغاء</button>
          <button type="submit" class="px-4 py-2 text-xs font-semibold rounded-lg bg-brand-600 hover:bg-brand-700 text-white" data-i18n="static_103">إنشاء الحساب</button>
        </div>
      </form>
    </div>
  </div>

  <!-- Career Elicitation Modal (CI-404, REM-208) -->
  <div id="careerElicitationModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="careerElicitationTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-lg w-full max-h-[90vh] overflow-y-auto p-6 shadow-2xl border border-slate-200 dark:border-slate-700">
      <div class="flex items-center justify-between mb-3 pb-3 border-b border-slate-100 dark:border-slate-700">
        <h3 id="careerElicitationTitle" class="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <i class="fa-solid fa-microphone-lines text-brand-600"></i>
          <span>استخراج أدلة الإنجاز (Skill Evidence Elicitation)</span>
        </h3>
        <span id="elicitDisplaySkill" class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-brand-100 text-brand-800 dark:bg-brand-950 dark:text-brand-300"></span>
      </div>
      <p id="elicitPromptText" class="text-xs text-slate-600 dark:text-slate-300 mb-4 leading-relaxed"></p>
      
      <form onsubmit="submitElicitationAnswer(event)" class="space-y-4">
        <input type="hidden" id="elicitSkillName">
        <input type="hidden" id="elicitRoleTitle">
        <input type="hidden" id="elicitGapCategory">
        <div>
          <label class="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
            إجابتك بصيغة STAR (الموقف، المهمة، الإجراء، النتيجة الملموسة والنسب):
          </label>
          <textarea id="elicitAnswerInput" rows="5" required placeholder="مثال: أثناء عملي على تطوير منصة التداول، قمت بإعادة هيكلة استعلامات SQL وأضفت فهارس مركبة، مما خفض زمن الاستجابة بنسبة 35% وزاد القدرة الاستيعابية إلى 100 ألف طلب يومياً." class="w-full bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded-xl p-3 text-xs outline-none leading-relaxed text-slate-800 dark:text-slate-200 focus:border-brand-500"></textarea>
        </div>
        <div class="flex gap-2 justify-end pt-2">
          <button type="button" onclick="hideDialog('careerElicitationModal')" class="px-4 py-2 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-200">إلغاء</button>
          <button id="elicitSubmitBtn" type="submit" class="px-4 py-2 text-xs font-semibold rounded-lg bg-brand-600 hover:bg-brand-700 text-white">حفظ وتحديث الرسم البياني</button>
        </div>
      </form>
    </div>
  </div>

  <!-- CV Draft Diff & Claim Entailment Modal (CI-404, AUD-107, REM-208) -->
  <div id="cvDraftDiffModal" class="hidden fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="cvDraftDiffTitle" tabindex="-1">
    <div class="bg-white dark:bg-slate-800 rounded-2xl max-w-3xl w-full max-h-[90vh] overflow-y-auto p-6 shadow-2xl border border-slate-200 dark:border-slate-700 flex flex-col">
      <div class="flex items-center justify-between mb-2 pb-3 border-b border-slate-100 dark:border-slate-700">
        <div>
          <h3 id="cvDraftDiffTitle" class="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <i class="fa-solid fa-code-compare text-brand-600"></i>
            <span>راجع تعديلات السيرة ومصادر المعلومات</span>
          </h3>
          <p id="cvDraftDiffSubtitle" class="text-xs text-slate-500 mt-1"></p>
        </div>
        <button type="button" onclick="hideDialog('cvDraftDiffModal')" class="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-sm">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>

      <div class="flex items-center gap-3 text-[11px] py-2 px-3 bg-slate-50 dark:bg-slate-900 rounded-lg mb-3">
        <span class="font-bold text-slate-600 dark:text-slate-400">دلالات الإسناد:</span>
        <span class="px-2 py-0.5 rounded font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">مسند بالأدلة (SUPPORTED)</span>
        <span class="px-2 py-0.5 rounded font-bold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">ادعاء غير موثق (UNVERIFIED)</span>
        <span class="px-2 py-0.5 rounded font-bold bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300">مقياس غير موجود بالأدلة (HALLUCINATED)</span>
      </div>

      <div id="cvDraftDiffContent" class="space-y-1 max-h-[55vh] overflow-y-auto font-mono text-xs p-3 bg-slate-50 dark:bg-slate-900/80 rounded-xl border border-slate-200 dark:border-slate-700/80">
        <!-- Dynamically populated lines -->
      </div>

      <div class="pt-4 flex justify-end">
        <button type="button" onclick="hideDialog('cvDraftDiffModal')" class="px-4 py-2 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-200">إغلاق</button>
      </div>
    </div>
  </div>

  <!-- Toast -->
  <div id="toast" class="hidden fixed bottom-6 left-6 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-medium flex items-center gap-2" role="status" aria-live="polite"></div>

  <!-- App Script -->
  <script>
    let currentUser = null;
    let currentModalJob = null;
    let allTrackerApps = [];
    let trackerRevision = '', trackerOwner = null, trackerLoadSequence = 0;
    let allBookmarks = [];
    let preferences = {personalization_enabled: true, history_count: 0};
    let aiStatus = {configured: false};
    let refreshPromise = null;
    let activeTab = 'search';
    let stateRestoring = false;
    let searchInFlight = false;
    let evaluationInFlight = false;
    let comparisonJobs = [];
    let comparisonInFlight = false;
    let cvAIInFlight = false;
    let cvDraftSaving = false;
    let cvDraftDirty = false;
    let currentCVDraft = null;
    let savedCVDrafts = [];
    let refinedPositions = [];
    let refinementInFlight = false;
    let selectedCVId = null;
    let cvLibrary = [];
    let cvContextChanging = false;
    let assessmentInFlight = false;
    let marketInFlight = false;
    let currentMarketReport = null;
    // Browser privacy settings and full storage must not prevent startup.
    const appearanceStorage = {
      getItem(key) { try { return localStorage.getItem(key); } catch (_) { return null; } },
      setItem(key, value) { try { localStorage.setItem(key, value); } catch (_) {} },
      removeItem(key) { try { localStorage.removeItem(key); } catch (_) {} }
    };
    let isArabic = appearanceStorage.getItem('ai_job_search_language') !== 'en';
    const nativeFetch = window.fetch.bind(window);
    const translations = {
      tabCareer: ['مساري المهني', 'My career'],
      careerReadiness: ['جاهزية', 'Readiness'],
      evaluateNow: ['قيّم الآن', 'Evaluate now'],
      fitStrong: ['توافق قوي', 'Strong fit'], fitGood: ['توافق جيد', 'Good fit'], fitModerate: ['توافق متوسط', 'Moderate fit'],
      statusDrafted: ['مسودة — لم أقدّم بعد', 'Draft — not submitted'], statusApplied: ['تم التقديم', 'Applied'],
      statusInterview: ['مقابلة', 'Interview'], statusOffer: ['عرض وظيفي', 'Offer'], statusHired: ['تم التوظيف', 'Hired'], statusRejected: ['مرفوض أو مغلق', 'Rejected or closed'],
      careerGuideTitle: ['ابدأ من هنا: كيف أستخدم مساري المهني؟', 'Start here: how to use My career'],
      careerGuideIntro: ['١. راجع سيرتك والوظيفة المستهدفة. ٢. افهم ما يحتاج توثيقاً أو تعلّماً. ٣. نفّذ خطوة من خطة التطوير ثم حدّث التحليل.', '1. Check your CV and target role. 2. Identify what needs evidence or learning. 3. Complete a development step, then refresh.'],
      careerGuideDetails: ['دليل الأدوات ومعنى النتائج', 'Tool guide and result definitions'],
      navigationSections: ['أقسام المنصة', 'Workspace sections'], chooseLocations: ['اختر المدن أو الدول', 'Choose cities or countries'], searchLocations: ['ابحث عن مدينة أو دولة', 'Search cities or countries'], removeLocationLabel: ['إزالة الموقع', 'Remove location'],
      cvLibrary: ['مكتبة سيرتي — اختر السيرة المستخدمة', 'My CV library — choose the CV to use'], selectedCV: ['السيرة المستخدمة في البحث والتحليل', 'CV used for search and analysis'], cvContextHelp: ['اختر سيرة لكل مسار مهني. البحث والتقييم والمسودات تستخدم السيرة المختارة، وتبقى بقية السير محفوظة.', 'Choose a CV for each career path. Search, assessment and drafts use the selected CV; your other CVs stay saved.'], renameCV: ['عدّل اسم السيرة ومسارها', 'Edit CV name and target roles'], downloadOriginalCV: ['نزّل السيرة الأصلية', 'Download original CV'], cvName: ['اسم السيرة (اختياري)', 'CV name (optional)'], cvRoles: ['مسميات هذه السيرة (اختياري، حتى 4)', 'Target roles for this CV (optional, up to 4)'], cvActivateUpload: ['استخدم السيرة الجديدة بعد رفعها', 'Use the new CV after uploading'], cvAddHelp: ['كل رفع يضيف سيرة جديدة؛ لا يستبدل الملفات السابقة.', 'Each upload adds a CV; previous files stay saved.'], noCV: ['لا توجد سيرة مرفوعة — يُستخدم ملفك المحفوظ', 'No uploaded CV — using your saved profile'], assessCV: ['قيّم اكتمال سيرتي مجاناً', 'Assess CV completeness for free'], assessmentHelp: ['فحص محلي للمعلومات ووضوح النص والكلمات المذكورة؛ ليس ضمان قبول أو محاكاة لنظام ATS. يستخدم الوظيفة المختارة عند تفعيل التخصيص.', 'A local check of information, text clarity and recorded keywords; it does not predict acceptance or simulate an ATS. Uses the selected job when tailoring is enabled.'], marketTitle: ['ماذا تطلب الوظائف من مهارات وشهادات؟', 'Which skills and certifications are jobs requesting?'], marketHelp: ['حلّل الإعلانات التي جمعتها المنصة. النتائج تصف عينة مرصودة، وليست السوق بأكمله. قارنها بالسيرة المختارة دون اعتبار المعلومات غير المذكورة مهارات لا تمتلكها.', 'Analyze postings collected by the platform. Results describe an observed sample, not the entire market. Compare with the selected CV; unrecorded skills are not proof of missing ability.'], marketRoles: ['المسميات المراد تحليلها (حتى 4)', 'Roles to analyze (up to 4)'], marketLocations: ['المواقع (حتى 4)', 'Locations (up to 4)'], marketPeriod: ['الإعلانات المرصودة خلال', 'Postings observed over'], market30: ['30 يوماً', '30 days'], market90: ['90 يوماً', '90 days'], market180: ['180 يوماً', '180 days'], marketUseSearch: ['حلّل مسميات ومواقع بحثي', 'Analyze my search roles and locations'], marketRefresh: ['احسب الطلب والفجوات مجاناً', 'Calculate demand and gaps for free'], marketAI: ['اقترح خطة تطوير ذكية لهذه العينة', 'Suggest an AI development plan for this sample'], marketEmpty: ['لا توجد إعلانات مطابقة في العينة المحفوظة. ابحث أولاً عن الوظائف بهذه المسميات والمواقع، ثم حدّث التحليل.', 'No matching postings in the saved sample. Search for jobs in these roles and locations first, then refresh this analysis.'], marketUnrecorded: ['غير مذكور في السيرة المختارة؛ تحقّق هل يحتاج إضافة أم تعلّماً', 'Not recorded in this CV; check whether it needs documenting or learning'], marketRecorded: ['مذكور في السيرة المختارة', 'Recorded in the selected CV'], marketRequired: ['مطلوب صراحة', 'Explicitly required'], marketPreferred: ['مفضّل صراحة', 'Explicitly preferred'], marketMentioned: ['مذكور في الإعلانات', 'Mentioned in postings'], marketSkills: ['المهارات المرصودة', 'Observed skills'], marketCertifications: ['شهادات مذكورة فعلياً في الإعلانات', 'Certifications actually mentioned in postings'], marketSearchKeyword: ['استخدم ككلمة بحث', 'Use as a search keyword'], assessmentNoCV: ['ارفع سيرة ثم اخترها لبدء التقييم المحلي.', 'Upload and select a CV to run a local assessment.'], selectedCVLabel: ['السيرة المختارة', 'Selected CV'], localAssessmentLabel: ['تقييم محلي استرشادي؛ لا يستخدم النموذج', 'Heuristic local assessment; no model call'], marketNoCertifications: ['لم تُذكر شهادات معروفة في هذه العينة؛ هذا لا يعني أن السوق لا يطلب شهادات.', 'No recognized certifications were mentioned in this sample; this does not mean the market never requests certifications.'], marketSample: ['عينة مرصودة، وليست السوق بأكمله', 'Observed sample, not the entire market'], searchScoredCV: ['التوافق في هذه النتائج محسوب باستخدام', 'Fit in these results was scored using'], searchCVChanged: ['غيّرت السيرة. أعد البحث لتحديث التوافق؛ تبقى النتائج الحالية مرجعاً للسيرة السابقة.', 'CV changed. Search again to update fit; existing results retain their original CV context.'], cvSource: ['مصدر هذه المسودة', 'Source of this draft'], noSourceCV: ['ملف الحساب المحفوظ', 'Saved account profile'], cvDeleted: ['تم حذف السيرة المختارة؛ بقيت السير الأخرى محفوظة.', 'Selected CV deleted; other CVs remain saved.'], cvAdded: ['أضيفت السيرة إلى مكتبتك.', 'CV added to your library.'], marketFreeHelp: ['الحساب المحلي مجاني؛ الخطة الذكية تُطلب عند الضغط فقط.', 'Local aggregation is free; the AI plan runs only when you click.'], assessmentScore: ['مؤشر اكتمال النص', 'Text completeness indicator'], marketEvidence: ['أمثلة من العينة', 'Examples from the sample'], cvSwitchBusy: ['انتظر اكتمال العمل الجاري على السيرة ثم غيّرها.', 'Wait for the current CV work to finish, then change CV.'], cvContextChanging: ['جاري تغيير السيرة المستخدمة...', 'Changing the selected CV…'], cvActive: ['مستخدمة', 'In use'], assessmentActions: ['تحسينات عملية', 'Actionable improvements'], assessmentLimits: ['حدود التقييم', 'Assessment limits'], assessmentDimensions: ['أبعاد الفحص', 'Assessment checks'], marketAllLocations: ['كل المواقع المرصودة', 'All observed locations'], marketAllRoles: ['كل المسميات المرصودة', 'All observed roles'], marketNoSkills: ['لا توجد مهارات معروفة قابلة للاستخراج في هذه العينة.', 'No recognized skills could be extracted from this sample.'], marketDate: ['نطاق الرصد', 'Observation period'], marketSources: ['البوابات', 'Portals'], marketCount: ['إعلانات فريدة', 'Unique postings'], marketDescribed: ['إعلانات بوصف متاح', 'Postings with descriptions'], marketThresholdNote: ['النسب من الإعلانات الفريدة في العينة، لا من عدد مرات تكرار الكلمة.', 'Percentages use unique postings in the sample, not keyword repetition.'], cvDraftContextHelp: ['تُعرض هنا مسودات السيرة المختارة. راجع مصدر المعلومات قبل استخدام أي مسودة قديمة.', 'Drafts for the selected CV appear here. Review the information source before using older drafts.'], marketKeywordFilled: ['تمت تعبئة كلمة البحث فقط. لم تتغير المهارات المسجلة في سيرتك.', 'Search keyword filled. Recorded CV skills were unchanged.'], marketFilterLimit: ['اختر حتى 4 مسميات و4 مواقع للتحليل.', 'Choose up to 4 roles and 4 locations to analyze.'], marketQueryBusy: ['جاري تحليل الإعلانات المحفوظة...', 'Analyzing saved postings…'], cvSaveRename: ['تم تحديث اسم السيرة ومسارها.', 'CV name and target roles updated.'], marketScope: ['المجال', 'Scope'], assessmentTarget: ['التوافق بالكلمات مع الوظيفة المختارة', 'Keyword fit with the selected job'], assessmentSource: ['نطاق التقييم', 'Assessment scope'], marketAIPlan: ['خطة تطوير من متطلبات العينة', 'Development plan grounded in this sample'], marketSourcesEmpty: ['لا توجد بوابات في هذه العينة بعد', 'No portals in this sample yet'], cvLibraryLimit: ['استخدم اسماً يوضح المسار المهني لكل سيرة.', 'Use a name that describes the career path of each CV.'], cvDownloadFail: ['تعذر تنزيل السيرة الأصلية.', 'Could not download original CV.'], cvRenamePrompt: ['اسم السيرة', 'CV name'], cvRolesPrompt: ['مسميات هذه السيرة؛ افصل بفاصلة (حتى 4)', 'Target roles for this CV; separate with commas (up to 4)'], cvEmptyName: ['أدخل اسماً للسيرة.', 'Enter a CV name.'], cvUploadRolesLimit: ['يمكن ربط السيرة بأربعة مسميات كحد أقصى.', 'Associate a CV with up to four target roles.'], cvAssessmentMethod: ['تحليل السيرة المختارة فقط', 'Only the selected CV is assessed'], marketCVContext: ['تُقارن المتطلبات بالسيرة المختارة فقط', 'Requirements are compared only with the selected CV'], marketNoRecommendations: ['لا توجد توصيات جاهزة لهذا التحليل.', 'No recommendations are available for this analysis.'], cvLibraryActiveNeeded: ['اختر سيرة من المكتبة أولاً.', 'Choose a CV from the library first.'], cvContextProfileFallback: ['لا توجد سيرة مختارة؛ التخصيص من ملف حسابك.', 'No CV selected; personalization uses your account profile.'], assessmentResult: ['نتيجة التقييم', 'Assessment result'], marketKnownGap: ['غير مثبت في السيرة', 'Not evidenced in the CV'], marketUnspecified: ['درجة الإلزام غير محددة', 'Requirement level unspecified'], marketSeenDates: ['تواريخ الإعلانات', 'Posting dates'], cvDraftOtherContext: ['هذه المسودة تخص سيرة أخرى؛ اختر سيرتها قبل فتحها.', 'This draft belongs to another CV; select its source CV before opening it.'],
      usefulSearchKeywords: ['كلمات تساعدك في البحث ومراجعة الإعلانات', 'Useful keywords for searching and reading postings'], keywordsHelp: ['اقتراحات للبحث؛ لا تعني أنك تمتلك هذه المهارات. يُضاف إلى حقل البحث المسميات فقط.', 'Search suggestions do not mean you have these skills. Only roles are added to the search field.'], requirementChecks: ['التحقق من الشروط الأساسية', 'Essential requirement checks'], gateEligibility: ['الأهلية', 'Eligibility'], gateLanguage: ['اللغة', 'Language'], gateLocation: ['الموقع', 'Location'], gatePass: ['مستوفى (PASS)', 'Met (PASS)'], gateFail: ['غير مستوفى (FAIL)', 'Not met (FAIL)'], gateFlag: ['يحتاج مراجعة (FLAG)', 'Needs review (FLAG)'], gateUnknown: ['غير معروف (UNKNOWN)', 'Unknown (UNKNOWN)'], scoreLocalEstimate: ['تقدير أولي بناءً على المطابقة المحلية', 'Initial estimate from local matching'], scoreAISemantic: ['تقييم ذكي بناءً على متطلبات الإعلان والأدلة المتاحة', 'AI assessment based on posting requirements and available evidence'], scoreRequirementGate: ['أحد الشروط الأساسية غير مستوفى؛ لا تُحسب نسبة توافق', 'An essential requirement is not met; no fit score is calculated'], scoreInsufficientEvidence: ['المعلومات غير كافية لحساب نسبة توافق', 'Insufficient information to calculate a fit score'], scoreUnknownSource: ['مصدر نسبة التوافق غير محدد', 'Fit score source is unspecified'],
      deleteDraft: ['احذف هذه المسودة', 'Delete this draft'],
      profileEvidence: ['خبراتي وأمثلة إنجازاتي (اختياري)', 'My experience and achievements (optional)'], profileEvidenceHelp: ['أضف الحقائق التي ترغب باستخدامها في سيرتك إذا لم تكن موجودة في الملف المرفوع. لا حاجة لتكرارها. احفظ الملف قبل طلب المسودة.', 'Add facts you want in your CV if they are missing from your uploaded file. You do not need to repeat them. Save your profile before requesting a draft.'], experienceFacts: ['الخبرات الفعلية: المسمى، الشركة، التواريخ، المسؤوليات', 'Actual experience: title, company, dates, responsibilities'], projectFacts: ['مشروعات نفذتها ودورك فيها', 'Projects you completed and your role'], achievementFacts: ['إنجازات ونتائج يمكنك تأكيدها', 'Achievements and results you can verify'], certificationFacts: ['الشهادات المكتملة (كل شهادة في سطر)', 'Completed certifications (one per line)'], exploreGap: ['حولها إلى خطة بحث', 'Use this in search planning'],
      compareTitle: ['قارن الوظائف بملفك', 'Compare jobs with your profile'], compareAction: ['قارن الوظائف المختارة', 'Compare selected jobs'], clearSelection: ['مسح الاختيار', 'Clear selection'], compareCheckbox: ['أضف للمقارنة', 'Add to comparison'], comparePriorities: ['ما الذي يهمك أكثر؟ (اختياري)', 'What matters most to you? (optional)'], compareMaximum: ['يمكن مقارنة أربع وظائف كحد أقصى.', 'Compare up to four jobs.'], compareMinimum: ['اختر وظيفتين إلى أربع وظائف للمقارنة.', 'Select two to four jobs to compare.'], comparisonFit: ['الملاءمة والمتطلبات', 'Fit and requirements'], comparisonTradeoffs: ['الأولويات والمفاضلات', 'Priorities and tradeoffs'], comparisonActions: ['خطوتك التالية', 'Your next step'], questionsToResolve: ['أسئلة تحتاج إجابة', 'Questions to resolve'], missingInformation: ['معلومات تحتاج إكمالها', 'Information to add'], reviewNeeded: ['مسودة تحتاج مراجعتك', 'Draft needs your review'], requirements: ['المتطلبات والفجوات', 'Requirements and gaps'], aiClickOnly: ['يُطلب التحليل عند الضغط فقط. تعديل المسودات وتنزيلها لا يستهلك النموذج.', 'Analysis runs only when you click. Editing and downloading drafts do not use the model.'],
      refineTitle: ['ساعدني في صياغة بحث أدق', 'Help me build a better search'], refineHelp: ['صف ما تبحث عنه، أو اتركه فارغاً لتحسين المسميات الحالية اعتماداً على ملفك. راجع الاقتراحات ثم ابحث.', 'Describe what you want, or leave this blank to improve your current roles using your profile. Review suggestions before searching.'], refineAction: ['اقتراح مسميات بحث أفضل', 'Suggest better search roles'], refinePreserves: ['تبقى المواقع والمرشحات ووضع البحث التي اخترتها كما هي.', 'Your chosen locations, filters, and search mode stay in place.'], useSuggestedRoles: ['استخدم هذه المسميات ثم ابحث', 'Use these roles, then search'], refinementApplied: ['تمت تعبئة المسميات. راجعها واضغط زر البحث عندما تكون جاهزاً.', 'Roles filled in. Review them and select Search when ready.'],
      horizonAdminTitle: ['لوحة الإدارة والتحكم', 'Administration Panel'],
      horizonUsersTitle: ['إدارة المستخدمين والحسابات', 'User accounts & access'],
      adminAIEngineTitle: ['محرك الذكاء الاصطناعي (AI Provider API)', 'AI Engine (AI Provider API)'],
      adminAIEngineDesc: ['التبديل بين API الجديد (Google Gemini 3.8 Flash) والمزود السابق (OpenRouter DeepSeek). التحكم متاح حصرياً للمشرف: Abdulrahman4Khaled@gmail.com', 'Switch between the new Google Gemini 3.8 Flash API and OpenRouter DeepSeek. Restricted to admin: Abdulrahman4Khaled@gmail.com'],
      adminUsersDesc: ['أنت المسؤول الوحيد المخول بإنشاء وإدارة الحسابات. التسجيل العام معطل بالكامل.', 'You are the only administrator authorized to create and manage accounts. Public registration is disabled.'],
      horizonWorkspace: ['مساحتك المهنية','Your workspace'], horizonKicker: ['مساحة لخطوتك القادمة','SPACE FOR YOUR NEXT CHAPTER'], horizonHeadingFoot: ['بحث أذكى. قرارات مدروسة.','Search thoughtfully. Choose confidently.'], horizonSidebarNote: ['خطوتك القادمة، أكثر وضوحاً.','Your next step. A clearer direction.'], horizonSidebarFoot: ['ابحث بوعي. اختر بثقة.','Search thoughtfully. Choose confidently.'], horizonCompassLabel: ['بوصلة مسارك','Your career compass'], horizonCompassTitle: ['اختر خطوتك بثقة.','Choose your next chapter.'], horizonCompassHelp: ['التوافق بداية القرار، والتفاصيل تكمله.','Match scores start the conversation. Details complete it.'], horizonCompassBottom: ['مساحتك تجمع البحث والمقارنة والتقديم.','Search, compare, and move forward in one place.'], horizonSavedLabel: ['فرص محفوظة','Saved opportunities'], horizonTrackedLabel: ['طلبات تتابعها','Applications tracked'], horizonFooter: ['سيرتيفاي · مساحة لمستقبلك المهني','Seertify · Space for your career'],
      cvAssistant: ['مساعد السيرة الذاتية', 'CV assistant'], cvTargetSelected: ['خصص للوظيفة الموجودة في التقييم', 'Tailor to the job in the evaluator'], reviewCV: ['راجع سيرتي واقترح تحسينات', 'Review my CV and suggest improvements'], generateCV: ['أنشئ مسودة سيرة من معلوماتي', 'Create a CV draft from my information'], cvDraftHelp: ['المسودة تستخدم معلوماتك المثبتة وتحتاج مراجعتك. تبقى السيرة الأصلية محفوظة، وتظهر المعلومات الناقصة لتكملها.', 'Drafts use your recorded information and need your review. Your original CV is preserved; missing details are listed for you to add.'], savedCVDrafts: ['مسودات سيرتي المحفوظة', 'My saved CV drafts'], refreshDrafts: ['تحديث', 'Refresh'], editCVDraft: ['راجع المسودة وعدّلها قبل استخدامها', 'Review and edit the draft before using it'], saveDraft: ['احفظ تعديلاتي', 'Save my edits'], noDrafts: ['لا توجد مسودات محفوظة بعد', 'No saved drafts yet'], cvGeneralTarget: ['المراجعة والمسودة اعتماداً على سيرتك وملفك المحفوظين.', 'Review and draft use your saved CV and profile.'], cvChooseJob: ['اختر وظيفة في التقييم أولاً، أو ألغِ التخصيص.', 'Select a job in the evaluator first, or turn tailoring off.'], draftUnsaved: ['لديك تعديلات غير محفوظة.', 'You have unsaved edits.'], draftSaved: ['تم حفظ تعديلاتك. راجع الحقائق قبل إرسال السيرة.', 'Edits saved. Review the facts before sending your CV.'], keywordCoverage: ['تغطية الكلمات المطلوبة', 'Required keyword coverage'], coveredKeywords: ['مغطاة', 'Covered'], missingKeywords: ['غير مثبتة في ملفك', 'Not evidenced in your profile'], evidenceLabel: ['مرجع المعلومات', 'Information source'],
      notEvaluated: ['لم يتم التقييم', 'Not evaluated'],
      rolesLimit: ['يمكنك اختيار حتى 4 مسميات في البحث الواحد. احذف مسمى لإضافة آخر.', 'Choose up to 4 titles per search. Remove a title to add another.'],
      roleInvalid: ['استخدم مسمى لا يتجاوز 120 حرفاً ولا يبدأ بشرطة.', 'Use a title of up to 120 characters that does not start with a dash.'],
      chooseRoles: ['اختر مسمى أو أكثر', 'Choose one or more job titles'],
      searchRoles: ['ابحث أو اكتب مسمى جديداً', 'Search or type a new job title'],
      addTypedRoles: ['أضف ما كتبته إلى الاختيارات', 'Add typed titles to selection'],
      selectionDone: ['تم الاختيار', 'Done selecting'],
      noRoleOptions: ['لا توجد مسميات مطابقة. يمكنك إضافة ما كتبته.', 'No matching titles. You can add what you typed.'],
      locationsHelp: ['اختر عدة مدن، أو اكتب مدينة أخرى ثم اضغط إضافة.', 'Choose multiple cities, or type another city and select Add.'],
      addTypedLocation: ['أضف الموقع المكتوب', 'Add typed location'],
      selectedCount: ['خيارات محددة', 'selected'],
      loadingWorkspace: ["جارٍ تجهيز مساحة عملك…", "Preparing your workspace…"],
      chooseCVFile: ["ملف السيرة الذاتية", "CV file"],
      cvUploadHelp: ["PDF، DOCX، TXT، MD، TEX — حتى 5 ميجابايت. اختر ملفاً يحتوي على نص قابل للقراءة.", "PDF, DOCX, TXT, MD, TEX — up to 5 MB. Choose a file with readable text."],
      cvChooseFirst: ["اختر ملف السيرة الذاتية أولاً.", "Choose a CV file first."],
      cvInvalidType: ["صيغة غير مدعومة. اختر PDF أو DOCX أو TXT أو MD أو TEX.", "Choose a PDF, DOCX, TXT, MD, or TEX file."],
      cvEmptyFile: ["الملف فارغ. اختر نسخة تحتوي على نص سيرتك.", "This file is empty. Choose a file containing your CV text."],
      cvTooLarge: ["حجم الملف يتجاوز 5 ميجابايت. اختر نسخة أصغر.", "The file exceeds 5 MB. Choose a smaller version."],
      cvUploading: ["جارٍ رفع السيرة واستخراج معلوماتها…", "Uploading your CV and extracting its details…"],
      cvUploadFailed: ["تعذر رفع السيرة. يمكنك إعادة المحاولة.", "Could not upload your CV. You can try again."],
      cvUploadSuccess: ["حُفظت السيرة في مكتبتك بنجاح. يمكنك مراجعتها أو البحث باستخدام السيرة المختارة.", "Your CV is saved in your library. Review it or search using your selected CV."],
      searchSortLabel: ["ترتيب النتائج", "Result order"],
      searchSortAuto: ["تلقائي حسب وضع البحث", "Automatic for search mode"],
      searchSortNewest: ["الأحدث أولاً", "Newest first"],
      searchSortRelevance: ["الأعلى ملاءمة أولاً", "Best match first"],
      salaryProvenance: ["مؤشر محلي غير موثق المصدر أو التاريخ؛ ليس راتبًا أو إحصائية سوق مؤكدة.", "Local index with unverified source and date; not a salary or verified market statistic."],
      cvSearchNext: ["ابحث باستخدام سيرتي المختارة", "Search using my selected CV"],
      trackerFit: ["التقييم", "Fit"],
      deleteApplication: ["حذف الطلب", "Delete application"],
      skipContent: ["انتقل إلى المحتوى", "Skip to content"],
      advancedFilters: ["فلاتر وخيارات إضافية", "Filters and search options"],
      static_0: ["تسجيل الدخول", "Sign in"],
      static_1: ["كل ما تحتاجه لخطوتك المهنية القادمة", "Your next career step starts here"],
      static_2: ["البريد الإلكتروني", "Email"],
      static_3: ["كلمة المرور", "Password"],
      static_4: ["دخول إلى النظام", "Sign in"],
      static_5: ["حساب جديد؟ اضغط «دخول» ثم أنشئ حسابك مجاناً من صفحة التسجيل.", "New here? Sign in, then create your free account from the registration page."],
      static_6: ["البحث", "Search"],
      static_7: ["تقييم الوظيفة", "Job fit"],
      static_8: ["طلباتي", "Applications"],
      static_9: ["الرواتب", "Salaries"],
      static_10: ["ملفي", "Profile"],
      static_11: ["الإدارة", "Administration"],
      static_12: ["محرك البحث عن الوظائف متعدد المصادر", "Search jobs across sources"],
      allPortals: ["جميع البوابات (الافتراضي)", "All portals (default)"],
      static_13: ["بوابة الوظائف", "Job portal"],
      static_14: ["Freehire (عالمي / تقني / Remote)", "Freehire (global / tech / remote)"],
      static_15: ["LinkedIn (عالمي / شامل)", "LinkedIn (global)"],
      static_16: ["Jobindex (الدنمارك Jobindex.dk)", "Jobindex (Denmark)"],
      static_17: ["Jobnet (بوابة الحكومة الدنماركية)", "Jobnet (Denmark public portal)"],
      static_18: ["الموقع / المدينة / الدولة (متعدد)", "Cities / countries (multiple)"],
      static_19: ["مسح الكل", "Clear all"],
      static_20: ["اختيار سريع:", "Quick picks:"],
      static_21: ["نمط العمل", "Work arrangement"],
      static_22: ["الكل (All)", "All"],
      static_23: ["عن بُعد (Remote)", "Remote"],
      static_24: ["هجين (Hybrid)", "Hybrid"],
      static_25: ["حضوري (Onsite)", "On-site"],
      static_26: ["المستوى الوظيفي", "Seniority"],
      static_27: ["الكل", "All"],
      static_28: ["مبتدئ (Junior / Trainee)", "Junior / Trainee"],
      static_29: ["متوسط (Mid-level)", "Mid-level"],
      static_30: ["خبير (Senior)", "Senior"],
      static_31: ["قائد فريق (Lead / Principal)", "Lead / Principal"],
      static_32: ["فلترة حسب التوافق مع سيرتي", "Filter by profile match"],
      static_33: ["جميع النتائج", "All results"],
      static_34: ["توافق 50%+ (متوسط فأعلى)", "50%+ initial match"],
      static_35: ["توافق 70%+ (جيد وقوي)", "70%+ initial match"],
      static_36: ["توافق 85%+ (أعلى تطابق)", "85%+ initial match"],
      static_37: ["عدد النتائج", "Result limit"],
      static_38: ["10 وظائف", "10 jobs"],
      static_39: ["20 وظيفة", "20 jobs"],
      static_40: ["40 وظيفة", "40 jobs"],
      static_41: ["بحث عام", "General search"],
      static_42: ["وضع البحث المختار:", "Search mode:"],
      static_43: ["بحث عام (شامل كل المواقع بدون فلترة لسيرتك)", "General (without profile matching)"],
      static_44: ["بحث مخصص (مطابقة بالمهارات، الخبرة، والموقع المفضل) ✨", "Personalized (skills, experience, preferred location)"],
      static_45: ["تخصيص بحسب موقعي المفضل أيضاً", "Use my preferred location"],
      static_46: ["تعبئة تلقائية من سيرتي", "Fill from my CV"],
      static_47: ["كلمات سريعة:", "Quick roles:"],
      static_48: ["تحليل ومطابقة الوظيفة", "Analyze job fit"],
      static_49: ["يقيم النظام الوظيفة مع ملفك الشخصي الخاص ويستخرج نقاط القوة ونسب التوافق.", "Compare the job with your profile and review strengths, gaps, and fit."],
      static_50: ["المسمى الوظيفي", "Job title"],
      static_51: ["اسم الشركة", "Company"],
      static_52: ["الوصف الوظيفي والمتطلبات", "Job description and requirements"],
      static_53: ["تحليل التوافق الآن", "Analyze fit"],
      static_54: ["لم يتم إجراء تحليل بعد", "No analysis yet"],
      static_55: ["اختر وظيفة من نتائج البحث واضغط على \"تقييم\"، أو الصق الوصف الوظيفي يدوياً.", "Choose a job from search results or paste a job description."],
      static_56: ["نسبة التوافق", "Fit estimate"],
      static_57: ["التوافق التقني", "Technical skills"],
      static_58: ["مستوى الخبرة", "Experience"],
      static_59: ["المسار المهني", "Career alignment"],
      static_60: ["نقاط القوة والتوافق", "Strengths and matches"],
      static_61: ["الفجوات أو المتطلبات الناقصة", "Gaps and missing requirements"],
      static_62: ["صياغة خطاب تقديم مخصص", "Draft a tailored cover letter"],
      static_63: ["حفظ في جدول تتبعي", "Save application draft"],
      static_64: ["مسودة خطاب التقديم", "Cover letter draft"],
      static_65: ["إجمالي تقديماتي", "My applications"],
      static_66: ["مسودات (Drafted)", "Drafted"],
      static_67: ["جميع الحالات", "All statuses"],
      static_68: ["إضافة تقديم جديد", "Add application"],
      static_69: ["التاريخ", "Date"],
      static_70: ["الشركة", "Company"],
      static_71: ["الوظيفة", "Role"],
      static_72: ["الحالة", "Status"],
      static_74: ["ملاحظات", "Notes"],
      static_75: ["إجراءات", "Actions"],
      static_76: ["أداة الاستعلام ومقارنة الرواتب", "Salary reference lookup"],
      static_77: ["قارن المؤشرات المرجعية المحلية. المصدر والتاريخ غير موثقين؛ المؤشر ليس راتبًا ولا متوسط سوق مثبتًا.", "Compare local reference indices. Source and date are unverified; the index is not a salary or verified market average."],
      static_78: ["بحث", "Search"],
      static_79: ["الاسم الكامل", "Full name"],
      static_80: ["المسمى المهني المستهدف", "Professional title"],
      static_81: ["رقم الهاتف", "Phone"],
      static_82: ["سنوات الخبرة", "Years of experience"],
      static_83: ["المهارات التقنية (مفصولة بفواصل)", "Skills (comma separated)"],
      static_84: ["نبذة عن مسارك المهني", "Career summary"],
      static_85: ["حفظ الملف الشخصي", "Save profile"],
      static_86: ["رفع وتحليل السيرة", "Upload and analyze CV"],
      static_88: ["التقديم على الموقع الأصلي", "Apply on original site"],
      static_89: ["تحليل التوافق", "Analyze fit"],
      static_90: ["إغلاق", "Close"],
      static_91: ["إضافة طلب توظيف للتتبع", "Track an application"],
      static_92: ["اسم الشركة *", "Company *"],
      static_93: ["المسمى الوظيفي *", "Job title *"],
      static_94: ["رابط الوظيفة", "Job URL"],
      static_95: ["إلغاء", "Cancel"],
      static_96: ["إضافة", "Add"],
      static_97: ["إنشاء حساب جديد", "Create account"],
      static_98: ["الاسم الأول *", "First name *"],
      static_100: ["اسم العائلة", "Last name"],
      static_101: ["البريد الإلكتروني *", "Email *"],
      static_102: ["كلمة المرور *", "Password *"],
      static_103: ["إنشاء الحساب", "Create account"],
      static_104: ["الاسم", "Name"],
      static_105: ["البريد الإلكتروني / اسم المستخدم", "Email / username"],
      static_106: ["تاريخ الإنشاء", "Created"],
      savedJobs: ['الوظائف المحفوظة', 'Saved jobs'], rolesLabel: ['المسميات الوظيفية (متعدد)', 'Job titles (multiple)'],
      rolesHelp: ['اختر حتى 4 مسميات، أو اكتب مسميات أخرى وأضفها. افصل بينها بفاصلة.', 'Choose up to 4 titles, or type your own and add them. Separate custom titles with commas.'],
      personalSearch: ['بحث حسب ملفي واهتماماتي', 'Search my profile & interests'], discoverForMe: ['اكتشف وظائف لي دون كتابة', 'Find jobs for me'],
      savedJobsHelp: ['احتفظ بالوظائف للعودة إليها لاحقاً. الحفظ لا يسجل تقديم طلب.', 'Keep jobs to revisit later. Saving a job does not record an application.'],
      searchSaved: ['البحث في المحفوظات', 'Search saved jobs'], semanticAnalysis: ['تحليل ذكي مفصل عند الضغط على التقييم', 'Use detailed AI analysis when I evaluate'],
      prepareInterview: ['حضّر مقابلة لهذه الوظيفة', 'Prepare for this interview'], interviewPreparation: ['تحضير المقابلة', 'Interview preparation'],
      personalizationSettings: ['التخصيص من نشاطي', 'Personalization from my activity'], learnFromActivity: ['تعلم اهتماماتي من الوظائف التي أشاهدها وأحفظها وأتقدم لها', 'Learn my interests from jobs I view, save, and apply for'],
      resetHistory: ['مسح سجل التخصيص', 'Clear personalization history'], saveJob: ['حفظ الوظيفة', 'Save job'], saved: ['محفوظة', 'Saved'],
      removeSaved: ['إزالة من المحفوظات', 'Remove saved job'], details: ['التفاصيل', 'Details'], evaluate: ['تقييم الوظيفة', 'Evaluate job'],
      apply: ['التقديم ↗', 'Apply ↗'], track: ['تتبع الطلب', 'Track application'], dismiss: ['غير مهتم', 'Not interested'],
      searching: ['جاري البحث...', 'Searching…'], error: ['تعذر إكمال الطلب: ', 'Request failed: '],
      emptySearch: ['اختر مسميات ومواقع، أو اضغط «اكتشف وظائف لي» للبدء من ملفك واهتماماتك.', 'Choose roles and locations, or select “Find jobs for me” to use your profile and interests.'],
      noResults: ['لا توجد وظائف مطابقة. جرّب توسيع الفلاتر أو تغيير بوابة البحث.', 'No matching jobs. Broaden your filters or try another portal.'],
      noSaved: ['لم تحفظ وظائف بعد. اضغط علامة الحفظ على أي نتيجة للعودة إليها هنا.', 'No saved jobs yet. Use the save button on any result to find it here.'],
      aiReady: ['المساعد الذكي جاهز', 'AI assistant ready'], aiNotConfigured: ['بحث جاهز · المساعد ينتظر التفعيل', 'Search ready · AI setup pending'],
      aiAvailable: ['التحليل الذكي والكتابة متاحان عند طلبهما. نتائج البحث تستخدم مطابقة سريعة.', 'AI analysis and writing are available on request. Search results use quick matching.'],
      aiUnavailable: ['البحث والمطابقة والحفظ تعمل الآن. التحليل الذكي سيتاح بعد ضبط المفتاح على الخادم.', 'Search, matching, and saved jobs work now. AI analysis will be available after server setup.'],
      aiUsed: ['تم التحليل بالذكاء الاصطناعي', 'Generated with AI'], localUsed: ['نتيجة مبنية على المطابقة المحلية', 'Based on local matching'], cached: [' · نتيجة محفوظة لتقليل التكلفة', ' · Reused result to reduce cost'],
      outage: ['خدمة الدخول غير متاحة مؤقتاً. سنحاول استعادة جلستك تلقائياً مع الحفاظ على الصفحة.', 'Sign-in service is temporarily unavailable. We will retry restoring your session while keeping this page.'],
      restored: ['تم استعادة جلستك', 'Session restored'], evaluating: ['جاري التحليل...', 'Analyzing…'], evalAction: ['تحليل التوافق الآن', 'Analyze fit'],
      coverAction: ['صياغة خطاب تقديم مخصص', 'Draft a tailored cover letter'], drafting: ['جاري إعداد المسودة...', 'Preparing draft…'], interviewLoading: ['جاري تحضير المقابلة...', 'Preparing interview…'],
      copied: ['تم نسخ الخطاب', 'Letter copied'], bookmarkAdded: ['تم حفظ الوظيفة', 'Job saved'], bookmarkRemoved: ['تمت إزالة الوظيفة من المحفوظات', 'Job removed from saved jobs'],
      targetRoles: ['المسميات التي أبحث عنها (حتى 4)', 'Target roles (up to 4)'], desiredLocations: ['المواقع المفضلة (كل موقع في سطر)', 'Preferred locations (one per line)'], languagesLabel: ['اللغات ومستواك فيها (كل لغة في سطر)', 'Languages and proficiency (one per line)'],
      careerPlan: ['خطة تطويري', 'My career plan'], careerPlanHelp: ['احفظ ملفك ثم اطلب خطة للمهارات والخطوات التالية بناءً على خبرتك واهتماماتك.', 'Save your profile, then request a skills and next steps plan based on your experience and interests.'], nextSteps: ['الخطوات التالية', 'Next steps'], suggestedPositions: ['مسميات يمكنك استكشافها', 'Roles to explore'], strengths: ['نقاط القوة', 'Strengths'],
      profileNeeded: ['أضف مسماك الوظيفي ومهاراتك أو ارفع سيرتك لبدء بحث مناسب لك.', 'Add your role and skills or upload your CV to get relevant jobs.'],
      candidateQuestions: ['أسئلة تطرحها على الشركة', 'Questions to ask the employer'], preparationPlan: ['خطة التحضير', 'Preparation plan'], gaps: ['نقاط تحتاج تحضيراً', 'Areas to prepare'], cautions: ['ملاحظات للمراجعة', 'Review notes'], evidence: ['أدلة من ملفك', 'Evidence from your profile']
    };
    function t(key) { const pair = translations[key]; return pair ? pair[isArabic ? 0 : 1] : key; }
    function getAuthHeaders() { return {'Content-Type': 'application/json'}; }
    function setSessionStatus(message) {
      const box = document.getElementById('sessionStatus');
      box.textContent = message;
      box.classList.toggle('hidden', !message);
    }
    async function refreshSession() {
      if (!refreshPromise) {
        refreshPromise = (async () => {
          const response = await nativeFetch('/api/auth/refresh', {method:'POST', credentials:'same-origin', headers:getAuthHeaders()});
          const data = await response.json();
          if (!response.ok) {
            const error = new Error(data.error || t('outage')); error.status = response.status; throw error;
          }
          if (data.user) currentUser = data.user;
          return data;
        })().finally(() => { refreshPromise = null; });
      }
      return refreshPromise;
    }
    async function apiFetch(url, options = {}, retry = true) {
      let response;
      const controller = new AbortController();
      const path = new URL(url, location.origin).pathname;
      // Search providers, document processing and AI legitimately exceed the
      // short session/read timeout. Do not abandon their response after 15s.
      const longOperation = /^\/api\/(?:search(?:\/|$)|evaluate$|generate-cover-letter$|interview$|career-insights$|jobs\/compare$|cv(?:s|\/|$)|market\/|studio\/|resumes(?:\/|$))/.test(path);
      const timeoutMs = path === '/api/cv/assess' ? 15000 : longOperation ? 180000 : path.startsWith('/api/career/') ? 60000 : 15000;
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        response = await nativeFetch(url, {signal: options.signal || controller.signal, ...options, credentials:'same-origin'});
      } catch (error) {
        window.PlatformDiagnostics?.report('CLIENT_NETWORK_ERROR', {type: error.name});
        if (error.name === 'AbortError' && controller.signal.aborted) {
          throw new Error(isArabic ? 'انتهت مهلة العملية. حاول مجدداً بعد قليل؛ لا تعِد إرسال الطلب أثناء تنفيذه.' : 'The operation timed out. Try again shortly; avoid resubmitting while it is running.');
        }
        throw error;
      } finally {
        clearTimeout(timer);
      }
      if (response.status === 401 && retry && !String(url).startsWith('/api/auth/')) {
        try { await refreshSession(); return await apiFetch(url, options, false); }
        catch (error) {
          if (error.status === 401) { currentUser = null; showLoginOverlay(); }
          else setSessionStatus(t('outage'));
          throw error;
        }
      }
      if (!response.ok) {
        let data = {}; try { data = await response.json(); } catch (_) {}
        const error = new Error(data.error || `HTTP ${response.status}`); error.status = response.status; error.code = data.code; error.data = data;
        if (response.status === 401) { currentUser = null; showLoginOverlay(); }
        if (response.status === 503 && (data.code === 'AUTH_UNAVAILABLE' || String(url).startsWith('/api/auth/'))) setSessionStatus(t('outage'));
        throw error;
      }
      return response;
    }
    async function initializeUser() {
      document.getElementById('workspaceLoading').classList.remove('hidden');
      window.SeertifyOnboarding?.reset();
      try {
        profileDirtyFields.clear(); profileLoadGeneration++; profileSaving = false;
        document.getElementById('profileForm').reset();
        document.querySelector('#profileForm button[type=submit]').disabled = false;
        ['detailModal', 'addTrackerModal', 'createUserModal', 'renameCVModal'].forEach(id => hideDialog(id, false));
        resetAIWorkflows(); window.HorizonUI?.reset?.(); window.OwnerMonitoring?.reset?.();
        setUploadFeedback(''); document.getElementById('cvUploadSuccessActions').classList.add('hidden');
        selectedCVId = null; cvLibrary = []; cvContextChanging = false; userCvData = null;
        renderCVSelectors();
        window.lastSearchResults = null; window.lastSearchMeta = {}; window.currentEvaluation = null; window.evaluatorJob = null;
        jobDetailRequests.clear(); jobDetailCache.clear();
        currentModalJob = null; allBookmarks = []; allTrackerApps = []; userCvData = null;
        preferences = {personalization_enabled:true, history_count:0};
        stateRestoring = true;
        selectedLocations = []; syncLocationUI();
        document.getElementById('searchQuery').value = '';
        document.getElementById('searchPortal').value = 'all';
        document.getElementById('searchRemote').value = '';
        document.getElementById('searchSeniority').value = '';
        document.getElementById('searchLimit').value = '20';
        document.getElementById('searchMinScore').value = '0';
        document.getElementById('matchLocationPref').checked = true;
        document.querySelectorAll('[name="searchModeOption"]').forEach(radio => { radio.checked = radio.value === 'tailored'; });
        ['evalJobTitle','evalCompany','evalJobDesc','coverLetterText','bookmarkSearch'].forEach(id => document.getElementById(id).value = '');
        ['evalResultCard','coverLetterBox','interviewBox','detailModal','careerInsightsBox','jobDetailStatus'].forEach(id => document.getElementById(id).classList.add('hidden'));
        document.getElementById('evalEmptyState').classList.remove('hidden');
        stateRestoring = false;
        restoreComparison();
        hideLoginOverlay(); renderUserUI(); setSessionStatus('');
        await Promise.allSettled([loadTracker(), loadProfile(), loadBookmarks(), loadPreferences(), loadAIStatus(), window.loadRecommendationChoices?.()]);
        const restored = restoreSearchState();
        if (!restored) renderSearchResults([], {initial:true});
        window.OrbitPages?.restore();
        applyLanguage();
        if (currentUser) window.SeertifyOnboarding?.start(currentUser.id);
      } finally {
        document.getElementById('workspaceLoading').classList.add('hidden');
      }
    }
    async function checkAuth() {
      try {
        const response = await apiFetch('/api/auth/me');
        const data = await response.json();
        currentUser = data.user;
        if (currentUser) await initializeUser(); else showLoginOverlay();
      } catch (error) {
        if (error.status === 401) showLoginOverlay(); else setSessionStatus(t('outage'));
      } finally { document.getElementById('workspaceLoading').classList.add('hidden'); }
    }
    // Shared modal behavior: one active dialog, contained focus, and an inert background.
    let activeDialog = null;
    let dialogReturnFocus = null;
    const dialogBackgroundState = new Map();
    function dialogFocusable(dialog) {
      return [...dialog.querySelectorAll('button, [href], input, select, textarea, [tabindex]')]
        .filter(element => !element.disabled && element.tabIndex >= 0 && element.getClientRects().length && !element.closest('[inert]'));
    }
    function showDialog(id, initialFocusId = null) {
      const dialog = document.getElementById(id);
      if (!dialog || activeDialog === dialog) return;
      const previousFocus = document.activeElement;
      if (activeDialog) hideDialog(activeDialog.id, false);
      dialogReturnFocus = previousFocus;
      activeDialog = dialog;
      dialog.classList.remove('hidden');
      for (const element of document.body.children) {
        if (element === dialog || ['SCRIPT', 'STYLE'].includes(element.tagName)) continue;
        dialogBackgroundState.set(element, element.inert);
        element.inert = true;
      }
      const initial = initialFocusId && document.getElementById(initialFocusId);
      (initial || dialogFocusable(dialog)[0] || dialog).focus();
    }
    function hideDialog(id, restoreFocus = true) {
      const dialog = document.getElementById(id);
      if (!dialog) return;
      dialog.classList.add('hidden');
      if (activeDialog !== dialog) return;
      activeDialog = null;
      for (const [element, wasInert] of dialogBackgroundState) element.inert = wasInert;
      dialogBackgroundState.clear();
      const target = dialogReturnFocus;
      dialogReturnFocus = null;
      if (restoreFocus && target?.isConnected && target.tabIndex >= 0 && target.getClientRects().length && !target.closest('[inert]')) target.focus();
      else if (restoreFocus) document.getElementById(`tab-${activeTab}`)?.focus();
    }
    function showLoginOverlay() {
      window.SeertifyOnboarding?.reset();
      showDialog('loginOverlay', 'loginEmail');
    }
    function hideLoginOverlay() { hideDialog('loginOverlay'); }
    function toggleSignup(show = document.getElementById('signupForm').classList.contains('hidden')) {
      document.getElementById('signupForm').classList.toggle('hidden', !show);
      document.getElementById('loginForm').classList.toggle('hidden', show);
      const toggle = document.getElementById('signupToggle');
      toggle.textContent = show ? 'العودة إلى تسجيل الدخول' : 'أنشئ حساباً جديداً';
      toggle.setAttribute('aria-expanded', String(show));
      document.getElementById('loginErrorAlert').classList.add('hidden');
      document.getElementById(show ? 'signupEmail' : 'loginEmail').focus();
    }
    async function handleSignup(event) {
      event.preventDefault();
      const btn = document.getElementById('signupSubmitBtn');
      if (btn.disabled) return;
      btn.disabled = true;
      const alert = document.getElementById('loginErrorAlert');
      alert.classList.add('hidden');
      const email = document.getElementById('signupEmail').value.trim().toLowerCase();
      const passwordField = document.getElementById('signupPassword');
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 25000);
      try {
        const response = await nativeFetch('/api/signup', {method:'POST', credentials:'same-origin',
          headers:{'Content-Type':'application/json'}, signal:controller.signal,
          body:JSON.stringify({email, password:passwordField.value, full_name:document.getElementById('signupName').value.trim()})});
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || 'تعذر إنشاء الحساب.');
        document.getElementById('loginEmail').value = email;
        document.getElementById('loginPassword').value = passwordField.value;
        passwordField.value = '';
        toggleSignup(false);
        await handleLogin({preventDefault() {}});
      } catch (error) {
        document.getElementById('loginErrorText').textContent = error.name === 'AbortError' ? 'انتهت مهلة الاتصال. حاول تسجيل الدخول أو أعد المحاولة لاحقاً.' : error.message;
        alert.classList.remove('hidden');
      } finally {
        clearTimeout(timer);
        btn.disabled = false;
      }
    }
    async function handleLogin(event) {
      event.preventDefault();
      const btn = document.getElementById('loginSubmitBtn');
      const original = btn.innerHTML; btn.disabled = true; btn.textContent = t('evaluating');
      const alert = document.getElementById('loginErrorAlert'); alert.classList.add('hidden');
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 15000);
      try {
        const response = await nativeFetch('/api/auth/login', {method:'POST', credentials:'same-origin', headers:getAuthHeaders(), signal:controller.signal, body:JSON.stringify({email:document.getElementById('loginEmail').value.trim(), password:document.getElementById('loginPassword').value})});
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || t('error'));
        currentUser = data.user;
        document.getElementById('loginPassword').value = '';
        const next = new URLSearchParams(location.search).get('next');
        if (next?.startsWith('/') && !next.startsWith('//')) {
          location.replace(location.origin + next);
          return;
        }
        await initializeUser(); showToast(t('restored'), 'success');
      } catch (error) {
        document.getElementById('loginErrorText').textContent = error.name === 'AbortError' ? (isArabic ? 'انتهت مهلة الاتصال بالخادم. حاول مجدداً.' : 'Connection timed out. Please try again.') : error.message;
        alert.classList.remove('hidden');
      } finally {
        clearTimeout(timer);
        btn.disabled = false; btn.innerHTML = original;
      }
    }
    async function handleLogout() {
      try {
        await apiFetch('/api/auth/logout', {method:'POST', headers:getAuthHeaders()}, false);
        try {
          if (currentUser) sessionStorage.removeItem(searchStateKey());
          if (currentUser) sessionStorage.removeItem(comparisonStateKey());
        } catch (_) { /* Logout still completes when browser storage is blocked. */ }
        resetAIWorkflows();
        currentUser = null; window.lastSearchResults = []; allBookmarks = []; allTrackerApps = [];
        location.reload();
      } catch (error) { showToast(t('error') + error.message, 'error'); }
    }
    function isAIAdminUser() {
      if (!currentUser) return false;
      const email = (currentUser.email || '').toLowerCase().trim();
      return !!currentUser.is_admin || email === 'abdulrahman4khaled@gmail.com';
    }
    function renderUserUI() {
      if (!currentUser) return;
      window.OwnerMonitoring?.start(currentUser);
      const isAdmin = isAIAdminUser();
      const badge = document.getElementById('userHeaderBadge'); badge.classList.remove('hidden'); badge.classList.add('flex');
      document.getElementById('headerUserName').textContent = currentUser.name || currentUser.email;
      document.getElementById('headerAdminTag').classList.toggle('hidden', !isAdmin);
      document.getElementById('tab-admin').classList.toggle('hidden', !isAdmin);
      document.getElementById('tab-admin').classList.toggle('flex', !!isAdmin);
      if (isAdmin) {
        loadAdminAIProvider();
      }
    }
    function applyLanguage(force = false) {
      document.documentElement.dir = isArabic ? 'rtl' : 'ltr'; document.documentElement.lang = isArabic ? 'ar' : 'en';
      document.getElementById('langText').textContent = isArabic ? 'English' : 'العربية';
      if (!isArabic || force) {
        document.querySelectorAll('[data-i18n]').forEach(element => { element.textContent = t(element.dataset.i18n); });
        document.querySelectorAll('[data-i18n-label]').forEach(element => { element.setAttribute('aria-label', t(element.dataset.i18nLabel)); });
      }
      document.getElementById('bookmarkSearch').placeholder = t('searchSaved');
      renderWorkspaceHeading();
      document.getElementById('dropdownSelectedCount').textContent = `${selectedLocations.length} ${t('selectedCount')}`;
      updateRolePreview(); renderRoleOptions(); filterLocationOptions(); renderAIStatus(); renderPreferenceHints();
      renderComparison(); renderCVTarget(); renderCVSelectors();
      if (careerHubData && careerHubDataScope === aiWorkflowScope()) renderCareerHub(careerHubData);
    }
    function toggleLanguage() {
      isArabic = !isArabic; appearanceStorage.setItem('ai_job_search_language', isArabic ? 'ar' : 'en'); applyLanguage(true);
      if (window.lastSearchResults) renderSearchResults(window.lastSearchResults, window.lastSearchMeta || {});
      renderBookmarks(); filterTrackerTable();
    }
    function toggleDarkMode() {
      const isDark = document.documentElement.classList.toggle('dark');
      appearanceStorage.setItem('ai_job_search_theme', isDark ? 'dark' : 'light');
      document.getElementById('themeIcon').className = isDark ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
    }
    function renderWorkspaceHeading() {
      const copy = {
        search: [["خبرتك تستحق\nفرصة تناسبها.", "Your experience.\nNew possibilities."], ["ابحث بكل مرشحاتك، قارن ما يناسبك، وابنِ سيرة تعبّر عنك. خطوتك التالية تبدأ من هنا.", "Search with every filter, compare your options, and build a resume that reflects your experience."]],
        evaluator: [["هل هذه الوظيفة مناسبة لك؟", "Is this role a good fit?"], ["أضف تفاصيل الوظيفة وقارن متطلباتها بخبراتك ومهاراتك.", "Add a job description to compare its requirements with your experience and skills."]],
        bookmarks: [["فرص تستحق العودة إليها", "Your saved opportunities"], ["راجع الوظائف التي حفظتها واختر خطوتك التالية.", "Revisit the roles you saved and decide what to do next."]],
        tracker: [["طلباتك، بوضوح", "Your applications, organized"], ["تابع كل طلب من المسودة حتى العرض الوظيفي.", "Keep track of each application from first draft to offer."]],
        salary: [["تعرّف على الرواتب", "Explore salary references"], ["ابحث عن مؤشرات الرواتب وقارن بين الشركات.", "Look up salary reference indices and compare companies."]],
        career: [["مسارك المهني والجاهزية", "Your Career & Market Readiness"], ["حلل فجواتك، واكتشف مساراتك الأربعة، وتابع خارطة تطورك المهني.", "Diagnose gaps, explore 4 career pathways, and follow your continuous roadmap."]],
        profile: [["خبراتك تصنع الفرق", "Make your experience count"], ["حدّث ملفك وسيرتك لتجد فرصاً أقرب إلى أهدافك.", "Keep your profile and CV up to date to find roles closer to your goals."]],
        admin: [["لوحة الإدارة والتحكم", "Administration Panel"], ["التحكم بمحرك الذكاء الاصطناعي وإدارة حسابات ومستخدمي المنصة.", "Configure AI model providers and manage platform users."]]
      };
      const entry = copy[activeTab] || copy.search, language = isArabic ? 0 : 1;
      document.getElementById('workspaceTitle').textContent = entry[0][language];
      document.getElementById('workspaceDescription').textContent = entry[1][language];
      document.body.dataset.workspaceTab = activeTab;
      document.getElementById('horizonBreadcrumb').textContent = document.querySelector(`#tab-${activeTab} [data-i18n]`)?.textContent || entry[0][language];
    }
    function switchTab(tabId, persist = true) {
      if (!document.getElementById(`content-${tabId}`) || (tabId === 'admin' && !currentUser?.is_admin)) tabId = 'search';
      document.querySelectorAll('.tab-btn[id^="tab-"]').forEach(btn => { btn.classList.remove('active','bg-brand-50','dark:bg-slate-700','text-brand-600','dark:text-brand-300'); btn.classList.add('text-slate-600','dark:text-slate-400'); btn.setAttribute('aria-selected','false'); btn.tabIndex = -1; });
      document.querySelectorAll('.tab-content').forEach(section => section.classList.add('hidden'));
      const btn = document.getElementById(`tab-${tabId}`);
      btn.classList.add('active','bg-brand-50','dark:bg-slate-700','text-brand-600','dark:text-brand-300'); btn.classList.remove('text-slate-600','dark:text-slate-400'); btn.setAttribute('aria-selected','true'); btn.tabIndex = 0;
      document.getElementById(`content-${tabId}`).classList.remove('hidden'); activeTab = tabId;
      renderWorkspaceHeading();
      window.OrbitPages?.sync(tabId, persist);
      if (persist) persistSearchState();
      if (tabId === 'tracker') loadTracker(); if (tabId === 'career') loadCareerHub(); if (tabId === 'profile') { loadProfile(); loadPreferences(); loadCVDrafts(); telegramDigestAction(); }
      if (tabId === 'bookmarks') loadBookmarks(); if (tabId === 'admin') { loadAdminUsers(); loadAdminAIProvider(); }
    }

    let toastTimeout;
    function showToast(message, type = 'info') {
      const toast = document.getElementById('toast');
      toast.className = `fixed bottom-6 left-6 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-medium ${type === 'success' ? 'bg-emerald-600 text-white' : type === 'error' ? 'bg-red-600 text-white' : 'bg-slate-800 text-white'}`;
      toast.textContent = message; clearTimeout(toastTimeout); toastTimeout = setTimeout(() => toast.classList.add('hidden'), 4500);
    }
    async function loadAIStatus() {
      const scope = aiWorkflowScope();
      try { const result = await (await apiFetch('/api/ai/status')).json(); if (scope === aiWorkflowScope()) { aiStatus = result; renderAIStatus(); } } catch (_) { if (scope === aiWorkflowScope()) renderAIStatus(); }
    }
    function renderAIStatus() {
      const ready = !!(aiStatus.configured ?? aiStatus.enabled);
      document.getElementById('aiStatusBadge').textContent = t(ready ? 'aiReady' : 'aiNotConfigured');
      document.getElementById('aiCapabilityNote').textContent = t(ready ? 'aiAvailable' : 'aiUnavailable');
      document.getElementById('cvAIAvailability').textContent = t(ready ? 'aiClickOnly' : 'aiUnavailable');
      syncAIActionButtons();
    }
    function aiMethodLabel(ai = {}) {
      return t(ai.used ? 'aiUsed' : 'localUsed') + (ai.cached ? t('cached') : '') + (ai.error ? ` · ${ai.error}` : '');
    }

    function positionSearchPicker(panelId, triggerId) {
      const panel = document.getElementById(panelId);
      if (panel.classList.contains('hidden')) return;
      if (window.matchMedia('(max-width: 640px)').matches) {
        panel.removeAttribute('style');
        // iOS keeps the layout viewport tall while its keyboard covers it.
        const viewport = window.visualViewport;
        if (viewport) {
          const covered = Math.max(0, innerHeight - viewport.height - viewport.offsetTop);
          panel.style.bottom = `max(${covered + 12}px, env(safe-area-inset-bottom))`;
          panel.style.maxHeight = `${Math.max(80, viewport.height - 24)}px`;
        }
        return;
      }
      const trigger = document.getElementById(triggerId).getBoundingClientRect();
      const width = Math.min(Math.max(trigger.width, 320), 420, innerWidth - 32);
      Object.assign(panel.style, {position:'fixed', insetInlineStart:'auto', insetInlineEnd:'auto', left:`${Math.max(16, Math.min(isArabic ? trigger.right - width : trigger.left, innerWidth - width - 16))}px`, right:'auto', width:`${width}px`, top:'16px', bottom:'auto', maxHeight:`${innerHeight - 32}px`, overflowY:'auto'});
      panel.style.top = `${Math.max(16, Math.min(trigger.bottom + 8, innerHeight - panel.offsetHeight - 16))}px`;
    }
    function positionOpenSearchPickers() {
      positionSearchPicker('rolesDropdownPanel','rolesDropdownTrigger');
      positionSearchPicker('locationDropdownPanel','locationDropdownTrigger');
    }
    let pickerFrame = 0;
    function scheduleSearchPickerPosition() {
      if (pickerFrame) return;
      pickerFrame = requestAnimationFrame(() => { pickerFrame = 0; positionOpenSearchPickers(); });
    }
    window.addEventListener('resize',scheduleSearchPickerPosition);
    window.addEventListener('scroll',scheduleSearchPickerPosition,{passive:true});
    window.visualViewport?.addEventListener('resize',scheduleSearchPickerPosition);
    window.visualViewport?.addEventListener('scroll',scheduleSearchPickerPosition,{passive:true});

    const roleCatalog = [
      ['Software Engineer','مهندس برمجيات'], ['Frontend Developer','مطور واجهات'], ['Backend Developer','مطور أنظمة خلفية'], ['Full Stack Developer','مطور متكامل'],
      ['Python Developer','مطور بايثون'], ['AI Engineer','مهندس ذكاء اصطناعي'], ['Data Engineer','مهندس بيانات'], ['Data Analyst','محلل بيانات'], ['Data Scientist','عالم بيانات'],
      ['DevOps Engineer','مهندس ديف أوبس'], ['Cybersecurity Specialist','أخصائي أمن سيبراني'], ['IT Support','دعم فني'], ['UX Designer','مصمم تجربة المستخدم'],
      ['Project Manager','مدير مشروع'], ['Product Manager','مدير منتج'], ['Business Analyst','محلل أعمال'], ['Accountant','محاسب'], ['Financial Analyst','محلل مالي'],
      ['Human Resources Specialist','أخصائي موارد بشرية'], ['Administrative Assistant','مساعد إداري'], ['Customer Service','خدمة العملاء'], ['Sales Representative','مندوب مبيعات'],
      ['Marketing Specialist','أخصائي تسويق'], ['Digital Marketing Specialist','أخصائي تسويق رقمي'], ['Content Writer','كاتب محتوى'], ['Graphic Designer','مصمم جرافيك'],
      ['Civil Engineer','مهندس مدني'], ['Electrical Engineer','مهندس كهربائي'], ['Mechanical Engineer','مهندس ميكانيكي'], ['Quality Engineer','مهندس جودة'],
      ['Supply Chain Specialist','أخصائي سلسلة الإمداد'], ['Procurement Specialist','أخصائي مشتريات'], ['Nurse','ممرض'], ['Pharmacist','صيدلي'], ['Teacher','معلم']
    ];
    function roleDisplayName(value) {
      const preset = roleCatalog.find(([en, ar]) => [en.toLowerCase(), ar.toLowerCase()].includes(value.toLowerCase()));
      return preset ? (isArabic ? preset[1] : preset[0]) : value;
    }
    function roleOptionValues() {
      return parseRoles([...(preferences.suggested_queries || []), ...textList(userCvData?.parsed?.suggested_queries), ...roleCatalog.map(item => item[0]), ...parseRoles(document.getElementById('searchQuery').value)].join(', '));
    }
    function renderRoleOptions() {
      const input = document.getElementById('roleSearchInput'), query = input.value.trim().toLowerCase();
      input.placeholder = t('searchRoles');
      const selected = parseRoles(document.getElementById('searchQuery').value).map(role => role.toLowerCase());
      const values = roleOptionValues().filter(value => !query || value.toLowerCase().includes(query) || roleDisplayName(value).toLowerCase().includes(query));
      document.getElementById('roleOptionsList').innerHTML = values.length ? values.map((value, index) => `<label for="searchRoleOption${index}" class="multi-select-option"><input id="searchRoleOption${index}" type="checkbox" class="role-checkbox" data-role="${escapeHtml(value)}" ${selected.includes(value.toLowerCase()) ? 'checked' : ''} ${selected.length >= 4 && !selected.includes(value.toLowerCase()) ? 'disabled' : ''} onchange="toggleSearchRole(this.dataset.role, this.checked)"><span>${escapeHtml(roleDisplayName(value))}${isArabic && roleDisplayName(value) !== value ? `<small class="block text-slate-500" dir="ltr">${escapeHtml(value)}</small>` : ''}</span></label>`).join('') : `<p class="text-sm text-slate-500 p-3">${escapeHtml(t('noRoleOptions'))}</p>`;
      document.getElementById('addCustomRoleBtn').classList.toggle('hidden', !query || parseRoles(input.value).every(value => selected.includes(value.toLowerCase())));
      positionSearchPicker('rolesDropdownPanel','rolesDropdownTrigger');
    }
    function toggleRolesDropdown(event) {
      event?.stopPropagation();
      const panel = document.getElementById('rolesDropdownPanel');
      if (!panel.classList.contains('hidden')) { closeRolesDropdown(); return; }
      document.getElementById('rolesSelectionError').textContent = '';
      closeLocationDropdown(); panel.classList.remove('hidden'); document.body.classList.add('picker-open');
      document.getElementById('rolesDropdownTrigger').setAttribute('aria-expanded','true');
      document.getElementById('roleSearchInput').value = ''; renderRoleOptions();
      positionSearchPicker('rolesDropdownPanel','rolesDropdownTrigger');
      document.getElementById('roleSearchInput').focus({preventScroll:true});
    }
    function closeRolesDropdown(restoreFocus = false) {
      const panel = document.getElementById('rolesDropdownPanel'), wasOpen = !panel.classList.contains('hidden');
      panel.classList.add('hidden'); document.getElementById('rolesDropdownTrigger').setAttribute('aria-expanded','false');
      if (document.getElementById('locationDropdownPanel')?.classList.contains('hidden')) document.body.classList.remove('picker-open');
      if (restoreFocus && wasOpen) document.getElementById('rolesDropdownTrigger').focus();
    }
    function setSearchRoles(roles) {
      const values = parseRoles(roles.join(', '));
      const error = values.length > 4 ? t('rolesLimit') : values.some(value => value.length > 120 || value.startsWith('-')) ? t('roleInvalid') : '';
      document.getElementById('rolesSelectionError').textContent = error;
      if (error) { updateRolePreview(); return false; }
      document.getElementById('searchQuery').value = values.join(', ');
      updateRolePreview(); persistSearchState(); return true;
    }
    function initializeSearchChoices() {
      const search = document.getElementById('content-search');
      function choiceFromEvent(event) {
        const label = event.target.closest('label');
        if (!label || !search.contains(label) || event.target.closest('input, button, a, select, textarea')) return null;
        return label.querySelector('input[type="checkbox"], input[type="radio"]');
      }
      // Keep focus inside an open picker until a text/row click is handled.
      search.addEventListener('pointerdown', event => {
        if (choiceFromEvent(event)) event.preventDefault();
      });
      search.addEventListener('click', event => {
        const control = choiceFromEvent(event);
        if (!control) return;
        event.preventDefault();
        if (!control.disabled) {
          control.focus({preventScroll:true});
          control.click();
        }
      });
    }
    function toggleSearchRole(value, checked) {
      const roles = parseRoles(document.getElementById('searchQuery').value).filter(role => checked || role.toLowerCase() !== value.toLowerCase());
      if (checked) roles.push(value);
      setSearchRoles(roles);
    }
    function addCustomSearchRoles() {
      const input = document.getElementById('roleSearchInput');
      const additions = parseRoles(input.value).map(value => roleCatalog.find(([en,ar]) => [en.toLowerCase(),ar.toLowerCase()].includes(value.toLowerCase()))?.[0] || value);
      if (!setSearchRoles([...parseRoles(document.getElementById('searchQuery').value), ...additions])) return;
      input.value = ''; renderRoleOptions(); input.focus();
    }
    function clearSearchRoles() { setSearchRoles([]); }
    document.addEventListener('click', event => { if (!document.getElementById('rolesDropdownContainer').contains(event.target)) closeRolesDropdown(); });

    // --- Location Multi-Select State & Management ---
    let selectedLocations = [];

    function toggleLocationDropdown(e) {
      if (e) e.stopPropagation();
      const panel = document.getElementById('locationDropdownPanel');
      const chevron = document.getElementById('locationChevron');
      if (!panel) return;
      const isHidden = panel.classList.contains('hidden');
      if (isHidden) {
        closeRolesDropdown();
        panel.classList.remove('hidden');
        document.getElementById('locationDropdownTrigger').setAttribute('aria-expanded', 'true');
        if (chevron) chevron.classList.add('rotate-180');
        const input = document.getElementById('locationSearchInput');
        if (input) {
          input.value = '';
          filterLocationOptions();
          positionSearchPicker('locationDropdownPanel','locationDropdownTrigger');
          input.focus({preventScroll:true});
        }
      } else {
        closeLocationDropdown();
      }
    }

    function closeLocationDropdown(restoreFocus = false) {
      const panel = document.getElementById('locationDropdownPanel');
      const chevron = document.getElementById('locationChevron');
      const trigger = document.getElementById('locationDropdownTrigger');
      const wasOpen = panel && !panel.classList.contains('hidden');
      if (panel) panel.classList.add('hidden');
      if (document.getElementById('rolesDropdownPanel')?.classList.contains('hidden')) document.body.classList.remove('picker-open');
      if (chevron) chevron.classList.remove('rotate-180');
      trigger?.setAttribute('aria-expanded', 'false');
      if (restoreFocus && wasOpen) trigger?.focus();
    }

    // Close on click outside
    document.addEventListener('click', function(e) {
      const container = document.getElementById('locationDropdownContainer');
      if (container && !container.contains(e.target)) {
        closeLocationDropdown();
      }
    });

    function addLocationSelection(value, label) {
      const cleanVal = (value || '').trim();
      if (!cleanVal) return;
      const exists = selectedLocations.some(l => l.value.toLowerCase() === cleanVal.toLowerCase());
      if (!exists) {
        selectedLocations.push({ value: cleanVal, label: label || cleanVal });
        syncLocationUI();
      }
    }

    function removeLocation(value, e) {
      if (e) e.stopPropagation();
      selectedLocations = selectedLocations.filter(l => l.value.toLowerCase() !== (value || '').trim().toLowerCase());
      syncLocationUI();
    }

    function quickToggleLocation(val, label) {
      const cleanVal = (val || '').trim();
      const idx = selectedLocations.findIndex(l => l.value.toLowerCase() === cleanVal.toLowerCase());
      if (idx >= 0) {
        selectedLocations.splice(idx, 1);
      } else {
        selectedLocations.push({ value: cleanVal, label: label || cleanVal });
      }
      syncLocationUI();
    }

    function handleLocationCheckboxChange(cb) {
      const val = cb.value;
      const label = cb.getAttribute('data-label') || val;
      if (cb.checked) {
        addLocationSelection(val, label);
      } else {
        removeLocation(val);
      }
    }

    function clearSelectedLocations(e) {
      if (e) e.stopPropagation();
      selectedLocations = [];
      syncLocationUI();
    }

    function addCustomLocationFromSearch() {
      const input = document.getElementById('locationSearchInput');
      if (!input) return;
      const val = input.value.trim();
      if (val) {
        parseRoles(val).forEach(value => { const preset = [...document.querySelectorAll('.location-checkbox')].find(cb => cb.value.toLowerCase() === value.toLowerCase() || cb.dataset.label?.toLowerCase() === value.toLowerCase()); addLocationSelection(preset?.value || value, preset?.dataset.label || value); });
        input.value = '';
        filterLocationOptions(); input.focus();
      }
    }

    function syncLocationUI() {
      const pillsContainer = document.getElementById('selectedLocationsPills');
      const countBadge = document.getElementById('selectedLocationsCountBadge');
      const clearBtn = document.getElementById('clearLocationsBtn');
      const dropdownCount = document.getElementById('dropdownSelectedCount');
      const hiddenInput = document.getElementById('searchLocation');

      if (selectedLocations.length === 0) {
        if (pillsContainer) pillsContainer.textContent = '';
        if (countBadge) countBadge.classList.add('hidden');
        if (clearBtn) clearBtn.classList.add('hidden');
        if (dropdownCount) dropdownCount.textContent = `0 ${t('selectedCount')}`;
        if (hiddenInput) hiddenInput.value = '';
      } else {
        if (pillsContainer) {
          pillsContainer.innerHTML = selectedLocations.map(loc => `
            <span class="inline-flex items-center gap-1 bg-brand-100 dark:bg-brand-950/80 text-brand-800 dark:text-brand-300 text-[11px] font-semibold px-2 py-0.5 rounded-lg border border-brand-200 dark:border-brand-800 shadow-xs">
              <span>${escapeHtml(loc.label)}</span>
              <button type="button" data-location="${escapeHtml(loc.value)}" aria-label="${escapeHtml(t('removeLocationLabel') + ': ' + loc.label)}" onclick="removeLocation(this.dataset.location, event)" class="hover:text-red-500 hover:bg-brand-200/50 rounded-full w-6 h-6 flex items-center justify-center transition">
                <i class="fa-solid fa-xmark text-[9px]"></i>
              </button>
            </span>
          `).join('');
        }
        if (countBadge) {
          countBadge.textContent = selectedLocations.length;
          countBadge.classList.remove('hidden');
        }
        if (clearBtn) clearBtn.classList.remove('hidden');
        if (dropdownCount) dropdownCount.textContent = `${selectedLocations.length} ${t('selectedCount')}`;
        if (hiddenInput) hiddenInput.value = selectedLocations.map(l => l.value).join(', ');
      }

      persistSearchState();
      // Sync checkboxes
      const checkboxes = document.querySelectorAll('.location-checkbox');
      checkboxes.forEach(cb => {
        const isChecked = selectedLocations.some(l => l.value.toLowerCase() === cb.value.toLowerCase());
        cb.checked = isChecked;
      });
    }

    function filterLocationOptions() {
      const input = document.getElementById('locationSearchInput');
      if (input) input.placeholder = t('searchLocations');
      const query = (input ? input.value : '').toLowerCase().trim();
      const rows = document.querySelectorAll('.location-opt-row');
      const addContainer = document.getElementById('addCustomLocationContainer');
      const customLabel = document.getElementById('customLocationLabel');

      let matchCount = 0;
      rows.forEach(row => {
        const searchData = (row.getAttribute('data-search') || '').toLowerCase();
        const text = (row.textContent || '').toLowerCase();
        if (!query || searchData.includes(query) || text.includes(query)) {
          row.classList.remove('hidden');
          matchCount++;
        } else {
          row.classList.add('hidden');
        }
      });

      if (query && matchCount === 0) {
        if (addContainer) addContainer.classList.remove('hidden');
        if (customLabel) customLabel.textContent = query;
      } else if (query && !selectedLocations.some(l => l.value.toLowerCase() === query)) {
        if (addContainer) addContainer.classList.remove('hidden');
        if (customLabel) customLabel.textContent = query;
      } else {
        if (addContainer) addContainer.classList.add('hidden');
      }
      positionSearchPicker('locationDropdownPanel','locationDropdownTrigger');
    }

    function setQuery(q, loc) {
      document.getElementById('searchQuery').value = q;
      selectedLocations = [];
      if (loc) {
        addLocationSelection(loc, loc);
      } else {
        syncLocationUI();
      }
      performSearch();
    }

    function getSelectedSearchMode() {
      const radios = document.getElementsByName('searchModeOption');
      for (const r of radios) {
        if (r.checked) return r.value;
      }
      return 'tailored';
    }

    function updateSearchModeUI() {
      const mode = getSelectedSearchMode();
      const minScoreSelect = document.getElementById('searchMinScore');
      if (mode === 'general') {
        if (minScoreSelect) minScoreSelect.value = '0';
      }
    }

    function quickApplyCVParams() {
      if (!userCvData || !userCvData.parsed) {
        showToast('يرجى رفع سيرتك الذاتية أولاً من تبويب الملف الشخصي', 'info');
        return;
      }
      const p = userCvData.parsed;
      if (p.suggested_queries && p.suggested_queries.length > 0) {
        document.getElementById('searchQuery').value = p.suggested_queries.slice(0, 4).join(', ');
      } else if (p.title) {
        document.getElementById('searchQuery').value = p.title;
      }

      selectedLocations = [];
      let loc = p.location || (currentUser && currentUser.location) || '';
      if (loc) {
        const parts = loc.split(/[,/|•]+/).map(s => s.trim()).filter(Boolean);
        parts.forEach(part => addLocationSelection(part, part));
      } else {
        syncLocationUI();
      }

      if (p.seniority && ['junior', 'middle', 'senior', 'lead'].includes(p.seniority)) {
        document.getElementById('searchSeniority').value = p.seniority;
      }
      showToast('تمت تعبئة معايير البحث من سيرتك الذاتية وموقعك!', 'success');
    }

    // Search state stays in this tab, scoped to the authenticated account.
    const searchFields = ['searchPortal','searchQuery','searchCompany','searchRemote','searchSeniority','searchLimit','searchSort','searchMinScore'];
    // اقتراحات الجهات في حقل البحث: من سجلّ تقديماتك وسيرك — بلا أي طلب خارجي
    const companySuggestionSet = new Set();
    function addCompanySuggestions(names) {
      (Array.isArray(names) ? names : []).forEach(name => {
        const clean = String(name || '').trim();
        if (clean && clean.toLowerCase() !== 'unknown company') companySuggestionSet.add(clean);
      });
      const list = document.getElementById('companySuggestions');
      if (!list) return;
      list.innerHTML = Array.from(companySuggestionSet).sort((a, b) => a.localeCompare(b)).slice(0, 150)
        .map(name => `<option value="${escapeHtml(name)}"></option>`).join('');
    }
    function searchStateKey() { return 'ai_job_search_view:' + String(currentUser?.id || currentUser?.sub || currentUser?.email || ''); }
    function persistSearchState() {
      if (!currentUser || stateRestoring) return;
      const values = Object.fromEntries(searchFields.map(id => [id, document.getElementById(id)?.value || '']));
      const state = {values, locations:selectedLocations, tailored:getSelectedSearchMode() === 'tailored', matchLocation:document.getElementById('matchLocationPref').checked, results:window.lastSearchResults || [], meta:window.lastSearchMeta || {}, tab:activeTab, scroll:window.scrollY};
      try { sessionStorage.setItem(searchStateKey(), JSON.stringify(state)); } catch (_) { /* Storage may be disabled or full; the current page still works. */ }
    }
    function restoreSearchState() {
      let state; try { state = JSON.parse(sessionStorage.getItem(searchStateKey()) || 'null'); } catch (_) { return false; }
      if (!state || !state.values) return false;
      stateRestoring = true;
      searchFields.forEach(id => { if (state.values[id] !== undefined && document.getElementById(id)) document.getElementById(id).value = state.values[id]; });
      selectedLocations = Array.isArray(state.locations) ? state.locations.filter(loc => typeof loc.value === 'string' && typeof loc.label === 'string') : [];
      syncLocationUI();
      document.querySelectorAll('[name="searchModeOption"]').forEach(radio => { radio.checked = radio.value === (state.tailored ? 'tailored' : 'general'); });
      document.getElementById('matchLocationPref').checked = state.matchLocation !== false;
      updateSearchModeUI(); renderSearchResults(Array.isArray(state.results) ? state.results : [], state.meta || {});
      switchTab(state.tab || 'search', false); stateRestoring = false; updateRolePreview();
      requestAnimationFrame(() => window.scrollTo(0, Number(state.scroll) || 0));
      return true;
    }
    function parseRoles(text) {
      return [...new Map(String(text || '').split(/[,،;\n]+/).map(role => role.trim()).filter(Boolean).map(role => [role.toLowerCase(), role])).values()];
    }
    function updateRolePreview() {
      const roles = parseRoles(document.getElementById('searchQuery').value);
      document.getElementById('rolePreview').innerHTML = roles.map((role,index) => `<span class="inline-flex items-center gap-2 px-2 py-1 rounded-lg bg-brand-50 dark:bg-slate-700 text-brand-700 dark:text-brand-300 text-xs"><span>${escapeHtml(roleDisplayName(role))}</span><button type="button" onclick="removeSearchRole(${index})" aria-label="${escapeHtml((isArabic ? 'إزالة ' : 'Remove ') + roleDisplayName(role))}" class="hover:text-red-500">×</button></span>`).join('');
      document.getElementById('selectedRolesCount').textContent = roles.length;
      document.getElementById('selectedRolesCount').classList.toggle('hidden', !roles.length);
      document.getElementById('clearRolesBtn').classList.toggle('hidden', !roles.length);
      document.getElementById('rolesSelectionSummary').textContent = `${roles.length} / 4 · ${t('selectedCount')}`;
      document.querySelectorAll('.role-checkbox').forEach(cb => { cb.checked = roles.some(role => role.toLowerCase() === cb.dataset.role.toLowerCase()); cb.disabled = roles.length >= 4 && !cb.checked; });
    }
    function removeSearchRole(index) { const roles = parseRoles(document.getElementById('searchQuery').value); roles.splice(index,1); setSearchRoles(roles); }
    function addSuggestedRole(index) {
      const role = (preferences.suggested_queries || [])[index]; if (!role) return;
      const roles = parseRoles(document.getElementById('searchQuery').value); roles.push(role);
      if (!setSearchRoles(roles)) showToast(t('rolesLimit'),'error');
    }
    async function loadPreferences() {
      if (!currentUser) return;
      try { preferences = await (await apiFetch('/api/preferences')).json(); renderPreferenceHints(); }
      catch (error) { showToast(t('error') + error.message, 'error'); }
    }
    function renderPreferenceHints() {
      const count = Number(preferences.history_count) || 0;
      document.getElementById('personalizationEnabled').checked = preferences.personalization_enabled !== false;
      document.getElementById('historySummary').textContent = isArabic ? `${count} نشاط محفوظ لتخصيص الاقتراحات` : `${count} activities saved to personalize suggestions`;
      document.getElementById('personalizationHint').textContent = preferences.personalization_enabled === false ? (isArabic ? 'التخصيص من النشاط متوقف · نستخدم ملفك فقط' : 'Activity personalization is off · using your profile only') : (isArabic ? 'من سيرتك وملفك والوظائف التي اهتممت بها' : 'From your CV, profile, and jobs you showed interest in');
      document.getElementById('suggestedRoles').innerHTML = (preferences.suggested_queries || []).slice(0,6).map((role,index) => `<button onclick="addSuggestedRole(${index})" class="text-[11px] px-2 py-1 rounded-lg border border-brand-200 dark:border-brand-800 text-brand-700 dark:text-brand-300">+ ${escapeHtml(role)}</button>`).join('');
    }
    async function savePersonalizationPreference() {
      const enabled = document.getElementById('personalizationEnabled').checked;
      try { await apiFetch('/api/preferences', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify({personalization_enabled:enabled})}); await loadPreferences(); }
      catch (error) { document.getElementById('personalizationEnabled').checked = preferences.personalization_enabled !== false; showToast(t('error') + error.message, 'error'); }
    }
    async function resetPersonalizationHistory() {
      if (!confirm(isArabic ? 'مسح سجل التخصيص؟ ستبقى سيرتك والوظائف المحفوظة وطلباتك.' : 'Clear personalization history? Your CV, saved jobs, and applications will stay.')) return;
      try { await apiFetch('/api/preferences', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify({reset_history:true})}); await loadPreferences(); showToast(isArabic ? 'تم مسح سجل التخصيص' : 'Personalization history cleared', 'success'); }
      catch (error) { showToast(t('error') + error.message, 'error'); }
    }
    async function recordActivity(type, job = null, queries = null) {
      if (!currentUser || preferences.personalization_enabled === false) return;
      try { await apiFetch('/api/activity', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify({type, ...(job ? {job} : {}), ...(queries ? {queries} : {})})}); }
      catch (_) { /* A preference signal must never interrupt opening a job. */ }
    }
    function discoverForMe() { document.getElementById('searchQuery').value = ''; updateRolePreview(); switchTab('search'); performSearch(true, true); }
    async function performSearch(forceTailored = null, personalized = null) {
      if (searchInFlight) return;
      if (!currentUser) { showLoginOverlay(); return; }
      const roles = parseRoles(document.getElementById('searchQuery').value);
      if (roles.length > 4) { showToast(isArabic ? 'يمكن البحث عن 4 مسميات في المرة الواحدة. قلل المسميات ثم أعد المحاولة.' : 'Search up to 4 roles at once. Remove extra roles and try again.', 'error'); return; }
      if (selectedLocations.length > 4) { showToast(isArabic ? 'اختر حتى 4 مواقع في المرة الواحدة.' : 'Choose up to 4 locations at once.', 'error'); return; }
      const tailored = forceTailored !== null ? forceTailored : getSelectedSearchMode() === 'tailored';
      document.querySelectorAll('[name="searchModeOption"]').forEach(radio => { radio.checked = radio.value === (tailored ? 'tailored' : 'general'); }); updateSearchModeUI();
      const personal = personalized !== null ? personalized : tailored && roles.length === 0;
      const payload = {cv_id:selectedCVId,portal:document.getElementById('searchPortal').value, query:roles[0] || '', queries:roles, company:document.getElementById('searchCompany').value.trim(), personalized:personal, location:selectedLocations.map(loc => loc.value).join(', '), locations:selectedLocations.map(loc => loc.value), remote:document.getElementById('searchRemote').value, seniority:document.getElementById('searchSeniority').value, limit:Number(document.getElementById('searchLimit').value), sort:document.getElementById('searchSort').value, cv_tailored:tailored, match_location:document.getElementById('matchLocationPref').checked, min_match_score:tailored ? Number(document.getElementById('searchMinScore').value) || 0 : 0};
      const scope = aiWorkflowScope(), sourceCVName = selectedCVName();
      const buttons = ['searchTailoredBtn','searchGeneralBtn','discoverForMeBtn'].map(id => document.getElementById(id));
      const originals = buttons.map(btn => btn.innerHTML); searchInFlight = true; buttons.forEach(btn => { btn.disabled = true; });
      const active = personal ? buttons[2] : tailored ? buttons[0] : buttons[1]; active.textContent = t('searching');
      document.getElementById('searchResultsGrid').innerHTML = `<div class="col-span-full py-12 text-center text-slate-500" role="status"><i class="fa-solid fa-spinner fa-spin text-2xl mb-3"></i><p>${escapeHtml(t('searching'))}</p></div>`;
      document.getElementById('resultsCountBar').classList.add('hidden');
      try {
        const data = await (await apiFetch('/api/search', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify(payload)})).json();
        if (scope !== aiWorkflowScope()) return;
        if (data.error) throw new Error(data.error);
        const results = Array.isArray(data.results) ? data.results : [];
        renderSearchResults(results, {tailored, ...data.meta, source_cv_id:data.meta?.source_cv_id ?? payload.cv_id,source_cv_name:data.meta?.source_cv_name || sourceCVName, queries_used:data.queries_used || data.meta?.queries_used || roles, personalized:data.personalized ?? data.meta?.personalized ?? personal, warnings:data.warnings || data.meta?.warnings || []});
        persistSearchState(); await loadPreferences();
      } catch (error) {
        if (scope !== aiWorkflowScope()) return;
        if (error.data?.meta?.recovery?.length) {
          renderSearchResults([], {...error.data.meta, sourceUnavailable:true});
          return;
        }
        document.getElementById('searchResultsGrid').innerHTML = `<div class="col-span-full p-4 rounded-xl bg-red-50 dark:bg-red-950 text-red-700 dark:text-red-300 text-sm" role="alert">${escapeHtml(t('error') + error.message)}</div>`;
      } finally { searchInFlight = false; buttons.forEach((btn,index) => { btn.disabled = false; btn.innerHTML = originals[index]; }); }
    }
    function retryAvailableSources() {
      document.getElementById('searchPortal').value = 'all';
      performSearch();
    }
    function sourceRecoveryHTML(meta) {
      const links = (Array.isArray(meta.recovery) ? meta.recovery : []).filter(item => {
        try { const url = new URL(item.url); return url.protocol === 'https:' && !url.username && !url.password && ['www.bayt.com','jobbank.dk'].includes(url.hostname); }
        catch (_) { return false; }
      });
      if (!links.length) return '';
      const names = links.map(item => item.name).join('، ');
      return `<div id="sourceRecovery" class="col-span-full p-4 rounded-xl border border-amber-300 bg-amber-50 dark:bg-slate-800 text-sm space-y-3" role="status"><p>${escapeHtml(isArabic ? `تعذر جلب نتائج ${names} تلقائياً حالياً. يمكنك فتح البحث على الموقع الأصلي أو البحث في بقية المصادر.` : `Automatic retrieval from ${names} is currently unavailable. Open the source website or search the other sources.`)}</p><div class="flex flex-wrap gap-3">${links.map(item => `<a data-source-recovery="${escapeHtml(item.portal)}" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" class="underline">${escapeHtml(isArabic ? `افتح بحث ${item.name}` : `Open ${item.name} search`)}</a>`).join('')}${document.getElementById('searchPortal').value !== 'all' ? `<button type="button" id="retryAvailableSources" onclick="retryAvailableSources()" class="px-3 py-2 rounded-lg border">${isArabic ? 'ابحث في بقية المصادر' : 'Search other sources'}</button>` : ''}</div><p class="text-xs">${isArabic ? 'الروابط تفتح مواقع خارجية؛ لم تُجلب نتائج منها داخل المنصة.' : 'These links open external sites; they are not retrieved search results.'}</p></div>`;
    }
    function safeExternalUrl(value) {
      try { const url = new URL(String(value || '')); return ['https:','http:'].includes(url.protocol) && !url.username && !url.password ? url.href : ''; }
      catch (_) { return ''; }
    }
    const jobDetailRequests = new Map();
    const jobDetailCache = new Map();
    function hasJobDescription(job) { return typeof job?.description === 'string' && job.description.trim().length > 0; }
    function jobDetailKey(job) { return [job?.portal || '', job?.job_id || job?.id || safeExternalUrl(job?.url)].join('|'); }
    function mergeJobDetail(original, detail) {
      const identity = jobIdentity(original); const key = jobDetailKey(original);
      const candidates = [original, ...(window.lastSearchResults || []), ...allBookmarks, currentModalJob, window.evaluatorJob].filter(Boolean);
      candidates.forEach(job => {
        if (job === original || jobIdentity(job) === identity || jobDetailKey(job) === key) {
          ['title','company','company_logo','location','url','description','skills','date','portal','last_verified_at'].forEach(field => { if (detail[field] !== undefined && detail[field] !== null && detail[field] !== '') job[field] = detail[field]; });
        }
      });
      persistSearchState(); return original;
    }
    async function ensureJobDetail(job) {
      if (hasJobDescription(job)) return {job,available:true};
      const key = jobDetailKey(job);
      if (jobDetailCache.has(key)) return {job:mergeJobDetail(job,jobDetailCache.get(key)),available:true};
      if (!jobDetailRequests.has(key)) {
        const promise = (async () => {
          try {
            const result = await (await apiFetch('/api/jobs/detail',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({job})})).json();
            if (result.available && hasJobDescription(result.job)) { jobDetailCache.set(key,result.job); return {job:result.job,available:true}; }
            return {job,available:false,warning:result.warning || (isArabic ? 'تعذر جلب الوصف الكامل. افتح الإعلان الأصلي أو الصق متطلباته قبل التحليل.' : 'Full description unavailable. Open the original posting or paste its requirements before analysis.')};
          } catch (error) { return {job,available:false,warning:t('error') + error.message}; }
        })().finally(() => { jobDetailRequests.delete(key); });
        jobDetailRequests.set(key,promise);
      }
      const result = await jobDetailRequests.get(key);
      return result.available ? {...result,job:mergeJobDetail(job,result.job)} : result;
    }
    function jobIdentity(job) { return safeExternalUrl(job?.url) || [job?.portal || '', job?.job_id || job?.id || '', job?.title || '', job?.company || ''].join('|'); }
    function findBookmark(job) { return allBookmarks.find(saved => (job.bookmark_id && saved.id === job.bookmark_id) || jobIdentity(saved) === jobIdentity(job)); }
    function jobFromList(index, list = 'search') { return (list === 'bookmarks' ? window.visibleBookmarks : window.lastSearchResults)?.[index]; }
    function jobCard(job, index, list = 'search') {
      const saved = findBookmark(job), url = safeExternalUrl(job.url), escapedList = list === 'bookmarks' ? 'bookmarks' : 'search';
      const score = Number(job.fit_score), aiScore = Number(job.ai_score);
      const hasScore = job.fit_score !== undefined && job.fit_score !== null && Number.isFinite(score);
      const hasAi = job.ai_score !== undefined && job.ai_score !== null && Number.isFinite(aiScore);
      const displayedScore = Math.round(Math.max(0, Math.min(100, hasAi ? aiScore : score)));
      const scoreHint = isArabic ? (hasAi ? 'تقييم ذكي' : 'توافق أولي') : (hasAi ? 'AI evaluation' : 'Initial match');
      const fit = (hasAi || hasScore) ? `<div class="h-fit" title="${isArabic ? (hasAi ? 'قراءة للوصف والمتطلبات' : 'تقدير أولي بالمهارات، وليس تقييماً كاملاً') : (hasAi ? 'Evaluation of the description and requirements' : 'Preliminary skills estimate, not a full evaluation')}"><div class="h-fit-ring" style="--fit:${displayedScore}"><strong>${displayedScore}%</strong></div><span>${scoreHint}</span>${hasAi && hasScore ? `<small class="h-initial">${Math.round(score)}% ${isArabic ? 'مطابقة أولية' : 'initial'}</small>` : ''}</div>` : '';
      const strengths = hasAi ? (Array.isArray(job.ai_strengths) ? job.ai_strengths : []) : (Array.isArray(job.matched_skills) ? job.matched_skills : []);
      const gaps = hasAi && Array.isArray(job.ai_gaps) ? job.ai_gaps : [];
      const reasons = (hasAi || hasScore) ? `<details class="h-score-details"><summary>${isArabic ? 'لماذا هذه الدرجة؟' : 'Why this score?'}${job.ai_confidence ? ` · ${escapeHtml(isArabic ? (job.ai_confidence === 'high' ? 'ثقة عالية' : job.ai_confidence === 'medium' ? 'ثقة متوسطة' : 'ثقة منخفضة') : job.ai_confidence)}` : ''}</summary>${strengths.slice(0,3).map(item=>`<p class="h-strength">↗ ${escapeHtml(item)}</p>`).join('')}${gaps.slice(0,3).map(item=>`<p class="h-gap">+ ${escapeHtml(item)}</p>`).join('')}${hasAi && job.ai_recommendation ? `<p>${escapeHtml(job.ai_recommendation)}</p>` : ''}${!hasAi ? `<p>${isArabic ? 'مطابقة سريعة اعتماداً على المهارات والوصف المتاح. استخدم التقييم لمراجعة الخبرة والمتطلبات والبوابات.' : 'Quick matching based on skills and available text. Use evaluation to review experience, requirements, and eligibility gates.'}</p>` : ''}</details>` : '';
      const appliedHere = Number(job.company_applications || 0), savedHere = Number(job.company_saves || 0);
      const affinity = appliedHere || savedHere ? `<span class="h-history"><i class="fa-solid fa-handshake" aria-hidden="true"></i>&nbsp; ${appliedHere ? (isArabic ? `قدّمت ${appliedHere} مرات لهذه الجهة` : `${appliedHere} previous applications`) : ''}${appliedHere && savedHere ? ' · ' : ''}${savedHere ? (isArabic ? `${savedHere} فرص محفوظة لهذه الجهة` : `${savedHere} saved at this company`) : ''}</span>` : '';
      const logo = safeExternalUrl(job.company_logo || job.logo_url);
      const company = `${logo ? `<img class="h-company-logo" src="${escapeHtml(logo)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ''}${escapeHtml(job.company || '')}`;
      const title = url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" onclick="onJobLinkClick(${index}, '${escapedList}', 'view')">${escapeHtml(job.title || 'Job')}</a>` : escapeHtml(job.title || 'Job');
      const portalNames = {tanqeeb:'تنقيب',bayt:'بيت',jadarat:'جدارات',linkedin:'LinkedIn',linkedin_sa:'LinkedIn',freehire_sa:'Freehire',freehire:'Freehire',jobindex:'Jobindex',jobnet:'Jobnet',jobdanmark:'Jobdanmark',jobbank:'Jobbank'};
      const portal = isArabic ? (portalNames[job.portal] || job.portal || '') : ({tanqeeb:'Tanqeeb',bayt:'Bayt',jadarat:'Jadarat'}[job.portal] || portalNames[job.portal] || job.portal || '');
      const skills = Array.isArray(job.skills) ? job.skills : [], matched = new Set((Array.isArray(job.matched_skills) ? job.matched_skills : []).map(item=>String(item).toLowerCase()));
      const comparisonSelected = comparisonJobs.some(item=>comparisonJobIdentity(item)===comparisonJobIdentity(job));
      return `<article class="job-card" aria-labelledby="${escapedList}-job-${index}">
        <div class="h-job-top"><div class="h-job-source"><span class="h-portal">${escapeHtml(portal)}</span>${job.date ? `<span>${escapeHtml(job.date)}</span>` : ''}${saved ? `<span>${escapeHtml(t('saved'))}</span>` : ''}</div><button class="h-save" onclick="toggleBookmarkFromList(${index}, '${escapedList}', this)" aria-label="${escapeHtml(t(saved ? 'removeSaved' : 'saveJob'))}" aria-pressed="${!!saved}"><i class="${saved ? 'fa-solid' : 'fa-regular'} fa-bookmark" aria-hidden="true"></i></button></div>
        <div class="h-job-heading">${window.HorizonUI?.emblem ? window.HorizonUI.emblem(job,index) : ''}<div class="h-job-name"><h3 id="${escapedList}-job-${index}">${title}</h3><div class="h-job-company">${company}</div></div>${fit}</div>
        <div class="h-job-meta"><span><i class="fa-solid fa-location-dot" aria-hidden="true"></i>${escapeHtml(job.location || (isArabic ? 'الموقع غير محدد' : 'Location not specified'))}</span>${job.work_mode ? `<span><i class="fa-solid fa-briefcase" aria-hidden="true"></i>${escapeHtml(job.work_mode)}</span>` : ''}${job.deadline ? `<span>${isArabic ? 'آخر موعد: ' : 'Deadline: '}${escapeHtml(job.deadline)}</span>` : ''}</div>
        <div class="h-local-match"><p>سبب الملاءمة: ${escapeHtml(job.match_reason || 'لا تتوفر حقائق كافية لتحديد الملاءمة')}</p><p>أهم فجوة: ${escapeHtml(job.top_gap || 'غير محددة')}</p><p>المصدر: ${escapeHtml(portal)} · آخر تحقق: ${escapeHtml(job.last_verified_at || 'غير معلوم')}</p></div>
        <p class="h-salary">${escapeHtml(job.salary_status === 'غير معلوم' || !job.salary ? 'غير معلوم' : (typeof job.salary === 'object' ? `${job.salary.currency || ''} ${job.salary.amount ?? job.salary.max ?? job.salary.min ?? ''} / ${job.salary.period || ''}` : job.salary))}</p>
        ${affinity}
        <div class="h-job-skills">${skills.slice(0,6).map(skill=>`<span class="h-skill ${hasScore ? (matched.has(String(skill).toLowerCase()) ? '' : 'is-gap') : 'is-neutral'}" ${hasScore && !matched.has(String(skill).toLowerCase()) ? `title="${isArabic ? 'غير مثبتة في الملف المستخدم للمطابقة؛ لا تعني عدم امتلاكها' : 'Not evidenced in the matching profile; not proof of missing ability'}"` : ''}>${escapeHtml(skill)}</span>`).join('')}</div>
        ${reasons}
        <label class="h-compare"><input type="checkbox" class="comparison-checkbox rounded text-brand-600" ${comparisonSelected ? 'checked' : ''} ${comparisonJobs.length >= 4 && !comparisonSelected ? 'disabled' : ''} onchange="toggleComparisonJob(${index}, '${escapedList}', this)"><span>${escapeHtml(t('compareCheckbox'))}</span></label>
        <div class="h-job-actions">
          ${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" onclick="onJobLinkClick(${index}, '${escapedList}', 'apply')" class="h-apply">${escapeHtml(t('apply'))}<i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i></a>` : ''}
          <button onclick="tailorFromSearch(${index}, '${escapedList}')" class="h-tailor" title="${isArabic ? 'أنشئ نسخة من سيرتي مستهدفة هذه الوظيفة' : 'Create a CV version targeted to this job'}">${isArabic ? 'تخصيص السيرة' : 'Tailor CV'}<i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i></button>
          <button onclick="viewJobDetail(${index}, '${escapedList}')" class="h-secondary">${escapeHtml(t('details'))}</button>
          <button onclick="evaluateFromCard(${index}, '${escapedList}', this)" class="h-secondary">${escapeHtml(t('evaluateNow'))}</button>
          <button onclick="trackFromSearch(${index}, '${escapedList}', this)" class="h-quiet">${escapeHtml(t('track'))}</button>
          ${list === 'search' ? `<button onclick="dismissJob(${index})" class="h-quiet h-dismiss">${escapeHtml(t('dismiss'))}</button>` : ''}
        </div></article>`;
    }
    function renderSearchResults(results, meta = {}) {
      window.lastSearchResults = results; window.lastSearchMeta = meta;
      const grid = document.getElementById('searchResultsGrid'); const count = document.getElementById('resultsCountBar');
      count.classList.toggle('hidden', !results.length);
      const queries = (meta.queries_used || []).join(' · ');
      const warnings = Array.isArray(meta.warnings) ? meta.warnings.map(warning => typeof warning === 'string' ? warning : warning.message || warning.code || '').filter(Boolean).join(' · ') : '';
      document.getElementById('resultsCountText').textContent = (isArabic ? `${results.length} وظيفة` : `${results.length} jobs`) + (queries ? ` · ${queries}` : '') + (warnings ? ` · ${warnings}` : '');
      const context = meta.tailored && results.length ? `${t('searchScoredCV')}: ${meta.source_cv_name || (meta.source_cv_id ? cvLibrary.find(cv => cv.id === meta.source_cv_id)?.name || meta.source_cv_id : t('noSourceCV'))}` : '';
      document.getElementById('searchCVContextNote').textContent = context + (context && meta.source_cv_id !== selectedCVId ? ` · ${t('searchCVChanged')}` : '');
      grid.innerHTML = sourceRecoveryHTML(meta) + (results.length ? results.map((job,index) => jobCard(job,index)).join('') : meta.sourceUnavailable ? '' : `<div class="col-span-full p-10 rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 text-center text-slate-500"><i class="fa-solid fa-compass text-3xl text-brand-500 mb-4"></i><p>${escapeHtml(t(meta.initial ? 'emptySearch' : 'noResults'))}</p>${warnings ? `<p class="text-xs mt-3">${escapeHtml(warnings)}</p>` : ''}</div>`);
      window.HorizonUI?.mount?.(grid, results);
    }
    function onJobLinkClick(index, list, type) { persistSearchState(); recordActivity(type, jobFromList(index,list)); }
    async function loadBookmarks() {
      if (!currentUser) return;
      try {
        const data = await (await apiFetch('/api/bookmarks')).json(); allBookmarks = data.bookmarks || [];
        document.getElementById('bookmarksBadge').textContent = allBookmarks.length; renderBookmarks();
        if (window.lastSearchResults) renderSearchResults(window.lastSearchResults, window.lastSearchMeta || {});
      } catch (error) { showToast(t('error') + error.message, 'error'); }
    }
    function renderBookmarks() {
      const query = (document.getElementById('bookmarkSearch').value || '').trim().toLowerCase();
      window.visibleBookmarks = allBookmarks.filter(job => `${job.title || ''} ${job.company || ''} ${job.location || ''}`.toLowerCase().includes(query));
      document.getElementById('bookmarksGrid').innerHTML = window.visibleBookmarks.length ? window.visibleBookmarks.map((job,index) => jobCard(job,index,'bookmarks')).join('') : `<div class="col-span-full text-center py-12 text-slate-500"><i class="fa-regular fa-bookmark text-3xl text-brand-500 mb-4"></i><p>${escapeHtml(t('noSaved'))}</p></div>`;
      window.HorizonUI?.mount?.(document.getElementById('bookmarksGrid'), window.visibleBookmarks);
    }
    const pendingBookmarks = new Set();
    async function toggleBookmark(job) {
      if (!job) return;
      const identity = jobIdentity(job); if (pendingBookmarks.has(identity)) return; pendingBookmarks.add(identity);
      const saved = findBookmark(job);
      try {
        if (saved) await apiFetch('/api/bookmarks/' + encodeURIComponent(saved.id || saved.bookmark_id), {method:'DELETE', headers:getAuthHeaders()});
        else await apiFetch('/api/bookmarks', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify(job)});
        await loadBookmarks(); await loadPreferences(); persistSearchState();
        document.getElementById('modalBookmarkBtn').textContent = t(findBookmark(job) ? 'removeSaved' : 'saveJob');
        showToast(t(saved ? 'bookmarkRemoved' : 'bookmarkAdded'), 'success');
      } catch (error) { showToast(t('error') + error.message, 'error'); }
      finally { pendingBookmarks.delete(identity); }
    }
    async function toggleBookmarkFromList(index, list, button) { button.disabled = true; try { await toggleBookmark(jobFromList(index,list)); } finally { button.disabled = false; } }
    function dismissJob(index) { const job = jobFromList(index); if (!job) return; recordActivity('dismiss',job); window.lastSearchResults.splice(index,1); renderSearchResults(window.lastSearchResults,window.lastSearchMeta); persistSearchState(); }
    function viewJobDetail(index, list = 'search') {
      const job = jobFromList(index,list); if (!job) return; currentModalJob = job; recordActivity('view',job);
      document.getElementById('modalTitle').textContent = job.title;
      document.getElementById('modalSubtitle').textContent = [job.company,job.location,job.portal].filter(Boolean).join(' • ');
      document.getElementById('modalBody').textContent = job.description || (isArabic ? 'لا يتوفر وصف كامل. يمكنك فتح الوظيفة الأصلية في تبويب جديد.' : 'Full description unavailable. Open the original job in a new tab.');
      const link = document.getElementById('modalApplyLink'); const url = safeExternalUrl(job.url); link.href = url || '#'; link.classList.toggle('hidden',!url);
      document.getElementById('modalBookmarkBtn').textContent = t(findBookmark(job) ? 'removeSaved' : 'saveJob');
      showDialog('detailModal');
      if (!hasJobDescription(job)) {
        document.getElementById('modalBody').textContent = isArabic ? 'جاري جلب تفاصيل الإعلان...' : 'Loading the full posting…';
        ensureJobDetail(job).then(result => {
          if (currentModalJob !== job) return;
          document.getElementById('modalBody').textContent = result.available ? result.job.description : result.warning;
        });
      }
    }
    function closeModal() { hideDialog('detailModal'); }
    function populateEvaluator(job, fetchDetails = true) {
      if (!job) return;
      if (activeDialog?.id === 'detailModal') closeModal();
      if (!evaluationInFlight) document.getElementById('evalBtn').disabled = false;
      window.evaluatorJob = job; window.currentEvaluation = null;
      renderCVTarget();
      document.getElementById('evalJobTitle').value = job.title || ''; document.getElementById('evalCompany').value = job.company || '';
      document.getElementById('evalJobDesc').value = job.description || `${job.title || ''}. Skills: ${(job.skills || []).join(', ')}`;
      const descriptionBeforeFetch = document.getElementById('evalJobDesc').value;
      const detailStatus = document.getElementById('jobDetailStatus'); detailStatus.classList.add('hidden');
      ['evalResultCard','coverLetterBox','interviewBox'].forEach(id => document.getElementById(id).classList.add('hidden'));
      document.getElementById('evalEmptyState').classList.remove('hidden'); switchTab('evaluator');
      if (fetchDetails && !hasJobDescription(job)) {
        document.getElementById('evalBtn').disabled = true;
        detailStatus.textContent = isArabic ? 'جاري جلب المتطلبات الكاملة من الإعلان...' : 'Loading full requirements from the posting…'; detailStatus.classList.remove('hidden');
        ensureJobDetail(job).then(result => {
          if (window.evaluatorJob !== job) return;
          const descriptionField = document.getElementById('evalJobDesc');
          if (result.available && descriptionField.value === descriptionBeforeFetch) descriptionField.value = result.job.description;
          detailStatus.textContent = result.available ? (isArabic ? 'تم جلب الإعلان. اضغط التقييم عندما تكون جاهزاً.' : 'Posting loaded. Select Analyze fit when ready.') : result.warning;
          if (!evaluationInFlight) document.getElementById('evalBtn').disabled = false;
        });
      }
    }
    let directEvaluationPending = false;
    async function evaluateSelectedJob(job, button = null) {
      if (!job || evaluationInFlight || directEvaluationPending) return;
      const scope = aiWorkflowScope(), originTab = activeTab;
      directEvaluationPending = true;
      if (button) button.disabled = true;
      try {
        const result = await ensureJobDetail(job);
        if (scope !== aiWorkflowScope() || activeTab !== originTab) return;
        populateEvaluator(result.job, false);
        if (!result.available) {
          const status = document.getElementById('jobDetailStatus');
          status.textContent = result.warning || (isArabic ? 'الصق متطلبات الإعلان ثم اضغط التقييم.' : 'Paste the posting requirements, then analyze.');
          status.classList.remove('hidden');
          document.getElementById('evalJobDesc').focus();
          return;
        }
        await evaluateJob();
      } catch (error) {
        if (scope === aiWorkflowScope()) showToast(t('error') + error.message, 'error');
      } finally {
        directEvaluationPending = false;
        if (button?.isConnected) button.disabled = false;
      }
    }
    function evaluateFromCard(index, list = 'search', button = null) { return evaluateSelectedJob(jobFromList(index, list), button); }
    function evaluateFromModal() { return evaluateSelectedJob(currentModalJob); }
    function sendToEvaluator(index, list = 'search') { populateEvaluator(jobFromList(index,list)); }
    async function trackFromSearch(index, list = 'search', button = null) {
      const job = jobFromList(index,list); if (!job) return; if (button) button.disabled = true;
      try {
        const data = await (await apiFetch('/api/tracker', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify({company:job.company,role:job.title,channel:'portal',status:'drafted',job_id:job.job_id || job.id || '',fit_rating:'',source:safeExternalUrl(job.url),notes:`Saved for follow-up from ${job.portal || 'search'}`})})).json();
        if (!data.success) throw new Error(data.error || t('error'));
        showToast(isArabic ? 'تمت إضافة مسودة للمتابعة. حدّثها إلى Applied بعد التقديم.' : 'Added a draft to track. Mark it Applied after submitting.', 'success'); loadTracker();
      } catch (error) { showToast(t('error') + error.message, 'error'); } finally { if (button) button.disabled = false; }
    }

    // AI work starts only from an explicit action, never when opening a result.
    async function evaluateJob() {
      if (evaluationInFlight) return;
      const title = document.getElementById('evalJobTitle').value.trim();
      const company = document.getElementById('evalCompany').value.trim();
      const description = document.getElementById('evalJobDesc').value.trim();
      if (!title && !description) { showToast(isArabic ? 'أدخل المسمى أو الوصف للتقييم' : 'Enter a role or description to evaluate', 'error'); return; }
      const btn = document.getElementById('evalBtn'); btn.disabled = true; btn.textContent = t('evaluating');
      evaluationInFlight = true;
      window.currentEvaluation = null;
      ['coverLetterBox','interviewBox'].forEach(id => document.getElementById(id).classList.add('hidden'));
      try {
        const job = {...window.evaluatorJob, title, company, description};
        const data = await (await apiFetch('/api/evaluate', {method:'POST', headers:getAuthHeaders(), body:JSON.stringify({job,semantic:document.getElementById('semanticAnalysis').checked,language:isArabic ? 'ar' : 'en'})})).json();
        if (data.error && !data.score && !data.semantic) throw new Error(data.error);
        document.getElementById('evalEmptyState').classList.add('hidden'); document.getElementById('evalResultCard').classList.remove('hidden');
        document.getElementById('evalResultJobTitle').textContent = title || 'Job'; document.getElementById('evalResultCompany').textContent = company;
        const percent = value => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? `${Math.round(Number(value))}%` : '—';
        document.getElementById('evalScoreNumber').textContent = percent(data.score);
        const badge = document.getElementById('evalFitBandBadge'); badge.textContent = (isArabic ? data.fit_band_ar : data.fit_band) || data.fit_band || '';
        const colors = {emerald:'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',blue:'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',amber:'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',red:'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'};
        badge.className = 'px-3 py-1 text-xs font-bold rounded-full ' + (colors[data.badge_color] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300');
        document.getElementById('evalTechScore').textContent = percent(data.tech_score); document.getElementById('evalExpScore').textContent = percent(data.exp_score); document.getElementById('evalCareerScore').textContent = percent(data.career_score);
        renderTextList('evalStrengthsList',data.strengths); renderTextList('evalGapsList',data.gaps);
        document.getElementById('evaluationMethod').textContent = aiMethodLabel(data.ai) + (data.score_source === 'local_estimate' ? (isArabic ? ' · نسبة التوافق تقدير أولي بالمهارات' : ' · Fit score is an initial skills estimate') : '');
        const semantic = data.semantic || {}; const gates = ['eligibility_gate','language_gate','location_gate'].map(key => semantic[key] || data[key]).filter(Boolean);
        const gateNotes = gates.map(gate => typeof gate === 'string' ? gate : [gate.verdict || gate.status, gate.reason || gate.note].filter(Boolean).join(': ')).filter(Boolean);
        const noteTexts = notes => Array.isArray(notes) ? notes : notes && typeof notes === 'object' ? Object.values(notes) : notes ? [notes] : [];
        const unknown = (semantic.unknown_dimensions || []).length ? (isArabic ? 'لا توجد أدلة كافية لتقييم: ' : 'Insufficient evidence to assess: ') + semantic.unknown_dimensions.join(', ') : '';
        const advice = [semantic.recommendation, ...noteTexts(data.gate_notes), ...noteTexts(semantic.gate_notes), ...gateNotes, unknown].filter(Boolean).join('\n'); const adviceBox = document.getElementById('evaluationAdvice'); adviceBox.textContent = advice; adviceBox.classList.toggle('hidden',!advice);
        const failed = gates.some(gate => String(typeof gate === 'string' ? gate : gate.verdict || gate.status || '').toUpperCase() === 'FAIL');
        document.getElementById('coverLetterBtn').disabled = failed;
        window.currentEvaluation = {title,company,description,job,matched_skills:data.matched_skills || [],fit_band:data.fit_band,gatesFailed:failed,semantic:document.getElementById('semanticAnalysis').checked};
      } catch (error) { showToast(t('error') + error.message,'error'); }
      finally { evaluationInFlight = false; btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-chart-pie"></i> <span>${escapeHtml(t('evalAction'))}</span>`; }
    }
    function renderTextList(id,items) {
      document.getElementById(id).innerHTML = (Array.isArray(items) ? items : []).map(item => `<li class="flex gap-2 items-start"><span class="text-brand-500">•</span><span>${escapeHtml(typeof item === 'string' ? item : JSON.stringify(item))}</span></li>`).join('') || `<li class="text-slate-400">—</li>`;
    }
    async function generateCoverLetter() {
      if (!window.currentEvaluation || window.currentEvaluation.gatesFailed) return;
      const btn = document.getElementById('coverLetterBtn'); btn.disabled = true; btn.textContent = t('drafting');
      try {
        const data = await (await apiFetch('/api/generate-cover-letter',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({...window.currentEvaluation,language:isArabic ? 'ar' : 'en'})})).json();
        if (!data.cover_letter) throw new Error(data.error || t('error'));
        document.getElementById('coverLetterBox').classList.remove('hidden'); document.getElementById('coverLetterText').value = data.cover_letter;
        document.getElementById('coverLetterText').dir = isArabic ? 'rtl' : 'ltr';
        document.getElementById('coverLetterMethod').textContent = aiMethodLabel(data.ai) + (isArabic ? ' · راجع الحقائق والتفاصيل قبل الإرسال.' : ' · Review facts and details before sending.');
        const cautions = Array.isArray(data.cautions) ? data.cautions.join('\n') : '';
        document.getElementById('coverLetterCautions').textContent = cautions;
        document.getElementById('coverLetterCautions').classList.toggle('hidden', !cautions);
      } catch (error) { showToast(t('error') + error.message,'error'); }
      finally { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-file-signature"></i> <span>${escapeHtml(t('coverAction'))}</span>`; }
    }
    async function prepareInterview() {
      if (!window.currentEvaluation) return;
      const btn = document.getElementById('interviewBtn'); btn.disabled = true; btn.textContent = t('interviewLoading');
      try {
        const job = {...window.evaluatorJob,...window.currentEvaluation};
        const result = await (await apiFetch('/api/interview',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({job,language:isArabic ? 'ar' : 'en'})})).json();
        if (result.ok === false && !result.data) throw new Error(result.error || t('error'));
        const data = result.data || {};
        document.getElementById('interviewBox').classList.remove('hidden'); document.getElementById('interviewMethod').textContent = aiMethodLabel(result.ai);
        const blocks = (data.questions || []).map((question,index) => `<details class="p-3 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700" ${index === 0 ? 'open' : ''}><summary class="font-semibold cursor-pointer">${escapeHtml(question.question)}</summary><p class="mt-3 whitespace-pre-line">${escapeHtml(question.answer_outline || '')}</p>${question.evidence?.length ? `<p class="font-semibold text-xs text-brand-600 mt-3">${escapeHtml(t('evidence'))}</p><ul class="list-disc list-inside text-xs mt-1">${question.evidence.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul>` : ''}</details>`);
        [['candidate_questions','candidateQuestions'],['preparation_plan','preparationPlan'],['gaps','gaps'],['cautions','cautions']].forEach(([key,label]) => { if (Array.isArray(data[key]) && data[key].length) blocks.push(`<div class="p-3"><h5 class="font-bold mb-2">${escapeHtml(t(label))}</h5><ul class="space-y-2 list-disc list-inside">${data[key].map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul></div>`); });
        document.getElementById('interviewContent').innerHTML = blocks.join('') || `<p>${escapeHtml(result.error || (isArabic ? 'لا توجد خطة جاهزة. أكمل ملفك وأعد المحاولة.' : 'No plan available. Complete your profile and try again.'))}</p>`;
      } catch (error) { showToast(t('error') + error.message,'error'); }
      finally { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-comments"></i> <span>${escapeHtml(t('prepareInterview'))}</span>`; }
    }
    async function copyCoverLetter() {
      try { await navigator.clipboard.writeText(document.getElementById('coverLetterText').value); showToast(t('copied'),'success'); }
      catch (_) { document.getElementById('coverLetterText').select(); showToast(isArabic ? 'حدد النص وانسخه من الحقل' : 'Select and copy the text from the field'); }
    }
    async function telegramDigestAction(action = 'status') {
      try {
        const path = '/api/telegram-digest' + (['link','confirm'].includes(action) ? '/' + action : '');
        const res = await apiFetch(path, {method: action === 'status' ? 'GET' : action === 'unsubscribe' ? 'DELETE' : 'POST', headers:getAuthHeaders()});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error);
        const link = document.getElementById('telegramDigestLink');
        if (action === 'link') { link.href=data.url; link.hidden=false; }
        else {
          link.hidden=true;
          document.getElementById('telegramDigestStatus').textContent = data.subscribed ? 'مشترك' : 'غير مشترك';
        }
      } catch(error) { showToast(error.message, 'error'); }
    }

    async function createApplicationPackage() {
      const job = window.evaluatorJob;
      if (!selectedCVId || !job) { showToast('اختر سيرة مؤكدة ووظيفة أولاً.', 'error'); return; }
      try {
        const res = await apiFetch('/api/application-packages', {method:'POST', headers:getAuthHeaders(),
          body:JSON.stringify({cv_id:selectedCVId, job_id:String(job.job_id || job.id || '')})});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error);
        const download = await apiFetch(data.export_url, {headers:getAuthHeaders()});
        if (!download.ok) { const failure = await download.json(); throw new Error(failure.error); }
        const url = URL.createObjectURL(await download.blob());
        const a = document.createElement('a'); a.href=url; a.download='application.zip'; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch(error) { showToast(error.message, 'error'); }
    }

    async function saveCurrentToTracker() {
      if (!window.currentEvaluation) return;
      const {title,company,fit_band} = window.currentEvaluation;
      try {
        const data = await (await apiFetch('/api/tracker',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({company:company || 'Company',role:title || 'Role',fit_rating:fit_band || '',status:'drafted',job_id:String(window.evaluatorJob?.job_id || window.evaluatorJob?.id || ''),source:safeExternalUrl(window.evaluatorJob?.url),notes:'Evaluated in Web UI'})})).json();
        if (!data.success) throw new Error(data.error || t('error'));
        showToast(isArabic ? 'تم حفظ مسودة الطلب في جدول المتابعة' : 'Application draft added to tracking','success'); loadTracker();
      } catch (error) { showToast(t('error') + error.message,'error'); }
    }

    // --- Tracker Logic (Isolated) ---
    async function loadTracker() {
      if (!currentUser) return;
      const owner = currentUser.id, sequence = ++trackerLoadSequence;
      try {
        const res = await apiFetch('/api/tracker', { headers: getAuthHeaders() });
        const data = await res.json();
        if (currentUser?.id !== owner || sequence !== trackerLoadSequence) return;
        if (!res.ok) throw new Error(data.error || (isArabic ? 'تعذر تحميل الطلبات.' : 'Could not load applications.'));
        allTrackerApps = data.applications || [];
        addCompanySuggestions(allTrackerApps.map(app => app && app.company));
        trackerRevision = data.revision || ''; trackerOwner = owner;

        const s = data.stats || {};
        document.getElementById('statTotal').innerText = s.total || 0;
        document.getElementById('statDrafted').innerText = s.drafted || 0;
        document.getElementById('statActive').innerText = s.applied || 0;
        document.getElementById('statInterview').innerText = s.interview || 0;
        document.getElementById('statOffer').innerText = s.offer || 0;
        document.getElementById('statHired').innerText = s.hired || 0;
        document.getElementById('trackerBadge').innerText = s.total || 0;

        filterTrackerTable();
      } catch (e) {
        if (currentUser?.id === owner && sequence === trackerLoadSequence) {
          showToast((isArabic ? 'فشل تحميل جدول التتبع: ' : 'Could not load tracker: ') + e.message, 'error');
        }
      }
    }

    function filterTrackerTable() {
      const query = (document.getElementById('trackerSearchInput').value || '').toLowerCase();
      const statusFilter = (document.getElementById('trackerStatusFilter').value || '').toLowerCase();

      const filtered = allTrackerApps.filter(app => {
        const matchQuery = (app.company || '').toLowerCase().includes(query) || (app.role || '').toLowerCase().includes(query);
        const status = (app.status || '').toLowerCase();
        const matchStatus = !statusFilter || status === statusFilter || (statusFilter === 'applied' && ['submitted','active'].includes(status));
        return matchQuery && matchStatus;
      });

      renderTrackerRows(filtered);
    }

    function renderTrackerRows(apps) {
      const tbody = document.getElementById('trackerTableBody');
      if (apps.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" class="py-8 text-center text-slate-400">لا توجد طلبات مسجلة في حسابك تطابق البحث.</td></tr>`;
        return;
      }

      tbody.innerHTML = apps.map((app) => {
        const st = (app.status || 'applied').toLowerCase();
        let badgeClass = 'badge-status-applied';
        if (st === 'drafted') badgeClass = 'badge-status-drafted';
        else if (st === 'interview') badgeClass = 'badge-status-interview';
        else if (st === 'offer') badgeClass = 'badge-status-offer';
        else if (st === 'hired') badgeClass = 'badge-status-hired';
        else if (['rejected', 'no_response', 'withdrawn'].includes(st)) badgeClass = 'badge-status-rejected';

        return `
          <tr role="row" class="hover:bg-slate-50/60 dark:hover:bg-slate-700/40 transition">
            <td data-label="${escapeHtml(t('static_69'))}" role="cell" class="py-3 px-4 font-mono text-xs text-slate-500">${escapeHtml(app.submitted_at || app.date || '—')}${app.follow_up_at && ['submitted','applied','active'].includes(st) ? '<br><span>' + escapeHtml(isArabic ? 'متابعة: ' : 'Follow up: ') + escapeHtml(app.follow_up_at) + '</span>' : ''}</td>
            <td data-label="${escapeHtml(t('static_70'))}" role="cell" class="py-3 px-4 font-bold text-slate-900 dark:text-white">${escapeHtml(app.company || '—')}</td>
            <td data-label="${escapeHtml(t('static_71'))}" role="cell" class="py-3 px-4 text-slate-700 dark:text-slate-300">${escapeHtml(app.role || '—')}</td>
            <td data-label="${escapeHtml(t('static_72'))}" role="cell" class="py-3 px-4">
              <select aria-label="${escapeHtml(t('static_72') + ': ' + app.role)}" onchange="updateAppStatus(${app._id}, this.value)" class="text-xs font-semibold px-2.5 py-1 rounded-full ${badgeClass} outline-none cursor-pointer">
                <option value="drafted" ${st === 'drafted' ? 'selected' : ''}>${escapeHtml(t('statusDrafted'))}</option>
                <option value="applied" ${['applied','submitted','active'].includes(st) ? 'selected' : ''}>${escapeHtml(t('statusApplied'))}</option>
                <option value="interview" ${st === 'interview' ? 'selected' : ''}>${escapeHtml(t('statusInterview'))}</option>
                <option value="offer" ${st === 'offer' ? 'selected' : ''}>${escapeHtml(t('statusOffer'))}</option>
                <option value="hired" ${st === 'hired' ? 'selected' : ''}>${escapeHtml(t('statusHired'))}</option>
                <option value="rejected" ${st === 'rejected' ? 'selected' : ''}>${escapeHtml(t('statusRejected'))}</option>
              </select>
            </td>
            <td data-label="${escapeHtml(t('trackerFit'))}" role="cell" class="py-3 px-4 text-xs font-medium text-slate-600 dark:text-slate-400">${escapeHtml(({'Strong Fit':t('fitStrong'),'Good Fit':t('fitGood'),'Moderate Fit':t('fitModerate')})[app.fit_rating] || app.fit_rating || '—')}</td>
            <td data-label="${escapeHtml(t('static_74'))}" role="cell" class="py-3 px-4 text-xs text-slate-500 max-w-[200px] truncate" title="${escapeHtml(app.notes || '')}">${escapeHtml(app.notes || '—')}</td>
            <td data-label="${escapeHtml(t('static_75'))}" role="cell" class="py-3 px-4 text-center">
              ${st === 'drafted' ? `<button onclick="submitTrackerApp(${app._id})" class="text-blue-600 p-1" style="width:auto">${isArabic ? 'قدّمت' : 'I submitted'}</button>` : ''}
              <button onclick="deleteTrackerApp(${app._id})" class="text-red-500 hover:text-red-700 p-1" aria-label="${escapeHtml(t('deleteApplication') + ': ' + app.role)}" title="${escapeHtml(t('deleteApplication'))}">
                <i class="fa-regular fa-trash-can"></i>
              </button>
            </td>
          </tr>
        `;
      }).join('');
    }

    async function updateAppStatus(id, newStatus) {
      if (!trackerRevision || trackerOwner !== currentUser?.id) { await loadTracker(); return; }
      const owner = currentUser.id;
      try {
        const res = await apiFetch(`/api/tracker/${id}`, {
          method: 'PUT',
          headers: {...getAuthHeaders(), 'If-Match': `"${trackerRevision}"`},
          body: JSON.stringify({ status: newStatus })
        });
        const d = await res.json();
        if (currentUser?.id !== owner) return;
        if (res.status === 409 && d.code === 'TRACKER_CHANGED') { await reloadChangedTracker(); return; }
        if (!res.ok || !d.success) throw new Error(d.error || (isArabic ? 'تعذر حفظ التغيير.' : 'Could not save this change.'));
        if (d.success) {
          showToast(isArabic ? 'تم تحديث حالة الطلب بنجاح' : 'Application status updated.', 'success');
          await loadTracker();
        }
      } catch (e) {
        if (currentUser?.id === owner) {
          if (e.status === 409 && e.code === 'TRACKER_CHANGED') { await reloadChangedTracker(); return; }
          showToast((isArabic ? 'تعذر التحديث: ' : 'Could not update application: ') + e.message, 'error');
          await loadTracker();
        }
      }
    }

    async function submitTrackerApp(id) {
      if (!trackerRevision || trackerOwner !== currentUser?.id) { await loadTracker(); return; }
      try {
        const res = await apiFetch(`/api/tracker/${id}/submit`, {method:'POST',
          headers:{...getAuthHeaders(), 'If-Match':`"${trackerRevision}"`}, body:JSON.stringify({})});
        const data = await res.json();
        if (!res.ok) throw new Error(data.error);
        await loadTracker();
      } catch(error) { showToast(error.message, 'error'); }
    }

    async function reloadChangedTracker() {
      showToast(isArabic ? 'تغيّر الجدول في نافذة أخرى. راجع القائمة المحدّثة وأعد المحاولة.' : 'The tracker changed in another window. Review the refreshed list and try again.', 'error');
      await loadTracker();
    }

    async function deleteTrackerApp(id) {
      if (!trackerRevision || trackerOwner !== currentUser?.id) { await loadTracker(); return; }
      if (!confirm(isArabic ? 'هل أنت متأكد من حذف هذا السجل من جدولك؟' : 'Delete this application from your tracker?')) return;
      const owner = currentUser.id;
      try {
        const res = await apiFetch(`/api/tracker/${id}`, { method: 'DELETE', headers: {...getAuthHeaders(), 'If-Match': `"${trackerRevision}"`} });
        const d = await res.json();
        if (currentUser?.id !== owner) return;
        if (res.status === 409 && d.code === 'TRACKER_CHANGED') { await reloadChangedTracker(); return; }
        if (!res.ok || !d.success) throw new Error(d.error || (isArabic ? 'تعذر حذف الطلب.' : 'Could not delete this application.'));
        if (d.success) {
          showToast(isArabic ? 'تم حذف السجل بنجاح' : 'Application deleted.', 'success');
          await loadTracker();
        }
      } catch (e) {
        if (currentUser?.id === owner) {
          if (e.status === 409 && e.code === 'TRACKER_CHANGED') { await reloadChangedTracker(); return; }
          showToast((isArabic ? 'تعذر الحذف: ' : 'Could not delete application: ') + e.message, 'error');
        }
      }
    }

    function openAddTrackerModal() { showDialog('addTrackerModal', 'addTrackCompany'); }
    function closeAddTrackerModal() { hideDialog('addTrackerModal'); }

    let trackerSubmissionKey = '';
    let trackerSubmissionFingerprint = '';
    let trackerSubmissionInFlight = false;
    async function submitNewTracker(e) {
      e.preventDefault();
      if (trackerSubmissionInFlight) return;
      const company = document.getElementById('addTrackCompany').value;
      const role = document.getElementById('addTrackRole').value;
      const status = document.getElementById('addTrackStatus').value;
      const fit_rating = document.getElementById('addTrackFit').value;
      const source = document.getElementById('addTrackSource').value;
      const notes = document.getElementById('addTrackNotes').value;
      const body = JSON.stringify({ company, role, status, fit_rating, source, notes });
      if (!trackerSubmissionKey || trackerSubmissionFingerprint !== body) {
        trackerSubmissionKey = crypto.randomUUID();
        trackerSubmissionFingerprint = body;
      }
      const form = e.currentTarget;
      const submit = form.querySelector('button[type="submit"]');
      const originalLabel = submit.textContent;
      trackerSubmissionInFlight = true;
      submit.disabled = true;
      submit.setAttribute('aria-busy', 'true');
      submit.textContent = isArabic ? 'جارٍ الحفظ…' : 'Saving…';

      try {
        const res = await apiFetch('/api/tracker', {
          method: 'POST',
          headers: {...getAuthHeaders(), 'Idempotency-Key': trackerSubmissionKey},
          body
        });
        const d = await res.json();
        if (d.success) {
          trackerSubmissionKey = '';
          trackerSubmissionFingerprint = '';
          closeAddTrackerModal();
          showToast('تمت إضافة التقديم بنجاح!', 'success');
          loadTracker();
        }
      } catch (err) {
        showToast('خطأ: ' + err.message, 'error');
      } finally {
        trackerSubmissionInFlight = false;
        submit.disabled = false;
        submit.removeAttribute('aria-busy');
        submit.textContent = originalLabel;
      }
    }

    // --- Salary Lookup ---
    async function lookupSalary() {
      const company = document.getElementById('salarySearchInput').value.trim();
      const box = document.getElementById('salaryResultBox');
      box.innerHTML = `<div class="py-8 text-center text-slate-400"><i class="fa-solid fa-spinner fa-spin text-2xl mb-2"></i><p>جاري الاستعلام عن بيانات الرواتب...</p></div>`;

      try {
        const res = await apiFetch(`/api/salary?company=${encodeURIComponent(company)}`, { headers: getAuthHeaders() });
        const data = await res.json();

        if (data.matches && data.matches.length > 0) {
          const sourceLabel = data.metadata?.source ? ` ${isArabic ? 'اسم المصدر في البيانات:' : 'Dataset source label:'} ${escapeHtml(data.metadata.source)}.` : '';
          box.innerHTML = `<p class="text-xs text-amber-800 dark:text-amber-200" role="note">${escapeHtml(t('salaryProvenance'))}${sourceLabel}</p>` + data.matches.map(m => `
            <div class="bg-slate-50 dark:bg-slate-900/60 rounded-xl p-5 border border-slate-200 dark:border-slate-700">
              <div class="flex items-center justify-between mb-3">
                <h4 class="font-bold text-base text-slate-900 dark:text-white">${escapeHtml(m.company)}</h4>
                <span class="text-xs text-slate-500"><i class="fa-solid fa-location-dot mr-1"></i> ${escapeHtml(m.city || 'المركز الرئيسي')}</span>
              </div>
              <div class="space-y-2">
                ${Object.entries(m.categories || {}).map(([cat, val]) => `
                  <div class="flex items-center justify-between text-xs py-1.5 border-b border-slate-200/50 dark:border-slate-700/50">
                    <span class="font-medium text-slate-700 dark:text-slate-300 capitalize">${escapeHtml(cat.replace('_', ' '))}</span>
                    <div class="flex items-center gap-3">
                      <span class="text-slate-400">${Number(val.count) || 0} موظف</span>
                      <span class="font-bold px-2 py-0.5 rounded ${val.index >= 100 ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'}">
                        ${isArabic ? 'المؤشر المرجعي' : 'Reference index'}: ${Number(val.index) || 0} (${val.index >= 100 ? '+' : ''}${((Number(val.index) || 0) - 100).toFixed(1)}%)
                      </span>
                    </div>
                  </div>
                `).join('')}
              </div>
            </div>
          `).join('');
        } else {
          box.innerHTML = `<div class="p-4 rounded-xl bg-amber-50 text-amber-700 text-xs">لم يتم العثور على بيانات رواتب محددة لهذه الشركة في قاعدة البيانات المرجعية.</div>`;
        }
      } catch (e) {
        box.innerHTML = `<div class="p-4 rounded-xl bg-red-50 text-red-600 text-xs">تعذر الاستعلام: ${escapeHtml(e.message)}</div>`;
      }
    }

    // --- Profile & CV Logic (Isolated per User) ---
    let userCvData = null;

    // AI work is requested explicitly. Draft edits and exports use stored artifacts.
    let aiWorkflowEpoch = 0;
    function aiWorkflowScope() { return `${currentUser?.id || currentUser?.sub || currentUser?.email || ''}:${aiWorkflowEpoch}`; }
    function resetAIWorkflows() {
      aiWorkflowEpoch++; comparisonJobs = []; currentCVDraft = null; savedCVDrafts = []; refinedPositions = [];
      comparisonInFlight = false; cvAIInFlight = false; cvDraftSaving = false; cvDraftDirty = false; refinementInFlight = false;
      aiStatus = {configured:false};
      assessmentInFlight = false; marketInFlight = false; currentMarketReport = null;
      ['cvAssessmentBox','marketInsightsBox'].forEach(id => document.getElementById(id).classList.add('hidden'));
      ['cvAssessmentContent','marketInsightsContent','marketInsightsMethod'].forEach(id => document.getElementById(id).textContent = '');
      ['marketPositions','marketLocations','cvUploadName','cvUploadRoles'].forEach(id => document.getElementById(id).value = '');
      ['cvReviewBox','cvDraftBox','searchRefinementBox','comparisonPanel'].forEach(id => document.getElementById(id).classList.add('hidden'));
      ['cvReviewContent','comparisonResults','comparisonMethod','searchRefinementReason','searchRefinementRoles','searchRefinementKeywords','searchRefinementQuestions','cvDraftCautions','cvDraftMethod'].forEach(id => document.getElementById(id).textContent = '');
      document.getElementById('searchRefinementKeywordsBox').classList.add('hidden');
      ['cvDraftEditor','searchIntent','comparisonPriorities'].forEach(id => document.getElementById(id).value = '');
      document.getElementById('cvUseSelectedJob').checked = false;
      window.currentComparisonRows = []; window.careerSuggestedRoles = []; window.careerSkillGaps = [];
      document.getElementById('careerInsightsBtn').disabled = false;
      window.resetRecommendationChoices?.();
      renderDraftOptions(); renderComparison(); syncAIActionButtons();
    }
    function syncAIActionButtons() {
      const ready = !!currentUser && !!(aiStatus.configured ?? aiStatus.enabled);
      document.getElementById('refineSearchBtn').disabled = !ready || refinementInFlight;
      document.getElementById('marketAIInsightsBtn').disabled = !ready || marketInFlight || cvContextChanging;
      document.getElementById('marketRefreshBtn').disabled = !currentUser || marketInFlight || cvContextChanging;
      document.getElementById('assessCVBtn').disabled = !selectedCVId || assessmentInFlight || cvContextChanging;
      document.getElementById('reviewCVBtn').disabled = !ready || cvAIInFlight || cvDraftSaving;
      document.getElementById('generateCVBtn').disabled = !ready || cvAIInFlight || cvDraftSaving;
      document.getElementById('compareJobsBtn').disabled = !ready || comparisonInFlight || comparisonJobs.length < 2;
      ['saveCVDraftBtn','downloadCVDocxBtn','downloadCVMarkdownBtn','deleteCVDraftBtn'].forEach(id => document.getElementById(id).disabled = !currentCVDraft || cvDraftSaving);
      document.getElementById('cvDraftSelect').disabled = cvDraftSaving || cvAIInFlight;
      document.getElementById('cvDraftEditor').disabled = cvAIInFlight;
      document.getElementById('cvUseSelectedJob').disabled = cvAIInFlight;
      document.getElementById('comparisonPriorities').disabled = comparisonInFlight;
      document.getElementById('useRefinedRolesBtn').disabled = refinementInFlight;
      document.getElementById('refineSearchBtn').textContent = t(refinementInFlight ? 'evaluating' : 'refineAction');
      document.getElementById('compareJobsBtn').textContent = t(comparisonInFlight ? 'evaluating' : 'compareAction');
      document.getElementById('cvAIAvailability').textContent = t(cvAIInFlight ? 'evaluating' : ready ? 'aiClickOnly' : 'aiUnavailable');
      document.querySelectorAll('.comparison-checkbox').forEach(checkbox => { checkbox.disabled = comparisonInFlight || comparisonJobs.length >= 4 && !checkbox.checked; });
    }
    async function requestAIWorkflow(path, payload) {
      if (!currentUser) throw new Error(t('profileNeeded'));
      if (!(aiStatus.configured ?? aiStatus.enabled)) throw new Error(t('aiUnavailable'));
      const result = await (await apiFetch(path,{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({...payload,cv_id:selectedCVId,language:isArabic ? 'ar' : 'en'})})).json();
      if (!result.ok || !result.data) throw new Error(result.error || t('aiUnavailable'));
      return result;
    }
    function textList(items) { return Array.isArray(items) ? items.filter(item => typeof item === 'string') : []; }
    function aiListBlock(label, items) {
      const values = textList(items);
      return values.length ? `<div><h4 class="font-bold mb-1">${escapeHtml(label)}</h4><ul class="list-disc list-inside space-y-1">${values.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul></div>` : '';
    }
    function prepareSearchRoles(roles, notify = true) {
      document.getElementById('searchQuery').value = parseRoles(textList(roles).join(', ')).slice(0,4).join(', ');
      updateRolePreview(); switchTab('search'); persistSearchState(); if (notify) showToast(t('refinementApplied'),'success');
    }
    async function refineSearch() {
      if (refinementInFlight) return;
      const scope = aiWorkflowScope(); refinementInFlight = true; syncAIActionButtons();
      try {
        const filters = {locations:selectedLocations.map(location => location.value),remote:document.getElementById('searchRemote').value,seniority:document.getElementById('searchSeniority').value,portal:document.getElementById('searchPortal').value};
        const result = await requestAIWorkflow('/api/search/refine',{request_text:document.getElementById('searchIntent').value.trim(),positions:parseRoles(document.getElementById('searchQuery').value).slice(0,4),filters});
        if (scope !== aiWorkflowScope()) return;
        refinedPositions = textList(result.data.positions).slice(0,4);
        if (!refinedPositions.length) throw new Error(isArabic ? 'لم تتوفر مسميات مناسبة. أضف تفاصيل أكثر عن خبرتك.' : 'No suitable roles returned. Add more information about your experience.');
        document.getElementById('searchRefinementMethod').textContent = aiMethodLabel(result.ai);
        document.getElementById('searchRefinementReason').textContent = result.data.rationale || '';
        document.getElementById('searchRefinementRoles').innerHTML = refinedPositions.map(role => `<span class="px-2 py-1 text-xs rounded-lg bg-brand-50 dark:bg-slate-700 text-brand-700 dark:text-brand-300">${escapeHtml(role)}</span>`).join('');
        const keywords = textList(result.data.keywords).slice(0,8);
        document.getElementById('searchRefinementKeywords').innerHTML = keywords.map(keyword => `<span class="px-2 py-1 text-xs rounded-lg border border-slate-200 dark:border-slate-700">${escapeHtml(keyword)}</span>`).join('');
        document.getElementById('searchRefinementKeywordsBox').classList.toggle('hidden',keywords.length === 0);
        document.getElementById('searchRefinementQuestions').textContent = textList(result.data.missing_information).join(' · ');
        document.getElementById('searchRefinementBox').classList.remove('hidden');
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { refinementInFlight = false; syncAIActionButtons(); } }
    }
    async function applyRefinedRoles() {
      if (refinementInFlight || !refinedPositions.length || searchInFlight) return;
      prepareSearchRoles(refinedPositions, false);
      return performSearch();
    }

    function comparisonJobIdentity(job) {
      return job?.bookmark_id || (job?.portal && (job?.job_id || job?.id) ? `${job.portal}:${job.job_id || job.id}` : jobIdentity(job));
    }
    function comparisonStateKey() { return 'ai_job_search_compare:' + String(currentUser?.id || currentUser?.sub || currentUser?.email || ''); }
    function persistComparison() { if (currentUser) try { sessionStorage.setItem(comparisonStateKey(),JSON.stringify(comparisonJobs)); } catch (_) {} }
    function restoreComparison() {
      if (!currentUser) return;
      try { const items = JSON.parse(sessionStorage.getItem(comparisonStateKey()) || '[]'); comparisonJobs = Array.isArray(items) ? items.filter(job => job && typeof job === 'object' && typeof job.title === 'string').slice(0,4) : []; } catch (_) { comparisonJobs = []; }
      renderComparison();
    }
    function rerenderComparisonCards() {
      if (window.lastSearchResults) renderSearchResults(window.lastSearchResults,window.lastSearchMeta || {});
      renderBookmarks();
    }
    function toggleComparisonJob(index, list, checkbox) {
      const job = jobFromList(index,list); if (!job) return;
      if (comparisonInFlight) { checkbox.checked = comparisonJobs.some(item => comparisonJobIdentity(item) === comparisonJobIdentity(job)); return; }
      const identity = comparisonJobIdentity(job), selected = comparisonJobs.findIndex(item => comparisonJobIdentity(item) === identity);
      if (selected >= 0) comparisonJobs.splice(selected,1);
      else if (comparisonJobs.length < 4) comparisonJobs.push({...job});
      else { checkbox.checked = false; showToast(t('compareMaximum'),'error'); return; }
      document.getElementById('comparisonResults').textContent = ''; document.getElementById('comparisonMethod').textContent = '';
      persistComparison(); renderComparison(); rerenderComparisonCards();
    }
    function removeComparisonJob(index) {
      if (comparisonInFlight) return;
      comparisonJobs.splice(index,1); document.getElementById('comparisonResults').textContent = ''; document.getElementById('comparisonMethod').textContent = '';
      persistComparison(); renderComparison(); rerenderComparisonCards();
    }
    function clearComparison() { if (comparisonInFlight) return; comparisonJobs = []; persistComparison(); document.getElementById('comparisonResults').textContent = ''; document.getElementById('comparisonMethod').textContent = ''; renderComparison(); rerenderComparisonCards(); }
    function renderComparison() {
      document.getElementById('comparisonPanel').classList.toggle('hidden',comparisonJobs.length === 0);
      document.getElementById('comparisonSelectionCount').textContent = isArabic ? `${comparisonJobs.length} من 4 وظائف مختارة · اختر وظيفتين على الأقل` : `${comparisonJobs.length} of 4 jobs selected · select at least two`;
      document.getElementById('comparisonChoices').innerHTML = comparisonJobs.map((job,index) => `<span class="inline-flex items-center gap-2 p-2 rounded-lg text-xs bg-brand-50 dark:bg-slate-700">${escapeHtml(job.title)}<button onclick="removeComparisonJob(${index})" aria-label="${escapeHtml((isArabic ? 'إزالة ' : 'Remove ') + job.title)}">×</button></span>`).join('');
      document.getElementById('comparisonPriorities').placeholder = isArabic ? 'الملاءمة لخبرتي، فرص التطور، العمل عن بُعد...' : 'Fit with my experience, growth opportunities, remote work…';
      syncAIActionButtons();
    }
    function comparisonGateLines(row) {
      return [['eligibility','gateEligibility'],['language','gateLanguage'],['location','gateLocation']].map(([key,label]) => {
        const gate = row[key + '_gate'] ?? row.gates?.[key];
        const status = String(typeof gate === 'string' ? gate : gate?.verdict || gate?.status || 'UNKNOWN').toUpperCase();
        const statusKey = {PASS:'gatePass',FAIL:'gateFail',FLAG:'gateFlag',UNKNOWN:'gateUnknown'}[status] || 'gateUnknown';
        return `${t(label)}: ${t(statusKey)}`;
      });
    }
    function comparisonGateNotes(row) {
      const notes = row.gate_notes ?? row.gates?.notes;
      return typeof notes === 'string' ? [notes] : textList(Array.isArray(notes) ? notes : notes && typeof notes === 'object' ? Object.values(notes) : []);
    }
    function comparisonScoreSourceLabel(source) {
      return t({local_estimate:'scoreLocalEstimate',ai_semantic:'scoreAISemantic',requirement_gate:'scoreRequirementGate',insufficient_evidence:'scoreInsufficientEvidence'}[source] || 'scoreUnknownSource');
    }
    async function compareSelectedJobs() {
      if (comparisonInFlight) return;
      if (comparisonJobs.length < 2) { showToast(t('compareMinimum'),'error'); return; }
      const scope = aiWorkflowScope(); const choices = comparisonJobs.map(job => ({...job}));
      comparisonInFlight = true; syncAIActionButtons(); document.getElementById('comparisonMethod').textContent = t('evaluating');
      try {
        await Promise.all(choices.map(job => ensureJobDetail(job)));
        if (scope !== aiWorkflowScope()) return;
        const result = await requestAIWorkflow('/api/jobs/compare',{jobs:choices,priorities:document.getElementById('comparisonPriorities').value.trim()});
        if (scope !== aiWorkflowScope()) return;
        const data = result.data;
        const rows = Array.isArray(data.comparisons) ? data.comparisons : [];
        window.currentComparisonRows = rows;
        const order = textList(data.recommended_order);
        const ordered = rows.map((row,index) => ({row,index})).sort((a,b) => { const rank = row => {const pos = order.indexOf(row.job_id);return pos < 0 ? rows.length : pos;}; return rank(a.row)-rank(b.row); });
        document.getElementById('comparisonMethod').textContent = aiMethodLabel(result.ai);
        document.getElementById('comparisonResults').innerHTML = `<p class="mb-3 text-sm whitespace-pre-line">${escapeHtml(data.summary || '')}</p><table class="w-full text-xs border-collapse"><thead><tr class="text-start"><th class="p-3 text-start">${escapeHtml(t('comparisonFit'))}</th><th class="p-3 text-start">${escapeHtml(t('comparisonTradeoffs'))}</th><th class="p-3 text-start">${escapeHtml(t('comparisonActions'))}</th></tr></thead><tbody>${ordered.map(({row,index},rank) => {
          const job = row.job || choices.find(job => comparisonJobIdentity(job) === row.job_id) || choices[index] || {};
          row.job = job;
          const url = safeExternalUrl(job.url); const score = row.score === null || row.score === undefined ? '—' : `${Math.max(0,Math.min(100,Number(row.score) || 0))}%`;
          const gateNotes = comparisonGateNotes(row);
          return `<tr class="border-t border-slate-200 dark:border-slate-700"><td class="p-3 align-top min-w-[220px]"><p class="font-bold">${rank + 1}. ${escapeHtml(job.title || row.job_id)}</p><p class="text-slate-500">${escapeHtml(job.company || '')}</p><p class="my-2">${escapeHtml(score)} · ${escapeHtml(row.fit_band || '')}</p><p class="text-slate-500">${escapeHtml(comparisonScoreSourceLabel(row.score_source))}</p>${aiListBlock(t('requirementChecks'),comparisonGateLines(row))}${aiListBlock(t('cautions'),gateNotes)}${aiListBlock(t('strengths'),row.strengths)}${aiListBlock(t('requirements'),row.gaps)}</td><td class="p-3 align-top min-w-[220px]"><p class="mb-2">${escapeHtml(row.best_for || '')}</p>${aiListBlock(t('comparisonTradeoffs'),row.tradeoffs)}</td><td class="p-3 align-top min-w-[150px]"><div class="flex flex-wrap gap-2"><button onclick="evaluateSelectedJob(window.currentComparisonRows[${index}].job, this)" class="p-2 rounded-lg bg-brand-50 dark:bg-indigo-950 text-brand-700 dark:text-brand-300">${escapeHtml(t('evaluate'))}</button><button onclick="tailorCVForComparison(${index})" class="p-2 rounded-lg bg-slate-100 dark:bg-slate-700">${escapeHtml(t('cvAssistant'))}</button>${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" class="p-2 rounded-lg bg-brand-600 text-white">${escapeHtml(t('apply'))}</a>` : ''}</div></td></tr>`;
        }).join('')}</tbody></table><div class="text-xs mt-4 space-y-3">${aiListBlock(t('questionsToResolve'),data.questions_to_resolve)}${aiListBlock(t('cautions'),data.cautions)}</div>`;
      } catch (error) { if (scope === aiWorkflowScope()) { document.getElementById('comparisonMethod').textContent = error.message; showToast(t('error') + error.message,'error'); } }
      finally { if (scope === aiWorkflowScope()) { comparisonInFlight = false; syncAIActionButtons(); } }
    }
    function tailorCVForComparison(index) {
      const job = window.currentComparisonRows?.[index]?.job; if (!job) return;
      populateEvaluator(job); document.getElementById('cvUseSelectedJob').checked = true; renderCVTarget(); switchTab('profile');
      document.getElementById('generateCVBtn').focus();
    }

    // تخصيص السيرة لوظيفة من نتائج البحث مباشرة (بلا المرور بالمقارنة)
    function tailorFromSearch(index, list = 'search') {
      const job = jobFromList(index, list); if (!job) return;
      populateEvaluator(job);
      document.getElementById('cvUseSelectedJob').checked = true;
      renderCVTarget(); switchTab('profile');
      document.getElementById('generateCVBtn').focus();
    }

    function selectedCVJob() {
      if (!document.getElementById('cvUseSelectedJob').checked) return null;
      const title = document.getElementById('evalJobTitle').value.trim(), description = document.getElementById('evalJobDesc').value.trim();
      if (!title || !description) throw new Error(t('cvChooseJob'));
      return {...(window.evaluatorJob || {}),title,company:document.getElementById('evalCompany').value.trim(),description};
    }
    function renderCVTarget() {
      const tailored = document.getElementById('cvUseSelectedJob').checked;
      const title = document.getElementById('evalJobTitle').value.trim();
      document.getElementById('cvTargetLabel').textContent = !tailored ? t('cvGeneralTarget') : title ? `${isArabic ? 'الوظيفة المستهدفة' : 'Target job'}: ${title}` : t('cvChooseJob');
    }
    async function reviewCV() {
      if (cvAIInFlight) return;
      const scope = aiWorkflowScope(); cvAIInFlight = true; syncAIActionButtons();
      try {
        const job = selectedCVJob();
        const result = await requestAIWorkflow('/api/cv/review',job ? {job} : {});
        if (scope !== aiWorkflowScope()) return;
        const data = result.data, coverage = data.keyword_coverage || {};
        document.getElementById('cvReviewMethod').textContent = aiMethodLabel(result.ai);
        document.getElementById('cvReviewContent').innerHTML = `<p class="whitespace-pre-line">${escapeHtml(data.summary || '')}</p>${aiListBlock(t('strengths'),data.strengths)}${(Array.isArray(data.issues) ? data.issues : []).map(issue => `<div class="p-3 rounded-lg bg-slate-50 dark:bg-slate-900"><h4 class="font-bold">${escapeHtml(issue.section || '')}</h4><p>${escapeHtml(issue.issue || '')}</p><p class="text-brand-700 dark:text-brand-300 mt-1">${escapeHtml(issue.suggestion || '')}</p>${textList(issue.evidence_ids).length ? `<p class="text-xs text-slate-500 mt-1">${escapeHtml(t('evidenceLabel'))}: ${escapeHtml(issue.evidence_ids.join(', '))}</p>` : ''}</div>`).join('')}<div class="space-y-2">${aiListBlock(t('coveredKeywords'),coverage.covered)}${aiListBlock(t('missingKeywords'),coverage.missing)}</div>${aiListBlock(t('missingInformation'),data.missing_information)}${aiListBlock(t('cautions'),data.cautions)}`;
        document.getElementById('cvReviewBox').classList.remove('hidden');
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { cvAIInFlight = false; syncAIActionButtons(); } }
    }
    function confirmDiscardCVDraft() {
      return !cvDraftDirty || confirm(isArabic ? 'لديك تعديلات غير محفوظة. هل تريد فتح مسودة أخرى دون حفظها؟' : 'You have unsaved edits. Open another draft without saving them?');
    }
    async function generateCVDraft() {
      if (cvAIInFlight || cvDraftSaving || !confirmDiscardCVDraft()) return;
      const scope = aiWorkflowScope(); cvAIInFlight = true; syncAIActionButtons();
      try {
        const job = selectedCVJob(); const result = await requestAIWorkflow('/api/cv/drafts',job ? {job} : {});
        if (scope !== aiWorkflowScope()) return;
        if (!result.draft?.id) throw new Error(isArabic ? 'تعذر حفظ مسودة السيرة.' : 'Could not store the CV draft.');
        showCVDraft(result.draft,result.ai); await loadCVDrafts();
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { cvAIInFlight = false; syncAIActionButtons(); } }
    }
    function renderDraftOptions() {
      document.getElementById('cvDraftSelect').innerHTML = `<option value="">${escapeHtml(t('noDrafts'))}</option>` + savedCVDrafts.map(draft => `<option value="${escapeHtml(draft.id)}">${escapeHtml(draft.headline || draft.title || draft.target?.title || draft.target_title || (isArabic ? 'مسودة سيرة' : 'CV draft'))}${draft.updated_at ? ` · ${escapeHtml(draft.updated_at.slice(0,10))}` : ''}</option>`).join('');
      if (currentCVDraft) document.getElementById('cvDraftSelect').value = currentCVDraft.id;
    }
    async function loadCVDrafts() {
      if (!currentUser) return;
      const scope = aiWorkflowScope();
      try { const result = await (await apiFetch('/api/cv/drafts' + (selectedCVId ? '?cv_id=' + encodeURIComponent(selectedCVId) : ''))).json(); if (scope !== aiWorkflowScope()) return; savedCVDrafts = (Array.isArray(result.drafts) ? result.drafts : []).filter(draft => !draft.source_cv_id || draft.source_cv_id === selectedCVId); renderDraftOptions(); }
      catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
    }
    async function openSavedCVDraft() {
      if (cvDraftSaving || cvAIInFlight) { renderDraftOptions(); return; }
      const id = document.getElementById('cvDraftSelect').value; if (!id) return;
      if (!confirmDiscardCVDraft()) { renderDraftOptions(); return; }
      const scope = aiWorkflowScope();
      try { const result = await (await apiFetch('/api/cv/drafts/' + encodeURIComponent(id))).json(); if (scope === aiWorkflowScope() && result.draft) { if (result.draft.source_cv_id && result.draft.source_cv_id !== selectedCVId) throw new Error(t('cvDraftOtherContext')); showCVDraft(result.draft); } }
      catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
    }
    function showCVDraft(draft, ai = null) {
      currentCVDraft = draft; cvDraftDirty = false;
      document.getElementById('cvDraftEditor').value = draft.body_markdown || '';
      document.getElementById('cvDraftStatus').textContent = t('reviewNeeded');
      document.getElementById('cvDraftMethod').textContent = ai ? aiMethodLabel(ai) : (isArabic ? 'مسودة محفوظة في حسابك. لا يتم طلب النموذج عند فتحها.' : 'Saved in your account. Opening a draft does not call the model.');
      document.getElementById('cvDraftMethod').textContent += ` · ${t('cvSource')}: ${draft.source_cv_name || cvLibrary.find(cv => cv.id === draft.source_cv_id)?.name || (draft.source_cv_id ? draft.source_cv_id : t('noSourceCV'))}`;
      document.getElementById('cvDraftCautions').innerHTML = aiListBlock(t('missingInformation'),draft.data?.missing_information) + aiListBlock(t('cautions'),draft.data?.cautions);
      if (Array.isArray(draft.evidence) && draft.evidence.length) {
        document.getElementById('cvDraftCautions').insertAdjacentHTML('beforeend',`<details class="mt-3"><summary class="font-semibold cursor-pointer">${escapeHtml(isArabic ? 'المعلومات الأصلية المستخدمة في المسودة' : 'Original information used in this draft')}</summary><ul class="mt-2 space-y-2">${draft.evidence.map(item => `<li class="p-2 rounded-lg bg-slate-50 dark:bg-slate-900"><p class="font-semibold">${escapeHtml(item.id || '')} · ${escapeHtml(item.section || '')}</p><p class="whitespace-pre-line">${escapeHtml(item.text || '')}</p></li>`).join('')}</ul></details>`);
      }
      document.getElementById('cvDraftBox').classList.remove('hidden'); renderDraftOptions(); syncAIActionButtons();
    }
    function markCVDraftEdited() { cvDraftDirty = true; document.getElementById('cvDraftStatus').textContent = t('draftUnsaved'); }
    async function saveCVDraft() {
      if (!currentCVDraft || cvDraftSaving) return false;
      const scope = aiWorkflowScope(), draftId = currentCVDraft.id, text = document.getElementById('cvDraftEditor').value;
      cvDraftSaving = true; syncAIActionButtons();
      try {
        const result = await (await apiFetch('/api/cv/drafts/' + encodeURIComponent(draftId),{method:'PUT',headers:getAuthHeaders(),body:JSON.stringify({text})})).json();
        if (scope !== aiWorkflowScope() || currentCVDraft?.id !== draftId) return false;
        currentCVDraft = result.draft || currentCVDraft;
        cvDraftDirty = document.getElementById('cvDraftEditor').value !== text;
        document.getElementById('cvDraftStatus').textContent = t(cvDraftDirty ? 'draftUnsaved' : 'draftSaved'); await loadCVDrafts(); return !cvDraftDirty;
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); return false; }
      finally { if (scope === aiWorkflowScope()) { cvDraftSaving = false; syncAIActionButtons(); } }
    }
    async function downloadCVDraft(format) {
      if (!currentCVDraft || cvDraftSaving || !['docx','md'].includes(format)) return;
      const scope = aiWorkflowScope(), id = currentCVDraft.id;
      if (cvDraftDirty && !await saveCVDraft()) return;
      if (scope !== aiWorkflowScope() || currentCVDraft?.id !== id) return;
      cvDraftSaving = true; syncAIActionButtons();
      try {
        const response = await apiFetch('/api/cv/drafts/' + encodeURIComponent(id) + '/download?format=' + format);
        const blob = await response.blob(); if (scope !== aiWorkflowScope()) return;
        const url = URL.createObjectURL(blob), anchor = document.createElement('a'); anchor.href = url; anchor.download = `cv-draft.${format}`;
        document.body.appendChild(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url),1000);
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { cvDraftSaving = false; syncAIActionButtons(); } }
    }
    async function deleteCVDraft() {
      if (!currentCVDraft || cvDraftSaving) return;
      if (!confirm(isArabic ? 'حذف هذه المسودة وتعديلاتها؟ ستبقى سيرتك الأصلية محفوظة.' : 'Delete this draft and its edits? Your original CV stays saved.')) return;
      const scope = aiWorkflowScope(), id = currentCVDraft.id; cvDraftSaving = true; syncAIActionButtons();
      try {
        await apiFetch('/api/cv/drafts/' + encodeURIComponent(id),{method:'DELETE',headers:getAuthHeaders()});
        if (scope !== aiWorkflowScope()) return;
        currentCVDraft = null; cvDraftDirty = false; document.getElementById('cvDraftEditor').value = ''; document.getElementById('cvDraftCautions').textContent = ''; document.getElementById('cvDraftBox').classList.add('hidden');
        await loadCVDrafts();
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { cvDraftSaving = false; syncAIActionButtons(); } }
    }

    let cvReviewSnapshot = null;
    async function reviewSelectedCV(reviewAfterConfirmation = false) {
      if (!selectedCVId) return;
      const scope = aiWorkflowScope();
      try {
        const response = await apiFetch(`/api/cvs/${encodeURIComponent(selectedCVId)}/confirm`);
        const data = await response.json();
        if (scope !== aiWorkflowScope()) return;
        if (!response.ok) throw new Error(data.error);
        cvReviewSnapshot = {id:data.cv.id,revision:data.cv.revision,reviewAfterConfirmation};
        const facts = {...data.document}; delete facts.evidence;
        document.getElementById('cvConfirmationFacts').textContent = JSON.stringify(facts,null,2);
        document.getElementById('cvConfirmationDialog').showModal();
      } catch(error) { showToast(error.message,'error'); }
    }
    async function confirmSelectedCV() {
      if (!cvReviewSnapshot) return;
      const {id, revision, reviewAfterConfirmation} = cvReviewSnapshot;
      try {
        const response = await apiFetch(`/api/cvs/${encodeURIComponent(id)}/confirm`,{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({confirmed:true,revision})});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error);
        document.getElementById('cvConfirmationDialog').close(); cvReviewSnapshot = null;
        await loadProfile(); await loadCVStatus();
        if (reviewAfterConfirmation && selectedCVId === id) await showQuickCVReview();
      } catch(error) { showToast(error.message,'error'); }
    }
    async function showQuickCVReview() {
      const button = document.getElementById('reviewCVBtn');
      if (!(aiStatus.configured ?? aiStatus.enabled)) {
        await assessCV();
        const assessment = document.getElementById('cvAssessmentBox');
        if (!assessment.classList.contains('hidden')) assessment.scrollIntoView({block:'start'});
        return;
      }
      button.scrollIntoView({block:'center'});
      if (button.disabled) return;
      button.focus();
      await reviewCV();
      const results = document.getElementById('cvReviewBox');
      if (!results.classList.contains('hidden')) results.scrollIntoView({block:'start'});
    }
    async function openOnboardingCVReview(cvId) {
      const userId = currentUser?.id;
      if (!userId) return;
      await loadCVStatus();
      if (currentUser?.id !== userId) return;
      switchTab('profile');
      if (cvLibrary.some(cv => cv.id === cvId) && selectedCVId !== cvId) await selectCV(cvId);
      if (currentUser?.id !== userId || selectedCVId !== cvId) return;
      document.getElementById('cvUseSelectedJob').checked = false;
      renderCVTarget();
      if (userCvData?.confirmation_status === 'confirmed') await showQuickCVReview();
      else await reviewSelectedCV(true);
    }
    function selectedCVName() { return userCvData?.name || userCvData?.filename || t('noSourceCV'); }
    function renderCVSelectors() {
      const options = cvLibrary.length ? cvLibrary.map(cv => `<option value="${escapeHtml(cv.id)}">${escapeHtml(cv.name || cv.filename || cv.id)}${textList(cv.target_roles).length ? ` · ${escapeHtml(cv.target_roles.join(', '))}` : ''}</option>`).join('') : `<option value="">${escapeHtml(t('noCV'))}</option>`;
      document.querySelectorAll('.cv-context-select').forEach(select => { select.innerHTML = options; select.value = selectedCVId || ''; select.disabled = cvContextChanging || !cvLibrary.length; });
      ['renameCVBtn','downloadOriginalCVBtn','confirmCVBtn'].forEach(id => document.getElementById(id).disabled = !selectedCVId || cvContextChanging);
      document.getElementById('cvContextStatus').textContent = cvContextChanging ? t('cvContextChanging') : `${t('selectedCVLabel')}: ${selectedCVName()} · ${userCvData?.confirmation_status === 'confirmed' ? 'مؤكدة' : 'بانتظار التأكيد'}`;
      document.getElementById('marketContextLabel').textContent = `${t('selectedCVLabel')}: ${selectedCVName()} · ${t('marketFreeHelp')}`;
      syncAIActionButtons();
    }
    function clearCVAnalysis() {
      aiWorkflowEpoch++; window.currentEvaluation = null; currentCVDraft = null; savedCVDrafts = []; cvDraftDirty = false; refinedPositions = []; currentMarketReport = null;
      cvAIInFlight = false; assessmentInFlight = false; marketInFlight = false; comparisonInFlight = false; refinementInFlight = false; cvDraftSaving = false;
      ['evalResultCard','coverLetterBox','interviewBox','cvReviewBox','cvDraftBox','cvAssessmentBox','marketInsightsBox','careerInsightsBox','searchRefinementBox'].forEach(id => document.getElementById(id).classList.add('hidden'));
      ['cvReviewContent','cvAssessmentContent','marketInsightsContent','marketInsightsMethod','comparisonResults','comparisonMethod','careerInsightsContent'].forEach(id => document.getElementById(id).textContent = '');
      document.getElementById('cvDraftEditor').value = ''; document.getElementById('coverLetterText').value = '';
      document.getElementById('evalEmptyState').classList.remove('hidden');
      window.currentComparisonRows = []; window.careerSuggestedRoles = []; window.careerSkillGaps = [];
      renderDraftOptions(); renderComparison(); syncAIActionButtons();
      if (window.lastSearchResults) renderSearchResults(window.lastSearchResults, window.lastSearchMeta || {});
    }
    async function selectCV(id) {
      if (cvUploadInFlight || !id || id === selectedCVId || cvContextChanging) { renderCVSelectors(); return; }
      if (cvAIInFlight || cvDraftSaving || evaluationInFlight || comparisonInFlight || refinementInFlight || searchInFlight || assessmentInFlight || marketInFlight) { showToast(t('cvSwitchBusy')); renderCVSelectors(); return; }
      if (!confirmDiscardCVDraft()) { renderCVSelectors(); return; }
      const scope = aiWorkflowScope(); cvContextChanging = true; renderCVSelectors();
      try {
        await apiFetch('/api/cvs/' + encodeURIComponent(id) + '/activate',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({})});
        if (scope !== aiWorkflowScope()) return;
        clearCVAnalysis(); await loadCVStatus(); await loadCVDrafts();
        persistSearchState();
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { cvContextChanging = false; renderCVSelectors(); }
    }
    function renameSelectedCV() {
      if (!selectedCVId || cvContextChanging) return;
      document.getElementById('renameCVName').value = userCvData?.name || userCvData?.filename || '';
      document.getElementById('renameCVRoles').value = textList(userCvData?.target_roles).join(', ');
      document.getElementById('renameCVError').textContent = '';
      document.getElementById('renameCVModal').dataset.cvId = selectedCVId;
      showDialog('renameCVModal', 'renameCVName');
    }
    async function saveCVDetails(event) {
      event.preventDefault();
      const button = document.getElementById('saveCVDetailsBtn');
      if (button.disabled) return;
      const name = document.getElementById('renameCVName').value.trim();
      const target_roles = parseRoles(document.getElementById('renameCVRoles').value);
      const errorBox = document.getElementById('renameCVError');
      if (!name || target_roles.length > 4) { errorBox.textContent = t(!name ? 'cvEmptyName' : 'cvUploadRolesLimit'); return; }
      const scope = aiWorkflowScope(), id = document.getElementById('renameCVModal').dataset.cvId;
      button.disabled = true; errorBox.textContent = '';
      try {
        await apiFetch('/api/cvs/' + encodeURIComponent(id), {method:'PATCH', headers:getAuthHeaders(), body:JSON.stringify({name,target_roles})});
        if (scope !== aiWorkflowScope()) return;
        hideDialog('renameCVModal'); await loadCVStatus(); showToast(t('cvSaveRename'), 'success');
      } catch (error) { if (scope === aiWorkflowScope()) errorBox.textContent = t('error') + error.message; }
      finally { button.disabled = false; }
    }
    async function downloadOriginalCV() {
      if (!selectedCVId) return;
      const scope = aiWorkflowScope(), id = selectedCVId, filename = userCvData?.filename || 'cv.txt';
      try { const response = await apiFetch('/api/cvs/' + encodeURIComponent(id) + '/download'); const blob = await response.blob(); if (scope !== aiWorkflowScope()) return; const url = URL.createObjectURL(blob), anchor = document.createElement('a'); anchor.href = url; anchor.download = filename; document.body.appendChild(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url),1000); }
      catch (error) { if (scope === aiWorkflowScope()) showToast(t('cvDownloadFail') + ' ' + error.message,'error'); }
    }

    async function loadCVStatus() {
      if (!currentUser) return;
      const scope = aiWorkflowScope();
      try {
        const res = await apiFetch('/api/cv', { headers: getAuthHeaders() });
        const data = await res.json();
        if (scope !== aiWorkflowScope()) return;
        const previousId = selectedCVId;
        selectedCVId = data.active_cv_id || data.cv?.id || null;
        cvLibrary = Array.isArray(data.cvs) ? data.cvs : data.has_cv && data.cv?.id ? [data.cv] : [];
        window.SeertifyOnboarding?.updateCV(data.cv, data.assessment);
        if (previousId && previousId !== selectedCVId) clearCVAnalysis();
        const box = document.getElementById('cvActiveStatusBox');

        if (data.has_cv && data.cv) {
          userCvData = data.cv;
          const parsed = data.cv.parsed || {};
          box.classList.remove('hidden');
          document.getElementById('cvFilename').innerText = data.cv.name || data.cv.filename || 'السيرة الذاتية';
          document.getElementById('cvUploadDate').innerText = `تم الرفع: ${data.cv.uploaded_at ? new Date(data.cv.uploaded_at).toLocaleDateString() : 'مؤخراً'}`;
          document.getElementById('cvFileSize').innerText = `${Math.round((data.cv.size || 0) / 1024)} KB`;

          document.getElementById('cvExtractedTitle').innerText = parsed.title || 'غير محدد';
          document.getElementById('cvExtractedExp').innerText = parsed.experience_years !== null ? `${parsed.experience_years} سنوات` : 'غير محدد';
          document.getElementById('cvExtractedSeniority').innerText = parsed.seniority || 'غير محدد';

          const queriesList = document.getElementById('cvQueriesList');
          const queries = parsed.suggested_queries || [];
          if (queries.length > 0) {
            queriesList.innerHTML = queries.map(q => `
              <button type="button" data-keyword="${escapeHtml(q)}" onclick="searchWithKeyword(this.dataset.keyword)" class="px-2.5 py-1 text-[11px] font-medium bg-brand-50 hover:bg-brand-100 dark:bg-slate-700 dark:hover:bg-slate-600 text-brand-700 dark:text-brand-300 rounded-lg transition border border-brand-200/50">
                <i class="fa-solid fa-magnifying-glass text-[9px] mr-1"></i> ${escapeHtml(q)}
              </button>
            `).join('');
          } else {
            queriesList.innerHTML = `<span class="text-xs text-slate-400">لا توجد اقتراحات مباشرة</span>`;
          }
        } else {
          userCvData = null;
          box.classList.add('hidden');
        }
        renderCVSelectors(); renderCVTarget();
      } catch (e) {
        console.error('Error loading CV status:', e);
      }
    }

    let cvUploadInFlight = false;
    function setUploadFeedback(message, state = '') {
      const box = document.getElementById('cvUploadFeedback');
      box.textContent = message; box.dataset.state = state;
      box.classList.toggle('hidden', !message);
    }
    function cvFileChanged() {
      if (cvUploadInFlight) return;
      const file = document.getElementById('cvFileInput').files?.[0];
      document.getElementById('cvUploadSuccessActions').classList.add('hidden');
      setUploadFeedback(file ? `${file.name} · ${(file.size / 1024).toFixed(1)} KB` : '');
    }
    async function searchFromUploadedCV() {
      if (searchInFlight) return;
      switchTab('search');
      document.getElementById('searchQuery').value = textList(userCvData?.parsed?.suggested_queries).slice(0,4).join(', ');
      updateRolePreview(); persistSearchState();
      document.getElementById('rolesDropdownTrigger').focus();
      document.getElementById('mainContent').scrollIntoView({block:'start'});
      return performSearch(true);
    }
    async function uploadCV() {
      if (cvUploadInFlight) return;
      const fileInput = document.getElementById('cvFileInput'), file = fileInput.files?.[0];
      const fail = key => { setUploadFeedback(t(key), 'error'); };
      if (!file) { fail('cvChooseFirst'); fileInput.focus(); return; }
      if (!/\.(pdf|docx|txt|md|tex)$/i.test(file.name)) { fail('cvInvalidType'); return; }
      if (!file.size) { fail('cvEmptyFile'); return; }
      if (file.size > 5 * 1024 * 1024) { fail('cvTooLarge'); return; }
      const cvRoles = document.getElementById('cvUploadRoles').value.trim();
      if (parseRoles(cvRoles).length > 4) { fail('cvUploadRolesLimit'); return; }
      if (!confirmDiscardCVDraft()) return;
      const scope = aiWorkflowScope();
      const formData = new FormData(); formData.append('cv',file);
      const cvName = document.getElementById('cvUploadName').value.trim();
      if (cvName) formData.append('name',cvName);
      if (cvRoles) formData.append('target_roles',cvRoles);
      formData.append('activate',document.getElementById('cvActivateUpload').checked ? 'true' : 'false');
      cvUploadInFlight = true;
      const button = document.getElementById('cvUploadBtn'); button.disabled = true;
      button.setAttribute('aria-busy','true'); fileInput.disabled = true;
      button.innerHTML = `<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i><span>${escapeHtml(t('cvUploading'))}</span>`;
      document.getElementById('cvUploadSuccessActions').classList.add('hidden');
      setUploadFeedback(t('cvUploading'));
      try {
        const data = await (await apiFetch('/api/cv',{method:'POST',body:formData})).json();
        if (scope !== aiWorkflowScope()) return;
        if (!data.success) throw new Error(data.error || t('cvUploadFailed'));
        fileInput.value = ''; document.getElementById('cvUploadName').value = ''; document.getElementById('cvUploadRoles').value = '';
        await loadProfile(); await loadCVStatus();
        setUploadFeedback(t('cvUploadSuccess'),'success');
        document.getElementById('cvUploadSuccessActions').classList.remove('hidden');
      } catch (error) { if (scope === aiWorkflowScope()) setUploadFeedback(t('cvUploadFailed') + ' ' + error.message,'error'); }
      finally {
        cvUploadInFlight = false; button.disabled = false; fileInput.disabled = false; button.removeAttribute('aria-busy');
        button.innerHTML = `<i class="fa-solid fa-cloud-arrow-up" aria-hidden="true"></i><span>${escapeHtml(t('static_86'))}</span>`;
      }
    }

    async function deleteUserCV() {
      if (!selectedCVId) return;
      if (!confirm(isArabic ? 'هل أنت متأكد من حذف هذه السيرة الذاتية من مكتبتك؟ لن يؤثر ذلك على أي حساب آخر.' : 'Delete this CV from your library? Other accounts and CVs are unaffected.')) return;
      try {
        const res = await apiFetch('/api/cvs/' + encodeURIComponent(selectedCVId), {
          method: 'DELETE',
          headers: getAuthHeaders()
        });
        const data = await res.json();
        if (data.success) {
          showToast(t('cvDeleted'), 'success');
          clearCVAnalysis();
          await loadCVStatus();
          await loadPreferences();
        }
      } catch (e) {
        showToast(t('error') + e.message, 'error');
      }
    }

    async function useSearchMarketFilters() {
      const q = document.getElementById('searchQuery')?.value || '';
      const locs = selectedLocations.map(location => location.value).join(', ');
      document.getElementById('marketPositions').value = q;
      document.getElementById('marketLocations').value = locs;
      return loadMarketInsights(false);
    }

    async function loadMarketInsights(useAI = false) {
      if (marketInFlight || cvContextChanging) return;
      const positionsRaw = document.getElementById('marketPositions')?.value || '';
      const locationsRaw = document.getElementById('marketLocations')?.value || '';
      const days = parseInt(document.getElementById('marketDays')?.value || '90', 10);
      const positions = parseRoles(positionsRaw);
      const locations = parseRoles(locationsRaw);
      if (positions.length > 4 || locations.length > 4) {
        showToast(t('marketFilterLimit'), 'error');
        return;
      }
      const box = document.getElementById('marketInsightsBox');
      const btn = useAI ? document.getElementById('marketAIInsightsBtn') : document.getElementById('marketRefreshBtn');
      const origText = btn.innerHTML;
      marketInFlight = true;
      btn.disabled = true;
      btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>${t('marketQueryBusy')}</span>`;
      const scope = aiWorkflowScope();
      try {
        const res = await apiFetch('/api/market/insights', {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify({
            positions,
            locations,
            days,
            use_ai: useAI,
            language: isArabic ? 'ar' : 'en'
          })
        });
        const data = await res.json();
        if (scope !== aiWorkflowScope()) return;
        if (!res.ok || !data.ok) {
          showToast(data.error || 'تعذر تحميل تحليلات السوق', 'error');
          return;
        }
        currentMarketReport = data.report;
        renderMarketInsights(data.report, data.ai_plan, data.ai);
        box.classList.remove('hidden');
      } catch (err) {
        if (scope === aiWorkflowScope()) showToast(t('error') + err.message, 'error');
      } finally {
        marketInFlight = false;
        btn.disabled = false;
        btn.innerHTML = origText;
        syncAIActionButtons();
      }
    }

    function renderMarketInsights(report, aiPlan, ai) {
      const content = document.getElementById('marketInsightsContent');
      const methodEl = document.getElementById('marketInsightsMethod');
      const sample = report?.sample || {};
      const denominator = sample.denominator || 0;

      methodEl.textContent = `${t('marketSample')}: ${denominator} ${t('marketCount')} · ${sample.days || 90} ${t('marketPeriod')} · ${t('marketCVContext')}`;

      if (denominator === 0) {
        content.innerHTML = `
          <div class="p-4 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-center">
            <i class="fa-solid fa-database text-slate-400 text-2xl mb-2"></i>
            <p class="font-semibold text-slate-700 dark:text-slate-300 text-sm mb-1">${t('marketEmpty')}</p>
            <p class="text-xs text-slate-500">${t('marketFreeHelp')}</p>
          </div>
        `;
        return;
      }

      let html = '';

      html += `
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div class="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
            <span class="text-slate-400 block mb-1">${t('marketCount')}</span>
            <span class="text-base font-bold text-slate-800 dark:text-slate-100">${denominator}</span>
          </div>
          <div class="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
            <span class="text-slate-400 block mb-1">${t('marketSources')}</span>
            <span class="text-xs font-semibold text-slate-800 dark:text-slate-100">${(sample.portals || []).map(p => `${escapeHtml(p.portal)} (${p.jobs})`).join(', ') || t('marketSourcesEmpty')}</span>
          </div>
          <div class="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
            <span class="text-slate-400 block mb-1">${t('marketRoles')}</span>
            <span class="text-xs font-semibold text-slate-800 dark:text-slate-100">${(sample.positions || []).map(r => escapeHtml(r)).join(', ') || t('marketAllRoles')}</span>
          </div>
          <div class="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
            <span class="text-slate-400 block mb-1">${t('marketLocations')}</span>
            <span class="text-xs font-semibold text-slate-800 dark:text-slate-100">${(sample.locations || []).map(l => escapeHtml(l)).join(', ') || t('marketAllLocations')}</span>
          </div>
        </div>
      `;

      if (aiPlan) {
        html += `
          <div class="p-4 rounded-xl bg-brand-50 dark:bg-brand-950/40 border border-brand-200 dark:border-brand-800 space-y-2">
            <div class="flex items-center justify-between">
              <h5 class="font-bold text-brand-900 dark:text-brand-200 text-sm flex items-center gap-2">
                <i class="fa-solid fa-wand-magic-sparkles text-brand-600"></i> ${t('marketAIPlan')}
              </h5>
              <span class="text-[11px] text-brand-600 dark:text-brand-400">${aiMethodLabel(ai)}</span>
            </div>
            ${aiPlan.summary ? `<p class="text-xs text-brand-800 dark:text-brand-300 leading-relaxed">${escapeHtml(aiPlan.summary)}</p>` : ''}
            ${Array.isArray(aiPlan.next_steps) && aiPlan.next_steps.length ? `
              <div class="mt-2 space-y-1">
                <span class="text-[11px] font-bold text-slate-700 dark:text-slate-300">${isArabic ? 'خطوات التنفيذ الموصى بها:' : 'Recommended next steps:'}</span>
                <ul class="list-disc list-inside text-xs space-y-1 text-slate-600 dark:text-slate-300">
                  ${aiPlan.next_steps.map(step => `<li>${escapeHtml(step)}</li>`).join('')}
                </ul>
              </div>
            ` : ''}
          </div>
        `;
      }

      const recs = report.recommendations || [];
      if (recs.length > 0) {
        html += `
          <div class="space-y-2">
            <h5 class="font-bold text-slate-800 dark:text-slate-200 text-xs flex items-center gap-1.5">
              <i class="fa-solid fa-triangle-exclamation text-amber-500"></i> ${isArabic ? 'مهارات وشهادات مطلوبة في السوق وغير مثبتة في سيرتك:' : 'Demanded skills/certifications missing in your CV:'}
            </h5>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              ${recs.map(rec => `
                <div class="p-3 rounded-xl bg-white dark:bg-slate-900 border border-amber-200/60 dark:border-amber-800/40 space-y-1.5 shadow-sm">
                  <div class="flex items-center justify-between">
                    <span class="font-bold text-xs text-slate-900 dark:text-slate-100">${escapeHtml(rec.name)}</span>
                    <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${rec.kind === 'certification' ? 'bg-purple-100 text-purple-700 dark:bg-purple-900/50 dark:text-purple-300' : 'bg-amber-100 text-amber-800 dark:bg-amber-900/50 dark:text-amber-300'}">
                      ${rec.kind === 'certification' ? (isArabic ? 'شهادة' : 'Certification') : (isArabic ? 'مهارة' : 'Skill')} · ${rec.percent}%
                    </span>
                  </div>
                  <p class="text-[11px] text-slate-500">${escapeHtml(rec.action)}</p>
                  <div class="flex items-center gap-2 text-[10px] text-slate-400">
                    <span>${rec.jobs} ${t('marketMentioned')}</span>
                    ${rec.required_jobs ? `<span>· ${rec.required_jobs} ${t('marketRequired')}</span>` : ''}
                    ${rec.preferred_jobs ? `<span>· ${rec.preferred_jobs} ${t('marketPreferred')}</span>` : ''}
                  </div>
                  ${window.renderRecommendationSupport ? renderRecommendationSupport(rec.support) : ''}
                  ${window.recommendationDecisionControls ? recommendationDecisionControls(rec.kind, rec.name, rec.name, 'market', sample) : ''}
                </div>
              `).join('')}
            </div>
          </div>
        `;
      }

      const skills = (report.skill_demand || []).slice(0, 16);
      if (skills.length > 0) {
        html += `
          <div class="space-y-2">
            <h5 class="font-bold text-slate-800 dark:text-slate-200 text-xs">${t('marketSkills')} (${t('marketThresholdNote')})</h5>
            <div class="flex flex-wrap gap-2">
              ${skills.map(s => `
                <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-xs border ${s.not_evidenced ? 'bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300' : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'}">
                  <i class="fa-solid ${s.not_evidenced ? 'fa-circle-xmark text-amber-500' : 'fa-circle-check text-emerald-500'} text-[10px]"></i>
                  <span class="font-semibold">${escapeHtml(s.skill)}</span>
                  <span class="text-[10px] opacity-75">${s.percent}%</span>
                </span>
              `).join('')}
            </div>
          </div>
        `;
      }

      const certs = (report.certification_demand || []).slice(0, 10);
      if (certs.length > 0) {
        html += `
          <div class="space-y-2">
            <h5 class="font-bold text-slate-800 dark:text-slate-200 text-xs">${t('marketCertifications')}</h5>
            <div class="flex flex-wrap gap-2">
              ${certs.map(c => `
                <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-xs border ${c.not_evidenced ? 'bg-purple-50 dark:bg-purple-950/40 border-purple-200 dark:border-purple-800 text-purple-800 dark:text-purple-300' : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'}">
                  <i class="fa-solid fa-certificate text-[10px] ${c.not_evidenced ? 'text-purple-500' : 'text-emerald-500'}"></i>
                  <span class="font-semibold">${escapeHtml(c.certification)}</span>
                  <span class="text-[10px] opacity-75">${c.percent}%</span>
                </span>
              `).join('')}
            </div>
          </div>
        `;
      }

      const examples = (report.job_examples || []).slice(0, 4);
      if (examples.length > 0) {
        html += `
          <details class="pt-2 text-xs">
            <summary class="font-bold text-slate-600 dark:text-slate-400 cursor-pointer mb-2">${t('marketEvidence')} (${examples.length})</summary>
            <div class="space-y-2 mt-2">
              ${examples.map(ex => `
                <div class="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                  <div class="flex items-center justify-between mb-1">
                    <a href="${escapeHtml(ex.url)}" target="_blank" rel="noopener noreferrer" class="font-bold text-brand-600 hover:underline">${escapeHtml(ex.title)} — ${escapeHtml(ex.company)}</a>
                    <span class="text-slate-400">${escapeHtml(ex.location)}</span>
                  </div>
                  <p class="text-slate-600 dark:text-slate-400 whitespace-pre-line text-[11px]">${escapeHtml(ex.snippet)}</p>
                </div>
              `).join('')}
            </div>
          </details>
        `;
      }

      content.innerHTML = html;
    }

    async function openNextCVStep() {
      switchTab('profile');
      const target = document.getElementById(selectedCVId ? 'assessCVBtn' : 'cvFileInput');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'center'});
      if (!selectedCVId) return;
      await assessCV({general:true});
      const results = document.getElementById('cvAssessmentBox');
      if (!results.classList.contains('hidden')) results.scrollIntoView({block:'start'});
    }

    async function assessCV({general = false} = {}) {
      if (!selectedCVId || assessmentInFlight || cvContextChanging) return;
      const box = document.getElementById('cvAssessmentBox');
      const content = document.getElementById('cvAssessmentContent');
      const btn = document.getElementById('assessCVBtn');
      const origText = btn.innerHTML;
      assessmentInFlight = true;
      btn.disabled = true;
      btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> <span>جاري التقييم...</span>`;
      const scope = aiWorkflowScope();
      const useJob = !general && document.getElementById('cvUseSelectedJob')?.checked;
      const job = useJob && window.currentEvaluation?.job ? window.currentEvaluation.job : null;
      try {
        const res = await apiFetch('/api/cv/assess', {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify({
            cv_id: selectedCVId,
            job: job
          })
        });
        const data = await res.json();
        if (scope !== aiWorkflowScope()) return;
        if (!res.ok || !data.ok) {
          showToast(data.error || 'تعذر تقييم السيرة', 'error');
          return;
        }
        renderCVAssessment(data.data, data.cv);
        box.classList.remove('hidden');
        if (data.assessment) window.SeertifyOnboarding?.updateCV(data.cv, data.assessment);
      } catch (err) {
        if (scope === aiWorkflowScope()) showToast(t('error') + err.message, 'error');
      } finally {
        assessmentInFlight = false;
        btn.disabled = false;
        btn.innerHTML = origText;
        syncAIActionButtons();
      }
    }

    function renderCVAssessment(ev, cv) {
      const content = document.getElementById('cvAssessmentContent');
      if (!ev) { content.innerHTML = ''; return; }

      const score = ev.score !== null ? ev.score : '—';
      const max = ev.maximum || 100;
      const scorePercent = ev.score !== null ? Math.round((ev.score / max) * 100) : 0;
      const scoreColor = scorePercent >= 80 ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800' : scorePercent >= 60 ? 'text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/40 border-blue-200 dark:border-blue-800' : 'text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800';

      let html = `
        <div class="p-4 rounded-xl border ${scoreColor} flex items-center justify-between flex-wrap gap-3">
          <div>
            <span class="text-xs font-semibold block">${t('assessmentScore')}</span>
            <h3 class="text-2xl font-black">${score} <span class="text-xs font-normal text-slate-500">/ ${max}</span></h3>
            <p class="text-xs text-slate-600 dark:text-slate-300 mt-1">${escapeHtml(ev.summary || '')}</p>
          </div>
          <div class="text-right text-xs text-slate-500">
            <span>${t('cvSource')}: <strong>${escapeHtml(cv?.name || cv?.filename || '')}</strong></span><br>
            <span class="text-[10px]">${t('localAssessmentLabel')}</span>
          </div>
        </div>
      `;

      if (Array.isArray(ev.dimensions) && ev.dimensions.length > 0) {
        html += `
          <div class="space-y-2 mt-3">
            <h5 class="text-xs font-bold text-slate-800 dark:text-slate-200">${t('assessmentDimensions')}</h5>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              ${ev.dimensions.map(d => {
                const badgeColor = d.status === 'good' ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300' : d.status === 'review' ? 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300' : 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400';
                return `
                  <div class="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 space-y-1">
                    <div class="flex items-center justify-between">
                      <span class="font-bold text-slate-800 dark:text-slate-200">${escapeHtml(d.label)}</span>
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${badgeColor}">
                        ${d.score !== null ? `${d.score}/${d.maximum}` : '—'}
                      </span>
                    </div>
                    <p class="text-[11px] text-slate-500 leading-normal">${escapeHtml(d.finding)}</p>
                  </div>
                `;
              }).join('')}
            </div>
          </div>
        `;
      }

      if (Array.isArray(ev.issues) && ev.issues.length > 0) {
        html += `
          <div class="space-y-2 mt-3">
            <h5 class="text-xs font-bold text-slate-800 dark:text-slate-200">${t('assessmentActions')}</h5>
            <div class="space-y-2">
              ${ev.issues.map(iss => `
                <div class="p-3 rounded-xl bg-white dark:bg-slate-900 border border-amber-200/60 dark:border-amber-800/40 text-xs space-y-1">
                  <div class="flex items-center gap-1.5 font-bold text-amber-800 dark:text-amber-300">
                    <i class="fa-solid fa-lightbulb"></i>
                    <span>${escapeHtml(iss.section || '')}: ${escapeHtml(iss.issue || '')}</span>
                  </div>
                  <p class="text-slate-600 dark:text-slate-300 text-[11px]">${escapeHtml(iss.suggestion || '')}</p>
                </div>
              `).join('')}
            </div>
          </div>
        `;
      }

      if (ev.keyword_coverage && ev.keyword_coverage.denominator > 0) {
        const cov = ev.keyword_coverage;
        html += `
          <div class="p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs space-y-2 mt-3">
            <div class="flex items-center justify-between">
              <span class="font-bold text-slate-800 dark:text-slate-200">${t('assessmentTarget')}</span>
              <span class="font-bold text-brand-600">${cov.covered.length} / ${cov.denominator}</span>
            </div>
            ${cov.covered.length ? `
              <div>
                <span class="text-[10px] text-emerald-600 font-semibold block mb-1">${t('coveredKeywords')}:</span>
                <div class="flex flex-wrap gap-1">
                  ${cov.covered.map(k => `<span class="px-2 py-0.5 rounded-lg bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 text-[10px]">${escapeHtml(k)}</span>`).join('')}
                </div>
              </div>
            ` : ''}
            ${cov.missing.length ? `
              <div>
                <span class="text-[10px] text-amber-600 font-semibold block mb-1">${t('missingKeywords')}:</span>
                <div class="flex flex-wrap gap-1">
                  ${cov.missing.map(k => `<span class="px-2 py-0.5 rounded-lg bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 text-[10px]">${escapeHtml(k)}</span>`).join('')}
                </div>
              </div>
            ` : ''}
          </div>
        `;
      }

      if (Array.isArray(ev.cautions) && ev.cautions.length > 0) {
        html += `
          <details class="mt-3 text-xs">
            <summary class="text-slate-400 cursor-pointer font-semibold">${t('assessmentLimits')}</summary>
            <ul class="list-disc list-inside mt-2 space-y-1 text-[11px] text-slate-500">
              ${ev.cautions.map(c => `<li>${escapeHtml(c)}</li>`).join('')}
            </ul>
          </details>
        `;
      }

      content.innerHTML = html;
    }

    function searchWithKeyword(keyword) {
      switchTab('search');
      document.getElementById('searchQuery').value = keyword;
      updateRolePreview();
      performSearch(true);
    }

    function applyCVSearchKeywords() {
      if (userCvData && userCvData.parsed && userCvData.parsed.suggested_queries && userCvData.parsed.suggested_queries.length > 0) {
        searchWithKeyword(userCvData.parsed.suggested_queries.slice(0, 4).join(', '));
      } else {
        switchTab('search');
        performSearch();
      }
    }


// ─────────────────────────────────────────────────────────────────────────
    // Career Intelligence Hub Frontend Handlers (CI-303, CI-304, CI-305, CI-401)
    // ─────────────────────────────────────────────────────────────────────────

    let careerHubData = null;
    let careerHubDataScope = null;
    let advisorSessionId = null;

    let careerHubLoadId = 0;
    async function loadCareerHub() {
      const loadId = ++careerHubLoadId;
      const scope = aiWorkflowScope();
      const status = document.getElementById('careerLoadStatus');
      if (status) status.textContent = 'جارٍ تحديث التحليل من معلوماتك المحفوظة…';
      try {
        const res = await apiFetch("/api/career/hub", { headers: getAuthHeaders() });
        const data = await res.json();
        if (loadId !== careerHubLoadId || scope !== aiWorkflowScope()) return;
        if (data && data.success) {
          careerHubData = data;
          careerHubDataScope = scope;
          renderCareerHub(data);
          if (status) status.textContent = "تم تحديث التحليل. اختر خطوة من خطة التطوير.";
        } else {
          if (status) status.textContent = "تعذر تحميل التحليل. اضغط تحديث التحليل للمحاولة مجدداً.";
          showToast("تعذر تحميل بيانات مسارك المهني", "error");
        }
      } catch (err) {
        if (loadId !== careerHubLoadId || scope !== aiWorkflowScope()) return;
        if (status) status.textContent = "تعذر التحديث. تحقق من الاتصال ثم حاول مجدداً.";
        showToast("خطأ في الاتصال بالمسار المهني: " + err.message, "error");
      }
    }

    function refreshCareerHub() {
      loadCareerHub();
      showToast("جاري تحديث تحليل المسار المهني...", "info");
    }

    function careerFitLabel(value) {
      const labels = {
        ready_now: ['جاهز للتقديم', 'Ready to apply'], near_ready: ['قريب من الجاهزية', 'Near ready'],
        gap_bridging_required: ['يحتاج تطويراً أو استيفاء متطلبات', 'Development or requirements needed'],
        'Direct Match': ['توافق مباشر', 'Direct match'], 'Near-Ready': ['قريب من الجاهزية', 'Near ready'],
        'Upskill Required': ['يحتاج تطوير مهارات', 'Upskilling needed'], 'Significant Pivot': ['انتقال يحتاج تأهيلاً', 'Significant transition']
      };
      return labels[value]?.[isArabic ? 0 : 1] || value;
    }

    function renderCareerHub(data) {
      if (!data) return;
      const readiness = data.readiness || {};
      const score = readiness.readiness_score !== undefined ? readiness.readiness_score : 0;
      const fitBand = readiness.fit_band || "--";
      const role = data.target_role || "--";

      const scoreEl = document.getElementById("careerReadinessScore");
      if (scoreEl) scoreEl.textContent = score;
      const fitEl = document.getElementById("careerFitBand");
      if (fitEl) fitEl.textContent = careerFitLabel(fitBand);
      const source = data.gaps?.data_source || readiness.gap_analysis?.data_source;
      const summary = document.getElementById('careerProfileSummary');
      if (summary) summary.textContent = source === 'live_market_corpus'
        ? `مبني على عينة من ${data.gaps?.sample_size ?? readiness.gap_analysis?.sample_size ?? 0} إعلاناً محفوظاً ومتطلبات التخصص. الدرجة من ١٠٠ وليست احتمال قبول.`
        : source === 'taxonomy_role_family_catalog'
          ? 'تقدير مرجعي من متطلبات التخصص؛ لا توجد عينة إعلانات كافية لهذا الدور. الدرجة ليست احتمال قبول.'
          : 'تقدير من المعلومات المسجلة؛ مصدر عينة الإعلانات غير متاح. الدرجة ليست احتمال قبول.';
      const roleEl = document.getElementById("careerRoleBadge");
      if (roleEl) roleEl.textContent = role;
      const judgEl = document.getElementById("careerReadinessJudgment");
      if (judgEl) judgEl.textContent = readiness.readiness_judgment_ar || readiness.readiness_judgment || "جاهزية المسار المهني";

      // Saturation alert
      const sat = data.saturation || {};
      const satBox = document.getElementById("careerSaturationAlert");
      if (satBox) {
        if (sat.is_saturated) {
          satBox.classList.remove("hidden");
          const txt = (sat.diagnostics && sat.diagnostics[0] && sat.diagnostics[0].message_ar) || "لديك تشبع في الشهادات النظرية مقابل غياب المشاريع التطبيقية.";
          const alertTextEl = document.getElementById("saturationAlertText");
          if (alertTextEl) alertTextEl.textContent = txt;
        } else {
          satBox.classList.add("hidden");
        }
      }

      // Outcome diagnostics alert
      const trackerDiag = data.tracker_diagnostics || {};
      const outBox = document.getElementById("careerOutcomeAlert");
      if (outBox) {
        if (trackerDiag.has_data && trackerDiag.diagnostics && trackerDiag.diagnostics.length > 0) {
          outBox.classList.remove("hidden");
          const diag = trackerDiag.diagnostics[0];
          const outTextEl = document.getElementById("careerOutcomeText");
          if (outTextEl) outTextEl.textContent = diag.observation_ar + " " + (diag.recommended_fix_ar || "");
        } else {
          outBox.classList.add("hidden");
        }
      }

      // Pathways
      const pwGrid = document.getElementById("careerPathwaysGrid");
      if (pwGrid) {
        pwGrid.innerHTML = "";
        const pathways = data.pathways || {};
        const pwList = [
          { key: "current_fit", title_ar: "استمر في تخصصك", icon: "fa-bullseye", color: "border-emerald-200 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20" },
          { key: "adjacent_pivot", title_ar: "انتقل إلى تخصص قريب", icon: "fa-shuffle", color: "border-blue-200 dark:border-blue-800 bg-blue-50/40 dark:bg-blue-950/20" },
          { key: "vertical_progression", title_ar: "تقدّم إلى مسؤولية أعلى", icon: "fa-arrow-trend-up", color: "border-purple-200 dark:border-purple-800 bg-purple-50/40 dark:bg-purple-950/20" },
          { key: "bridge_role", title_ar: "وظيفة تمهّد لانتقالك", icon: "fa-bridge", color: "border-amber-200 dark:border-amber-800 bg-amber-50/40 dark:bg-amber-950/20" },
        ];

        pwList.forEach(pDef => {
          const pData = pathways[pDef.key] || {};
          const pCard = document.createElement("div");
          pCard.className = `p-4 rounded-xl border ${pDef.color} flex flex-col justify-between space-y-2`;
          const scoreVal = pData.readiness_score !== undefined ? pData.readiness_score : "--";
          const roleTarget = pData.target_role || "--";
          const timeToReadiness = pData.time_to_readiness_ar || "--";
          const activeJobs = pData.active_jobs_count !== undefined ? pData.active_jobs_count : "--";
          const topGaps = Array.isArray(pData.top_3_gaps) ? pData.top_3_gaps : [];
          const gapsHtml = topGaps.length > 0
            ? `<div class="pathway-gaps flex flex-wrap gap-1 mt-1.5">${topGaps.map(g => `<span class="px-1.5 py-0.5 rounded bg-white/70 dark:bg-slate-800 text-[10px] text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700">${escapeHtml(g)}</span>`).join("")}</div>`
            : "";
          pCard.innerHTML = `
            <div>
              <div class="flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-300">
                <span class="flex items-center gap-1.5"><i class="fa-solid ${pDef.icon}"></i> ${pDef.title_ar}</span>
                <span class="px-2 py-0.5 rounded-full bg-white dark:bg-slate-800 text-[10px] font-bold shadow-sm">${scoreVal}/100</span>
              </div>
              <div class="font-bold text-sm text-slate-900 dark:text-white mt-1.5">${escapeHtml(roleTarget)}</div>
              <div class="flex items-center gap-3 text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                <span><i class="fa-regular fa-clock ml-1"></i>${escapeHtml(timeToReadiness)} (تقديري)</span>
                <span><i class="fa-solid fa-briefcase ml-1"></i>حجم الفرص (تقديري): ${escapeHtml(activeJobs)}</span>
              </div>
              <p class="text-[11px] text-slate-500 mt-1">${escapeHtml(pData.strategic_rationale_ar || pData.description_ar || "")}</p>
              ${gapsHtml}
            </div>
            <button data-simulate-role class="w-full mt-2 py-1.5 px-3 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-xs font-bold border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200">
              محاكاة الجاهزية
            </button>
          `;
          pCard.querySelector("[data-simulate-role]").onclick = () => simulateRoleDirect(roleTarget);
          pwGrid.appendChild(pCard);
        });
      }

      // Roadmap Milestones
      renderRoadmapMilestones(data.roadmap);

      // Gaps, Recommendations, and Drafts (CI-201, CI-202, CI-404, REM-208)
      renderCareerGaps(data.gaps, data.target_role);
      renderCareerRecommendations(data.recommendations);
      renderCareerDrafts(data.drafts || []);
    }

    function renderRoadmapMilestones(roadmap) {
      const container = document.getElementById("roadmapMilestonesList");
      if (!container) return;
      container.innerHTML = "";
      if (!roadmap || !roadmap.milestones || roadmap.milestones.length === 0) {
        container.innerHTML = '<p class="text-xs text-slate-400 text-center py-4">لا توجد خارطة طريق نشطة بعد.</p>';
        return;
      }
      roadmap.milestones.forEach(m => {
        const isDone = m.status === "completed";
        const mEl = document.createElement("div");
        mEl.className = `p-3 rounded-xl border text-xs flex items-center justify-between gap-3 ${isDone ? "bg-emerald-50/50 dark:bg-emerald-950/20 border-emerald-300 dark:border-emerald-800" : "bg-slate-50 dark:bg-slate-900/60 border-slate-200 dark:border-slate-700"}`;
        const horizonBadge = m.horizon === 1 ? "14 يوماً" : (m.horizon === 2 ? "45 يوماً" : "90 يوماً");
        mEl.innerHTML = `
          <div class="flex-1">
            <div class="flex items-center gap-2">
              <span class="px-2 py-0.5 rounded text-[10px] font-bold ${m.horizon === 1 ? "bg-blue-100 text-blue-800" : (m.horizon === 2 ? "bg-purple-100 text-purple-800" : "bg-amber-100 text-amber-800")}">${horizonBadge}</span>
              <span class="font-bold text-slate-900 dark:text-white ${isDone ? "line-through text-slate-400" : ""}">${escapeHtml(m.title_ar || m.title_en || "")}</span>
            </div>
            <p class="text-[11px] text-slate-500 mt-1">${escapeHtml(m.description_ar || m.description_en || "")}</p>
          </div>
          <button onclick="toggleMilestoneStatus('${m.id}', '${m.status}')" class="px-3 py-1.5 rounded-lg text-xs font-bold ${isDone ? "bg-emerald-600 text-white" : "bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-300"}">
            ${isDone ? '<i class="fa-solid fa-check"></i> منجز' : 'إكمال'}
          </button>
        `;
        container.appendChild(mEl);
      });
    }

    async function toggleMilestoneStatus(milestoneId, currentStatus) {
      const newStatus = currentStatus === "completed" ? "todo" : "completed";
      try {
        const res = await apiFetch(`/api/career/roadmap/milestones/${milestoneId}/status`, {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({ status: newStatus }),
        });
        const result = await res.json();
        if (result && result.success) {
          showToast(newStatus === "completed" ? "تم تحديث الإنجاز!" : "تم التحديث");
          await loadCareerHub();
        }
      } catch (err) {
        showToast("فشل تحديث المعلم", "error");
      }
    }

    async function generateFreshRoadmap() {
      showToast("جاري توليد خارطة طريق جديدة...", "info");
      try {
        const res = await apiFetch("/api/career/roadmap/generate", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({}),
        });
        const result = await res.json();
        if (result && result.success) {
          showToast("تم إنشاء خارطة الطريق بنجاح!", "success");
          await loadCareerHub();
        } else {
          showToast("تعذر توليد خارطة الطريق", "error");
        }
      } catch (err) {
        showToast("خطأ أثناء توليد الخارطة: " + err.message, "error");
      }
    }

    function renderCareerGaps(gaps, targetRole) {
      const badgesBox = document.getElementById("careerGapCountBadges");
      if (badgesBox) {
        badgesBox.innerHTML = "";
        const catDefs = [
          { key: "G1", label: "نقاط قوة موثقة", color: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300" },
          { key: "G2", label: "مهارات تحتاج دليلاً", color: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300" },
          { key: "G3", label: "إنجازات تحتاج توضيح أثرها", color: "bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300" },
          { key: "G4", label: "خبرات قابلة للنقل", color: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300" },
          { key: "G5", label: "مهارات تحتاج تعلّماً", color: "bg-purple-100 text-purple-800 dark:bg-purple-950 dark:text-purple-300" },
          { key: "G6", label: "مؤهلات وتراخيص", color: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300" },
          { key: "G7", label: "خبرة تحتاج تعميقاً", color: "bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-200" },
        ];
        const counts = (gaps && (gaps.category_counts || gaps.breakdown_by_category)) || {};
        catDefs.forEach(c => {
          const count = counts[c.key] || 0;
          const badge = document.createElement("span");
          badge.className = `px-2 py-0.5 rounded-full font-bold ${c.color} text-[11px]`;
          badge.textContent = `${c.label} (${count})`;
          badgesBox.appendChild(badge);
        });
      }

      const listBox = document.getElementById("careerGapList");
      if (listBox) {
        listBox.innerHTML = "";
        const topGaps = (gaps && gaps.top_priority_gaps) || (gaps && gaps.top_priorities) || (gaps && gaps.gaps) || [];
        if (topGaps.length === 0) {
          listBox.innerHTML = '<p class="text-xs text-slate-400 col-span-full text-center py-4">رائع! لا توجد فجوات معروضة حالياً. تحقق من اكتمال سيرتك ومصدر التحليل.</p>';
          return;
        }
        topGaps.forEach(g => {
          const card = document.createElement("div");
          card.className = "p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40 flex flex-col justify-between space-y-2 text-xs";
          const catName = g.category_name_ar || g.category_name_en || g.category;
          const isReq = g.modality ? (g.modality === "required" || g.modality === "hard_gate") : (g.required !== false);
          const canElicit = ["G2", "G3", "G4"].includes(g.category);

          let actionBtnHtml = "";
          if (canElicit) {
            actionBtnHtml = `
              <button onclick="openElicitationModal('${escapeHtml(g.name || "").replace(/'/g, "\\x27")}', '${escapeHtml(targetRole || "").replace(/'/g, "\\x27")}', '${escapeHtml(g.category || "")}')" class="w-full mt-2 py-1.5 px-3 rounded-lg text-xs font-bold bg-brand-50 hover:bg-brand-100 dark:bg-brand-950/40 dark:hover:bg-brand-900/40 text-brand-700 dark:text-brand-300 border border-brand-200 dark:border-brand-800 flex items-center justify-center gap-1.5 transition">
                <i class="fa-solid fa-microphone-lines"></i>
                <span>وثّق إنجازاً من خبرتك</span>
              </button>
            `;
          } else if (g.category === "G6") {
            actionBtnHtml = `
              <div class="mt-2 p-1.5 rounded bg-rose-50 dark:bg-rose-950/30 text-rose-700 dark:text-rose-300 text-[11px] font-semibold text-center border border-rose-200 dark:border-rose-800">
                <i class="fa-solid fa-stamp mr-1"></i> ${g.is_license_gate ? 'يتطلب التحقق من الترخيص الرسمي للممارسة' : 'مؤهل أو شهادة مطلوبة للدور؛ راجع شروط الجهة'}
              </div>
            `;
          } else {
            actionBtnHtml = `
              <div class="mt-2 text-[10px] text-slate-500 text-center font-medium">
                ${escapeHtml(g.action_ar || "توصية سد الفجوة مدرجة في خارطة الطريق")}
              </div>
            `;
          }

          card.innerHTML = `
            <div>
              <div class="flex items-center justify-between gap-1 mb-1.5">
                <span class="px-2 py-0.5 rounded text-[10px] font-bold ${g.category === 'G1' ? 'bg-emerald-100 text-emerald-800' : (g.category === 'G6' ? 'bg-rose-100 text-rose-800' : 'bg-brand-100 text-brand-800 dark:bg-brand-950 dark:text-brand-300')}">${escapeHtml(g.category)}: ${escapeHtml(catName)}</span>
                <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${isReq ? 'bg-red-50 text-red-600 dark:bg-red-950 dark:text-red-400' : 'bg-slate-100 text-slate-500'}">${isReq ? 'مطلوب للدور' : 'مفضل'}</span>
              </div>
              <div class="font-bold text-slate-900 dark:text-white text-sm">${escapeHtml(g.name || "")}</div>
              <p class="text-[11px] text-slate-600 dark:text-slate-400 mt-1">${escapeHtml(g.action_ar || g.action_en || "")}</p>
            </div>
            ${actionBtnHtml}
          `;
          listBox.appendChild(card);
        });
      }
    }

    function renderCareerRecommendations(recs) {
      const certBox = document.getElementById("careerCertRecommendationsList");
      if (certBox) {
        certBox.innerHTML = "";
        const certs = (recs && recs.certifications) || [];
        if (certs.length === 0) {
          certBox.innerHTML = '<p class="text-xs text-slate-400 text-center py-4">لا توجد توصيات شهادات إضافية لهذا المسار.</p>';
        } else {
          certs.forEach(c => {
            const isEligible = (c.candidate_eligible !== undefined) ? Boolean(c.candidate_eligible) : (c.is_eligible !== false);
            const certTitle = c.title_ar || c.title_en || c.certification || c.title || c.canonical_name || "";
            const prepWeeks = c.prep_weeks_estimate || c.duration_weeks || 4;
            const reason = c.rationale_ar || c.ineligibility_reason_ar || c.ineligibility_reason_en || "";
            const item = document.createElement("div");
            item.className = "p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40 text-xs space-y-1.5";
            item.innerHTML = `
              <div class="flex items-center justify-between">
                <span class="font-bold text-slate-900 dark:text-white">${escapeHtml(certTitle)}</span>
                ${isEligible ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">مؤهل للتقديم</span>' : `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300" title="${escapeHtml(reason)}">غير مؤهل حالياً</span>`}
              </div>
              <div class="text-[11px] text-slate-500 flex flex-wrap gap-2">
                ${c.is_license_gate ? '<span class="font-bold text-rose-600"><i class="fa-solid fa-stamp mr-1"></i>بوابة ترخيص</span>' : ''}
                ${c.market_demand_percent !== undefined ? `<span><i class="fa-solid fa-chart-line mr-1"></i>طلب السوق: ${c.market_demand_percent}%</span>` : ''}
                <span><i class="fa-regular fa-clock mr-1"></i>${prepWeeks} أسابيع</span>
                ${c.decision ? `<span class="font-bold text-brand-600">${escapeHtml(c.decision)}</span>` : ''}
              </div>
              ${reason ? `<p class="text-[10px] ${isEligible ? 'text-slate-600 dark:text-slate-400' : 'text-amber-700 dark:text-amber-400'} font-semibold">${escapeHtml(reason)}</p>` : ''}
            `;
            certBox.appendChild(item);
          });
        }
      }

      const projBox = document.getElementById("careerProjectRecommendationsList");
      if (projBox) {
        projBox.innerHTML = "";
        const projects = (recs && (recs.proof_projects || recs.portfolio_projects)) || [];
        if (projects.length === 0) {
          projBox.innerHTML = '<p class="text-xs text-slate-400 text-center py-4">لا توجد مشاريع إضافية مقترحة حالياً.</p>';
        } else {
          projects.forEach(p => {
            const item = document.createElement("div");
            item.className = "p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40 text-xs space-y-1.5";
            const projName = p.project_name_ar || p.project_name_en || p.title_ar || p.title_en || p.title || "";
            const hours = p.estimated_hours || p.time_commitment_hours || 12;
            const rawTech = p.recommended_tech_stack || p.skills_practiced || p.closes_gaps || [];
            const skillsHtml = (Array.isArray(rawTech) ? rawTech : [rawTech]).map(s => `<span class="px-1.5 py-0.5 rounded bg-brand-50 dark:bg-brand-950 text-brand-700 dark:text-brand-300 text-[10px]">${escapeHtml(String(s))}</span>`).join(" ");
            const deliverable = p.deliverable || p.deliverable_ar || p.deliverable_en || p.rationale_ar || "";
            item.innerHTML = `
              <div class="flex items-center justify-between">
                <span class="font-bold text-slate-900 dark:text-white">${escapeHtml(projName)}</span>
                <span class="text-[10px] text-slate-500 font-bold">${hours} ساعة</span>
              </div>
              ${deliverable ? `<p class="text-[11px] text-slate-600 dark:text-slate-400">${escapeHtml(deliverable)}</p>` : ''}
              ${skillsHtml ? `<div class="flex flex-wrap gap-1 pt-1">${skillsHtml}</div>` : ''}
            `;
            projBox.appendChild(item);
          });
        }
      }
    }

    function renderCareerDrafts(drafts) {
      const box = document.getElementById("careerDraftsList");
      if (!box) return;
      box.innerHTML = "";
      if (!drafts || drafts.length === 0) {
        box.innerHTML = '<p class="text-xs text-slate-400 col-span-full text-center py-4">لا توجد مسودات موجهة حالياً. اضغط على \'مسودة سيرة جديدة\' لإنشاء سيرة مخصصة ومفحوصة بالأدلة.</p>';
        return;
      }
      drafts.forEach(d => {
        const item = document.createElement("div");
        item.className = "p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40 flex flex-col justify-between space-y-2 text-xs";
        item.innerHTML = `
          <div>
            <div class="flex items-center justify-between text-[10px] text-slate-400 mb-1">
              <span class="font-mono">${escapeHtml(d.id || "")}</span>
              <span>${d.created_at ? escapeHtml(new Date(d.created_at).toLocaleDateString()) : ""}</span>
            </div>
            <div class="font-bold text-slate-900 dark:text-white text-sm">${escapeHtml(d.target_role || "مسودة عامة")}</div>
            <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300 mt-1 inline-block">${escapeHtml(d.target_pathway || "current_fit")}</span>
          </div>
          <button onclick="viewDraftDiff('${d.id}')" class="w-full mt-2 py-1.5 px-3 rounded-lg text-xs font-bold bg-slate-100 hover:bg-slate-200 dark:bg-slate-700 dark:hover:bg-slate-600 text-slate-800 dark:text-slate-200 flex items-center justify-center gap-1.5 border border-slate-200 dark:border-slate-600 transition">
            <i class="fa-solid fa-code-compare text-brand-600"></i>
            <span>راجع التعديلات ومصادرها</span>
          </button>
        `;
        box.appendChild(item);
      });
    }

    function openElicitationModal(skillName, roleTitle, gapCategory) {
      document.getElementById("elicitSkillName").value = skillName || "";
      document.getElementById("elicitRoleTitle").value = roleTitle || "";
      document.getElementById("elicitGapCategory").value = gapCategory || "";
      document.getElementById("elicitDisplaySkill").textContent = skillName || "";
      document.getElementById("elicitAnswerInput").value = "";

      let promptText = "";
      if (gapCategory === "G2") {
        promptText = `ذكرت مهارة "${skillName}" في قسم المهارات، ولكنها تفتقر لسياق وظيفي أو مشروع يثبتها. أين مارستها وما النتائج الملموسة التي حققتها؟`;
      } else if (gapCategory === "G3") {
        promptText = `الصياغة الحالية لمهارة "${skillName}" في سيرتك تفتقر لأفعال إنجاز قوية أو نتائج رقمية محددة. كيف تصف أثرك بالأرقام (STAR)؟`;
      } else if (gapCategory === "G4") {
        promptText = `مهارة "${skillName}" لم يتم ممارستها مؤخراً في سيرتك (أكثر من سنتين). هل استخدمتها في مبادرات أو مشاريع حديثة؟`;
      } else {
        promptText = `صف موقفاً عملياً وظفت فيه مهارة "${skillName}" لدعم دورك المستهدف (${roleTitle || "المهني"}) مع ذكر الموقف والمهمة والإجراء والنتيجة بالأرقام.`;
      }
      document.getElementById("elicitPromptText").textContent = promptText;
      showDialog("careerElicitationModal", "elicitAnswerInput");
    }

    async function submitElicitationAnswer(e) {
      if (e) e.preventDefault();
      const skillName = document.getElementById("elicitSkillName").value;
      const roleTitle = document.getElementById("elicitRoleTitle").value;
      const question = document.getElementById("elicitPromptText").textContent;
      const answer = document.getElementById("elicitAnswerInput").value.trim();

      if (!answer) {
        showToast("يرجى كتابة إجابة توضح خبرتك الميدانية", "error");
        return;
      }

      const submitBtn = document.getElementById("elicitSubmitBtn");
      if (submitBtn) submitBtn.disabled = true;

      try {
        const res = await apiFetch("/api/cv/elicit-answer", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({
            skill: skillName,
            skill_name: skillName,
            question: question,
            user_answer: answer,
            answer: answer,
            target_role: roleTitle
          })
        });
        const data = await res.json();
        if (data && data.success) {
          showToast("تم توثيق الدليل وإضافته إلى ملفك ورسمك البياني بنجاح!", "success");
          hideDialog("careerElicitationModal");
          await loadCareerHub();
        } else {
          showToast("تعذر حفظ الدليل: " + (data.error || "خطأ غير معروف"), "error");
        }
      } catch (err) {
        showToast("خطأ في الاتصال: " + err.message, "error");
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    }

    async function viewDraftDiff(draftId) {
      try {
        const res = await apiFetch(`/api/cv/drafts/${encodeURIComponent(draftId)}/diff`, {
          headers: getAuthHeaders()
        });
        const data = await res.json();
        if (!data || !data.success) {
          showToast("تعذر جلب تفاصيل مقارنة المسودة", "error");
          return;
        }

        const sub = document.getElementById("cvDraftDiffSubtitle");
        if (sub) {
          sub.textContent = `المسودة: ${draftId} • الدور: ${data.target_role || "--"} • المسار: ${data.target_pathway || "--"}`;
        }

        const box = document.getElementById("cvDraftDiffContent");
        if (box) {
          box.innerHTML = "";
          const diffLines = data.entries || data.diff || [];
          if (diffLines.length === 0) {
            box.innerHTML = '<p class="text-xs text-slate-400 text-center py-4">لا توجد فروقات بين المسودة والسيرة الأساسية.</p>';
          } else {
            diffLines.forEach(item => {
              const row = document.createElement("div");
              const status = item.status || item.type || "unchanged";
              const text = item.line || item.text || "";
              const entail = item.entailment_status || (item.entailment && item.entailment.status) || "SUPPORTED";
              const isAdd = (status === "added" || status === "addition");
              const isDel = (status === "removed" || status === "deletion");

              if (isAdd) {
                row.className = "flex items-start justify-between gap-2 p-1.5 rounded bg-emerald-50 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200 border-l-4 border-emerald-500";
                let badgeHtml = "";
                if (entail === "SUPPORTED") {
                  badgeHtml = '<span class="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-200 text-emerald-900 dark:bg-emerald-900 dark:text-emerald-200">مسند بالأدلة (SUPPORTED)</span>';
                } else if (entail === "UNVERIFIED_CLAIM") {
                  badgeHtml = '<span class="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-200 text-amber-900 dark:bg-amber-900 dark:text-amber-200">ادعاء غير موثق (UNVERIFIED)</span>';
                } else if (entail === "HALLUCINATED_METRIC") {
                  badgeHtml = '<span class="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-red-200 text-red-900 dark:bg-red-900 dark:text-red-200">مقياس غير موجود بالأدلة (HALLUCINATED)</span>';
                }
                row.innerHTML = `
                  <div class="flex-1 break-words"><span class="font-bold text-emerald-600 mr-1">+</span>${escapeHtml(text)}</div>
                  ${badgeHtml}
                `;
              } else if (isDel) {
                row.className = "flex items-start gap-2 p-1.5 rounded bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 line-through border-l-4 border-red-400";
                row.innerHTML = `<div class="flex-1 break-words"><span class="font-bold mr-1">-</span>${escapeHtml(text)}</div>`;
              } else {
                row.className = "p-1 text-slate-600 dark:text-slate-400 pl-4";
                row.innerHTML = `<div class="flex-1 break-words">${escapeHtml(text)}</div>`;
              }
              box.appendChild(row);
            });
          }
        }

        showDialog("cvDraftDiffModal");
      } catch (err) {
        showToast("خطأ أثناء عرض المقارنة: " + err.message, "error");
      }
    }

    async function createNewPathDraft() {
      const targetRole = (careerHubData && careerHubData.target_role) || "Software Engineer";
      try {
        const res = await apiFetch("/api/cv/drafts", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({
            target_role: targetRole,
            target_pathway: "current_fit"
          })
        });
        const data = await res.json();
        if (data && (data.ok || data.success || data.draft)) {
          showToast("تم إنشاء مسودة سيرة موجهة بنجاح!", "success");
          await loadCareerHub();
          const draftId = (data.draft && data.draft.id) || (data.id);
          if (draftId) {
            viewDraftDiff(draftId);
          }
        } else {
          showToast("تعذر إنشاء المسودة: " + (data.error || "خطأ غير معروف"), "error");
        }
      } catch (err) {
        showToast("خطأ في إنشاء المسودة: " + err.message, "error");
      }
    }

    async function simulateRoleDirect(roleTarget) {
      const inp = document.getElementById("simRoleInput");
      if (inp) inp.value = roleTarget;
      await runRoleSimulation();
    }

    async function runRoleSimulation() {
      const inp = document.getElementById("simRoleInput");
      const targetRole = inp ? inp.value.trim() : "";
      if (!targetRole) {
        showToast("يرجى كتابة المسمى المستهدف", "info");
        return;
      }
      const box = document.getElementById("simResultBox");
      if (box) {
        box.classList.remove("hidden");
        box.innerHTML = '<p class="text-slate-400 text-center py-2">جاري المحاكاة الفورية...</p>';
      }
      try {
        const res = await apiFetch("/api/career/simulate-role", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({ target_role: targetRole }),
        });
        const data = await res.json();
        if (data && data.success) {
          const sim = data.simulation || {};
          const steps = sim.fastest_3_steps || sim.fastest_steps || [];
          const stepsHtml = steps.map(s => `
            <li class="flex items-start gap-1.5 text-xs text-slate-700 dark:text-slate-300">
              <i class="fa-solid fa-arrow-right text-brand-600 mt-1"></i>
              <span>${escapeHtml(s.title_ar || s.action_ar || s.title_en || s.action_en || "")} ${s.impact ? `<span class="text-emerald-600 font-bold text-[10px]">(${escapeHtml(s.impact)})</span>` : ''}</span>
            </li>
          `).join("");
          const isGateBlocked = (sim.mandatory_gate_passed === false) || Boolean(sim.statutory_blocked) || (sim.gates_passed === false);
          box.innerHTML = `
            <div class="flex items-center justify-between">
              <span class="font-bold text-slate-900 dark:text-white">${escapeHtml(data.target_role || targetRole)}</span>
              <span class="px-2 py-0.5 rounded text-xs font-bold ${sim.fit_band === "Direct Match" ? "bg-emerald-100 text-emerald-800" : "bg-blue-100 text-blue-800"}">${escapeHtml(careerFitLabel(sim.fit_band || ""))} (${escapeHtml(sim.readiness_score ?? "--")}/100)</span>
            </div>
            <p class="text-xs text-slate-600 dark:text-slate-400 mt-1">${escapeHtml(sim.judgment_ar || sim.judgment || sim.readiness_judgment_ar || "")}</p>
            ${isGateBlocked ? '<div class="p-2 rounded bg-red-100 text-red-800 dark:bg-red-950/60 dark:text-red-300 text-[11px] font-bold flex items-center gap-1.5"><i class="fa-solid fa-ban"></i> حاجز تنظيمي: تنقصك تراخيص أو متطلبات نظامية إلزامية لممارسة هذه المهنة</div>' : ''}
            <div class="mt-2 pt-2 border-t border-slate-200 dark:border-slate-700">
              <div class="text-[11px] font-bold text-slate-500 mb-1">أسرع 3 خطوات للجاهزية:</div>
              <ul class="space-y-1">${stepsHtml || '<li class="text-xs text-slate-400">لا توجد خطوات إضافية مطلوبة</li>'}</ul>
            </div>
          `;
        } else {
          box.innerHTML = '<p class="text-red-500 text-xs">تعذر إجراء المحاكاة.</p>';
        }
      } catch (err) {
        if (box) box.innerHTML = `<p class="text-red-500 text-xs">خطأ: ${escapeHtml(err.message)}</p>`;
      }
    }

    async function reframeExperience() {
      const box = document.getElementById("reframerResultBox");
      if (box) box.innerHTML = '<p class="text-slate-400 text-center py-4">جاري تحليل الخبرات وإعادة التأطير...</p>';
      try {
        const res = await apiFetch("/api/career/reframe-experience", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({}),
        });
        const data = await res.json();
        if (data && data.success && data.reframed && data.reframed.reframed_evidence) {
          const list = data.reframed.reframed_evidence;
          if (list.length === 0) {
            box.innerHTML = '<p class="text-slate-400 text-center py-4">لا توجد خبرات مسجلة لإعادة تأطيرها.</p>';
            return;
          }
          box.innerHTML = list.map(item => `
            <div class="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40">
              <div class="flex items-center justify-between font-bold text-xs text-brand-600 dark:text-brand-400 mb-1">
                <span>${escapeHtml(item.canonical_competency || "")}</span>
                <span class="text-[10px] text-slate-400 font-mono">${escapeHtml(item.source_evidence_id || "")}</span>
              </div>
              <p class="text-xs text-slate-800 dark:text-slate-200">${escapeHtml(item.reframed_bullet_ar || item.reframed_bullet_en || "")}</p>
              ${item.original_excerpt ? `<p class="text-[10px] text-slate-400 mt-1 italic border-r-2 border-slate-300 pr-2">الأصل: ${escapeHtml(item.original_excerpt)}</p>` : ""}
            </div>
          `).join("");
        } else {
          box.innerHTML = '<p class="text-slate-400 text-center py-4">تعذر إعادة تأطير الخبرات.</p>';
        }
      } catch (err) {
        if (box) box.innerHTML = `<p class="text-red-500 text-xs">خطأ: ${escapeHtml(err.message)}</p>`;
      }
    }

    let advisorSending = false;
    async function sendAdvisorMessage() {
      if (advisorSending) return;
      const inp = document.getElementById("advisorInput");
      const text = inp ? inp.value.trim() : "";
      if (!text) return;
      inp.value = "";

      const log = document.getElementById("advisorChatLog");
      const userMsg = document.createElement("div");
      userMsg.className = "p-3 bg-brand-600 text-white rounded-xl text-xs max-w-[85%] self-end mr-auto text-left";
      userMsg.textContent = text;
      log.appendChild(userMsg);
      log.scrollTop = log.scrollHeight;

      const loadingMsg = document.createElement("div");
      loadingMsg.className = "p-3 bg-slate-100 dark:bg-slate-700 text-slate-500 rounded-xl text-xs max-w-[85%] animate-pulse";
      loadingMsg.textContent = "المستشار يفكر...";
      log.appendChild(loadingMsg);
      log.scrollTop = log.scrollHeight;

      advisorSending = true;
      try {
        const res = await apiFetch("/api/career/advisor/chat", {
          method: "POST",
          headers: getAuthHeaders(),
          body: JSON.stringify({
            message: text,
            session_id: advisorSessionId,
            language: isArabic ? "ar" : "en",
            target_role: (careerHubData && careerHubData.target_role) || ""
          }),
        });
        const data = await res.json();
        loadingMsg.remove();
        if (data && data.success) {
          if (data.session_id) {
            advisorSessionId = data.session_id;
          }
          const statusBadge = document.getElementById('advisorStatusBadge');
          if (statusBadge) statusBadge.textContent = data.is_ai === true ? 'رد ذكي' : 'إرشاد محلي';
          const botMsg = document.createElement("div");
          botMsg.className = "p-3 bg-brand-50 dark:bg-slate-900 border border-brand-100 dark:border-slate-800 text-slate-800 dark:text-slate-200 rounded-xl text-xs space-y-2";
          
          let botHtml = `<div class="leading-relaxed">${escapeHtml(data.reply || "")}</div>`;
          if (data.actionable_steps && data.actionable_steps.length > 0) {
            botHtml += `<div class="mt-2 pt-2 border-t border-brand-200/50 dark:border-slate-700/50 space-y-1">
              <div class="text-[10px] font-bold text-brand-700 dark:text-brand-300">الخطوات المقترحة:</div>
              ${data.actionable_steps.map(s => `<div class="text-[11px] flex items-center gap-1.5"><i class="fa-solid fa-angle-left text-brand-500"></i> ${escapeHtml(s)}</div>`).join("")}
            </div>`;
          }
          const citations = data.citations || data.evidence_references || data.evidence_ids || [];
          if (citations.length > 0) {
            botHtml += `<div class="text-[10px] text-slate-400 font-mono mt-1">المراجع: ${escapeHtml(citations.join(", "))}</div>`;
          }
          botMsg.innerHTML = botHtml;
          log.appendChild(botMsg);

          // Update suggested questions / actions pills
          const pillsBox = document.getElementById("advisorActionPills");
          if (pillsBox) {
            pillsBox.innerHTML = "";
            const actions = data.suggested_actions || [];
            const questions = data.suggested_questions || [];

            actions.forEach(act => {
              const actLabel = (typeof act === "string") ? act : (act.action_ar || act.label || act.action_en || act.title || "");
              if (!actLabel) return;
              const btn = document.createElement("button");
              btn.className = "px-2.5 py-1 rounded-full bg-brand-50 hover:bg-brand-100 dark:bg-brand-950/60 dark:hover:bg-brand-900/60 text-brand-700 dark:text-brand-300 text-[11px] font-bold border border-brand-200 dark:border-brand-800 transition";
              btn.textContent = actLabel;
              btn.dataset.advisorAction = ['simulate_role','view_roadmap','view_gap'].includes(act.action_type) ? act.action_type : 'question';
              btn.onclick = () => {
                if (act.action_type === "simulate_role" && act.payload) {
                  simulateRoleDirect(act.payload);
                } else if (act.action_type === "view_roadmap") {
                  document.getElementById("roadmapMilestonesList")?.scrollIntoView({ behavior: "smooth" });
                } else if (act.action_type === "view_gap") {
                  document.getElementById("careerGapAnalysisContainer")?.scrollIntoView({ behavior: "smooth" });
                } else {
                  advisorAskQuick(actLabel);
                }
              };
              pillsBox.appendChild(btn);
            });

            const actionLabels = new Set(actions.map(a => typeof a === 'string' ? a : (a.label || a.action_ar || a.action_en || a.title || '')));
            questions.filter(q => !actionLabels.has(q)).forEach(q => {
              const btn = document.createElement("button");
              btn.className = "px-2.5 py-1 rounded-full bg-slate-100 hover:bg-slate-200 dark:bg-slate-700 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-300 text-[11px] transition";
              btn.textContent = q;
              btn.dataset.advisorAction = 'question';
              btn.onclick = () => advisorAskQuick(q);
              pillsBox.appendChild(btn);
            });
          }
        } else {
          const errMsg = document.createElement("div");
          errMsg.className = "p-3 bg-red-50 text-red-600 rounded-xl text-xs";
          errMsg.textContent = "تعذر الحصول على رد من المستشار المهني.";
          log.appendChild(errMsg);
        }
      } catch (err) {
        loadingMsg.remove();
        const errMsg = document.createElement("div");
        errMsg.className = "p-3 bg-red-50 text-red-600 rounded-xl text-xs";
        errMsg.textContent = "خطأ في الاتصال: " + err.message;
        log.appendChild(errMsg);
      } finally {
        advisorSending = false;
        log.scrollTop = log.scrollHeight;
      }
    }

    function advisorAskQuick(text) {
      const inp = document.getElementById("advisorInput");
      if (inp) {
        inp.value = text;
        sendAdvisorMessage();
      }
    }

    const profileDirtyFields = new Set();
    let profileLoadGeneration = 0, profileSaving = false;
    async function loadProfile() {
      if (!currentUser) return;
      const userId = currentUser.id, generation = ++profileLoadGeneration;
      try {
        const res = await apiFetch('/api/profile', { headers: getAuthHeaders() });
        const p = await res.json();
        if (currentUser?.id !== userId || generation !== profileLoadGeneration) return;
        window.SeertifyOnboarding?.updateProfile(p);
        const setField = (id, value) => { if (!profileDirtyFields.has(id)) document.getElementById(id).value = value; };
        setField('profName', p.name || currentUser.name || '');
        setField('profTitle', p.title || '');
        addCompanySuggestions(p.companies);
        setField('profTargetRoles', (p.target_roles || []).join(', '));
        setField('profDesiredLocations', (p.desired_locations || []).join('\n'));
        setField('profLanguages', (p.languages || []).join('\n'));
        setField('profEmail', currentUser.email || '');
        setField('profPhone', p.phone || '');
        setField('profExp', p.experience_years !== undefined && p.experience_years !== null ? p.experience_years : '');
        setField('profSkills', (p.skills || []).join(', '));
        setField('profMinimumSalary', p.minimum_salary?.amount ?? '');
        setField('profSalaryCurrency', p.minimum_salary?.currency || 'SAR');
        setField('profSalaryPeriod', p.minimum_salary?.period || 'month');
        setField('profSummary', p.summary || '');
        setField('profExperience', p.experience || '');
        setField('profProjects', p.projects || '');
        setField('profAchievements', p.achievements || '');
        setField('profCertifications', (p.certifications || []).join('\n'));
        await loadCVStatus();
      } catch (e) {
        if (currentUser?.id === userId && generation === profileLoadGeneration) showToast('تعذر تحميل الملف الشخصي: ' + e.message, 'error');
      }
    }

    async function saveProfile(e) {
      e.preventDefault();
      if (profileSaving) return;
      const targetRoles = parseRoles(document.getElementById('profTargetRoles').value);
      if (targetRoles.length > 4) { showToast(isArabic ? 'اختر حتى 4 مسميات مستهدفة.' : 'Choose up to 4 target roles.', 'error'); return; }
      const p = {
        minimum_salary: document.getElementById('profMinimumSalary').value === '' ? null : {amount:Number(document.getElementById('profMinimumSalary').value),currency:document.getElementById('profSalaryCurrency').value,period:document.getElementById('profSalaryPeriod').value},
        name: document.getElementById('profName').value,
        title: document.getElementById('profTitle').value,
        target_roles: targetRoles,
        desired_locations: document.getElementById('profDesiredLocations').value.split('\n').map(value => value.trim()).filter(Boolean),
        languages: document.getElementById('profLanguages').value.split('\n').map(value => value.trim()).filter(Boolean),
        phone: document.getElementById('profPhone').value,
        experience_years: document.getElementById('profExp').value.trim() === '' ? null : Number(document.getElementById('profExp').value),
        skills: document.getElementById('profSkills').value.split(',').map(s => s.trim().toLowerCase()).filter(Boolean),
        summary: document.getElementById('profSummary').value,
        experience: document.getElementById('profExperience').value,
        projects: document.getElementById('profProjects').value,
        achievements: document.getElementById('profAchievements').value,
        certifications: document.getElementById('profCertifications').value.split('\n').map(value => value.trim()).filter(Boolean)
      };

      const userId = currentUser?.id;
      const submitted = [...document.querySelectorAll('#profileForm input[id], #profileForm textarea[id]')].map(field => [field.id, field.value]);
      const button = document.querySelector('#profileForm button[type=submit]');
      profileSaving = true; button.disabled = true;
      try {
        const res = await apiFetch('/api/profile', {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify(p)
        });
        const d = await res.json();
        if (currentUser?.id !== userId) return;
        if (d.success) {
          profileLoadGeneration++;
          for (const [id, value] of submitted) if (document.getElementById(id).value === value) profileDirtyFields.delete(id);
          window.SeertifyOnboarding?.updateProfile(d.profile);
          loadCVStatus();
          showToast(profileDirtyFields.size ? 'تم حفظ القيم المرسلة. توجد تعديلات جديدة لم تُحفظ بعد.' : 'تم حفظ الملف الشخصي في مساحة حسابك بنجاح!', 'success');
          loadPreferences();
        }
      } catch (err) {
        if (currentUser?.id === userId) showToast('تعذر حفظ الملف الشخصي: ' + err.message, 'error');
      } finally {
        if (currentUser?.id === userId) { profileSaving = false; button.disabled = false; }
      }
    }

    async function loadCareerInsights() {
      const scope = aiWorkflowScope();
      const btn = document.getElementById('careerInsightsBtn'); btn.disabled = true; btn.textContent = t('evaluating');
      try {
        const result = await (await apiFetch('/api/career-insights',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({language:isArabic ? 'ar' : 'en'})})).json();
        if (!result.ok || !result.data) throw new Error(result.error || (isArabic ? 'تحتاج هذه الميزة إلى تفعيل المساعد الذكي.' : 'This feature needs the AI assistant to be configured.'));
        if (scope !== aiWorkflowScope()) return;
        const data = result.data;
        const blocks = [`<p class="whitespace-pre-line">${escapeHtml(data.summary || '')}</p>`];
        [['strengths','strengths'],['next_steps','nextSteps'],['cautions','cautions']].forEach(([key,label]) => {
          if (Array.isArray(data[key]) && data[key].length) blocks.push(`<div><h4 class="font-bold mb-2">${escapeHtml(t(label))}</h4><ul class="list-disc list-inside space-y-1">${data[key].map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul></div>`);
        });
        window.careerSuggestedRoles = textList(data.suggested_positions); window.careerSkillGaps = textList(data.skill_gaps);
        if (window.careerSuggestedRoles.length) blocks.push(`<div><h4 class="font-bold mb-2">${escapeHtml(t('suggestedPositions'))}</h4><div class="flex flex-wrap gap-2">${window.careerSuggestedRoles.map((role,index) => `<button onclick="prepareSearchRoles([window.careerSuggestedRoles[${index}]])" class="px-3 py-2 rounded-lg bg-brand-50 dark:bg-slate-700 text-brand-700 dark:text-brand-300">${escapeHtml(role)} <i class="fa-solid fa-arrow-up-right-from-square text-[9px]"></i></button>`).join('')}</div></div>`);
        if (window.careerSkillGaps.length) blocks.push(`<div><h4 class="font-bold mb-2">${escapeHtml(t('gaps'))}</h4><ul class="space-y-2">${window.careerSkillGaps.map((gap,index) => `<li>${escapeHtml(gap)} <button onclick="planSearchForGap(${index})" class="px-2 py-1 text-xs rounded-lg border border-brand-200 dark:border-brand-800 text-brand-700 dark:text-brand-300">${escapeHtml(t('exploreGap'))}</button></li>`).join('')}</ul></div>`);
        document.getElementById('careerInsightsMethod').textContent = aiMethodLabel(result.ai);
        document.getElementById('careerInsightsContent').innerHTML = blocks.join('');
        document.getElementById('careerInsightsBox').classList.remove('hidden');
      } catch (error) { if (scope === aiWorkflowScope()) showToast(t('error') + error.message,'error'); }
      finally { if (scope === aiWorkflowScope()) { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-route mr-1"></i><span>${escapeHtml(t('careerPlan'))}</span>`; } }
    }
    function planSearchForGap(index) {
      const gap = window.careerSkillGaps?.[index]; if (!gap) return;
      switchTab('search'); document.getElementById('searchIntent').value = isArabic ? `اقترح وظائف مناسبة لخبرتي يمكن أن أطور فيها مهارة ${gap}. لا تفترض أنني أتقنها بالفعل.` : `Suggest roles suitable for my experience where I can develop ${gap}. Do not assume I already have this skill.`;
      document.getElementById('searchIntent').closest('details').open = true; document.getElementById('searchIntent').focus();
    }

    // --- Admin AI Provider Management Logic ---
    async function loadAdminAIProvider() {
      try {
        const res = await apiFetch('/api/admin/ai/provider', { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        const active = (data.provider || 'gemini').toLowerCase();
        const isAuth = !!data.is_authorized_ai_admin;

        const badge = document.getElementById('aiProviderBadge');
        if (badge) {
          badge.textContent = active === 'gemini' ? 'Google Gemini 3.8 Flash' : 'OpenRouter (DeepSeek)';
        }

        const geminiActive = document.getElementById('geminiActiveTag');
        const openrouterActive = document.getElementById('openrouterActiveTag');
        if (geminiActive) geminiActive.classList.toggle('hidden', active !== 'gemini');
        if (openrouterActive) openrouterActive.classList.toggle('hidden', active !== 'openrouter');

        const btnGemini = document.getElementById('btnSwitchGemini');
        const btnOpenrouter = document.getElementById('btnSwitchOpenrouter');
        if (btnGemini) {
          btnGemini.disabled = !isAuth || active === 'gemini';
          btnGemini.classList.toggle('opacity-50', !isAuth || active === 'gemini');
        }
        if (btnOpenrouter) {
          btnOpenrouter.disabled = !isAuth || active === 'openrouter';
          btnOpenrouter.classList.toggle('opacity-50', !isAuth || active === 'openrouter');
        }

        const notice = document.getElementById('aiProviderPermissionNotice');
        if (notice) notice.classList.toggle('hidden', isAuth);
      } catch (err) {
        console.warn('loadAdminAIProvider failed:', err);
      }
    }

    async function switchAIProvider(provider) {
      try {
        const res = await apiFetch('/api/admin/ai/provider', {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify({ provider })
        });
        const data = await res.json();
        if (res.ok && data.success) {
          showToast(data.message || 'تم التبديل بنجاح!', 'success');
          await loadAdminAIProvider();
          await loadAIStatus();
        } else {
          showToast(data.error || 'تعذر تغيير مزود الذكاء الاصطناعي', 'error');
        }
      } catch (err) {
        showToast('خطأ: ' + err.message, 'error');
      }
    }

    // --- Admin User Management Logic ---
    async function loadAdminUsers() {
      if (!currentUser || !currentUser.is_admin) return;
      const tbody = document.getElementById('adminUsersTableBody');
      tbody.innerHTML = `<tr><td colspan="5" class="py-8 text-center text-slate-400"><i class="fa-solid fa-spinner fa-spin mr-2"></i>جاري جلب قائمة المستخدمين من Keycloak...</td></tr>`;

      try {
        const res = await apiFetch('/api/admin/users', { headers: getAuthHeaders() });
        const data = await res.json();
        const users = data.users || [];

        if (users.length === 0) {
          tbody.innerHTML = `<tr><td colspan="5" class="py-8 text-center text-slate-400">لا يوجد مستخدمين مسجلين في هذا الـ Realm.</td></tr>`;
          return;
        }

        tbody.innerHTML = users.map(u => {
          const isSelf = u.id === currentUser.id;
          const createdDate = u.createdTimestamp ? new Date(u.createdTimestamp).toLocaleDateString() : '—';
          return `
            <tr class="hover:bg-slate-50/60 dark:hover:bg-slate-700/40 transition">
              <td class="py-3 px-4 font-bold text-slate-900 dark:text-white">
                ${escapeHtml((u.firstName + ' ' + u.lastName).trim() || u.username)}
                ${isSelf ? '<span class="text-[10px] bg-brand-100 dark:bg-brand-950 text-brand-600 px-2 py-0.5 rounded-full mr-1.5 font-bold">أنت (المسؤول)</span>' : ''}
              </td>
              <td class="py-3 px-4 text-xs font-mono text-slate-600 dark:text-slate-300">${escapeHtml(u.email || u.username)}</td>
              <td class="py-3 px-4 text-xs text-slate-500">${createdDate}</td>
              <td class="py-3 px-4">
                <span class="text-xs px-2 py-0.5 rounded-full font-semibold ${u.enabled ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-red-100 text-red-700'}">
                  ${u.enabled ? 'نشط (Active)' : 'معطل'}
                </span>
              </td>
              <td class="py-3 px-4 text-center">
                ${!isSelf ? `
                  <button data-user-id="${escapeHtml(u.id)}" data-email="${escapeHtml(u.email)}" onclick="deleteKeycloakUser(this.dataset.userId, this.dataset.email)" class="text-red-500 hover:text-red-700 p-1.5 transition text-xs font-semibold flex items-center gap-1 mx-auto" title="حذف الحساب">
                    <i class="fa-regular fa-trash-can"></i>
                    <span>حذف الحساب</span>
                  </button>
                ` : '<span class="text-xs text-slate-400">المسؤول الرئيسي</span>'}
              </td>
            </tr>
          `;
        }).join('');
      } catch (e) {
        tbody.innerHTML = `<tr><td colspan="5" class="py-8 text-center text-red-500">فشل جلب المستخدمين: ${escapeHtml(e.message)}</td></tr>`;
      }
    }

    function openCreateUserModal() { showDialog('createUserModal', 'newFirstName'); }
    function closeCreateUserModal() { hideDialog('createUserModal'); }

    async function submitCreateUser(e) {
      e.preventDefault();
      const firstName = document.getElementById('newFirstName').value.trim();
      const lastName = document.getElementById('newLastName').value.trim();
      const email = document.getElementById('newEmail').value.trim();
      const password = document.getElementById('newPassword').value;

      try {
        const res = await apiFetch('/api/admin/users', {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify({ firstName, lastName, email, password })
        });
        const d = await res.json();
        if (res.ok && d.success) {
          closeCreateUserModal();
          showToast(`تم إنشاء حساب "${email}" بنجاح في Keycloak!`, 'success');
          loadAdminUsers();
        } else {
          showToast(d.error || 'تعذر إنشاء الحساب', 'error');
        }
      } catch (err) {
        showToast('خطأ: ' + err.message, 'error');
      }
    }

    async function deleteKeycloakUser(userId, email) {
      if (!confirm(`هل أنت متأكد تماماً من حذف حساب ${email}؟ سيتم حذف حسابه من Keycloak وكافة ملفاته وبياناته المعزولة.`)) return;
      try {
        const res = await apiFetch(`/api/admin/users/${encodeURIComponent(userId)}`, {
          method: 'DELETE',
          headers: getAuthHeaders()
        });
        const d = await res.json();
        if (res.ok && d.success) {
          showToast('تم حذف الحساب وبياناته بنجاح!', 'success');
          loadAdminUsers();
        } else {
          showToast(d.error || 'تعذر حذف الحساب', 'error');
        }
      } catch (err) {
        showToast('خطأ: ' + err.message, 'error');
      }
    }

    function escapeHtml(str) {
      if (str === null || str === undefined) return '';
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    let heartbeatInFlight = false;
    async function keepSessionAlive() {
      if (document.hidden || heartbeatInFlight) return;
      heartbeatInFlight = true;
      try {
        if (!currentUser) { await checkAuth(); return; }
        const data = await (await apiFetch('/api/auth/me')).json();
        if (data.user) currentUser = data.user;
        setSessionStatus('');
      } catch (error) { if (error.status !== 401) setSessionStatus(t('outage')); }
      finally { heartbeatInFlight = false; }
    }
    document.addEventListener('visibilitychange', () => { if (!document.hidden) keepSessionAlive(); });
    window.addEventListener('pagehide', persistSearchState);
    document.addEventListener('focusin', event => {
      if (activeDialog && !activeDialog.contains(event.target)) (dialogFocusable(activeDialog)[0] || activeDialog).focus();
    });
    window.addEventListener('keydown', event => {
      if (activeDialog) {
        if (event.key === 'Escape') {
          event.preventDefault();
          if (activeDialog.id !== 'loginOverlay') hideDialog(activeDialog.id);
        } else if (event.key === 'Tab') {
          const focusable = dialogFocusable(activeDialog);
          const first = focusable[0] || activeDialog, last = focusable.at(-1) || activeDialog;
          if (event.shiftKey && (document.activeElement === first || !focusable.includes(document.activeElement))) { event.preventDefault(); last.focus(); }
          else if (!event.shiftKey && (document.activeElement === last || !focusable.includes(document.activeElement))) { event.preventDefault(); first.focus(); }
        }
        return;
      }
      if (event.key === 'Escape') {
        closeLocationDropdown(true);
        closeRolesDropdown(true);
      }
    });
    function initializeAccessibility() {
      document.querySelectorAll('.tab-btn[id^="tab-"]').forEach(button => {
        const tabId = button.id.slice(4), panel = document.getElementById(`content-${tabId}`);
        if (!panel) return;
        button.setAttribute('role', 'tab'); button.setAttribute('aria-controls', panel.id);
        button.setAttribute('aria-selected', String(tabId === activeTab)); button.tabIndex = tabId === activeTab ? 0 : -1;
        panel.setAttribute('role', 'tabpanel'); panel.setAttribute('aria-labelledby', button.id); panel.tabIndex = 0;
      });
      document.getElementById('mainTabs').addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key) || !event.target.matches('[role="tab"]')) return;
        const tabs = [...document.querySelectorAll('#mainTabs [role="tab"]')].filter(button => !button.classList.contains('hidden'));
        const current = tabs.indexOf(event.target), step = (event.key === 'ArrowRight' ? 1 : -1) * (isArabic ? -1 : 1);
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + step + tabs.length) % tabs.length;
        event.preventDefault(); switchTab(tabs[next].id.slice(4)); tabs[next].focus(); tabs[next].scrollIntoView({block:'nearest', inline:'nearest'});
      });
      // Associate the existing visible labels in dialog forms with their controls.
      document.querySelectorAll('[role="dialog"] label:not([for])').forEach(label => {
        const control = label.parentElement.querySelector('input[id], select[id], textarea[id]');
        if (control) label.htmlFor = control.id;
      });
    }
    window.addEventListener('DOMContentLoaded', () => {
      initializeAccessibility();
      document.getElementById('profileForm').addEventListener('input', event => { if (event.target.id) profileDirtyFields.add(event.target.id); });
      appearanceStorage.removeItem('ai_job_search_token');
      const dark = (appearanceStorage.getItem('ai_job_search_theme') || (window.AfaqDesign ? 'dark' : 'light')) === 'dark';
      document.documentElement.classList.toggle('dark', dark);
      document.getElementById('themeIcon').className = dark ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
      searchFields.forEach(id => document.getElementById(id)?.addEventListener('change', persistSearchState));
      document.getElementById('matchLocationPref').addEventListener('change', persistSearchState);
      document.querySelectorAll('[name="searchModeOption"]').forEach(radio => radio.addEventListener('change', persistSearchState));
      document.getElementById('searchQuery').addEventListener('keydown', event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) performSearch(); });
      document.getElementById('evalJobDesc').addEventListener('input', () => { if (!evaluationInFlight) document.getElementById('evalBtn').disabled = false; });
      document.getElementById('salarySearchInput').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); lookupSalary(); } });
      document.getElementById('searchCompany').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); performSearch(); } });
      document.getElementById('simRoleInput').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); runRoleSimulation(); } });
      document.getElementById('evalJobDesc').addEventListener('keydown', event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) { event.preventDefault(); evaluateJob(); } });
      applyLanguage(); checkAuth();
      setTimeout(() => { document.getElementById('workspaceLoading')?.classList.add('hidden'); }, 8000);
      setInterval(keepSessionAlive, 4 * 60 * 1000);
    });
  </script>
</body>
</html>
"""

def _user_job_digest():
    from user_job_digest import UserJobDigest
    return UserJobDigest(Path(os.environ.get("USER_JOB_DIGEST_DB", str(ROOT / "runtime" / "user_job_digest.sqlite3"))))


from application_feature_routes import register_application_features
register_application_features(app, login_required=login_required,
    workspace=lambda user: get_user_workspace(user["id"], user["email"], user["name"])[0],
    library=_cv_library, archive=_job_archive, digest=_user_job_digest,
    tracker=lambda user: TrackerStore(get_user_workspace(user["id"], user["email"], user["name"])[1], TRACKER_COLUMNS))


from resume_routes import register_resume_routes

register_resume_routes(app, login_required=login_required,
    workspace=lambda user: get_user_workspace(user["id"], user["email"], user["name"])[0],
    profile=load_profile, archive=_job_archive, ai_service=lambda user: _ai_service(user),
    tracker=lambda user: TrackerStore(get_user_workspace(user["id"], user["email"], user["name"])[1], TRACKER_COLUMNS))

from studio_routes import register_studio_routes
from studio_io_routes import register_studio_io_routes

for register in (register_studio_routes, register_studio_io_routes):
    register(app, login_required=login_required,
        workspace=lambda user: get_user_workspace(user["id"], user["email"], user["name"])[0],
        ai_service=lambda user: _ai_service(user),
        **({"profile": load_profile} if register is register_studio_routes else {}))

install_observability(app, owner_email=lambda: os.environ.get("PLATFORM_OWNER_EMAIL", AUTHORIZED_AI_ADMIN),
                      login_required=login_required, storage_directory=lambda: USER_SPACES)

def _warm_market_corpus():
    """تسخين فهرس السوق خارج مسار الطلب.

    كان أول طلب لـ`/api/career/hub` يدفع ~٢٥ ثانية لتسخين ثمانية أدوار داخل
    الطلب نفسه (قياس حيّ: 50.3s لأول نداء). التسخين هنا يجعل أول مستخدم
    لا يدفع ثمن إعداد مشترك.
    """
    try:
        _market_corpus()
    except Exception:
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"Starting Seertify Web Interface on http://0.0.0.0:{port}")
    threading.Thread(target=_warm_market_corpus, name="warm-market-corpus", daemon=True).start()
    app.run(host="0.0.0.0", port=port, debug=False)

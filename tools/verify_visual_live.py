#!/usr/bin/env python3
"""Opt-in local, authenticated acceptance check with temporary synthetic users.

The default invocation performs no HTTP requests or mutations. --run creates two
ordinary Keycloak users, tests the running platform and deletes only resources
created by this run. Credentials/tokens remain in memory and are never reported.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/resume-studio/LIVE_PLATFORM_CHECK.json"
_CONFIG_KEYS = {"KEYCLOAK_URL", "KEYCLOAK_REALM", "KEYCLOAK_ADMIN_USER", "KEYCLOAK_ADMIN_PASS", "PORT", "USER_SPACES"}


class CheckFailure(Exception):
    """Messages contain static check labels, never provider responses/secrets."""


def load_config():
    values = {}
    source = ROOT / ".env"
    if source.is_file():
        # Parse only the handful of scalar settings required here, without shell
        # expansion/execution or reading unrelated API keys into process state.
        for line in source.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            key, separator, raw = line.partition("=")
            if not separator or key.strip() not in _CONFIG_KEYS:
                continue
            raw = raw.strip()
            if raw[:1] in {"'", '"'} and raw[-1:] == raw[:1]:
                raw = raw[1:-1]
            else:
                raw = re.split(r"\s+#", raw, maxsplit=1)[0].rstrip()
            values[key.strip()] = raw
    for key in _CONFIG_KEYS:
        if key in os.environ:
            values[key] = os.environ[key]
    return values


def local_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise CheckFailure("Local loopback service URLs are required")
    return value.rstrip("/")


def checked_json(response, expected, label):
    if response.status_code != expected:
        raise CheckFailure(f"{label}: unexpected HTTP status {response.status_code}")
    try:
        value = response.json()
    except ValueError:
        raise CheckFailure(f"{label}: invalid JSON response") from None
    if not isinstance(value, dict):
        raise CheckFailure(f"{label}: expected JSON object")
    return value


def request(session, method, url, **kwargs):
    return session.request(method, url, timeout=kwargs.pop("timeout", 90), allow_redirects=False, **kwargs)


def run(args):
    config = load_config()
    base = local_url(args.base_url or f"http://127.0.0.1:{config.get('PORT', '5000')}")
    identity = local_url(config.get("KEYCLOAK_URL", "http://127.0.0.1:8080"))
    realm = config.get("KEYCLOAK_REALM", "ai-job-search")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", realm):
        raise CheckFailure("Unsupported local realm configuration")
    admin_name, admin_password = config.get("KEYCLOAK_ADMIN_USER"), config.get("KEYCLOAK_ADMIN_PASS")
    if not admin_name or not admin_password:
        raise CheckFailure("Explicit Keycloak admin credentials are required in local configuration")
    spaces = Path(config.get("USER_SPACES", str(ROOT / "user_spaces"))).expanduser()
    if not spaces.is_absolute():
        spaces = ROOT / spaces
    spaces = spaces.resolve()
    run_id = uuid.uuid4().hex
    report = {"schema_version": "1.0", "started_at": datetime.now(timezone.utc).isoformat(),
              "execution": "real_local_http_and_keycloak", "synthetic_language": "mixed_ar_en",
              "external_ai_calls": 0, "checks": [], "cleanup": [], "status": "failed"}
    created, attempted, logged_in = [], [], []
    resume_id = None
    admin = requests.Session()
    admin.trust_env = False
    accounts = []

    def passed(name, **data):
        report["checks"].append({"name": name, "status": "passed", **data})

    def admin_users():
        return f"{identity}/admin/realms/{quote(realm, safe='')}/users"

    def authenticate_admin():
        response = request(admin, "POST", f"{identity}/realms/master/protocol/openid-connect/token", headers={"Authorization": ""}, data={"client_id": "admin-cli", "grant_type": "password", "username": admin_name, "password": admin_password})
        token_data = checked_json(response, 200, "Local identity administrator authentication")
        access_token = token_data.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise CheckFailure("Identity administrator token was missing")
        admin.headers["Authorization"] = "Bearer " + access_token

    def identify_created(username):
        response = request(admin, "GET", admin_users(), params={"username": username, "exact": "true"})
        if response.status_code != 200:
            raise CheckFailure("Temporary-account lookup failed")
        for user in response.json():
            # Keycloak deployments can strip unmanaged attributes. Exact
            # server-returned username/email plus this run's random UUID and
            # standard synthetic identity fields remain an ownership marker.
            expected=re.fullmatch(r"visual-probe-"+re.escape(run_id)+r"-[ab]@example\.invalid",username)
            marked=(user.get("attributes",{}).get("visualStudioProbe")==[run_id] or
                    (expected and user.get("email")==username and user.get("firstName")=="Synthetic"
                     and user.get("lastName")=="Studio Probe"))
            if user.get("username") == username and marked:
                user_id = user.get("id", "")
                try:
                    uuid.UUID(user_id)
                except (ValueError, TypeError, AttributeError):
                    raise CheckFailure("Temporary account returned an unexpected identifier") from None
                return user_id
        return None

    try:
        # Readiness is checked before the first external mutation.
        response = request(admin, "GET", base + "/resume-studio/visual")
        if response.status_code != 401:
            raise CheckFailure("Unauthenticated visual page did not require login")
        passed("unauthenticated_page_requires_login", http_status=401)
        authenticate_admin()
        for suffix in ("a", "b"):
            username = f"visual-probe-{run_id}-{suffix}@example.invalid"
            password = secrets.token_urlsafe(32) + "!9Aa"
            attempted.append(username)
            response = request(admin, "POST", admin_users(), json={"username": username, "email": username,
                "firstName": "Synthetic", "lastName": "Studio Probe", "enabled": True, "emailVerified": True,
                "requiredActions": [], "attributes": {"visualStudioProbe": [run_id]},
                "credentials": [{"type": "password", "value": password, "temporary": False}]})
            if response.status_code != 201:
                raise CheckFailure("Temporary ordinary-account creation failed")
            user_id = identify_created(username)
            if not user_id:
                raise CheckFailure("Temporary account could not be identified safely")
            record = {"id": user_id, "username": username, "workspace_existed": (spaces / user_id).exists()}
            created.append(record)
            if record["workspace_existed"]:
                raise CheckFailure("A workspace unexpectedly existed for a new temporary account")
            browser = requests.Session()
            browser.trust_env = False
            logged_in.append(browser)
            login = checked_json(request(browser, "POST", base + "/api/auth/login", json={"username": username, "password": password}), 200, "Temporary ordinary-account app login")
            user = login.get("user", {})
            if user.get("id") != user_id or user.get("is_admin") or "admin" in user.get("roles", []):
                raise CheckFailure("Synthetic account was not an ordinary isolated user")
            access_token = login.get("token")
            if not isinstance(access_token, str) or not access_token:
                raise CheckFailure("Normal app login returned no usable access token")
            client = requests.Session()
            client.trust_env = False
            client.headers["Authorization"] = "Bearer " + access_token
            me = checked_json(request(client, "GET", base + "/api/auth/me"), 200, "Signed normal bearer authentication")
            if me.get("user", {}).get("id") != user_id:
                raise CheckFailure("Signed bearer identity did not match created account")
            accounts.append(client)
        passed("two_temporary_normal_accounts_authenticated", count=2, admin_roles_granted=False, notifications_sent=False)
        alice, bob = accounts
        page = request(alice, "GET", base + "/resume-studio/visual")
        if page.status_code != 200 or "text/html" not in page.headers.get("Content-Type", ""):
            raise CheckFailure("Authenticated visual editor page failed")
        passed("authenticated_visual_editor_page", http_status=200)
        canonical = {"language": "ar", "basics": {"name": "سارة التجريبية", "email": "synthetic@example.invalid", "summary": "Built Python APIs in 2024."},
                     "skills": [{"name": "Python"}], "sections": [{"id": "synthetic-project", "title": "المشاريع", "items": ["أتمتة التقارير باستخدام Python."]}]}
        item = checked_json(request(alice, "POST", base + "/api/resumes", json={"title": "Temporary live visual acceptance", "document": canonical}), 201, "Canonical resume creation")
        resume_id = item.get("id")
        if not isinstance(resume_id, str) or not re.fullmatch(r"[a-f0-9]{32}", resume_id):
            raise CheckFailure("Canonical resume returned invalid identifier")
        endpoint = base + "/api/studio/resumes/" + resume_id
        doc = checked_json(request(alice, "GET", endpoint), 200, "Initial visual reconstruction")
        field = next((e for e in doc.get("elements", []) if e.get("field_path") == "basics.summary"), None)
        if not field:
            raise CheckFailure("Editable professional paragraph was missing")
        original_others = {e["id"]: e["text"] for e in doc["elements"] if e["id"] != field["id"]}
        version = doc["version_id"]
        start = field["text"].index("APIs")
        end = start + len("APIs")
        updated = checked_json(request(alice, "PATCH", endpoint, json={"version_id": version,
            "operations": [{"tool": "replace_text", "element_id": field["id"], "start": start, "end": end, "text": "services"}]}), 200, "Selected-range text edit")
        if updated["content"]["basics"]["summary"] != "Built Python services in 2024.":
            raise CheckFailure("Selected-range edit changed unexpected text")
        if any(e["text"] != original_others[e["id"]] for e in updated["elements"] if e["id"] in original_others):
            raise CheckFailure("Selected-range edit changed another paragraph")
        canonical_after = checked_json(request(alice, "GET", base + "/api/resumes/" + resume_id), 200, "Canonical synchronization")
        if canonical_after["document"] != updated["content"]:
            raise CheckFailure("Canonical and visual professional content diverged")
        passed("selected_text_edit_and_atomic_canonical_sync", other_paragraphs_preserved=True)
        doc = updated
        operations = [{"tool": "set_element_style", "element_id": field["id"], "style": {"color": "#115e59"}}]
        proposal = checked_json(request(alice, "POST", endpoint + "/preview", json={"version_id": doc["version_id"], "operations": operations}), 200, "Proposal preview")
        rejected = checked_json(request(alice, "POST", endpoint + "/proposals/" + proposal["proposal_id"] + "/reject", json={}), 200, "Proposal rejection")
        after_reject = checked_json(request(alice, "GET", endpoint), 200, "Document after rejection")
        if rejected.get("status") != "rejected" or after_reject != doc:
            raise CheckFailure("Rejecting a proposal modified the document")
        passed("preview_reject_preserves_document")
        stale = request(alice, "PATCH", endpoint, json={"version_id": version, "operations": operations})
        if stale.status_code != 409:
            raise CheckFailure("Concurrent stale version was not rejected")
        passed("stale_version_rejected", http_status=409)
        unauthorized = request(bob, "GET", endpoint)
        if unauthorized.status_code != 404:
            raise CheckFailure("Another ordinary account accessed a private resume")
        unauthorized_export = request(bob, "POST", endpoint + "/export", json={"version_id": doc["version_id"], "format": "pdf"})
        if unauthorized_export.status_code != 404:
            raise CheckFailure("Another ordinary account exported a private resume")
        passed("cross_user_read_and_export_rejected", http_status=404)
        for format in ("pdf", "docx", "png"):
            artifact = request(alice, "POST", endpoint + "/export", json={"version_id": doc["version_id"], "format": format}, timeout=120)
            if artifact.status_code != 200:
                raise CheckFailure(f"Real {format.upper()} export failed with HTTP {artifact.status_code}")
            try:
                validation = json.loads(artifact.headers.get("X-Studio-Validation", "{}"))
            except ValueError:
                raise CheckFailure("Export validation header was malformed") from None
            if validation.get("status") not in {"valid", "valid_with_warnings"}:
                raise CheckFailure("Export did not pass server text validation")
            if format == "pdf":
                from pypdf import PdfReader
                parsed = PdfReader(io.BytesIO(artifact.content))
                text = "\n".join(page.extract_text() or "" for page in parsed.pages)
                if not artifact.content.startswith(b"%PDF-") or "2024" not in text:
                    raise CheckFailure("PDF bytes or extractable synthetic date were invalid")
                details = {"pages": len(parsed.pages), "text_layer": True}
            elif format == "docx":
                from docx import Document
                parsed = Document(io.BytesIO(artifact.content))
                text = "\n".join(paragraph.text for paragraph in parsed.paragraphs)
                if "2024" not in text:
                    raise CheckFailure("Editable DOCX did not contain the synthetic source date")
                details = {"editable_paragraphs": len(parsed.paragraphs), "text_layer": True}
            else:
                from PIL import Image
                with Image.open(io.BytesIO(artifact.content)) as parsed:
                    width, height = parsed.size
                    parsed.verify()
                if not artifact.content.startswith(b"\x89PNG\r\n\x1a\n") or width < 200 or height < 200:
                    raise CheckFailure("PNG export was invalid")
                details = {"width": width, "height": height, "text_layer": False}
            passed("real_" + format + "_export", bytes=len(artifact.content), server_validation=validation["status"], **details)
        deleted = request(alice, "DELETE", base + "/api/resumes/" + resume_id)
        if deleted.status_code != 200:
            raise CheckFailure("Temporary resume deletion failed")
        if request(alice, "GET", endpoint).status_code != 404:
            raise CheckFailure("Deleted temporary resume was still accessible")
        resume_id = None
        passed("own_resume_and_visual_data_deleted")
        report["status"] = "passed"
    except (CheckFailure, requests.RequestException, ValueError, KeyError, TypeError, ImportError, OSError) as exc:
        # Exception traces and provider bodies can contain credentials; report
        # static CheckFailure messages only and otherwise just the exception type.
        report["failure"] = str(exc) if isinstance(exc, CheckFailure) else type(exc).__name__
    finally:
        if resume_id and accounts:
            try:
                deleted = request(accounts[0], "DELETE", base + "/api/resumes/" + resume_id)
                report["cleanup"].append({"resource": "synthetic_resume", "ok": deleted.status_code in {200, 404}})
            except requests.RequestException:
                report["cleanup"].append({"resource": "synthetic_resume", "ok": False})
        for browser in logged_in:
            try:
                response = request(browser, "POST", base + "/api/auth/logout", json={})
                report["cleanup"].append({"resource": "temporary_browser_session", "ok": response.status_code == 200})
            except requests.RequestException:
                report["cleanup"].append({"resource": "temporary_browser_session", "ok": False})
            browser.close()
        if attempted:
            # Rendering may outlast a short-lived admin token. Reauthenticate
            # before exact resource cleanup, without persisting either token.
            try:
                authenticate_admin()
            except (CheckFailure, requests.RequestException, ValueError):
                report["cleanup"].append({"resource": "cleanup_admin_authentication", "ok": False})
        # Recover only accounts carrying this run's marker, including a create
        # response lost before the normal created[] bookkeeping completed.
        for username in attempted:
            if any(record["username"] == username for record in created):
                continue
            try:
                user_id = identify_created(username)
                if user_id:
                    created.append({"id": user_id, "username": username, "workspace_existed": False})
            except (CheckFailure, requests.RequestException, ValueError):
                report["cleanup"].append({"resource": "temporary_account_recovery", "ok": False})
        for record in created:
            try:
                # Verify exact ownership marker again immediately before delete.
                if identify_created(record["username"]) != record["id"]:
                    raise CheckFailure("Temporary account marker changed")
                response = request(admin, "DELETE", admin_users() + "/" + quote(record["id"], safe=""))
                deleted = response.status_code in {204, 404}
                report["cleanup"].append({"resource": "temporary_keycloak_account", "ok": deleted})
                directory = spaces / record["id"]
                if not record["workspace_existed"] and deleted:
                    if directory.is_symlink() or directory.parent.resolve() != spaces:
                        raise CheckFailure("Temporary workspace cleanup boundary failed")
                    if directory.exists():
                        shutil.rmtree(directory)
                    report["cleanup"].append({"resource": "exact_temporary_uuid_workspace", "ok": not directory.exists()})
            except (CheckFailure, requests.RequestException, ValueError, OSError):
                report["cleanup"].append({"resource": "temporary_account_or_workspace", "ok": False})
        for session in accounts:
            session.close()
        admin.close()
        if any(not item["ok"] for item in report["cleanup"]):
            report["status"] = "failed"
            report.setdefault("failure", "One or more exact temporary-resource cleanup checks failed")
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": len(report["checks"]), "report": str(REPORT.relative_to(ROOT))}))
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Explicitly create, test, and clean up two temporary local accounts")
    parser.add_argument("--base-url", help="Running local app origin; defaults to PORT from local configuration")
    args = parser.parse_args()
    if not args.run:
        print("Refusing live mutations without --run. No network requests were made.")
        return 2
    try:
        return run(args)
    except (CheckFailure, OSError, ValueError):
        print("Local live-check configuration is unavailable or invalid; no credentials were printed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

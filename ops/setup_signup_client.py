#!/usr/bin/env python3
"""Provision signup-service with only realm-management/manage-users.

Run with /usr/bin/python3 ops/setup_signup_client.py on the Keycloak host.
Credentials are written privately to the application's .env, never stdout.
"""
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_config import load_environment
from ops import kc_admin


def setup():
    env_path = ROOT / ".env"
    load_environment(env_path)
    kc_admin.KC = os.environ.get("KEYCLOAK_URL", kc_admin.KC).rstrip("/")
    kc_admin.REALM = os.environ.get("KEYCLOAK_REALM", kc_admin.REALM)
    kc_admin.ADMIN_USER = os.environ.get("KEYCLOAK_ADMIN_USER", kc_admin.ADMIN_USER)
    kc_admin.ADMIN_PASS = os.environ.get("KEYCLOAK_ADMIN_PASS", kc_admin.ADMIN_PASS)
    token = kc_admin.token()
    base = "/admin/realms/" + quote(kc_admin.REALM, safe="")

    def call(method, path, data=None):
        status, result = kc_admin._req(method, base + path, token, data)
        if status not in (200, 201, 204):
            raise RuntimeError(f"Keycloak setup failed ({method}, HTTP {status})")
        return result

    def client(name):
        matches = call("GET", "/clients?clientId=" + quote(name, safe=""))
        return next((item for item in matches if item["clientId"] == name), None)

    definition = {"clientId": "signup-service", "enabled": True, "protocol": "openid-connect",
                  "publicClient": False, "serviceAccountsEnabled": True,
                  "standardFlowEnabled": False, "implicitFlowEnabled": False,
                  "directAccessGrantsEnabled": False, "fullScopeAllowed": False}
    existing = client("signup-service")
    if existing:
        call("PUT", f"/clients/{existing['id']}", definition)
    else:
        call("POST", "/clients", definition)
    signup = client("signup-service")
    management = client("realm-management")
    if not signup or not management:
        raise RuntimeError("Required Keycloak clients are unavailable")
    cid, mid = signup["id"], management["id"]
    account = call("GET", f"/clients/{cid}/service-account-user")
    user_path = f"/users/{account['id']}/role-mappings"
    role = call("GET", f"/clients/{mid}/roles/manage-users")
    # Remove inherited defaults and all previous assignments on reruns.
    for path in (user_path, f"/clients/{cid}/scope-mappings"):
        mappings = call("GET", path)
        if mappings.get("realmMappings"):
            call("DELETE", path + "/realm", mappings["realmMappings"])
        for mapping in mappings.get("clientMappings", {}).values():
            call("DELETE", path + "/clients/" + mapping["id"], mapping["mappings"])
        call("POST", path + f"/clients/{mid}", [role])
    # Keep the roles mapper, but remove other default scopes (e.g. offline_access).
    for scope in call("GET", f"/clients/{cid}/default-client-scopes"):
        if scope["name"] != "roles":
            call("DELETE", f"/clients/{cid}/default-client-scopes/{scope['id']}")
    for scope in call("GET", f"/clients/{cid}/optional-client-scopes"):
        call("DELETE", f"/clients/{cid}/optional-client-scopes/{scope['id']}")
    # Confirm the role assignments are exactly the intended privilege.
    mappings = call("GET", user_path)
    assigned = [(mapping["client"], item["name"])
                for mapping in mappings.get("clientMappings", {}).values()
                for item in mapping["mappings"]]
    if mappings.get("realmMappings") or assigned != [("realm-management", "manage-users")]:
        raise RuntimeError("Unexpected signup service account privileges")
    secret = call("GET", f"/clients/{cid}/client-secret")["value"]
    values = {"KEYCLOAK_SIGNUP_CLIENT_ID": "signup-service", "KEYCLOAK_SIGNUP_CLIENT_SECRET": secret}
    original = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    lines = [line for line in original.splitlines()
             if not any(re.match(r"^\s*(?:export\s+)?" + key + r"\s*=", line) for key in values)]
    lines.extend(f"{key}={value}" for key, value in values.items())
    fd, name = tempfile.mkstemp(prefix=".env-signup-", dir=ROOT)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, env_path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print("signup-service configured: realm-management/manage-users only; .env mode 600")


if __name__ == "__main__":
    try:
        setup()
    except Exception:
        # Provider errors can include secrets. Keep CLI failures non-sensitive.
        sys.exit("Signup client setup failed: check Keycloak connectivity and admin credentials.")

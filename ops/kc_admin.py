#!/usr/bin/env python3
"""Keycloak admin helper for the ai-job-search realm (master-realm admin auth).

Usage:
  kc_admin.py users                     -> list realm users + roles
  kc_admin.py roles                     -> list realm roles
  kc_admin.py grant <username> <role>   -> assign a realm role
  kc_admin.py create <username> <email> <password> [role]
  kc_admin.py delete <username>
"""
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_config import load_environment

load_environment(ROOT / ".env")

KC = os.environ.get("KEYCLOAK_URL", "http://127.0.0.1:8080").rstrip("/")
REALM = "ai-job-search"
ADMIN_USER = os.environ.get("KEYCLOAK_ADMIN_USER")
ADMIN_PASS = os.environ.get("KEYCLOAK_ADMIN_PASS")


def _req(method, path, token=None, data=None, form=False):
    url = KC + path
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]


def token():
    if not ADMIN_USER or not ADMIN_PASS:
        sys.exit("Set KEYCLOAK_ADMIN_USER and KEYCLOAK_ADMIN_PASS in the environment or local .env.")
    st, d = _req("POST", "/realms/master/protocol/openid-connect/token", data={
        "client_id": "admin-cli", "username": ADMIN_USER, "password": ADMIN_PASS,
        "grant_type": "password"}, form=True)
    if st != 200 or not isinstance(d, dict):
        sys.exit(f"admin auth failed: {st} {d}")
    return d["access_token"]


def users(tok):
    st, d = _req("GET", f"/admin/realms/{REALM}/users", tok)
    return d if st == 200 else []


def user_roles(tok, uid):
    st, d = _req("GET", f"/admin/realms/{REALM}/users/{quote(str(uid), safe='')}/role-mappings/realm", tok)
    return [r["name"] for r in d] if st == 200 and isinstance(d, list) else []


def find_user(tok, username):
    for u in users(tok):
        if u.get("username") == username:
            return u
    return None


def realm_role(tok, name):
    st, d = _req("GET", f"/admin/realms/{REALM}/roles/{quote(str(name), safe='')}", tok)
    return d if st == 200 else None


def assign_role(tok, uid, role_name):
    role = realm_role(tok, role_name)
    if not role:
        return f"role {role_name} not found"
    st, d = _req("POST", f"/admin/realms/{REALM}/users/{quote(str(uid), safe='')}/role-mappings/realm", tok, [role])
    return "ok" if st in (204, 201) else f"failed {st} {d}"


def create_user(tok, username, email, password, role=None):
    existing = find_user(tok, username)
    if existing and not os.environ.get("KC_RESET_EXISTING") == "1":
        print(f"user {username} already exists (id {existing['id'][:8]}) — لم تُغيَّر كلمته. "
              f"لإعادة تعيينها صراحةً: KC_RESET_EXISTING=1")
        return "exists"
    if existing:
        print(f"user {username} already exists (id {existing['id'][:8]}) — KC_RESET_EXISTING=1 ⇒ إعادة تعيين صريحة")
        uid = existing["id"]
    else:
        st, d = _req("POST", f"/admin/realms/{REALM}/users", tok, {
            "username": username, "email": email, "enabled": True,
            "emailVerified": True, "firstName": "Hirara", "lastName": "Ops"})
        if st not in (201, 204):
            return f"create failed {st} {d}"
        uid = find_user(tok, username)["id"]
        print(f"created user {username} (id {uid[:8]})")
    # set password (non-temporary so no email/action is required)
    st, d = _req("PUT", f"/admin/realms/{REALM}/users/{uid}/reset-password", tok,
                 {"type": "password", "value": password, "temporary": False})
    print("password set:", st)
    if role:
        print("grant role:", assign_role(tok, uid, role))
    return uid


def delete_user(tok, username):
    u = find_user(tok, username)
    if not u:
        return "not found"
    st, d = _req("DELETE", f"/admin/realms/{REALM}/users/{quote(str(u['id']), safe='')}", tok)
    return "deleted" if st in (204, 200) else f"failed {st} {d}"


def _password_from_input(argv_index=4):
    """كلمة المرور من KC_NEW_PASS أو إدخال مخفي — لا تُمرَّر في سطر الأوامر."""
    value = os.environ.get("KC_NEW_PASS", "").strip()
    if value:
        return value
    if len(sys.argv) > argv_index:
        print("تحذير: تمرير كلمة المرور في سطر الأوامر يكشفها في ps؛ استخدم KC_NEW_PASS أو الإدخال المخفي.")
        return sys.argv[argv_index]
    import getpass
    return getpass.getpass("new password: ")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "users"
    tok = token()
    if cmd == "users":
        for u in users(tok):
            print(f"  {u.get('username')} | {u.get('email')} | id={u.get('id')[:8]} "
                  f"| roles={user_roles(tok, u['id'])}")
    elif cmd == "roles":
        st, d = _req("GET", f"/admin/realms/{REALM}/roles", tok)
        print([r["name"] for r in d])
    elif cmd == "grant":
        u = find_user(tok, sys.argv[2])
        print(assign_role(tok, u["id"], sys.argv[3]) if u else "user not found")
    elif cmd == "create":
        create_user(tok, sys.argv[2], sys.argv[3], _password_from_input(4),
                    sys.argv[5] if len(sys.argv) > 5 else None)
    elif cmd == "delete":
        print(delete_user(tok, sys.argv[2]))
    else:
        print(__doc__)

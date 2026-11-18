#!/usr/bin/env python3
"""End-to-end proof that login works on the public domain.

Creates a temporary Keycloak user, logs in through https://seertify.qutb.dev,
calls /api/auth/me with the session cookie, then deletes the user.
Prints statuses only — never the password or tokens.
"""
import json, os, subprocess, sys, urllib.error, urllib.parse, urllib.request

BASE = "https://seertify.qutb.dev"
REALM = "ai-job-search"
KC = "http://127.0.0.1:8080"
UA = "Mozilla/5.0 (compatible; hermes-verify/1.0)"
EMAIL = "probe.tunnel@example.test"
PASSWORD = "Pr0be-Tunnel-9f2c!"


def kc_env():
    out = subprocess.run(["systemctl", "show", "keycloak", "-p", "Environment", "--no-pager"],
                         capture_output=True, text=True).stdout
    env = {}
    for part in out.split():
        if "=" in part:
            k, v = part.split("=", 1)
            env[k] = v.strip('"')
    return env


def req(url, data=None, headers=None, method=None, cookies=None, as_json=False):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    if cookies:
        h["Cookie"] = cookies
    body = None
    if data is not None:
        if as_json:
            body = json.dumps(data).encode()
            h.setdefault("Content-Type", "application/json")
        else:
            body = urllib.parse.urlencode(data).encode()
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    r = urllib.request.Request(url, data=body, headers=h, method=method or ("POST" if body else "GET"))
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.read().decode(errors="replace"), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), e.headers


def main():
    env = kc_env()
    user = env.get("KEYCLOAK_ADMIN", "admin")
    pw = env.get("KEYCLOAK_ADMIN_PASSWORD") or env.get("KC_BOOTSTRAP_ADMIN_PASSWORD")
    if not pw:
        print("no admin password"); return 1

    st, body, _ = req(f"{KC}/realms/master/protocol/openid-connect/token",
                      {"client_id": "admin-cli", "username": user, "password": pw,
                       "grant_type": "password"})
    if st != 200:
        print("admin token failed", st, body[:120]); return 1
    at = json.loads(body)["access_token"]
    H = {"Authorization": f"Bearer {at}", "Content-Type": "application/json"}

    # clean any leftover
    st, body, _ = req(f"{KC}/admin/realms/{REALM}/users?email={urllib.parse.quote(EMAIL)}", headers=H)
    for u in json.loads(body or "[]"):
        req(f"{KC}/admin/realms/{REALM}/users/{u['id']}", headers=H, method="DELETE")

    payload = {"username": EMAIL, "email": EMAIL, "firstName": "Probe", "lastName": "Tunnel",
               "enabled": True, "emailVerified": True, "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}]}
    st, body, _ = req(f"{KC}/admin/realms/{REALM}/users", payload, headers=H, as_json=True)
    print("create kc user:", st)
    if st not in (201, 409):
        print(body[:200]); return 1

    st, body, hdrs = req(f"{BASE}/api/auth/login", {"email": EMAIL, "password": PASSWORD}, as_json=True,
                         headers={"Content-Type": "application/json", "Origin": BASE, "Referer": BASE + "/"})
    print("POST /api/auth/login:", st, body[:160].replace(PASSWORD, "***"))
    parts = []
    for c in (hdrs.get_all("Set-Cookie") or []):
        first = c.split(";", 1)[0]
        if "=" in first:
            parts.append(first)
    cookie = "; ".join(parts)

    st2, body2, _ = req(f"{BASE}/api/auth/me", headers={"Accept": "application/json"}, cookies=cookie)
    print("GET /api/auth/me:", st2, body2[:200].replace(EMAIL, "<email>"))

    # cleanup
    st, body, _ = req(f"{KC}/admin/realms/{REALM}/users?email={urllib.parse.quote(EMAIL)}", headers=H)
    for u in json.loads(body or "[]"):
        req(f"{KC}/admin/realms/{REALM}/users/{u['id']}", headers=H, method="DELETE")
    print("cleaned up kc user")
    return 0 if (st == 200 and st2 == 200) else 1


if __name__ == "__main__":
    sys.exit(main())

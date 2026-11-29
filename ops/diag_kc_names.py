import os
#!/usr/bin/env python3
"""يعرض الاسم الأول/الأخير والسمات لكل مستخدم — لكشف الحسابات الناقصة."""
import json
import urllib.error
import urllib.parse
import urllib.request

def _kc_admin_credentials():
    """بيانات مدير Keycloak من البيئة فقط — لا قيم سرّية في الكود."""
    user = os.environ.get("KEYCLOAK_ADMIN_USER", "").strip()
    password = os.environ.get("KEYCLOAK_ADMIN_PASS", "").strip()
    if not user or not password:
        env_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        if os.path.isfile(env_file):
            for line in open(env_file, encoding="utf-8", errors="ignore"):
                if line.startswith("KEYCLOAK_ADMIN_USER=") and not user:
                    user = line.split("=", 1)[1].strip().strip('"').strip("'")
                elif line.startswith("KEYCLOAK_ADMIN_PASS=") and not password:
                    password = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not user or not password:
        raise SystemExit("KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASS missing in env/.env")
    return user, password


KC = "http://127.0.0.1:8080"
REALM = "ai-job-search"


def req(method, path, token=None, data=None, form=False):
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    r = urllib.request.Request(KC + path, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


st, tok = req("POST", "/realms/master/protocol/openid-connect/token", data={
    "client_id": "admin-cli", "username": ADMIN_USER, "password": ADMIN_PASS,
    "grant_type": "password"}, form=True)
token = tok["access_token"]

st, users = req("GET", f"/admin/realms/{REALM}/users?max=50", token)
print("═══ اكتمال بيانات المستخدمين ═══")
for u in users:
    fn, ln = u.get("firstName"), u.get("lastName")
    missing = [n for n, v in (("firstName", fn), ("lastName", ln)) if not (v or "").strip()]
    mark = "❌ ناقص: " + ", ".join(missing) if missing else "✅ مكتمل"
    print(f"  {u['username']:<30} email={u.get('email')}")
    print(f"      firstName={fn!r}  lastName={ln!r}   → {mark}")
    print(f"      attributes={u.get('attributes') or {}}")

print("\n═══ السمات الإلزامية المعرَّفة في الـRealm ═══")
st, prof = req("GET", f"/admin/realms/{REALM}/users/profile", token)
if isinstance(prof, dict):
    for a in prof.get("attributes", []):
        if a.get("required") or a.get("name") in ("email", "firstName", "lastName"):
            print(f"  {a.get('name'):<14} required={a.get('required')} permissions={a.get('permissions')}")
import os
#!/usr/bin/env python3
"""إثبات A/B لسبب رسالة "Account is not fully set up" وإصلاحها.

ينشئ مستخدماً تجريبياً بلا اسم أخير، ثم يجرّب الدخول بنفس مسار التطبيق
(password grant على client_id=job-search-app) في الحالتين:
  1. lastName إلزامي  → نتوقّع رسالة الخطأ
  2. lastName اختياري → نتوقّع نجاح الدخول
ثم يحذف المستخدم التجريبي وينظّف.
"""
import json
import sys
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
CLIENT = "job-search-app"
TEST_EMAIL = "zz-attr-test@example.invalid"
TEST_PASS = "Tmp-9f3Kq2!test"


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


def admin_token():
    st, d = req("POST", "/realms/master/protocol/openid-connect/token", data={
        "client_id": "admin-cli", "username": ADMIN_USER, "password": ADMIN_PASS,
        "grant_type": "password"}, form=True)
    return d["access_token"]


def try_login():
    st, d = req("POST", f"/realms/{REALM}/protocol/openid-connect/token", data={
        "client_id": CLIENT, "grant_type": "password",
        "username": TEST_EMAIL, "password": TEST_PASS, "scope": "openid"}, form=True)
    if st == 200 and isinstance(d, dict) and d.get("access_token"):
        return "نجح الدخول ✅", None
    msg = (d or {}).get("error_description") or (d or {}).get("error") or str(d)[:120]
    return "فشل ❌", msg


def set_lastname_required(token, required: bool):
    st, prof = req("GET", f"/admin/realms/{REALM}/users/profile", token)
    for a in prof.get("attributes", []):
        if a.get("name") == "lastName":
            if required:
                a["required"] = {"roles": ["user"]}
            else:
                a.pop("required", None)
    st, _ = req("PUT", f"/admin/realms/{REALM}/users/profile", token, data=prof)
    return st


token = admin_token()

# ── مستخدم تجريبي: بلا اسم أخير، مطابق لحساب مرام ──
st, users = req("GET", f"/admin/realms/{REALM}/users?email={urllib.parse.quote(TEST_EMAIL)}", token)
if users:
    req("DELETE", f"/admin/realms/{REALM}/users/{users[0]['id']}", token)

st, _ = req("POST", f"/admin/realms/{REALM}/users", token, data={
    "username": TEST_EMAIL, "email": TEST_EMAIL,
    "firstName": "اختبار", "lastName": "",
    "enabled": True, "emailVerified": True,
    "credentials": [{"type": "password", "value": TEST_PASS, "temporary": False}],
})
print(f"إنشاء مستخدم تجريبي (بلا اسم أخير): HTTP {st}")

try:
    print("\n── الحالة 1: lastName إلزامي (كما كان) ──")
    print(f"  set required → HTTP {set_lastname_required(token, True)}")
    ok, msg = try_login()
    print(f"  النتيجة: {ok}  {msg or ''}")

    print("\n── الحالة 2: lastName اختياري (بعد الإصلاح) ──")
    print(f"  set optional → HTTP {set_lastname_required(token, False)}")
    ok, msg = try_login()
    print(f"  النتيجة: {ok}  {msg or ''}")
finally:
    st, users = req("GET", f"/admin/realms/{REALM}/users?email={urllib.parse.quote(TEST_EMAIL)}", token)
    if users:
        req("DELETE", f"/admin/realms/{REALM}/users/{users[0]['id']}", token)
    print("\n🧹 حُذف المستخدم التجريبي، والإعداد النهائي: lastName اختياري.")

st, prof = req("GET", f"/admin/realms/{REALM}/users/profile", token)
print("\nالإعداد النهائي للملف الشخصي:")
for a in prof.get("attributes", []):
    if a.get("name") in ("email", "firstName", "lastName"):
        print(f"  {a.get('name'):<10} required={a.get('required')}")
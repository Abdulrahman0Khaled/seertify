import os
#!/usr/bin/env python3
"""فحص عميق لحساب مستخدم: الاعتمادات، الجلسات، والأدوار."""
import datetime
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
TARGET = sys.argv[1] if len(sys.argv) > 1 else "almaram_des@outlook.com"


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

st, users = req("GET", f"/admin/realms/{REALM}/users?email={urllib.parse.quote(TARGET)}", token)
if not users:
    sys.exit(f"لا يوجد مستخدم بالبريد {TARGET}")
u = users[0]
uid = u["id"]

print(f"═══ {u['username']} ═══")
print(f"  id            : {uid}")
print(f"  enabled       : {u.get('enabled')}")
print(f"  emailVerified : {u.get('emailVerified')}")
print(f"  requiredActions: {u.get('requiredActions') or []}")
ts = u.get("createdTimestamp")
if ts:
    print(f"  أُنشئ          : {datetime.datetime.fromtimestamp(ts / 1000, datetime.UTC):%Y-%m-%d %H:%M UTC}")

print("\n═══ الاعتمادات (كلمة المرور) ═══")
st, creds = req("GET", f"/admin/realms/{REALM}/users/{uid}/credentials", token)
if not creds:
    print("  ❌ لا توجد أي كلمة مرور لهذا الحساب — هذا سبب الرسالة")
else:
    for c in creds:
        print(f"  ✓ نوع: {c.get('type')} | أُنشئت: {c.get('createdDate')} | مؤقتة: {c.get('temporary')}")

print("\n═══ الأدوار ═══")
st, roles = req("GET", f"/admin/realms/{REALM}/users/{uid}/role-mappings/realm", token)
print("  " + (", ".join(r["name"] for r in roles) if roles else "(لا أدوار)"))

print("\n═══ الجلسات النشطة ═══")
st, sessions = req("GET", f"/admin/realms/{REALM}/users/{uid}/sessions", token)
print(f"  عدد الجلسات: {len(sessions or [])}")

print("\n═══ إعداد الملف الشخصي المطلوب (Unmanaged attributes) ═══")
st, prof = req("GET", f"/admin/realms/{REALM}/users/profile", token)
if isinstance(prof, dict):
    print(f"  unmanagedAttributePolicy: {prof.get('unmanagedAttributePolicy')}")
    missing = [a.get("name") for a in prof.get("attributes", []) if a.get("required")]
    print(f"  سمات إلزامية: {missing}")

print("\n═══ هل الحساب يستطيع الدخول فعلاً؟ (اختبار دخول مباشر) ═══")
st, res = req("POST", f"/realms/{REALM}/protocol/openid-connect/token", data={
    "client_id": "admin-cli", "username": u["username"], "password": "wrong-on-purpose",
    "grant_type": "password"}, form=True)
msg = (res or {}).get("error_description") if isinstance(res, dict) else str(res)[:120]
print(f"  HTTP {st} → {msg}")
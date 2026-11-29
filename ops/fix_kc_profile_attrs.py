import os
#!/usr/bin/env python3
"""يجعل حقل lastName غير إلزامي في ملف Keycloak (مع نسخة احتياطية قبل التعديل).

السبب: الـRealm يفرض email+firstName+lastName. لو أُنشئ حساب بلا اسم أخير
(كما يفعل التطبيق عند تركه فارغاً) يستحيل على المستخدم الدخول برسالة
"Account is not fully set up" — ولا توجد صفحة تُتيح له إصلاحها بنفسه.
"""
import json
import pathlib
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
BACKUP = pathlib.Path("/home/ubuntu/runtime/keycloak-user-profile-before.json")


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

st, prof = req("GET", f"/admin/realms/{REALM}/users/profile", token)
if not isinstance(prof, dict):
    raise SystemExit(f"تعذّر قراءة إعداد الملف الشخصي: {st} {prof}")

BACKUP.parent.mkdir(parents=True, exist_ok=True)
BACKUP.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"💾 نسخة احتياطية: {BACKUP}")

print("\nقبل التعديل:")
changed = False
for a in prof.get("attributes", []):
    if a.get("name") == "lastName":
        print(f"  lastName.required = {a.get('required')}")
        if "required" in a:
            a.pop("required")
            changed = True
    elif a.get("name") in ("email", "firstName"):
        print(f"  {a.get('name')}.required = {a.get('required')}  (نبقيه)")

if not changed:
    print("\n✅ لا تغيير مطلوب — lastName غير إلزامي أصلاً.")
else:
    st, res = req("PUT", f"/admin/realms/{REALM}/users/profile", token, data=prof)
    print(f"\nPUT /users/profile → HTTP {st}")
    if st not in (200, 204):
        raise SystemExit(f"فشل التعديل: {res}")

st, prof2 = req("GET", f"/admin/realms/{REALM}/users/profile", token)
print("بعد التعديل:")
for a in prof2.get("attributes", []):
    if a.get("name") in ("email", "firstName", "lastName"):
        print(f"  {a.get('name'):<10} required={a.get('required')}")
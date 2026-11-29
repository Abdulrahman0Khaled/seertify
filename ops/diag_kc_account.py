import os
#!/usr/bin/env python3
"""تشخيص رسالة Keycloak: Account is not fully set up."""
import json
import urllib.error
import urllib.parse
import urllib.request

KC = "http://127.0.0.1:8080"
REALM = "ai-job-search"
ADMIN_USER, ADMIN_PASS = _kc_admin_credentials()



def req(method, path, token=None, data=None, form=False):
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
if st != 200:
    raise SystemExit(f"فشل دخول الأدمن: {st} {tok}")
token = tok["access_token"]

print("═══ 1. المستخدمون وحالتهم ═══")
st, users = req("GET", f"/admin/realms/{REALM}/users?max=50", token)
for u in sorted(users, key=lambda x: x.get("createdTimestamp") or 0):
    print(f"  {u['username']:<28} verified={u.get('emailVerified')} enabled={u.get('enabled')}")
    print(f"      requiredActions = {u.get('requiredActions') or []}")
    print(f"      email = {u.get('email')}   id = {u['id']}")

print("\n═══ 2. الإجراءات المطلوبة المفروضة على الـRealm ═══")
st, ra = req("GET", f"/admin/realms/{REALM}/authentication/required-actions", token)
for a in ra or []:
    print(f"  {a['alias']:<24} enabled={a['enabled']} default={a['defaultAction']}")

print("\n═══ 3. إعدادات إرسال البريد (SMTP) ═══")
st, realm = req("GET", f"/admin/realms/{REALM}", token)
smtp = realm.get("smtpServer") or {}
print(f"  مضبوط؟ {'نعم' if smtp.get('host') else 'لا — لا يستطيع إرسال أي بريد'}")
for k in ("host", "port", "from", "user"):
    if smtp.get(k):
        print(f"    {k} = {smtp[k]}")

print("\n═══ 4. هل تسجيل الدخول يفرض إجراءً غير موجود في المسار؟ ═══")
st, flow = req("GET", f"/admin/realms/{REALM}/authentication/flows/browser/executions", token)
for e in flow or []:
    if e.get("requirement") in ("REQUIRED", "ALTERNATIVE"):
        print(f"  {e['displayName']:<40} {e['requirement']}  (provider={e.get('providerId')})")

#!/usr/bin/env python3
"""يتحقق: هل يعمل الذكاء الاصطناعي في وضع «السعودية فقط» أيضاً؟

يُنشئ حساباً مؤقتاً، يسجّل الدخول، ثم يبحث في LinkedIn بوضع السعودية باستعلام
صريح («محاسب») ويفحص هل النتائج تحمل تقييم الذكاء الاصطناعي (ai_score/الأسباب).
"""
import http.cookiejar
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"
USER, EMAIL = "e2e.ai.saudi", "e2e.ai.saudi@example.com"
OPS = "/home/ubuntu/ai-job-search/ops"
SPACES = "/home/ubuntu/ai-job-search/user_spaces"
PW = secrets.token_urlsafe(16)

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, payload=None, timeout=420):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "create", USER, EMAIL, PW, "admin"],
               capture_output=True, text=True, cwd=OPS)
st, _ = call("POST", "/api/auth/login", {"username": EMAIL, "password": PW})
print(f"تسجيل الدخول: {st}")
if st != 200:
    sys.exit("فشل الدخول — لا يمكن إكمال الفحص")

try:
    print("\n═══ بحث في 🇸🇦 LinkedIn — السعودية فقط باستعلام صريح: «محاسب» ═══")
    st, data = call("POST", "/api/search", {"portal": "linkedin_sa", "queries": ["محاسب"], "limit": 8})
    print(f"  HTTP: {st}")
    if st != 200:
        print(f"  الاستجابة: {data}")
    else:
        results = data.get("results") or []
        ai_meta = (data.get("ai") or {}).get("ranking") or {}
        print(f"  عدد النتائج: {len(results)}")
        print(f"  حالة الترتيب الذكي: {ai_meta}")
        scored = [j for j in results if isinstance(j.get("ai_score"), int)]
        print(f"  نتائج مُقيَّمة بالذكاء: {len(scored)} من {len(results)}")
        print("\n  أول النتائج (بالترتيب الذي يراه المستخدم):")
        for job in results[:5]:
            ai = job.get("ai_score")
            print(f"    • {str(job.get('title'))[:44]:<44} | {str(job.get('location'))[:26]:<26} | "
                  f"AI: {ai if ai is not None else '—'} | ملاءمة محلية: {job.get('fit_score')}")
            for reason in (job.get("ai_strengths") or [])[:1]:
                print(f"        ✅ {reason[:90]}")
            for gap in (job.get("ai_gaps") or [])[:1]:
                print(f"        ⚠️ {gap[:90]}")
finally:
    call("POST", "/api/auth/logout")
    subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "delete", USER],
                   capture_output=True, text=True, cwd=OPS)
    for entry in os.listdir(SPACES) if os.path.isdir(SPACES) else []:
        pass
    print("\n🧹 حُذف حساب الفحص")

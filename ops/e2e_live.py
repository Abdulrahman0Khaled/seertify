#!/usr/bin/env python3
"""End-to-end live test of the ai-job-search platform (login -> APIs -> AI -> logout).

Creates a temporary admin account, exercises the real HTTP surface, then deletes it.
"""
import http.cookiejar
import os
import json
import secrets
import subprocess
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"
TMP_USER = "e2e.admin.test"
TMP_EMAIL = "e2e.admin.test@example.com"
OPS = os.path.dirname(os.path.abspath(__file__))
PASSWORD = secrets.token_urlsafe(16)

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
results = []


def call(method, path, payload=None, expect=200):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with opener.open(req, timeout=180) as r:
            body = r.read().decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        status, body = "ERR", str(e)
    ok = status == expect
    snippet = body[:220].replace("\n", " ")
    results.append((f"{method} {path}", status, ok, snippet))
    print(f"{'✅' if ok else '❌'} {method} {path} -> {status} (expected {expect})")
    if not ok:
        print(f"     {snippet}")
    try:
        return status, json.loads(body)
    except Exception:
        return status, None


def kc(*args):
    p = subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", *args],
                       capture_output=True, text=True, cwd=OPS)
    return p.stdout.strip(), p.stderr.strip()




def main() -> int:
    print("=== 1. إنشاء حساب اختبار مؤقت ===")
    print(kc("create", TMP_USER, TMP_EMAIL, PASSWORD, "admin")[0])

    print("\n=== 2. مسار المصادقة ===")
    st, d = call("POST", "/api/auth/login", {"username": TMP_EMAIL, "password": PASSWORD})
    logged_in = st == 200
    call("GET", "/api/auth/me")
    st, ai = call("GET", "/api/ai/status")
    if ai:
        print(f"     AI: enabled={ai.get('enabled')} model={ai.get('model')} "
              f"limits={json.dumps(ai.get('limits'), ensure_ascii=False)[:120]}")
    call("GET", "/api/profile")

    print("\n=== 3. صلاحيات الأدمن ===")
    st, users = call("GET", "/api/admin/users")
    if isinstance(users, dict) and users.get("users") is not None:
        print(f"     عدد المستخدمين المرئيين للأدمن: {len(users['users'])}")

    print("\n=== 4. البحث الحقيقي في البوابات ===")
    st, search = call("POST", "/api/search",
                      {"portal": "freehire", "queries": "Python Developer", "limit": 5})
    job = None
    if isinstance(search, dict):
        jobs = search.get("results") or search.get("jobs") or []
        print(f"     نتائج: {len(jobs)} | بوابات: {search.get('portals')} "
              f"| مصادر فاشلة: {search.get('failed_sources') or search.get('errors') or 'لا شيء'}")
        if jobs:
            job = jobs[0]
            print(f"     أول وظيفة: {str(job.get('title'))[:60]} @ {str(job.get('company'))[:30]}")

    print("\n=== 5. مهمة ذكاء اصطناعي حقيقية ===")
    if job:
        st, ev = call("POST", "/api/evaluate", {"job": job})
        if isinstance(ev, dict):
            print(f"     ai.ok={ev.get('ai', {}).get('ok')} cached={ev.get('ai', {}).get('cached')} "
                  f"| المفتاح: {list(ev.keys())[:8]}")
    else:
        print("     تخطّيت: لا توجد وظيفة من البحث")

    print("\n=== 6. ذخيرة السوق ===")
    call("POST", "/api/market/insights", {"days": 30})

    print("\n=== 7. الخروج ===")
    call("POST", "/api/auth/logout")

    print("\n=== 8. تنظيف: حذف حساب الاختبار ===")
    print(kc("delete", TMP_USER)[0])

    passed = sum(1 for _, _, ok, _ in results if ok)
    print(f"\n===== النتيجة: {passed}/{len(results)} نداء ناجح =====")
    for name, status, ok, _ in results:
        if not ok:
            print(f"  فشل: {name} -> {status}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

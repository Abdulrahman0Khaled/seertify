#!/usr/bin/env python3
"""اختبار حيّ: بحث جدارات عبر المنصة (وظائف حكومية/رسمية سعودية)."""
import http.cookiejar
import json
import secrets
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"
USER, EMAIL = "e2e.jadarat", "e2e.jadarat@example.com"
OPS = "/home/ubuntu/ai-job-search/ops"
PW = secrets.token_urlsafe(14)

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, payload=None, timeout=180):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload else None,
                                 method=method, headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:250]


subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "create", USER, EMAIL, PW, "admin"], capture_output=True)
print("  login:", call("POST", "/api/auth/login", {"username": EMAIL, "password": PW})[0])

for query in ("teacher", "engineer", "محاسب"):
    started = time.time()
    status, data = call("POST", "/api/search", {"portal": "jadarat", "queries": [query], "limit": 10})
    print(f"\n═══ «{query}» → HTTP {status} في {time.time() - started:.1f}s ═══")
    if status != 200:
        print("  ", str(data)[:180])
        continue
    results = data.get("results") or []
    print(f"  النتائج: {len(results)}")
    for job in results[:5]:
        print(f"    • {str(job.get('title'))[:58]:<58} | {job.get('location')}")

subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "delete", USER], capture_output=True)
print("\n  🧹 حُذف حساب الفحص")

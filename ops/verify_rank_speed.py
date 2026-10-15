#!/usr/bin/env python3
"""يقيس زمن البحث ويرى الترتيب الحتمي الجديد (فوري، بلا استدعاء ذكاء)."""
import http.cookiejar
import json
import secrets
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5000"
USER, EMAIL = "e2e.rank.check", "e2e.rank.check@example.com"
OPS = "/home/ubuntu/ai-job-search/ops"
PW = secrets.token_urlsafe(14)

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, payload=None, timeout=300):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload else None,
                                 method=method, headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:200]


subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "create", USER, EMAIL, PW, "admin"], capture_output=True)
print("  login:", call("POST", "/api/auth/login", {"username": EMAIL, "password": PW})[0])

started = time.time()
status, data = call("POST", "/api/search", {"portal": "linkedin_sa", "queries": ["محاسب"], "limit": 8})
elapsed = time.time() - started
print(f"  بحث LinkedIn السعودية: HTTP {status} في {elapsed:.1f} ثانية")

if status == 200:
    results = data.get("results") or []
    print(f"  نتائج: {len(results)}")
    for job in results[:5]:
        print(f"    • {str(job.get('title'))[:36]:<36} | {str(job.get('location'))[:20]:<20} "
              f"| ترتيب {job.get('rank_score')} = أساس {job.get('fit_score')} + إشارات {job.get('rank_boost')}")

subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "delete", USER], capture_output=True)
print("  🧹 حُذف حساب الفحص")

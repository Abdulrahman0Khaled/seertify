#!/usr/bin/env python3
"""Confirm the live AI path: inspect the response envelope and the per-user usage ledger."""
import http.cookiejar
import os, json, secrets, sqlite3, subprocess, sys, urllib.request, urllib.error

BASE = "http://127.0.0.1:5000"
USER, EMAIL = "e2e.ai.probe", "e2e.ai.probe@example.com"
OPS = os.path.dirname(os.path.abspath(__file__))
PW = secrets.token_urlsafe(16)
SPACES = "/home/ubuntu/ai-job-search/user_spaces"

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=180) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200]


subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "create", USER, EMAIL, PW, "admin"],
               capture_output=True, text=True, cwd=OPS)
st, _ = call("POST", "/api/auth/login", {"username": EMAIL, "password": PW})
print("login:", st)

job = {
    "title": "Python Software Engineer",
    "company": "Square One Resources",
    "location": "London, UK",
    "description": "Build Python services. Required: Python, FastAPI, SQL. Preferred: AWS, Docker.",
}
st, res = call("POST", "/api/evaluate", {"job": job})
print("evaluate:", st)
if isinstance(res, dict):
    print("  ai envelope:", json.dumps(res.get("ai"), ensure_ascii=False))
    print("  scores:", {k: res.get(k) for k in ("fit_band", "confidence", "tech_score", "exp_score",
                                                "behavior_score", "career_score", "eligibility_gate")})

# per-user AI ledger
st, me = call("GET", "/api/auth/me")
uid = (me or {}).get("user", {}).get("id") if isinstance(me, dict) else None
print("user id:", uid)
if uid:
    try:
        con = sqlite3.connect(f"{SPACES}/{uid}/ai.sqlite3")
        for t in ("ai_usage", "ai_cache"):
            rows = con.execute(f"select * from {t}").fetchall()
            cols = [d[0] for d in con.execute(f"select * from {t} limit 1").description] if rows else []
            print(f"  {t}: {len(rows)} صف | {cols}")
            for r in rows[:3]:
                print("     ", dict(zip(cols, r)))
    except Exception as e:
        print("  ledger read failed:", e)

call("POST", "/api/auth/logout")
subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "delete", USER], capture_output=True, text=True, cwd=OPS)
print("cleanup: temp user deleted")

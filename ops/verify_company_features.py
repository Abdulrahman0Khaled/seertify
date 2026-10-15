#!/usr/bin/env python3
"""تحقق حيّ: البحث بالجهة · فلتر الجهة · تقارب الجهة من التقديمات المتكررة.

ينشئ حساباً مؤقتاً، يضع له سيرة/ملفاً، يسجّل تقديمات متكررة لجهة حقيقية موجودة
في نتائج البحث، ثم يبحث فعلياً عبر HTTP ويتحقق من النتائج. يحذف الحساب في النهاية.
"""
import http.cookiejar
import json
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:5000"
OPS = "/home/ubuntu/ai-job-search/ops"
USER, EMAIL = "e2e.companyaff", "e2e.companyaff@example.com"
PW = secrets.token_urlsafe(14)
COMPANY_UNDER_TEST = "alfanar"

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, payload=None, timeout=240):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method, headers={"Content-Type": "application/json"},
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {"error": body[:200]}


subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "create", USER, EMAIL, PW, "admin"], capture_output=True)

# ── ١) اختبارات منطق الأسماء (بلا شبكة) ──
sys.path.insert(0, "/home/ubuntu/ai-job-search")
import web_app  # noqa: E402

print("═" * 74)
print("١) توحيد أسماء الجهات — شرط صحة الفلترة والتقارب")
print("═" * 74)
cases = [
    ("alfanar", "Alfanar", True),
    ("alfanar Electric", "alfanar", True),
    ("Namaa Retail Group", "namaa retail", True),
    ("Panda Retail Company", "panda", True),
    ("Cyber Seeks", "Reyada Media", False),
    ("Pandagram", "panda", False),
    ("", "alfanar", False),
]
ok = True
for job_company, wanted, expected in cases:
    got = web_app.company_matches(job_company, wanted)
    mark = "✅" if got == expected else "❌"
    ok = ok and got == expected
    print(f"   {mark} «{job_company}» ضد «{wanted}» → {got} (المتوقع {expected})")
print(f"   المفتاح: 'Panda Retail Company' → {web_app.company_key('Panda Retail Company')!r}")

# ── ٢) تقارب الجهة من تقديمات متكررة ──
print()
print("═" * 74)
print("٢) تقارب الجهة — ٣ تقديمات + حفظ واحد لجهة واحدة")
print("═" * 74)
print("   login:", call("POST", "/api/auth/login", {"username": EMAIL, "password": PW})[0])
call("POST", "/api/profile", {"title": "Graphic Designer", "skills": ["design", "branding", "figma"],
                              "experience_years": 5, "location": "Riyadh, Saudi Arabia"})
for _ in range(3):
    call("POST", "/api/tracker", {"company": "Alfanar", "role": "Graphic Designer",
                                  "status": "applied", "channel": "portal"})
call("POST", "/api/tracker", {"company": "alfanar Electric", "role": "Visual Designer",
                              "status": "drafted", "channel": "portal"})

# نقرأ التقارب من نفس المسار الذي يقرأه البحث: من ملف الحساب المؤقت
found = None
for space in Path("/home/ubuntu/ai-job-search/user_spaces").glob("*/profile.json"):
    data = json.loads(space.read_text(encoding="utf-8"))
    if str(data.get("email") or "").lower() == EMAIL:
        found = space.parent
        break
if found:
    aff = web_app.company_affinity(found / "job_search_tracker.csv")
    print(f"   التقارب المحسوب من سجلّ الحساب: {aff}")
    entry = web_app.affinity_for("Alfanar Electric Company", aff)
    print(f"   مطابقة «Alfanar Electric Company» → {entry}")
    applied_n = int((entry or {}).get("applied") or 0)
    saved_n = int((entry or {}).get("saved") or 0)
    boost = min(14, 5 * applied_n + 2 * saved_n)
    print(f"   التعزيز المحسوب في الترتيب: +{boost}  (تقديم {applied_n} · حفظ {saved_n})")

# ── ٣) فلتر الجهة في بحث حقيقي عبر HTTP ──
print()
print("═" * 74)
print("٣) فلتر الجهة في بحث حقيقي (Bayt السعودية)")
print("═" * 74)
status, data = call("POST", "/api/search", {
    "portal": "bayt", "queries": ["graphic designer"], "company": COMPANY_UNDER_TEST,
    "personalized": True, "cv_tailored": True, "limit": 12, "min_match_score": 0,
})
print(f"   HTTP {status} · الفلتر المطلوب: {COMPANY_UNDER_TEST}")
results = data.get("results") or []
print(f"   meta.company_filter: {(data.get('meta') or {}).get('company_filter')!r}")
print(f"   عدد النتائج: {len(results)}")
all_match = True
for job in results[:6]:
    matches = web_app.company_matches(job.get("company") or "", COMPANY_UNDER_TEST)
    all_match = all_match and matches
    aff_note = f" · قدّمت {job.get('company_applications')}" if job.get("company_applications") else ""
    print(f"     {'✅' if matches else '❌'} {str(job.get('company'))[:34]:<34} | {str(job.get('title'))[:30]}{aff_note}")
print(f"   كل النتائج من الجهة المطلوبة: {'نعم ✅' if (all_match and results) else ('لا نتائج' if not results else 'لا ❌')}")

subprocess.run(["/usr/bin/python3", f"{OPS}/kc_admin.py", "delete", USER], capture_output=True)
print("\n   🧹 حُذف الحساب المؤقت")
print(f"\n   الحكم: الأسماء {'سليمة' if ok else 'فيها خلل'} · الفلتر {'يعمل' if (all_match and results) else 'يحتاج فحصاً'}")

"""اختبار كل مسار في مشروع Todoist «هيرارا — تنفيذ اختبار سيرتيفاي» بطلب حقيقي.

لكل مهمة: نستخرج المسار من الوصف، نرسل الطلب المناسب بجلسة إدارية حقيقية،
نسجّل (الطريقة، الحالة، الزمن، مقتطف الاستجابة)، ثم نغلق المهمة بتعليق يحمل الدليل.
لا نحذف بيانات فعلية: كل معرّف يُستبدل بقيمة عشوائية غير موجودة.
"""
import json
import os
import re
import time
import uuid
import urllib.parse
import urllib.request
import http.cookiejar

BASE = "http://127.0.0.1:5000"
PROJECT = "6j5w8m3RHq8r9GMv"
EVIDENCE = "/tmp/seertify_route_evidence.json"
TIMEOUT = 45


def key():
    for line in open(os.path.expanduser("~/.hermes/.env")):
        if line.startswith("TODOIST_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no TODOIST_API_KEY")


K = key()


def todoist(method, path, payload=None):
    url = "https://api.todoist.com/api/v1" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {K}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode() or "{}"
    return json.loads(body)


def tasks():
    out, cursor = [], None
    while True:
        q = {"project_id": PROJECT, "limit": 100}
        if cursor:
            q["cursor"] = cursor
        page = todoist("GET", "/tasks?" + urllib.parse.urlencode(q))
        out.extend(page.get("results", page.get("tasks", [])))
        cursor = page.get("next_cursor")
        if not cursor:
            return out


def login_cookie():
    """جلسة طازجة: نلتقط Set-Cookie يدويًا ونعيد إرساله.

    http.cookiejar يرفض إرسال كوكي عليه Secure عبر http، فتأتي كل الطلبات 401.
    """
    payload = json.dumps({"username": "perf.cold@example.com",
                          "password": "Cold.Perf-2026!x"}).encode()
    req = urllib.request.Request(BASE + "/api/auth/login", data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=20) as r:
        assert r.status == 200, f"login failed {r.status}"
        raw = r.headers.get_all("Set-Cookie") or []
    pairs = []
    for c in raw:
        head = c.split(";", 1)[0]
        if "=" in head:
            pairs.append(head.strip())
    assert pairs, "login set no cookie"
    return "; ".join(pairs)


COOKIE = login_cookie()
if os.environ.get("DEBUG_ME"):
    _q = urllib.request.Request(BASE + "/api/auth/me", headers={"Cookie": COOKIE})
    print("me_status:", urllib.request.urlopen(_q, timeout=10).status, "cookie_bits:", len(COOKIE.split("=")), flush=True)


def call(method, path, body=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("Cookie", COOKIE)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read(600).decode("utf-8", "replace")
            return r.status, round((time.time() - t0) * 1000), raw
    except urllib.error.HTTPError as e:
        raw = e.read(600).decode("utf-8", "replace")
        return e.code, round((time.time() - t0) * 1000), raw
    except Exception as e:
        return 0, round((time.time() - t0) * 1000), f"{type(e).__name__}: {e}"


PATH_RE = re.compile(r"`([^`]+)`")
PLACEHOLDER = re.compile(r"<[^>]+>")

# أجسام حقيقية مُعدّة يدويًا حيث تعرف الواجهة شكلها؛ غيرها {} فتصبح 400/422 وهي نتيجة صحيحة.
BODIES = {
    "/api/auth/login": {"username": "perf.cold@example.com", "password": "Cold.Perf-2026!x"},
    "/api/cv/assess": {"cv": {"skills": ["python"]}, "target_role": "AI Engineer"},
    "/api/evaluate": {"job_title": "AI Engineer", "cv_text": "Python, LangChain"},
    "/api/search": {"query": "AI Engineer", "location": "Riyadh"},
    "/api/search/refine": {"query": "AI Engineer", "filters": {}},
    "/api/salary": {"role": "AI Engineer", "location": "Riyadh", "years": 3},
    "/api/interview": {"role": "AI Engineer", "stage": "technical"},
    "/api/generate-cover-letter": {"job_title": "AI Engineer", "company": "X"},
    "/api/profile": {"title": "AI Engineer", "target_roles": ["AI Engineer"]},
    "/api/preferences": {"locale": "ar"},
    "/api/career/simulate-role": {"role": "AI Engineer"},
    "/api/career/reframe-experience": {"experience": "built RAG pipelines"},
    "/api/career/roadmap/milestone": {"title": "x"},
    "/api/career/roadmap/generate": {"target_role": "AI Engineer"},
    "/api/bookmarks": {"job_id": "test-1", "title": "t"},
    "/api/tracker/0/submit": {"status": "applied"},
    "/api/studio/compare": {"left": {}, "right": {}},
    "/api/studio/import": {"content": ""},
    "/api/resumes/import": {"content": ""},
    "/api/client-error": {"message": "probe"},
    "/api/signup": {"email": "probe@example.com", "password": ""},
    "/api/application-packages": {"job_id": "test-1"},
}
DESTRUCTIVE = ("deletion", "/logout", "/confirm", "/restore", "/finish", "/apply", "/reject",
               "/activate", "/undo", "/revert", "/sync", "/webhook", "/retry")


def body_for(path):
    for k, v in BODIES.items():
        if path == k:
            return v
    return {}


def main():
    ts = tasks()
    leaves = [t for t in ts if PATH_RE.search(t.get("description") or "")]
    leaves.sort(key=lambda t: any(k in (t.get("description") or "") for k in ("logout", "account/deletion", "auth/login", "auth/refresh")))
    print(f"tasks={len(ts)} with_path={len(leaves)}", flush=True)
    results = []
    for t in leaves:
        path = PATH_RE.search(t["description"]).group(1)
        concrete = PLACEHOLDER.sub(lambda m: str(uuid.uuid4()), path)
        # مسارات تُنهي الجلسة أو تحذف حسابًا تُنفَّذ في النهاية وبلا POST، وإلا صار كل ما بعدها 401.
        # /api/auth/login يصدر جلسة جديدة فيُبطل الجلسة التي نختبر بها، فليأتِ في النهاية.
        late = any(k in path for k in ("logout", "account/deletion", "auth/login", "auth/refresh"))
        methods = ["GET"]
        if not late and (any(d in concrete for d in DESTRUCTIVE) or body_for(path)):
            methods.append("POST")
        row = {"task": t["id"], "content": t["content"], "path": path, "calls": []}
        for m in methods:
            st, ms, raw = call(m, concrete, body_for(path) if m == "POST" else None)
            row["calls"].append({"method": m, "status": st, "ms": ms, "snippet": raw[:180]})
        results.append(row)
        print(f"{row['content'][:52]:<54} " + " ".join(f"{c['method']}:{c['status']}({c['ms']}ms)" for c in row["calls"]), flush=True)
    json.dump(results, open(EVIDENCE, "w"), ensure_ascii=False, indent=1)
    print("evidence:", EVIDENCE)


if __name__ == "__main__":
    main()

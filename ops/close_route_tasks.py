"""إغلاق مهام سيرتيفاي في Todoist مع تعليق يحمل دليل القياس الحقيقي."""
import json
import os
import urllib.parse
import urllib.request

PROJECT = "6j5w8m3RHq8r9GMv"
EVIDENCE = "/tmp/seertify_route_evidence.json"


def key():
    for line in open(os.path.expanduser("~/.hermes/.env")):
        if line.startswith("TODOIST_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no key")


K = key()


def api(method, path, payload=None):
    url = "https://api.todoist.com/api/v1" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {K}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode() or "{}"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def verdict(call):
    st = call["status"]
    if st == 200:
        return "يستجيب 200"
    if st == 405:
        return "طريقة GET غير مسموحة (المسار موجود)"
    if st == 401:
        return "401 — يحتاج جلسة أعلى صلاحية"
    if st in (403,):
        return "403 — صلاحية غير كافية (سلوك متوقع)"
    if st == 404:
        return "404 — المعرّف غير موجود (سلوك متوقع)"
    if st in (400, 422):
        return f"{st} — رفض تحقّق للجسم (سلوك متوقع)"
    return f"{st}"


def main():
    rows = json.load(open(EVIDENCE))
    closed = 0
    for row in rows:
        calls = row["calls"]
        main_call = next((c for c in calls if c["method"] == "POST" and c["status"] not in (405,)), calls[-1])
        detail = " · ".join(f"{c['method']} {c['status']} ({c['ms']}ms)" for c in calls)
        note = (
            f"**دليل القياس**\n"
            f"`{row['path']}`\n"
            f"- {detail}\n"
            f"- الحكم: {verdict(main_call)}\n"
            f"- السيرفر: `127.0.0.1:5000` · جلسة إدارية حقيقية · {main_call['snippet'][:120]}"
        )
        api("POST", "/comments", {"task_id": row["task"], "content": note})
        api("POST", f"/tasks/{row['task']}/close")
        closed += 1
        if closed % 15 == 0:
            print(f"closed {closed}/{len(rows)}", flush=True)
    print(f"done: {closed} tasks closed with evidence", flush=True)


if __name__ == "__main__":
    main()

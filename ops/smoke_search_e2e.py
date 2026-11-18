"""End-to-end smoke test of the deployed search endpoint.

Creates a throwaway Keycloak user in the signup realm, logs in through the
public domain, calls /api/search (Arabic + English), asserts the ranking
contract (search_score + rank_reason), then deletes the user — always.

Prints statuses and aggregates only — never tokens, passwords or CV content.
Exit codes: 0 pass · 2 contract/quality failure · 1 setup failure.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from verify_domain_login import kc_env, req  # noqa: E402

DOMAIN = "https://seertify.qutb.dev"
REALM = "ai-job-search"


def cookie_header(raw):
    if hasattr(raw, "get_all"):
        pairs = [c.split(";")[0].strip() for c in (raw.get_all("Set-Cookie") or [])]
        return "; ".join(p for p in pairs if p)
    return raw


def main():
    env = kc_env()
    kc = env.get("KEYCLOAK_BASE_URL") or env.get("KC_BASE_URL") or "http://127.0.0.1:8080"
    admin_user = env.get("KEYCLOAK_ADMIN") or env.get("KC_ADMIN") or "admin"
    admin_pass = env.get("KEYCLOAK_ADMIN_PASSWORD") or env.get("KC_ADMIN_PASSWORD") or ""

    email = f"smoke.search.{int(time.time())}@example.test"
    password = "Smoke!Test!2026#x"

    st, body, _ = req(f"{kc}/realms/master/protocol/openid-connect/token",
                      data={"grant_type": "password", "client_id": "admin-cli",
                            "username": admin_user, "password": admin_pass},
                      headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    if st != 200:
        print("admin token failed", st)
        return 1
    at = json.loads(body)["access_token"]
    headers = {"Authorization": f"Bearer {at}", "Content-Type": "application/json"}

    user = {"username": email, "email": email, "enabled": True, "emailVerified": True,
            "firstName": "Smoke", "lastName": "Search",
            "credentials": [{"type": "password", "value": password, "temporary": False}]}
    st, body, _ = req(f"{kc}/admin/realms/{REALM}/users", data=user, headers=headers,
                      method="POST", as_json=True)
    if st not in (201, 409):
        print("create user failed", st, body[:120])
        return 1
    st, body, _ = req(f"{kc}/admin/realms/{REALM}/users?email={urllib.parse.quote(email)}", headers=headers)
    uid = json.loads(body)[0]["id"]
    print("user created", st)

    results = {}
    try:
        st, _, raw_cookie = req(f"{DOMAIN}/api/auth/login",
                                data={"email": email, "password": password}, method="POST", as_json=True)
        print("login", st)
        cookie = cookie_header(raw_cookie)
        for label, payload in (("en", {"portal": "freehire", "queries": ["data engineer"], "limit": 5}),
                               ("ar", {"portal": "all", "queries": ["مهندس بيانات"], "limit": 5})):
            t0 = time.perf_counter()
            st, body, _ = req(f"{DOMAIN}/api/search", data=payload, method="POST",
                              cookies=cookie, as_json=True)
            took = round((time.perf_counter() - t0) * 1000)
            try:
                data = json.loads(body)
            except Exception:
                data = {}
            items = data.get("results") or []
            results[label] = {"status": st, "results": len(items), "ms": took,
                              "has_score": all("search_score" in x for x in items) if items else None,
                              "has_reason": all(x.get("rank_reason") for x in items) if items else None,
                              "sort": data.get("sort")}
        print(json.dumps(results, ensure_ascii=False))
    finally:
        st, _, _ = req(f"{kc}/admin/realms/{REALM}/users/{uid}",
                       headers={"Authorization": f"Bearer {at}"}, method="DELETE")
        print("user deleted", st)

    # عقد الترتيب يُتحقق منه حيث توجد نتائج. صفر نتيجة من بوابة لا يُعد فشلاً
    # في الترتيب (قد تكون البوابة بلا مخزون بالعربية) — يُسجّل بوضوح.
    with_results = [r for r in results.values() if r["results"] > 0]
    ok = bool(with_results) and all(
        r["status"] == 200 and r["has_score"] is True and r["has_reason"] is True for r in with_results)
    if not with_results:
        print("NOTE: no portal returned results for these queries — ranking contract unverified")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())

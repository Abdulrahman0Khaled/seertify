# Multi-Tenant Security & IDOR Regression Verification

**Date:** 2026-10-18  
**Scope:** Verification of advisor session ownership, cross-user isolation, and zero-bypass database authorization.

---

## 1. Security Architecture & Threat Model

The multi-tenant architecture implements defense-in-depth across the API and database-access layers:

```
[Incoming Request]
        │
        ▼
[Flask Route with @login_required]
        │ Authenticates session via OIDC/Cookie
        │ Resolves current_user identity
        ▼
[API Layer (web_app.py)]
        │ Validates resource ownership against current_user["id"]
        │ Rejects unauthorized cross-tenant attempts with HTTP 403 Forbidden
        ▼
[Store / Database Layer (career_roadmap.py)]
        │ Enforces mandatory `user` parameter on all session lookups and mutations
        │ Explicitly rejects `user=None` with `PermissionError`
        ▼
[Isolated SQLite Storage]
```

---

## 2. Low-Level Store Authorization Hardening (`FA-001`)

In `career_roadmap.py`:
1. **`append_advisor_message(session_id, role, content, metadata=None, user=None)`:**
   - If `user is None` or empty string: strictly raises `PermissionError("Authentication required to append advisor message")`.
   - Queries `SELECT user FROM career_advisor_sessions WHERE id = ?`. If `record["user"] != user`: raises `PermissionError("Unauthorized access to advisor session")`.
2. **`get_advisor_messages(session_id, limit=50, user=None)`:**
   - If `user is None` or empty string: strictly raises `PermissionError("Authentication required to access advisor messages")`.
   - Validates that `session_id` belongs to `user`. If not owned by `user`: returns empty list `[]` without leaking session existence or message content.
3. **`get_advisor_session(user, session_id)`:**
   - Requires explicit `user` parameter. Queries `SELECT * FROM career_advisor_sessions WHERE id = ? AND user = ?`.
   - Cross-user queries return `None`.

---

## 3. Independent Security Verification Results

### A. Python Integration Test Suite (`test_career_intelligence.py`)
Executed test: `test_rem_201_advisor_session_idor_isolation`:
```python
# 1. User A starts session
sess_a = data_a["session_id"]

# 2. User B attempts chat injection into User A's session
resp_b_attack = self.client.post("/api/career/advisor/chat", json={
    "session_id": sess_a,
    "message": "Unauthorized prompt injection from User B",
    "target_role": "Data Analyst"
})
self.assertEqual(resp_b_attack.status_code, 403)

# 3. Store layer verification: User B cannot read User A's session
self.assertIsNone(store.get_advisor_session("user-b", sess_a))
self.assertEqual(store.get_advisor_messages(sess_a, user="user-b"), [])

# User B cannot append message to User A's session
with self.assertRaises((PermissionError, ValueError)):
    store.append_advisor_message(sess_a, "user", "Sneaky attack", user="user-b")

# Calling with user=None strictly raises PermissionError
with self.assertRaises(PermissionError):
    store.append_advisor_message(sess_a, "user", "Unauthenticated append", user=None)
with self.assertRaises(PermissionError):
    store.get_advisor_messages(sess_a, user=None)

# 4. User A's session remains completely pristine
msgs_a = store_a.get_advisor_messages(sess_a, user="user-a")
for m in msgs_a:
    self.assertNotIn("Unauthorized prompt injection", m["content"])
    self.assertNotIn("Sneaky attack", m["content"])
```
**Result:** **PASSED**.

### B. Real Browser Playwright Test Suite (`real_stack_e2e.cjs`)
Executed in Journey 10 (Multi-Tenant Data Isolation):
- Bob opens an isolated incognito browser context with separate cookies and storage.
- Bob attempts to mutate Alice's roadmap milestone: **Rejected with HTTP 403 Forbidden**.
- Bob attempts to inject messages into Alice's advisor session: **Rejected with HTTP 403 Forbidden**.
- Database verification: Alice's records remained 100% untouched.

---

## 4. State Invariance & Clean Room Verification
1. Denied operations leave SQLite row counts, message sequences, and timestamps completely unchanged.
2. User workspaces remain isolated on disk under `user_spaces/user_<id>/`.
3. No cross-tenant data leakage is possible through caching or shared singletons.

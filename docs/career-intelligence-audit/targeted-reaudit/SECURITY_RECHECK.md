# Targeted Re-Audit — Security & Multi-Tenant Isolation Recheck (`FA-001`)

## 1. Scope of Security Re-Audit

This recheck independently evaluated **Finding `FA-001` (`REM-201`)** — Cross-User Advisor Session Exposure (IDOR) across:
1. Flask HTTP endpoint `/api/career/advisor/chat` (`web_app.py:3489-3602`)
2. SQLite persistence methods in `CareerIntelligenceStore` (`career_roadmap.py:394-496`)
3. Playwright full-stack security journey (`tests/real_stack_e2e.cjs:243-257`)

---

## 2. What Was Fixed & Verified

### 2.1 HTTP Endpoint Ownership Enforcement (`web_app.py:3512-3522`)
When an authenticated user (`user["id"] = "bob"`) supplies an existing `session_id` owned by another user (`"alice"`):
1. `api_career_advisor_chat` calls `store.get_advisor_session(user["id"], session_id)` which queries:
   ```sql
   SELECT * FROM advisor_sessions WHERE id=? AND user=?
   ```
2. When that returns `None`, `web_app.py` checks if the `session_id` exists in `advisor_sessions` belonging to another user (`other_sess["user"] != user["id"]`).
3. If owned by another user, `web_app.py` immediately returns **HTTP `403 FORBIDDEN`** (`{"error": "Unauthorized access to advisor session", "code": "FORBIDDEN"}`) before reading messages or appending any message.
4. Independent verification confirmed that Alice's session rows in `advisor_sessions` remain completely unmutated after Bob's `403` attempt.

### 2.2 Explicit `user` Parameter on Store Methods (`career_roadmap.py:394-465`)
- `get_advisor_session(self, user: str, session_id: str)` enforces `WHERE id=? AND user=?`.
- `get_or_create_advisor_session(self, user: str, session_id: Optional[str] = None, ...)` enforces `WHERE id=? AND user=?`; if `session_id` belongs to another user, it raises `PermissionError("Unauthorized access to advisor session")`.
- `append_advisor_message(self, session_id: str, role: str, content: str, ..., user: Optional[str] = None)` enforces `WHERE id=? AND user=?` **when `user` is provided**, raising `PermissionError` on mismatch.

---

## 3. Residual Security Gaps Requiring Closure (`PARTIALLY FIXED`)

### 3.1 Residual Defect 1 — `user` Parameter Is Still Optional (`None` Default) in `append_advisor_message` and `get_advisor_messages`
In `career_roadmap.py`:
- Line `446`:
  ```python
  def append_advisor_message(self, session_id: str, role: str, content: str, metadata: Optional[Dict[str, Any]] = None, user: Optional[str] = None) -> bool:
  ```
- Line `474`:
  ```python
  def get_advisor_messages(self, session_id: str, limit: int = 12, user: Optional[str] = None) -> List[Dict[str, Any]]:
  ```
When `user=None` (the default), both methods execute `SELECT messages_json FROM advisor_sessions WHERE id=?` **without** `AND user=?`.

**Independent Reproduction Evidence:**
```text
store.get_advisor_messages(alice_sid) without user arg:
  -> [{'role': 'user', 'content': 'Alice private salary question', 'timestamp': '2026-10-18T10:36:14.706458+00:00', 'metadata': {}}]
store.append_advisor_message(alice_sid, 'user', 'Unauthenticated/default-arg injection') without user arg:
  -> True (mutates Alice's session!)
```
Per `IMPLEMENTATION_AGENT_HANDOFF.md` (`REM-201`):
> *"In `career_roadmap.py`, update `get_or_create_advisor_session`, `append_advisor_message`, and `get_advisor_messages` to require `user: str` and filter every `SELECT` and `UPDATE` by `WHERE id = ? AND user = ?`."*

Making `user` optional with `None` default violates the defense-in-depth requirement at the data-access layer.

### 3.2 Residual Defect 2 — Playwright E2E Suite (`tests/real_stack_e2e.cjs`) Does Not Test Advisor Session Isolation
In `tests/real_stack_e2e.cjs` (Journey 10, lines `243-257`), the E2E test only sends a cross-user `POST /api/career/roadmap/milestone` request and never tests cross-user `POST /api/career/advisor/chat` with User A's `session_id`.

---

## 4. Mandatory Remediation to Close `FA-001`
1. In `career_roadmap.py`, make `user: str` a **required** parameter (or raise `PermissionError`/`ValueError` whenever `not user`) in both `append_advisor_message` and `get_advisor_messages`, so no caller can ever read or mutate `advisor_sessions` without an explicit `WHERE id=? AND user=?` filter.
2. In `tests/real_stack_e2e.cjs` (Journey 10), add an E2E assertion where User B (`attacker_user_999`) attempts `POST /api/career/advisor/chat` with User A's `session_id`, verifying HTTP `403` and verifying that User A's session message count is unchanged.


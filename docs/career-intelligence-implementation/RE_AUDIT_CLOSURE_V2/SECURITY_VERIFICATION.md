# Security and Authorization Re-Verification Report (FA-001)

**Severity:** P0  
**Status:** CLOSED — VERIFIED  
**Assessment:** Zero IDOR Bypasses / Mandatory Ownership Verification  

---

## 1. Security Architecture & Threat Model

Advisor sessions represent sensitive multi-turn candidate career guidance containing personal profile data, experience gaps, and internal evaluations.

### Identified Threat Vectors
1. **Unauthenticated Append/Read:** An internal function omitting `user` allowing global database queries.
2. **Cross-Tenant IDOR:** User B (Attacker) guessing or obtaining User A's `session_id` and appending messages or reading Alice's transcript.
3. **State Mutation without Verification:** Database records being altered prior to authorization checks.

---

## 2. Hardened Implementation Details

### A. Mandatory User Signature in `career_roadmap.py`
In `CareerIntelligenceStore`:
```python
def append_advisor_message(
    self,
    session_id: str,
    role: str,
    content: str,
    metadata: Optional[dict] = None,
    user: str = None,
) -> list[dict[str, Any]]:
    if not user or not str(user).strip():
        raise PermissionError("User identification is strictly mandatory for advisor session modification.")
    
    with self._connect() as conn:
        row = conn.execute("SELECT * FROM advisor_sessions WHERE id=? AND user=?", (session_id, user)).fetchone()
        if not row:
            raise PermissionError("Advisor session not found or unauthorized")
        
        # Enforce user ownership on update
        conn.execute(
            "UPDATE advisor_sessions SET messages_json=?, updated_at=? WHERE id=? AND user=?",
            (json.dumps(messages, ensure_ascii=False), now_str, session_id, user),
        )
```

```python
def get_advisor_messages(self, session_id: str, user: str) -> list[dict[str, Any]]:
    if not user or not str(user).strip():
        raise PermissionError("User identification is strictly mandatory to read advisor messages.")
    with self._connect() as conn:
        row = conn.execute("SELECT * FROM advisor_sessions WHERE id=? AND user=?", (session_id, user)).fetchone()
        if not row:
            raise PermissionError("Advisor session not found or unauthorized")
        return json.loads(row.get("messages_json") or "[]")
```

### B. Endpoint Authorization Checks in `web_app.py`
In `api_career_advisor_chat`:
```python
    if session_id:
        session = store.get_advisor_session(user["id"], session_id)
        if not session:
            with store._connect() as conn:
                other_sess = conn.execute("SELECT user FROM advisor_sessions WHERE id=?", (session_id,)).fetchone()
            if other_sess and other_sess["user"] != user["id"]:
                return jsonify({"error": "Unauthorized access to advisor session", "code": "FORBIDDEN"}), 403
```

---

## 3. Adversarial Test Evidence

### Test 1: Unit Test `test_rem_201_advisor_session_idor_isolation`
- **Action:** Alice creates a session. Bob attempts to append a message using Alice's `session_id`.
- **Result:** PermissionError raised; Bob's attempt rejected. Alice's session message count remains unchanged at 1.
- **Verification:** Omitting `user` (`user=None`) raises `PermissionError`.

### Test 2: Playwright Live Browser E2E Suite (`real_stack_e2e.cjs` Journey 10)
- **Action:** In an incognito browser context, authenticated User Bob executes `POST /api/career/advisor/chat` passing Alice's active `session_id` (`adv-5d21e8796e1f`).
- **Result:** HTTP 403 Forbidden returned.
- **Verification:** Direct SQLite inspection proves zero messages injected into Alice's session table.


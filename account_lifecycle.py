"""دورة حياة الحساب: حذف بفترة سماح ٣٠ يوماً، مع استعادة، ثم محو نهائي.

البيانات تُحفظ في ملف JSON لكل مستخدم داخل `user_spaces/.lifecycle/`.
الحذف النهائي يمسّ Keycloak وبيانات المستخدم على القرص، ولذلك لا يُنفَّذ
إلا بعد انقضاء المهلة، وبطلب من مهمة مجدولة منفصلة (لا من الطلب الحي).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import requests

GRACE_DAYS = 30
GRACE_SECONDS = GRACE_DAYS * 24 * 3600


class LifecycleError(RuntimeError):
    """فشل تشغيلي يمكن عرضه للمستخدم دون كشف تفاصيل المزوّد."""


def _root(base: Path | None = None) -> Path:
    root = Path(base) if base else Path(os.environ.get("USER_SPACES", Path(__file__).resolve().parent / "user_spaces"))
    folder = root / ".lifecycle"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder


def _record_path(user_id: str, base: Path | None = None) -> Path:
    safe = "".join(ch for ch in str(user_id) if ch.isalnum() or ch in "-_")[:80]
    if not safe:
        raise LifecycleError("معرّف مستخدم غير صالح")
    return _root(base) / f"{safe}.json"


def _keycloak():
    base = os.environ.get("KEYCLOAK_URL", "http://127.0.0.1:8080").rstrip("/")
    realm = os.environ.get("KEYCLOAK_REALM", "ai-job-search")
    client_id = os.environ.get("KEYCLOAK_SIGNUP_CLIENT_ID", "")
    secret = os.environ.get("KEYCLOAK_SIGNUP_CLIENT_SECRET", "")
    if not client_id or not secret:
        raise LifecycleError("خدمة إدارة الحسابات غير مهيّأة")
    try:
        response = requests.post(
            f"{base}/realms/{realm}/protocol/openid-connect/token",
            data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret},
            timeout=10)
        token = response.json().get("access_token") if response.status_code == 200 else None
    except (requests.RequestException, ValueError):
        token = None
    if not isinstance(token, str) or not token:
        raise LifecycleError("تعذّر الوصول إلى خدمة الحسابات")
    return base, realm, token


def _find_user(email: str) -> dict[str, Any] | None:
    base, realm, token = _keycloak()
    response = requests.get(
        f"{base}/admin/realms/{realm}/users",
        headers={"Authorization": f"Bearer {token}"},
        params={"email": email, "exact": "true", "max": 2},
        timeout=10)
    if response.status_code != 200:
        raise LifecycleError("تعذّر قراءة حالة الحساب")
    items = response.json()
    if not isinstance(items, list):
        return None
    for item in items:
        if str(item.get("email", "")).casefold() == email.casefold():
            return item
    return None


def _set_enabled(keycloak_id: str, enabled: bool) -> None:
    base, realm, token = _keycloak()
    response = requests.put(
        f"{base}/admin/realms/{realm}/users/{keycloak_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"enabled": enabled}, timeout=10)
    if response.status_code not in (200, 204):
        raise LifecycleError("تعذّر تحديث حالة الحساب")


def status(user_id: str, base: Path | None = None) -> dict[str, Any]:
    path = _record_path(user_id, base)
    if not path.is_file():
        return {"pending": False}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pending": False}
    return {
        "pending": True,
        "requested_at": record.get("requested_at"),
        "purge_at": record.get("purge_at"),
        "days_left": max(0, int((float(record.get("purge_at", 0)) - time.time()) // 86400)),
    }


def request_deletion(user_id: str, email: str, base: Path | None = None) -> dict[str, Any]:
    current = status(user_id, base)
    if current.get("pending"):
        return current
    user = _find_user(email)
    if not user or not user.get("id"):
        raise LifecycleError("لم يُعثر على الحساب")
    now = time.time()
    record = {
        "user_id": user_id,
        "email": email,
        "keycloak_id": user["id"],
        "requested_at": now,
        "purge_at": now + GRACE_SECONDS,
    }
    _set_enabled(user["id"], False)
    path = _record_path(user_id, base)
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return status(user_id, base)


def cancel_deletion(user_id: str, base: Path | None = None) -> dict[str, Any]:
    path = _record_path(user_id, base)
    if not path.is_file():
        return {"pending": False}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        return {"pending": False}
    keycloak_id = str(record.get("keycloak_id") or "")
    if keycloak_id:
        _set_enabled(keycloak_id, True)
    path.unlink(missing_ok=True)
    return {"pending": False}


def purge_due(now: float | None = None, base: Path | None = None) -> list[str]:
    """يمحو الحسابات التي انقضت مهلتها. يُشغّل من مهمة مجدولة فقط."""
    now = time.time() if now is None else now
    purged: list[str] = []
    for path in sorted(_root(base).glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if float(record.get("purge_at", 0)) > now:
            continue
        keycloak_id = str(record.get("keycloak_id") or "")
        if keycloak_id:
            try:
                base_url, realm, token = _keycloak()
                requests.delete(f"{base_url}/admin/realms/{realm}/users/{keycloak_id}",
                                headers={"Authorization": f"Bearer {token}"}, timeout=10)
            except (requests.RequestException, LifecycleError):
                continue
        user_dir = Path(os.environ.get("USER_SPACES", Path(__file__).resolve().parent / "user_spaces")) / str(record.get("user_id", ""))
        if user_dir.is_dir() and user_dir.parent.name == "user_spaces":
            shutil.rmtree(user_dir, ignore_errors=True)
        path.unlink(missing_ok=True)
        purged.append(str(record.get("user_id", "")))
    return purged

"""Public registration using a dedicated, restricted Keycloak service account."""
import math
import re
import threading
import time
from collections import deque
from urllib.parse import quote

import requests
from flask import jsonify, request


class SignupLimiter:
    def __init__(self):
        self.attempts = {}
        self.lock = threading.Lock()

    def consume(self, ip):
        now = time.monotonic()
        with self.lock:
            for key in list(self.attempts):
                hits = self.attempts[key]
                while hits and hits[0] <= now - 3600:
                    hits.popleft()
                if not hits:
                    del self.attempts[key]
            hits = self.attempts.setdefault(ip, deque())
            if len(hits) >= 5:
                return max(1, math.ceil(3600 - (now - hits[0])))
            hits.append(now)
        return 0


def validate_signup(data):
    if not isinstance(data, dict):
        raise ValueError("أرسل البريد الإلكتروني وكلمة المرور والاسم بصيغة صحيحة.")
    email, password, name = (data.get(key) for key in ("email", "password", "full_name"))
    if not all(isinstance(value, str) for value in (email, password, name)):
        raise ValueError("البريد الإلكتروني وكلمة المرور والاسم مطلوبة.")
    email = email.strip().lower()
    name = " ".join(name.split())
    local, sep, domain = email.rpartition("@")
    labels = domain.split(".")
    if (len(email) > 254 or not sep or not 1 <= len(local) <= 64
            or not re.fullmatch(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+", local)
            or local.startswith(".") or local.endswith(".") or ".." in local
            or len(labels) < 2 or not re.fullmatch(r"[a-z]{2,63}", labels[-1])
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)):
        raise ValueError("أدخل بريداً إلكترونياً صحيحاً.")
    if not 8 <= len(password) <= 1024 or not password.strip() or any(ord(c) < 32 for c in password):
        raise ValueError("يجب أن تتكون كلمة المرور من 8 أحرف على الأقل، وبحد أقصى 1024 حرفاً.")
    if not name or len(name) > 200 or any(ord(c) < 32 for c in data["full_name"]):
        raise ValueError("أدخل اسماً غير فارغ لا يتجاوز 200 حرف.")
    return email, password, name


def register_signup(app, *, keycloak_url, realm, client_id, client_secret):
    limiter = SignupLimiter()
    app.extensions["signup_limiter"] = limiter
    realm_path = quote(realm, safe="")
    base = keycloak_url.rstrip("/")

    @app.post("/api/signup")
    def signup():
        # Use the socket peer; arbitrary forwarding headers must not bypass limits.
        retry_after = limiter.consume(request.remote_addr or "unknown")
        if retry_after:
            return jsonify(error="تجاوزت الحد المسموح: 5 محاولات في الساعة. حاول لاحقاً."), 429, {"Retry-After": str(retry_after)}
        if request.content_length and request.content_length > 8192:
            return jsonify(error="طلب التسجيل أكبر من الحد المسموح."), 413
        try:
            email, password, name = validate_signup(request.get_json(silent=True))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        unavailable = {"error": "خدمة التسجيل غير متاحة حالياً. حاول لاحقاً."}
        if not client_id or not client_secret:
            return jsonify(unavailable), 503
        try:
            token_response = requests.post(
                f"{base}/realms/{realm_path}/protocol/openid-connect/token",
                data={"grant_type": "client_credentials", "client_id": client_id,
                      "client_secret": client_secret}, timeout=10)
            if token_response.status_code != 200:
                return jsonify(unavailable), 503
            token = token_response.json().get("access_token")
            if not isinstance(token, str) or not token:
                return jsonify(unavailable), 503
            first, _, last = name.partition(" ")
            created = requests.post(
                f"{base}/admin/realms/{realm_path}/users",
                headers={"Authorization": f"Bearer {token}"},
                json={"username": email, "email": email, "enabled": True,
                      "emailVerified": False, "firstName": first, "lastName": last,
                      "credentials": [{"type": "password", "value": password, "temporary": False}]},
                timeout=10)
            if created.status_code == 409:
                return jsonify(error="هذا البريد الإلكتروني مسجل بالفعل. سجّل الدخول إلى حسابك."), 409
            if created.status_code == 400:
                return jsonify(error="تعذر إنشاء الحساب. تحقق من البيانات ومتطلبات كلمة المرور."), 400
            if created.status_code != 201:
                return jsonify(unavailable), 503

            # أرسل رابط تحقق البريد (best-effort: فشل البريد لا يُفشل التسجيل).
            verification_sent = False
            location = created.headers.get("Location", "") if hasattr(created.headers, "get") else ""
            if not isinstance(location, str) or not location.startswith("http"):
                location = ""
            user_id = location.rstrip("/").rsplit("/", 1)[-1] if location else ""
            if user_id:
                try:
                    sent = requests.put(
                        f"{base}/admin/realms/{realm_path}/users/{user_id}/execute-actions-email",
                        headers={"Authorization": f"Bearer {token}"},
                        params={"lifespan": 86400},
                        json=["VERIFY_EMAIL"],
                        timeout=10)
                    verification_sent = sent.status_code in (200, 204)
                except requests.RequestException:
                    verification_sent = False
        except (requests.RequestException, ValueError, AttributeError):
            # Do not log provider bodies or exceptions containing credentials.
            return jsonify(unavailable), 503
        return jsonify(success=True, verification_sent=verification_sent), 201

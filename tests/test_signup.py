"""Public registration contract, abuse limits, and credential privacy."""
import tests

import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import requests
from flask import Flask

from signup_routes import SignupLimiter, register_signup
from web_observability import _request_body


class SignupTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True
        register_signup(self.app, keycloak_url="http://keycloak.invalid", realm="jobs",
                        client_id="signup-service", client_secret="test-only-secret")
        self.client = self.app.test_client()
        self.payload = {"email": " Candidate@Example.com ", "password": "test-password-123",
                        "full_name": "  اسم   المستخدم  "}
        self.provider = patch("signup_routes.requests.post")
        self.post = self.provider.start()
        self.addCleanup(self.provider.stop)
        self.post.side_effect = [Mock(status_code=200, json=Mock(return_value={"access_token": "service-token"})),
                                 Mock(status_code=201)]

    def test_success_creates_user_with_service_credentials(self):
        response = self.client.post("/api/signup", json=self.payload)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json.get("success"))
        self.assertIn("verification_sent", response.json)
        token_call, create_call = self.post.call_args_list
        self.assertEqual(token_call.kwargs["data"], {"grant_type": "client_credentials",
                         "client_id": "signup-service", "client_secret": "test-only-secret"})
        user = create_call.kwargs["json"]
        self.assertEqual(user["email"], "candidate@example.com")
        self.assertEqual(user["username"], "candidate@example.com")
        self.assertEqual(user["firstName"] + " " + user["lastName"], "اسم المستخدم")
        self.assertFalse(user["emailVerified"])
        self.assertEqual(user["credentials"], [{"type": "password", "value": self.payload["password"], "temporary": False}])
        self.assertEqual(create_call.kwargs["headers"]["Authorization"], "Bearer service-token")

    def test_duplicate_email_has_clear_message(self):
        self.post.side_effect = [Mock(status_code=200, json=Mock(return_value={"access_token": "token"})),
                                 Mock(status_code=409)]
        response = self.client.post("/api/signup", json=self.payload)
        self.assertEqual(response.status_code, 409)
        self.assertIn("مسجل بالفعل", response.json["error"])

    def test_weak_password_is_rejected_before_provider(self):
        self.payload["password"] = "short"
        response = self.client.post("/api/signup", json=self.payload)
        self.assertEqual(response.status_code, 400)
        self.post.assert_not_called()

    def test_invalid_payloads_are_rejected(self):
        for value in ([], None, {"email": []}, dict(self.payload, full_name="  "),
                      dict(self.payload, email="a..b@example.com"), dict(self.payload, email="x@-bad.com"),
                      dict(self.payload, email="x@example"), dict(self.payload, password=12345678)):
            with self.subTest(value=value):
                self.app.extensions["signup_limiter"].attempts.clear()
                self.assertEqual(self.client.post("/api/signup", json=value).status_code, 400)
        self.post.assert_not_called()

    def test_five_attempts_per_ip_and_forwarded_headers_cannot_bypass(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/api/signup", json={}).status_code, 400)
        response = self.client.post("/api/signup", json=self.payload, headers={"X-Forwarded-For": "192.0.2.2"})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.assertIn("5", response.json["error"])
        self.assertEqual(self.client.post("/api/signup", json={}, environ_overrides={"REMOTE_ADDR": "192.0.2.3"}).status_code, 400)
        self.post.assert_not_called()

    def test_limit_expires_and_concurrent_attempts_are_atomic(self):
        limiter = SignupLimiter()
        with patch("signup_routes.time.monotonic", return_value=100):
            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(lambda _: limiter.consume("ip"), range(20)))
        self.assertEqual(results.count(0), 5)
        with patch("signup_routes.time.monotonic", return_value=3700):
            self.assertEqual(limiter.consume("ip"), 0)
            self.assertEqual(len(limiter.attempts["ip"]), 1)

    def test_provider_errors_never_expose_credentials(self):
        for result in (requests.Timeout("password=test-password-123"), Mock(status_code=401),
                       Mock(status_code=200, json=Mock(return_value={})),
                       Mock(status_code=200, json=Mock(side_effect=ValueError("private")))):
            self.app.extensions["signup_limiter"].attempts.clear()
            self.post.side_effect = result if isinstance(result, Exception) else None
            self.post.return_value = result
            response = self.client.post("/api/signup", json=self.payload)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn(self.payload["password"], response.get_data(as_text=True))
            self.assertNotIn("test-only-secret", response.get_data(as_text=True))

    def test_signup_request_body_is_omitted_from_telemetry(self):
        with self.app.test_request_context("/api/signup", method="POST", json=self.payload):
            self.assertEqual(_request_body(), {"omitted": "authentication body"})

    def test_real_application_route_and_ui_are_connected(self):
        import web_app
        self.assertIn("/api/signup", {rule.rule for rule in web_app.app.url_map.iter_rules()})
        # الصفحة العامة تعرض التعريف أولاً، والتطبيق ونموذج التسجيل على /?app=1
        response = web_app.app.test_client().get("/?app=1")
        page = response.get_data(as_text=True)
        self.assertIn('id="signupForm"', page)
        self.assertIn("await handleLogin({preventDefault() {}})", page)
        self.assertIn("أنشئ حساباً جديداً", page)


if __name__ == "__main__":
    unittest.main()

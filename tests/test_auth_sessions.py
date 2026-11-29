"""Regression coverage for persistent Keycloak browser authentication."""

import tests  # Isolate telemetry before importing monitored application code.

import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import rsa

import web_app


class AuthSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state_dir = Path(self.directory.name) / "auth"
        self.store = web_app._AuthSessionStore(self.state_dir)
        self.original_config = {
            key: web_app.app.config[key]
            for key in ("TESTING", "SESSION_COOKIE_SECURE", "AUTH_REFRESH_EARLY_SECONDS")
        }
        web_app.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False, AUTH_REFRESH_EARLY_SECONDS=60)
        self.addCleanup(web_app.app.config.update, self.original_config)
        for patcher in (
            patch.object(web_app, "_AUTH_STORE", self.store),
            patch.object(web_app, "USER_SPACES", Path(self.directory.name) / "users"),
            patch.object(web_app._JWKS_CLIENT, "get_signing_key_from_jwt", return_value=SimpleNamespace(key=self.key.public_key())),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = web_app.app.test_client()

    def token(self, *, lifetime=300, subject="candidate-123", issuer=None, client=None, key=None, email="candidate@example.com", roles=None):
        now = int(time.time())
        return jwt.encode(
            {
                "sub": subject,
                "iss": issuer or web_app.KEYCLOAK_ISSUER_URL,
                "azp": client or web_app.KEYCLOAK_CLIENT_ID,
                "iat": now - 120,
                "exp": now + lifetime,
                "name": "Candidate",
                "email": email,
                "realm_access": {"roles": roles or []},
            },
            key or self.key,
            algorithm="RS256",
        )

    def token_response(self, access_token=None, refresh_token="refresh-initial"):
        return Mock(status_code=200, json=Mock(return_value={
            "access_token": access_token or self.token(),
            "refresh_token": refresh_token,
            "refresh_expires_in": 3600,
        }))

    def login(self, token=None):
        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response(token)):
            response = self.client.post("/api/auth/login", json={"email": "candidate@example.com", "password": "secret"})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response

    def session_id(self):
        with self.client.session_transaction() as session:
            return session["auth_session_id"]

    def expire_access(self):
        session_id = self.session_id()
        credentials = self.store.load(session_id)
        credentials.update(access_token=self.token(lifetime=-60), expires_at=time.time() - 60, last_refresh_at=time.time() - 120)
        self.store.save(session_id, credentials)
        return session_id

    def age_last_refresh(self):
        session_id = self.session_id()
        credentials = self.store.load(session_id)
        credentials["last_refresh_at"] = time.time() - 120
        self.store.save(session_id, credentials)

    def test_cookie_contains_only_opaque_id_and_is_persistent(self):
        response = self.login()
        cookie = self.client.get_cookie("session")
        payload = web_app.app.session_interface.get_signing_serializer(web_app.app).loads(cookie.value)
        self.assertEqual(set(payload), {"auth_session_id", "_permanent"})
        self.assertTrue(payload["_permanent"])
        self.assertNotIn("refresh_token", payload)
        self.assertNotIn("token", payload)
        self.assertNotIn("refresh-initial", str(response.get_json()))
        self.assertIn("Expires=", response.headers["Set-Cookie"])
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", response.headers["Set-Cookie"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.state_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.store.database.stat().st_mode & 0o777, 0o600)

    def test_html_navigation_redirects_and_api_stays_json(self):
        from urllib.parse import parse_qs, urlsplit

        headers = {"Accept": "text/html,application/xhtml+xml"}
        response = self.client.get("/resume-studio?lang=ar&view=cv", headers=headers)
        self.assertEqual(response.status_code, 302)
        login = urlsplit(response.location)
        self.assertEqual(login.path, "/")
        self.assertEqual(parse_qs(login.query), {"app": ["1"], "next": ["/resume-studio?lang=ar&view=cv"]})
        for path, accept in [("/api/auth/me", "text/html"), ("/resume-studio", "*/*")]:
            response = self.client.get(path, headers={"Accept": accept})
            self.assertEqual(response.status_code, 401)
            self.assertTrue(response.is_json)

    def test_session_restores_after_browser_and_store_restart(self):
        self.login()
        restarted_client = web_app.app.test_client()
        restarted_client.set_cookie("session", self.client.get_cookie("session").value)
        with patch.object(web_app, "_AUTH_STORE", web_app._AuthSessionStore(self.state_dir)):
            response = restarted_client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["authenticated"])
        self.assertEqual(response.json["user"]["id"], "candidate-123")

    def test_expired_access_token_refreshes_automatically_and_rotates_credentials(self):
        self.login()
        session_id = self.expire_access()
        replacement = self.token()
        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response(replacement, "refresh-rotated")) as provider:
            response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("token", response.json)
        self.assertEqual(self.store.load(session_id)["access_token"], replacement)
        provider.assert_called_once_with({"grant_type": "refresh_token", "refresh_token": "refresh-initial"})
        self.assertEqual(self.store.load(session_id)["refresh_token"], "refresh-rotated")

    def test_near_expiry_is_refreshed_before_it_expires(self):
        self.login(self.token(lifetime=20))
        self.age_last_refresh()
        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response()) as provider:
            response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        provider.assert_called_once()

    def test_stale_bearer_header_does_not_break_a_valid_browser_session(self):
        self.login()
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.token(lifetime=-60)}"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["authenticated"])

    def test_concurrent_refresh_requests_consume_rotation_once(self):
        self.login()
        self.expire_access()
        cookie = self.client.get_cookie("session").value

        def provider_response(form):
            self.assertEqual(form["refresh_token"], "refresh-initial")
            time.sleep(0.08)
            return self.token_response(refresh_token="refresh-rotated")

        def refresh(_):
            with web_app.app.test_client() as client:
                client.set_cookie("session", cookie)
                return client.post("/api/auth/refresh").status_code

        with patch.object(web_app, "_keycloak_token_request", side_effect=provider_response) as provider:
            with ThreadPoolExecutor(max_workers=6) as pool:
                statuses = list(pool.map(refresh, range(6)))
        self.assertEqual(statuses, [200] * 6)
        provider.assert_called_once()

    def test_temporary_provider_outage_preserves_session_for_recovery(self):
        self.login()
        session_id = self.expire_access()
        with patch.object(web_app, "_keycloak_token_request", side_effect=requests.Timeout("temporary")):
            response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["code"], "AUTH_UNAVAILABLE")
        self.assertIsNotNone(self.store.load(session_id))
        self.assertEqual(self.session_id(), session_id)
        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response()):
            recovered = self.client.get("/api/auth/me")
        self.assertEqual(recovered.status_code, 200)

    def test_proactive_outage_keeps_still_valid_access_usable(self):
        self.login(self.token(lifetime=20))
        self.age_last_refresh()
        with patch.object(web_app, "_keycloak_token_request", return_value=Mock(status_code=503)):
            response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["authenticated"])

    def test_revoked_refresh_token_invalidates_local_session(self):
        self.login()
        session_id = self.expire_access()
        with patch.object(web_app, "_keycloak_token_request", return_value=Mock(status_code=400)):
            response = self.client.post("/api/auth/refresh")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["code"], "SESSION_EXPIRED")
        self.assertIsNone(self.store.load(session_id))

    def test_logout_revokes_provider_and_cookie_replay_cannot_restore(self):
        self.login()
        session_id = self.session_id()
        old_cookie = self.client.get_cookie("session").value
        with patch.object(web_app.requests, "post", return_value=Mock(status_code=204)) as provider:
            response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.store.load(session_id))
        self.assertEqual(provider.call_args.kwargs["data"]["refresh_token"], "refresh-initial")
        replay = web_app.app.test_client()
        replay.set_cookie("session", old_cookie)
        self.assertEqual(replay.get("/api/auth/me").status_code, 401)

    def test_logout_invalidates_local_session_when_provider_is_unavailable(self):
        self.login()
        session_id = self.session_id()
        with patch.object(web_app.requests, "post", side_effect=requests.Timeout()):
            response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.store.load(session_id))

    def test_rotated_token_survives_temporary_signing_key_lookup_failure(self):
        self.login()
        session_id = self.expire_access()
        replacement = self.token()
        original_decoder = web_app.decode_keycloak_token

        def decoder(token):
            if token == replacement:
                raise jwt.PyJWKClientError("Temporary JWKS outage")
            return original_decoder(token)

        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response(replacement, "refresh-rotated")) as provider:
            with patch.object(web_app, "decode_keycloak_token", side_effect=decoder):
                response = self.client.get("/api/auth/me")
            self.assertEqual(response.status_code, 503)
            self.assertIn("pending_token_data", self.store.load(session_id))
            recovered = self.client.get("/api/auth/me")
        self.assertEqual(recovered.status_code, 200)
        provider.assert_called_once()
        self.assertEqual(self.store.load(session_id)["refresh_token"], "refresh-rotated")

    def test_refresh_cannot_change_candidate_identity(self):
        self.login()
        session_id = self.expire_access()
        with patch.object(web_app, "_keycloak_token_request", return_value=self.token_response(self.token(subject="different-user"))):
            response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["code"], "INVALID_TOKEN")
        self.assertIsNone(self.store.load(session_id))

    def test_forged_wrong_issuer_and_wrong_client_tokens_are_rejected(self):
        for token in (self.token(key=self.other_key), self.token(issuer="https://attacker.example/realm"), self.token(client="other-client")):
            with self.subTest(token=token[:16]):
                response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json["code"], "INVALID_TOKEN")
        valid = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.token()}"})
        self.assertEqual(valid.status_code, 200)

    def test_admin_access_requires_role_not_email_identity(self):
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.token(email='abdulrahman4khaled@gmail.com')}"})
        self.assertFalse(response.json["user"]["is_admin"])
        response = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.token(roles=['admin'])}"})
        self.assertTrue(response.json["user"]["is_admin"])

    def test_new_candidate_profile_does_not_invent_qualifications(self):
        response = self.login()
        profile = web_app.load_profile(response.json["user"])
        self.assertEqual(profile["skills"], [])
        self.assertEqual(profile["experience_years"], 0)
        self.assertEqual(profile["education"], "")
        self.assertEqual(profile["summary"], "")

    def test_unconfigured_secret_remains_stable_and_private(self):
        directory = Path(self.directory.name) / "secret"
        with patch.object(web_app, "AUTH_STATE_DIR", directory), patch.dict(os.environ, {"SECRET_KEY": ""}):
            first = web_app._application_secret()
            second = web_app._application_secret()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertEqual((directory / "secret.key").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()

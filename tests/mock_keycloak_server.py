"""
Lightweight Mock Keycloak OIDC Server for Real Stack Testing.
Provides real RSA JWKS certs and Token endpoint for web_app.py without external dependencies.
"""
import json
import os
import sys
import time
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
import jwt

# Generate ephemeral RSA keypair
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_JWK = json.loads(RSAAlgorithm.to_jwk(PRIVATE_KEY.public_key()))
KEY_ID = "test-key-1"
PUBLIC_JWK["kid"] = KEY_ID
PUBLIC_JWK["use"] = "sig"
PUBLIC_JWK["alg"] = "RS256"

REALM = os.environ.get("KEYCLOAK_REALM", "ai-job-search")
CLIENT_ID = os.environ.get("KEYCLOAK_CLIENT_ID", "job-search-app")
PORT = int(os.environ.get("MOCK_KEYCLOAK_PORT", "8089"))
ISSUER = f"http://127.0.0.1:{PORT}/realms/{REALM}"


class MockKeycloakHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Silence routine logs
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == f"/realms/{REALM}/protocol/openid-connect/certs":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"keys": [PUBLIC_JWK]}).encode("utf-8"))
            return

        if parsed.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        form = parse_qs(body)

        if parsed.path == f"/realms/{REALM}/protocol/openid-connect/token":
            username = form.get("username", ["candidate@example.com"])[0]
            # Deterministic user id based on email
            user_id = f"user_{uuid.uuid5(uuid.NAMESPACE_DNS, username).hex[:12]}"
            name = username.split("@")[0].replace(".", " ").capitalize()

            now = int(time.time())
            payload = {
                "sub": user_id,
                "iss": ISSUER,
                "azp": CLIENT_ID,
                "iat": now - 10,
                "exp": now + 3600,
                "name": name,
                "email": username,
                "preferred_username": username,
                "realm_access": {"roles": ["candidate"]},
            }

            token = jwt.encode(
                payload,
                PRIVATE_KEY,
                algorithm="RS256",
                headers={"kid": KEY_ID},
            )

            res = {
                "access_token": token,
                "refresh_token": f"refresh_{uuid.uuid4().hex}",
                "expires_in": 3600,
                "refresh_expires_in": 7200,
                "token_type": "Bearer",
            }

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return

        if parsed.path == f"/realms/{REALM}/protocol/openid-connect/logout":
            self.send_response(204)
            self.end_headers()
            return

        self.send_response(404)
        self.end_headers()


def run_server():
    server = HTTPServer(("127.0.0.1", PORT), MockKeycloakHandler)
    print(f"Mock Keycloak running on http://127.0.0.1:{PORT}")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()


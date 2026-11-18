"""Provisioning removes default privileges and stores credentials privately."""
import tests

import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ops import setup_signup_client


class SignupClientSetupTests(unittest.TestCase):
    def test_only_manage_users_is_assigned_and_secret_is_private(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("OTHER=keep\nKEYCLOAK_SIGNUP_CLIENT_SECRET=old\n")
            calls = []
            role = {"id": "role-id", "name": "manage-users"}
            mapping = {"clientMappings": {"realm-management": {
                "id": "management-id", "client": "realm-management", "mappings": [role]}}}
            user_reads = 0

            def provider(method, path, token=None, data=None, form=False):
                nonlocal user_reads
                path = path.removeprefix("/admin/realms/jobs")
                calls.append((method, path, data))
                if method != "GET":
                    return 204, None
                if path.startswith("/clients?clientId="):
                    name = path.split("=", 1)[1]
                    return 200, [{"id": "signup-id" if name == "signup-service" else "management-id", "clientId": name}]
                if path.endswith("/service-account-user"):
                    return 200, {"id": "service-user"}
                if path.endswith("/roles/manage-users"):
                    return 200, role
                if path == "/users/service-user/role-mappings":
                    user_reads += 1
                    if user_reads == 1:
                        return 200, {"realmMappings": [{"id": "default", "name": "default-roles-jobs"}],
                                     "clientMappings": {"account": {"id": "account-id", "mappings": [{"name": "manage-account"}]}}}
                    return 200, mapping
                if path.endswith("/scope-mappings"):
                    return 200, {}
                if path.endswith("/default-client-scopes"):
                    return 200, [{"id": "roles-id", "name": "roles"}, {"id": "profile-id", "name": "profile"}]
                if path.endswith("/optional-client-scopes"):
                    return 200, [{"id": "offline-id", "name": "offline_access"}]
                if path.endswith("/client-secret"):
                    return 200, {"value": "generated-test-secret"}
                raise AssertionError((method, path))

            output = io.StringIO()
            with patch.object(setup_signup_client, "ROOT", Path(directory)), \
                 patch.object(setup_signup_client, "load_environment"), \
                 patch.dict("os.environ", {"KEYCLOAK_REALM": "jobs"}), \
                 patch.object(setup_signup_client.kc_admin, "REALM", "jobs"), \
                 patch.object(setup_signup_client.kc_admin, "token", return_value="admin-token"), \
                 patch.object(setup_signup_client.kc_admin, "_req", side_effect=provider), \
                 contextlib.redirect_stdout(output):
                setup_signup_client.setup()
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            self.assertIn("OTHER=keep\n", env.read_text())
            self.assertIn("KEYCLOAK_SIGNUP_CLIENT_ID=signup-service\n", env.read_text())
            self.assertEqual(env.read_text().count("KEYCLOAK_SIGNUP_CLIENT_SECRET="), 1)
            self.assertIn("KEYCLOAK_SIGNUP_CLIENT_SECRET=generated-test-secret\n", env.read_text())
            self.assertNotIn("generated-test-secret", output.getvalue())
            grants = [(path, data) for method, path, data in calls if method == "POST"]
            self.assertEqual(grants, [("/users/service-user/role-mappings/clients/management-id", [role]),
                                     ("/clients/signup-id/scope-mappings/clients/management-id", [role])])
            self.assertIn(("DELETE", "/users/service-user/role-mappings/realm", [{"id": "default", "name": "default-roles-jobs"}]), calls)
            self.assertIn(("DELETE", "/clients/signup-id/optional-client-scopes/offline-id", None), calls)
            definition = next(data for method, path, data in calls if method == "PUT")
            self.assertFalse(definition["fullScopeAllowed"])
            self.assertFalse(definition["directAccessGrantsEnabled"])


if __name__ == "__main__":
    unittest.main()

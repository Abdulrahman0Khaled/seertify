#!/usr/bin/env python3
"""
Orchestrator for Real Stack End-to-End Verification.
Spins up Mock Keycloak Server and Flask web_app.py in isolated sandbox,
executes tests/real_stack_e2e.cjs via Playwright Chromium,
and verifies SQLite state directly on disk.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE_PATH = os.environ.get("NODE_PATH", "/home/ubuntu/.npm-global/lib/node_modules/n8n/node_modules")
CHROMIUM_BIN = os.environ.get(
    "PLAYWRIGHT_CHROMIUM_EXECUTABLE",
    "/usr/local/bin/chromium",
)
PORT = 5055
KEYCLOAK_PORT = 8089


def wait_for_url(url, timeout=15):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status in (200, 401, 404):
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    temp_dir = tempfile.mkdtemp(prefix="real_stack_test_")
    users_dir = os.path.join(temp_dir, "users")
    auth_dir = os.path.join(temp_dir, "auth")
    os.makedirs(users_dir, exist_ok=True)
    os.makedirs(auth_dir, exist_ok=True)

    print(f"=== Real Stack E2E Environment Setup ===")
    print(f"Sandboxed User Spaces: {users_dir}")
    print(f"Sandboxed Auth State:  {auth_dir}")

    auth_proc = None
    web_proc = None

    try:
        # 1. Start Mock Keycloak Server
        print("Starting Mock Keycloak Server on port 8089...")
        auth_env = os.environ.copy()
        auth_env["MOCK_KEYCLOAK_PORT"] = str(KEYCLOAK_PORT)
        auth_log = open(os.path.join(temp_dir, "auth.log"), "w")
        auth_proc = subprocess.Popen(
            [sys.executable, os.path.join(REPO_ROOT, "tests", "mock_keycloak_server.py")],
            cwd=REPO_ROOT,
            env=auth_env,
            stdout=auth_log,
            stderr=subprocess.STDOUT,
        )

        if not wait_for_url(f"http://127.0.0.1:{KEYCLOAK_PORT}/health", timeout=10):
            print("ERROR: Mock Keycloak failed to start!")
            return 1
        print("Mock Keycloak OIDC is healthy.")

        # 2. Start Real Flask Web App
        print(f"Starting Real Flask web_app on port {PORT}...")
        web_env = os.environ.copy()
        web_env["PORT"] = str(PORT)
        web_env["KEYCLOAK_URL"] = f"http://127.0.0.1:{KEYCLOAK_PORT}"
        web_env["KEYCLOAK_ISSUER_URL"] = f"http://127.0.0.1:{KEYCLOAK_PORT}/realms/ai-job-search"
        web_env["USER_SPACES"] = users_dir
        web_env["AUTH_STATE_DIR"] = auth_dir
        web_env["SECRET_KEY"] = "real_stack_verification_secret_key"
        web_env["FLASK_ENV"] = "development"

        web_log = open(os.path.join(temp_dir, "web.log"), "w")
        web_proc = subprocess.Popen(
            [sys.executable, os.path.join(REPO_ROOT, "web_app.py")],
            cwd=REPO_ROOT,
            env=web_env,
            stdout=web_log,
            stderr=subprocess.STDOUT,
        )

        if not wait_for_url(f"http://127.0.0.1:{PORT}/", timeout=15):
            print("ERROR: Real Flask app failed to start!")
            if web_proc.poll() is not None:
                out = web_proc.stdout.read().decode("utf-8", errors="replace")
                print("Server Output:\n", out)
            return 1
        print("Real Flask web application is up and accepting connections.")

        # 3. Execute Playwright E2E Suite
        print("\n=== Launching Playwright Chromium E2E Test Suite ===")
        test_env = os.environ.copy()
        test_env["NODE_PATH"] = NODE_PATH
        test_env["PLAYWRIGHT_CHROMIUM_EXECUTABLE"] = CHROMIUM_BIN
        test_env["TEST_APP_URL"] = f"http://127.0.0.1:{PORT}"

        test_result = subprocess.run(
            ["node", os.path.join(REPO_ROOT, "tests", "real_stack_e2e.cjs")],
            cwd=REPO_ROOT,
            env=test_env,
        )

        if test_result.returncode != 0:
            print(f"\nERROR: Playwright E2E tests failed with exit code {test_result.returncode}!")
            web_log_path = os.path.join(temp_dir, "web.log")
            if os.path.exists(web_log_path):
                print("\n--- Last 50 lines of web.log ---")
                with open(web_log_path, "r", errors="replace") as f:
                    lines = f.readlines()
                    print("".join(lines[-50:]))
            return test_result.returncode

        # 4. Direct SQLite Disk Verification
        print("\n=== Verifying SQLite State on Disk ===")
        created_users = os.listdir(users_dir)
        print(f"Created User Workspaces: {created_users}")
        assert len(created_users) >= 2, "Both Alice and Bob workspaces must exist on disk"

        for u in created_users:
            u_path = os.path.join(users_dir, u)
            print(f"Inspecting workspace {u}: {os.listdir(u_path)}")
            # If Alice, check career_intelligence.sqlite3
            if "ac7e" in u or "user_" in u:
                db_path = os.path.join(u_path, "career_intelligence.sqlite3")
                if os.path.exists(db_path):
                    import sqlite3
                    with sqlite3.connect(db_path) as conn:
                        rm_count = conn.execute("SELECT count(*) FROM career_roadmaps").fetchone()[0]
                        ms_count = conn.execute("SELECT count(*) FROM roadmap_milestones").fetchone()[0]
                        completed_ms = conn.execute("SELECT count(*) FROM roadmap_milestones WHERE status='completed'").fetchone()[0]
                        print(f"✓ SQLite Persistence Verified in {db_path}:")
                        print(f"   Roadmaps: {rm_count}, Milestones: {ms_count}, Completed: {completed_ms}")
                        assert rm_count >= 1, "At least 1 roadmap must be persisted"
                        assert completed_ms >= 1, "At least 1 completed milestone must be persisted"

        print("\n✓ ALL REAL STACK DISK AND API VERIFICATIONS COMPLETED SUCCESSFULLY!")
        return 0

    finally:
        print("\nCleaning up processes and sandboxed storage...")
        if web_proc:
            web_proc.terminate()
            try:
                web_proc.wait(timeout=3)
            except Exception:
                web_proc.kill()
        if auth_proc:
            auth_proc.terminate()
            try:
                auth_proc.wait(timeout=3)
            except Exception:
                auth_proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)
        print("Sandbox destroyed cleanly.")


if __name__ == "__main__":
    sys.exit(main())


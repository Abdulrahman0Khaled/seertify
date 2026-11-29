"""
tests/test_security_and_reliability.py - Security, Isolation & Reliability Test Suite
Verifies cross-user isolation, SQL injection prevention, concurrent SQLite access,
and unauthenticated API rejection across the Career Intelligence system.
"""

import tests  # Isolate telemetry before importing monitored application code.

import tempfile
import threading
import unittest
from pathlib import Path
from career_roadmap import CareerIntelligenceStore
import web_app

class TestSecurityAndReliability(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_career.sqlite3"
        self.store = CareerIntelligenceStore(str(self.db_path))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_user_data_isolation(self):
        """User A data must NEVER be accessible to User B."""
        gaps_a = {"gaps": [{"name": "Python", "category": "G2", "action_ar": "تعلم"}]}
        gaps_b = {"gaps": [{"name": "Java", "category": "G2", "action_ar": "تعلم"}]}

        roadmap_a = self.store.generate_and_save_roadmap("user_alice", "Data Scientist", 80, gaps_a)
        roadmap_b = self.store.generate_and_save_roadmap("user_bob", "Backend Engineer", 70, gaps_b)

        # Alice cannot retrieve Bob's active roadmap
        alice_active = self.store.get_active_roadmap("user_alice")
        bob_active = self.store.get_active_roadmap("user_bob")

        self.assertEqual(alice_active["id"], roadmap_a["id"])
        self.assertEqual(alice_active["user"], "user_alice")
        self.assertEqual(bob_active["id"], roadmap_b["id"])
        self.assertEqual(bob_active["user"], "user_bob")

        # Bob cannot update Alice's milestone status
        milestone_a_id = roadmap_a["milestones"][0]["id"]
        updated = self.store.update_milestone_status("user_bob", milestone_a_id, "completed")
        self.assertFalse(updated, "Security breach: User Bob updated User Alice's milestone!")

    def test_sql_injection_resilience(self):
        """Malicious SQL injection payloads in roles and names must not compromise the DB."""
        malicious_role = "Data Scientist' OR '1'='1'; DROP TABLE career_roadmaps; --"
        gaps = {"gaps": [{"name": "SQL'; DROP TABLE career_milestones; --", "category": "G2"}]}

        roadmap = self.store.generate_and_save_roadmap("user_victim", malicious_role, 75, gaps)
        self.assertIsNotNone(roadmap["id"])

        # Tables must still exist and be intact
        active = self.store.get_active_roadmap("user_victim")
        self.assertEqual(active["target_role"], malicious_role)

    def test_concurrent_access_and_transaction_safety(self):
        """Concurrent writes from multiple threads must succeed without database locks or corruptions."""
        def worker(user_idx):
            store = CareerIntelligenceStore(str(self.db_path))
            u_id = f"user_thread_{user_idx}"
            g = {"gaps": [{"name": f"Skill_{user_idx}", "category": "G5"}]}
            rm = store.generate_and_save_roadmap(u_id, "Engineer", 60 + user_idx, g)
            if rm and rm["milestones"]:
                store.update_milestone_status(u_id, rm["milestones"][0]["id"], "completed")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Verify all 10 users have persisted records
        for i in range(10):
            rm = self.store.get_active_roadmap(f"user_thread_{i}")
            self.assertIsNotNone(rm, f"Missing roadmap for user_thread_{i}")
            self.assertEqual(rm["milestones"][0]["status"], "completed")

    def test_persistence_across_simulated_restart(self):
        """Database reconnect simulates server process restart."""
        gaps = {"gaps": [{"name": "FastAPI", "category": "G2"}]}
        rm1 = self.store.generate_and_save_roadmap("user_restart", "Cloud Engineer", 85, gaps)
        m_id = rm1["milestones"][0]["id"]
        self.store.update_milestone_status("user_restart", m_id, "completed")

        # Simulate fresh process opening DB
        fresh_store = CareerIntelligenceStore(str(self.db_path))
        retrieved = fresh_store.get_active_roadmap("user_restart")
        self.assertEqual(retrieved["id"], rm1["id"])
        self.assertEqual(retrieved["milestones"][0]["status"], "completed")

    def test_unauthenticated_career_api_rejection(self):
        """Endpoints under /api/career/* must reject unauthenticated requests with 401."""
        client = web_app.app.test_client()
        endpoints = [
            ("GET", "/api/career/hub"),
            ("POST", "/api/career/simulate-role"),
            ("POST", "/api/career/reframe-experience"),
            ("POST", "/api/career/advisor/chat"),
            ("GET", "/api/career/diagnostics"),
            ("GET", "/api/career/roadmap"),
            ("POST", "/api/career/roadmap/generate"),
            ("POST", "/api/career/roadmap/milestones/m-123/status"),
        ]
        for method, path in endpoints:
            if method == "GET":
                res = client.get(path)
            else:
                res = client.post(path, json={})
            self.assertEqual(
                res.status_code, 401,
                f"Endpoint {method} {path} allowed access without authentication (status: {res.status_code})"
            )

if __name__ == "__main__":
    unittest.main()

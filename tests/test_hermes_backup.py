from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tools.hermes_backup import snapshot, verify_restore


class BackupTests(unittest.TestCase):
    def setUp(self):
        available = patch("tools.hermes_backup.shutil.disk_usage",
                          return_value=SimpleNamespace(free=100*1024**3))
        available.start()
        self.addCleanup(available.stop)

    def test_restores_private_files_and_wal_database_without_replacing_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/"app"
            user = root/"user_spaces"/"synthetic"
            user.mkdir(parents=True)
            (user/"profile.json").write_text('{"name":"Synthetic"}')
            with sqlite3.connect(user/"state.sqlite3") as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE sample(value TEXT)")
                db.execute("INSERT INTO sample VALUES('synthetic')")
                db.commit()
                manifest = snapshot(root,Path(temp)/"backup")
            count = verify_restore(Path(temp)/"backup",Path(temp)/"restore")
            self.assertEqual(count,2)
            with sqlite3.connect(Path(temp)/"restore/user_spaces/synthetic/state.sqlite3") as db:
                self.assertEqual(db.execute("SELECT value FROM sample").fetchone()[0],"synthetic")
            self.assertTrue(manifest["guard_restore_requires_billing_reconciliation"])
            self.assertEqual((user/"profile.json").read_text(),'{"name":"Synthetic"}')

    def test_corrupt_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"app"
            root.mkdir()
            (root/".env").write_text("SYNTHETIC=1")
            backup=Path(temp)/"backup"
            snapshot(root,backup)
            (backup/".env").write_text("altered")
            with self.assertRaises(ValueError):
                verify_restore(backup,Path(temp)/"restore")

    def test_h2_trace_database_extension_is_copied_as_a_regular_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"app"
            root.mkdir()
            h2=Path(temp)/"keycloak/data/h2"
            h2.mkdir(parents=True)
            (h2/"keycloakdb.trace.db").write_text("synthetic H2 log")
            backup=Path(temp)/"backup"
            manifest=snapshot(root,backup,keycloak=Path(temp)/"keycloak")
            self.assertEqual(manifest["files"][0]["storage"],"file")
            self.assertEqual(verify_restore(backup,Path(temp)/"restored"),1)

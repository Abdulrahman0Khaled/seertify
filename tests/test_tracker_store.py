"""Data-integrity checks for the CSV tracker, using temporary workspaces only."""

import csv
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tracker_store import TrackerError, TrackerStore


COLUMNS = ["company", "role", "status", "notes"]


def _write_worker(arguments):
    path, number = arguments
    store = TrackerStore(path, COLUMNS)
    store.initialize()
    store.add({"company": "Example", "role": f"Role {number}", "status": "drafted"})
    store.update(0, {"notes": f"Update {number}"})


class TrackerStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "tracker.csv"
        self.store = TrackerStore(self.path, COLUMNS)

    def add(self, role="Engineer"):
        return self.store.add({"company": "Example", "role": role, "status": "drafted"})

    def test_independent_processes_do_not_lose_concurrent_additions_or_updates(self):
        self.add("Initial")
        with ProcessPoolExecutor(max_workers=4) as executor:
            list(executor.map(_write_worker, [(str(self.path), number) for number in range(24)]))
        rows, _ = self.store.snapshot()
        self.assertEqual(len(rows), 25)
        self.assertEqual({row["role"] for row in rows}, {"Initial", *(f"Role {n}" for n in range(24))})
        self.assertTrue(rows[0]["notes"].startswith("Update "))

    def test_failed_commit_preserves_complete_original_file(self):
        self.add()
        original = self.path.read_bytes()
        with patch("tracker_store.os.replace", side_effect=OSError("Simulated full filesystem")):
            with self.assertRaises(OSError):
                self.store.update(0, {"status": "interview"})
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.glob(".tracker-*.tmp")), [])

    def test_stale_index_cannot_modify_another_application_after_deletion(self):
        for role in ("A", "B", "C"):
            self.add(role)
        _, original_revision = self.store.snapshot()
        self.store.delete(0, original_revision)
        for operation in (lambda: self.store.update(1, {"status": "hired"}, original_revision),
                          lambda: self.store.delete(1, original_revision)):
            with self.assertRaises(TrackerError) as error:
                operation()
            self.assertEqual(error.exception.code, "TRACKER_CHANGED")
            self.assertEqual(error.exception.status, 409)
        rows, _ = self.store.snapshot()
        self.assertEqual([(row["role"], row["status"]) for row in rows], [("B", "drafted"), ("C", "drafted")])

    def test_quoted_current_revision_allows_update_and_changes_revision(self):
        self.add()
        _, revision = self.store.snapshot()
        result = self.store.update(0, {"status": "interview"}, f'"{revision}"')
        self.assertEqual(result["status"], "interview")
        self.assertNotEqual(self.store.snapshot()[1], revision)

    def test_corrupt_csv_is_not_overwritten(self):
        for raw in (b"company,role,status\nExample,Engineer\n", b"company,company,role\nA,B,C\n",
                    b"company,role\nExample,Engineer,unexpected\n", b'company,role\nExample,"unfinished'):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                with self.assertRaises(TrackerError) as error:
                    self.add()
                self.assertEqual(error.exception.code, "TRACKER_UNAVAILABLE")
                self.assertEqual(self.path.read_bytes(), raw)

    def test_bom_multiline_unicode_and_additional_columns_survive_updates(self):
        with self.path.open("w", newline="", encoding="utf-8-sig") as output:
            writer = csv.DictWriter(output, fieldnames=[*COLUMNS, "custom_field"])
            writer.writeheader()
            writer.writerow({"company": "مثال", "role": "مهندس", "notes": 'First, line\nSecond "line"',
                             "status": "drafted", "custom_field": "Keep me"})
        self.store.update(0, {"status": "interview"})
        rows, _ = self.store.snapshot()
        self.assertEqual(rows[0]["company"], "مثال")
        self.assertEqual(rows[0]["notes"], 'First, line\nSecond "line"')
        self.assertEqual(rows[0]["custom_field"], "Keep me")

    def test_initialize_preserves_existing_data(self):
        self.add()
        original = self.path.read_bytes()
        self.store.initialize()
        self.assertEqual(self.path.read_bytes(), original)

    def test_invalid_fields_do_not_change_data(self):
        self.add()
        original = self.path.read_bytes()
        for changes in ([], None, {"status": []}, {"notes": "a" * 20_001}, {"role": " "}, {"notes": "bad\x00text"}):
            with self.subTest(changes_type=type(changes).__name__):
                with self.assertRaises(TrackerError):
                    self.store.update(0, changes)
                self.assertEqual(self.path.read_bytes(), original)

    def test_missing_index_and_separate_user_files(self):
        self.add()
        other = TrackerStore(self.path.parent / "other.csv", COLUMNS)
        with self.assertRaises(TrackerError) as error:
            other.update(0, {"status": "hired"})
        self.assertEqual(error.exception.status, 404)
        self.assertEqual(self.store.snapshot()[0][0]["status"], "drafted")

    def test_committed_files_are_private(self):
        self.add()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.with_suffix(".lock").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()

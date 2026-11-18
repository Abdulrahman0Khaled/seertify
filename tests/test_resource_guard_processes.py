import multiprocessing
import os
import tempfile
import unittest
from unittest.mock import patch

import resource_guard


def hold_slot(root, ready):
    os.environ["RESOURCE_GUARD_ROOT"] = root
    os.environ["RESOURCE_GLOBAL_SLOTS"] = "1"
    resource_guard.reserve(1)
    ready.set()
    ready.wait(60)
    import time
    time.sleep(60)


class HostAdmissionTests(unittest.TestCase):
    def test_other_process_blocks_and_death_releases_capacity(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
                "RESOURCE_GUARD_ROOT": root, "RESOURCE_GLOBAL_SLOTS": "1"}):
            ctx = multiprocessing.get_context("spawn")
            ready = ctx.Event()
            process = ctx.Process(target=hold_slot, args=(root, ready))
            process.start()
            try:
                self.assertTrue(ready.wait(10))
                with self.assertRaises(resource_guard.CapacityError):
                    resource_guard.reserve(1)
            finally:
                process.terminate()
                process.join(10)
            with resource_guard.memory_budget(1):
                pass

    def test_double_release_does_not_release_another_reservation(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
                "RESOURCE_GUARD_ROOT": root, "RESOURCE_GLOBAL_SLOTS": "1"}):
            token = resource_guard.reserve(1)
            resource_guard.release(token)
            second = resource_guard.reserve(1)
            resource_guard.release(token)
            try:
                with self.assertRaises(resource_guard.CapacityError):
                    resource_guard.reserve(1)
            finally:
                resource_guard.release(second)

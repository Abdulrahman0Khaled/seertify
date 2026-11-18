"""Real SQLite scheduling, subprocess timeout, isolation and lease acceptance."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from resume_store import ResumeError
from studio_render_queue import RenderQueue


def doc(version=1, name="document"):
    return {"document_id": name, "version_id": version, "text": "private synthetic text"}


def render(snapshot, directory):
    data = str(snapshot["version_id"]).encode()
    for name in ("document.pdf", "document.png", "page-1.png"):
        (directory / name).write_bytes(data)
    entry = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return {"version_id": snapshot["version_id"], "pdf": entry, "png": entry,
            "pages": [{"page_number": 1, **entry}]}


class RenderQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.queues = []

    def tearDown(self):
        for queue in self.queues:
            queue.close()
        self.tmp.cleanup()

    def queue(self, **kwargs):
        queue = RenderQueue(self.tmp.name, renderer=kwargs.pop("renderer", render), **kwargs)
        self.queues.append(queue)
        return queue

    def wait(self, queue, owner, job_id, state="ready", timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = queue.get(owner, job_id)
            if result["status"] == state:
                return result
            if result["status"] in {"failed", "cancelled"} and state != result["status"]:
                self.fail(result)
            time.sleep(.01)
        self.fail(queue.get(owner, job_id))

    def test_dedupe_is_owner_scoped_and_private_artifact_paths_are_allowlisted(self):
        queue = self.queue()
        first = queue.submit("alice", doc())
        self.assertEqual(queue.submit("alice", doc())["id"], first["id"])
        other = queue.submit("bob", doc())
        self.assertNotEqual(other["id"], first["id"])
        ready = self.wait(queue, "alice", first["id"])
        self.assertEqual(ready["attempts"], 1)
        self.assertEqual(queue.artifact_path("alice", first["id"], "pdf").read_bytes(), b"1")
        self.assertEqual(queue.artifact_path("alice", first["id"], "png", page=1).name, "page-1.png")
        for action in (lambda: queue.get("bob", first["id"]),
                       lambda: queue.cancel("bob", first["id"]),
                       lambda: queue.artifact_path("bob", first["id"], "pdf"),
                       lambda: queue.artifact_path("alice", first["id"], "../../queue.sqlite3"),
                       lambda: queue.artifact_path("alice", first["id"], "png", page=0)):
            with self.assertRaises(ResumeError) as error:
                action()
            self.assertEqual(error.exception.status, 404)

    def test_capacity_is_shared_and_duplicate_submission_uses_no_extra_slot(self):
        queue = self.queue(capacity=2, per_user_capacity=1, autostart=False)
        one = queue.submit("alice", doc())
        self.assertEqual(queue.submit("alice", doc())["id"], one["id"])
        with self.assertRaises(ResumeError) as own:
            queue.submit("alice", doc(2))
        self.assertEqual(own.exception.code, "RENDER_QUEUE_FULL")
        queue.submit("bob", doc())
        other_queue = self.queue(capacity=2, autostart=False)
        with self.assertRaises(ResumeError) as full:
            other_queue.submit("carol", doc())
        self.assertEqual(full.exception.status, 429)
        queue.cancel("alice", one["id"])
        self.assertEqual(other_queue.submit("carol", doc())["status"], "queued")

    def test_concurrent_duplicate_submissions_create_exactly_one_job(self):
        queue = self.queue(autostart=False)
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = list(pool.map(lambda _: queue.submit("alice", doc()), range(16)))
        self.assertEqual(len({job["id"] for job in jobs}), 1)
        self.assertEqual(queue.metrics()["counts"], {"queued": 1})

    def test_worker_bound_applies_across_scheduler_instances_and_owners(self):
        lock = threading.Lock()
        active = 0
        peak = 0
        own_active = set()

        def slow(snapshot, directory):
            nonlocal active, peak
            with lock:
                self.assertNotIn(snapshot["document_id"], own_active)
                own_active.add(snapshot["document_id"])
                active += 1
                peak = max(peak, active)
            time.sleep(.07)
            result = render(snapshot, directory)
            with lock:
                active -= 1
                own_active.remove(snapshot["document_id"])
            return result

        first = self.queue(workers=2, renderer=slow, autostart=False)
        second = self.queue(workers=2, renderer=slow, autostart=False)
        jobs = [(owner, first.submit(owner, doc(v, owner))["id"])
                for owner in ("alice", "bob", "carol") for v in (1, 2)]
        first.start()
        second.start()
        for owner, job_id in jobs:
            self.wait(first, owner, job_id)
        self.assertEqual(peak, 2)
        self.assertEqual(first.metrics()["worker_limit"], 2)

    def test_fairness_serves_waiting_other_owner_before_same_owner_second_job(self):
        order = []
        def ordered(snapshot, directory):
            order.append((snapshot["document_id"], snapshot["version_id"]))
            return render(snapshot, directory)
        queue = self.queue(workers=1, renderer=ordered, autostart=False)
        a = queue.submit("alice", doc(1, "alice"))
        queue.submit("alice", doc(2, "alice"))
        b = queue.submit("bob", doc(1, "bob"))
        queue.start()
        self.wait(queue, "alice", a["id"])
        self.wait(queue, "bob", b["id"])
        deadline = time.monotonic()+3
        while len(order)<3 and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(order, [("alice", 1), ("bob", 1), ("alice", 2)])

    def test_failure_isolation_and_transient_only_retry(self):
        attempts = {}
        def failures(snapshot, directory):
            name = snapshot["document_id"]
            attempts[name] = attempts.get(name, 0)+1
            if name == "permanent":
                raise ResumeError("synthetic", 422, "LAYOUT_OVERFLOW")
            if name == "transient" and attempts[name] == 1:
                raise ResumeError("synthetic", 503, "DOCUMENT_BUSY")
            return render(snapshot, directory)
        queue = self.queue(renderer=failures)
        bad = queue.submit("alice", doc(name="permanent"))
        transient = queue.submit("bob", doc(name="transient"))
        good = queue.submit("carol", doc(name="good"))
        self.assertEqual(self.wait(queue,"alice",bad["id"],"failed")["attempts"],1)
        self.assertEqual(self.wait(queue,"bob",transient["id"])["attempts"],2)
        self.wait(queue,"carol",good["id"])
        self.assertFalse(any((Path(self.tmp.name)/"staging").iterdir()))

    def test_exhausted_transient_failure_can_be_explicitly_retried_after_cooldown(self):
        attempts=[]
        def temporary(snapshot,directory):
            attempts.append(snapshot["document_id"])
            if len(attempts)<=2:
                raise ResumeError("synthetic temporary outage",503,"DOCUMENT_BUSY")
            return render(snapshot,directory)
        queue=self.queue(renderer=temporary)
        original=queue.submit("alice",doc())
        failed=self.wait(queue,"alice",original["id"],"failed")
        self.assertEqual(failed["attempts"],2)
        self.assertEqual(queue.submit("alice",doc())["id"],original["id"])
        with queue._connect() as con:
            con.execute("UPDATE jobs SET finished=? WHERE id=?",(time.time()-6,original["id"]))
        replacement=queue.submit("alice",doc())
        self.assertNotEqual(replacement["id"],original["id"])
        self.wait(queue,"alice",replacement["id"])
        self.assertEqual(len(attempts),3)

    def test_restart_recovers_expired_lease_and_old_worker_cannot_publish(self):
        queue = self.queue(autostart=False)
        submitted = queue.submit("alice", doc())
        abandoned = queue._claim()
        with queue._connect() as con:
            con.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (submitted["id"],))
        restarted = self.queue(autostart=False)
        restarted.start()
        self.assertEqual(self.wait(restarted,"alice",submitted["id"])["attempts"],2)
        path = restarted.artifact_path("alice",submitted["id"],"pdf")
        before = path.read_bytes()
        queue._run(abandoned)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(restarted.get("alice",submitted["id"])["status"],"ready")

    def test_running_cancellation_never_publishes_result(self):
        entered, release = threading.Event(), threading.Event()
        def paused(snapshot, directory):
            entered.set()
            release.wait(3)
            return render(snapshot,directory)
        queue = self.queue(renderer=paused)
        job = queue.submit("alice",doc())
        self.assertTrue(entered.wait(2))
        queue.cancel("alice",job["id"])
        release.set()
        self.wait(queue,"alice",job["id"],"cancelled")
        queue.close()
        self.assertFalse((Path(self.tmp.name)/"artifacts"/job["id"]).exists())

    def test_real_subprocess_timeout_kills_worker_and_releases_slot(self):
        queue = self.queue(autostart=False,timeout=.15)
        job = queue.submit("alice",doc())
        claimed = queue._claim()
        stage = Path(self.tmp.name)/"timeout-stage"
        stage.mkdir()
        popen = subprocess.Popen
        processes = []
        def sleeping(*args, **kwargs):
            process = popen([sys.executable,"-c","import time; time.sleep(30)"],**kwargs)
            processes.append(process)
            return process
        started = time.monotonic()
        with patch("studio_render_queue.subprocess.Popen",side_effect=sleeping):
            with self.assertRaises(ResumeError) as error:
                queue._subprocess(claimed,stage)
        self.assertEqual(error.exception.code,"RENDER_TIMEOUT")
        self.assertLess(time.monotonic()-started,2)
        self.assertIsNotNone(processes[0].poll())
        queue.cancel("alice",job["id"])

    def test_timeout_kills_real_nested_renderer_in_same_process_group(self):
        queue = self.queue(autostart=False,timeout=.25)
        job = queue.submit("alice",doc())
        claimed = queue._claim()
        stage = Path(self.tmp.name)/"nested-timeout-stage"
        stage.mkdir()
        marker = stage/"child.pid"
        # Run the real studio_documents._worker supervisor, replacing only its
        # renderer executable with a deterministic long-running Python process.
        script = """import sys,subprocess
from pathlib import Path
import studio_documents
original = subprocess.Popen
def start(command,**kwargs):
    process=original([sys.executable,'-c','import time; time.sleep(30)'],**kwargs)
    Path(sys.argv[1]).write_text(str(process.pid))
    return process
studio_documents.subprocess.Popen=start
studio_documents._worker({'document':{}},render=True)
"""
        original = subprocess.Popen
        def nested(*args,**kwargs):
            process = original([sys.executable,"-c",script,str(marker)],**kwargs)
            # Start the timeout assertion only once the descendant exists;
            # module-import speed under the shared test load is not the subject.
            deadline = time.monotonic()+20
            while not marker.exists() and process.poll() is None and time.monotonic()<deadline:
                time.sleep(.01)
            return process
        with patch("studio_render_queue.subprocess.Popen",side_effect=nested):
            with self.assertRaises(ResumeError) as error:
                queue._subprocess(claimed,stage)
        self.assertEqual(error.exception.code,"RENDER_TIMEOUT")
        self.assertTrue(marker.exists())
        pid = int(marker.read_text())
        deadline = time.monotonic()+2
        while time.monotonic()<deadline:
            process = Path(f"/proc/{pid}/stat")
            if not process.exists() or process.read_text().split()[2] == "Z":
                break
            time.sleep(.01)
        else:
            os.kill(pid,9)
            self.fail("Nested renderer survived cancellation of its worker group")
        queue.cancel("alice",job["id"])

    def test_retention_removes_old_artifacts_and_keeps_latest(self):
        queue = self.queue(retained_per_owner=1)
        old = queue.submit("alice",doc(1))
        self.wait(queue,"alice",old["id"])
        newest = queue.submit("alice",doc(2))
        self.wait(queue,"alice",newest["id"])
        queue.cleanup()
        with self.assertRaises(ResumeError):
            queue.get("alice",old["id"])
        self.assertFalse((Path(self.tmp.name)/"artifacts"/old["id"]).exists())
        self.assertTrue(queue.artifact_path("alice",newest["id"],"pdf").exists())

    def test_corrupt_artifact_is_blocked_invalidated_and_can_be_rebuilt(self):
        queue = self.queue()
        job = queue.submit("alice",doc())
        self.wait(queue,"alice",job["id"])
        queue.artifact_path("alice",job["id"],"pdf").write_bytes(b"corruption")
        with self.assertRaises(ResumeError) as error:
            queue.artifact_path("alice",job["id"],"pdf")
        self.assertEqual(error.exception.code,"ARTIFACT_INTEGRITY_FAILED")
        self.assertEqual(queue.get("alice",job["id"])["status"],"failed")
        rebuilt = queue.submit("alice",doc())
        self.assertNotEqual(job["id"],rebuilt["id"])
        self.wait(queue,"alice",rebuilt["id"])
        self.assertEqual(queue.artifact_path("alice",rebuilt["id"],"pdf").read_bytes(),b"1")

    def test_worker_engine_identity_mismatch_blocks_publication(self):
        queue = self.queue(autostart=False)
        job = queue.submit("alice",doc())
        claimed = queue._claim()
        queue.renderer = None
        mismatch = {"artifact_id": "changed-engine", "document_id": "document",
                    "version_id": 1, "pages": []}
        with patch.object(queue,"_subprocess",return_value=mismatch):
            queue._run(claimed)
        failed = queue.get("alice",job["id"])
        self.assertEqual(failed["status"],"failed")
        self.assertEqual(failed["error_code"],"ENGINE_VERSION_CHANGED")
        self.assertFalse((Path(self.tmp.name)/"artifacts"/job["id"]).exists())

    def test_administrative_worker_limit_persists_and_lowering_drains(self):
        gates = {name: threading.Event() for name in ("one","two","three")}
        entered = set()
        lock = threading.Lock()
        def paused(snapshot,directory):
            name = snapshot["document_id"]
            with lock:
                entered.add(name)
            if name in gates:
                gates[name].wait(5)
            return render(snapshot,directory)
        queue = self.queue(workers=1,renderer=paused)
        self.assertEqual(queue.configure_workers(3)["worker_limit"],3)
        first = [(name,queue.submit(name,doc(name=name))["id"]) for name in gates]
        deadline = time.monotonic()+3
        while len(entered)<3 and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(len(entered),3)
        self.assertTrue(queue.configure_workers(1)["draining"])
        fourth = queue.submit("four",doc(name="four"))
        gates["one"].set()
        gates["two"].set()
        self.wait(queue,"one",first[0][1])
        self.wait(queue,"two",first[1][1])
        self.assertEqual(queue.get("four",fourth["id"])["status"],"queued")
        self.assertNotIn("four",entered)
        gates["three"].set()
        self.wait(queue,"four",fourth["id"])
        queue.configure_workers(4)
        # A new web instance with default2 cannot undo an administrative choice.
        another = self.queue(workers=2,autostart=False)
        self.assertEqual(another.metrics()["worker_limit"],4)
        for value in (0,9,True,"2"):
            with self.assertRaises(ResumeError):
                another.configure_workers(value)


if __name__ == "__main__":
    unittest.main()

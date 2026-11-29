#!/usr/bin/env python3
"""Bounded, synthetic real-renderer load evidence; never declares capacity from guesses.

Run from repository root with .runtime/resume-venv/bin/python tests/verify_studio_canonical_load.py.
The fixture uses private temporary queue/artifact storage and no external provider.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import resource
import statistics
import sys
import tempfile
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tests  # isolate telemetry before platform imports
from studio_render_queue import RenderQueue
from resume_store import ResumeStore
from studio_store import StudioStore
from tests.test_studio_canonical import canonical_fixture
from tests.verify_visual_documents import fixture

OUT = Path("docs/resume-studio/canonical-acceptance/load-report.json")


def available_memory():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return None


def process_tree_rss():
    rows = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            status = (entry / "status").read_text()
            fields = {line.split(":", 1)[0]: line.split(":", 1)[1].strip() for line in status.splitlines() if ":" in line}
            rows[int(entry.name)] = (int(fields["PPid"]), int(fields.get("VmRSS", "0 kB").split()[0])*1024)
        except (OSError, ValueError, KeyError):
            pass
    descendants = {os.getpid()}
    while True:
        expanded = descendants | {pid for pid, (parent, _) in rows.items() if parent in descendants}
        if expanded == descendants:
            break
        descendants = expanded
    return sum(rows.get(pid, (0, 0))[1] for pid in descendants), len(descendants)


def cpu_seconds():
    own = resource.getrusage(resource.RUSAGE_SELF)
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return own.ru_utime + own.ru_stime + children.ru_utime + children.ru_stime


def synthetic_document(page_count, case):
    document = canonical_fixture("ar" if case % 2 else "en", page_count)
    document["document_id"] = uuid.uuid4().hex
    # Exercise actual text layout on every page, rather than benchmarking mostly
    # blank pages in the 5/15-page raster cases.
    sample=next(element for element in document["elements"] if element["id"]=="mixed")
    for index in range(1,page_count):
        element=copy.deepcopy(sample)
        element.update(id=f"load-text-{index+1}",page_id=document["pages"][index]["id"],reading_order=len(document["elements"]),rich_text=None)
        element["layout"].update(x=48,y=200,width=document["pages"][index]["width"]-96,height=180)
        document["elements"].append(element)
    return document


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered)-1, max(0, math.ceil(len(ordered)*fraction)-1))]


def run():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tiers = [int(v) for v in os.environ.get("CANONICAL_LOAD_TIERS", "1,2,4,8").split(",")]
    pages = [int(v) for v in os.environ.get("CANONICAL_LOAD_PAGES", "1,5,15").split(",")]
    report = {"status": "running", "fixture_policy": "synthetic isolated temporary data only",
              "host": {"logical_cpus": os.cpu_count(), "affinity_cpus": len(os.sched_getaffinity(0)),
                       "mem_available_start_bytes": available_memory(), "python": sys.version.split()[0]},
              "configuration": {"workers": 2, "tiers": tiers, "page_counts": pages,
                                "job_timeout_seconds": 120, "tier_deadline_seconds": 300,
                                "memory_stop_available_bytes": 160*1024*1024},
              "tiers": [], "limitations": ["This measures the current host, not a production SLO or a promised user capacity.",
                  "RSS is sampled every 100ms; short peaks can be missed.",
                  "CPU seconds includes the test process and reaped child renderers; external host activity is excluded."]}
    with tempfile.TemporaryDirectory(prefix="canonical-load-") as temp:
        queue = RenderQueue(Path(temp)/"queue", workers=2, capacity=32, per_user_capacity=2, timeout=90)
        report["configuration"]["job_timeout_seconds"]=90
        resumes = ResumeStore(Path(temp)/"interactive", "interactive-synthetic")
        saved = resumes.create(fixture("en"), "Interactive synthetic latency")
        editor = StudioStore(Path(temp)/"interactive", "interactive-synthetic")
        editable = editor.get(saved["id"])
        editable = editor.update(saved["id"], editable["version_id"], [{"tool": "set_mode", "mode": "free"}])
        save_latencies = []

        def interactive_save():
            nonlocal editable
            started = time.monotonic()
            editable = editor.update(saved["id"], editable["version_id"], [{"tool": "set_element_style",
                "element_id": editable["elements"][0]["id"], "style": {"color": "#123456" if editable["version_id"]%2 else "#654321"}}])
            return time.monotonic()-started

        for _ in range(12):
            save_latencies.append(interactive_save())
        report["interactive_save_baseline_seconds"] = {"p50": percentile(save_latencies,.5), "p95": percentile(save_latencies,.95), "max":max(save_latencies)}
        # Declare the local acceptance budget before measuring any loaded tier.
        # This is a server-side save budget, not a browser/network SLA.
        report["acceptance_targets"]={"job_failures":0,"save_failures":0,"maximum_active_workers":2,
            "loaded_save_p95_seconds":max(.25,report["interactive_save_baseline_seconds"]["p95"]*5),
            "minimum_available_memory_bytes":160*1024*1024}
        report["limitations"].append("Interactive save timings exercise the real StudioStore path, excluding HTTP and browser/network overhead.")
        try:
            case_index = 0
            for page_count in pages:
                for concurrency in tiers:
                    mem = available_memory()
                    if mem is not None and mem < 160*1024*1024:
                        report["stopped_reason"] = "available_memory_below_safety_floor"
                        break
                    row = {"concurrent_users": concurrency, "pages_per_document": page_count, "jobs": []}
                    started = time.monotonic(); cpu_start = cpu_seconds(); stop = threading.Event(); samples = []

                    def sample():
                        while not stop.is_set():
                            counts=queue.metrics()["counts"]
                            samples.append((*process_tree_rss(), available_memory(),counts.get("running",0)+counts.get("cancelling",0)))
                            stop.wait(.1)

                    sampler = threading.Thread(target=sample, daemon=True); sampler.start()
                    submitted = []
                    for user in range(concurrency):
                        case_index += 1
                        owner = f"synthetic-load-{page_count}-{concurrency}-{user}"
                        requested = time.monotonic()
                        job = queue.submit(owner, synthetic_document(page_count, case_index))
                        submitted.append((owner, job["id"], requested))
                    terminal = {};save_latencies=[];save_failures=[];next_save=time.monotonic()
                    deadline = time.monotonic() + 300
                    while len(terminal) < len(submitted) and time.monotonic() < deadline:
                        if time.monotonic()>=next_save:
                            try:
                                save_latencies.append(interactive_save())
                            except Exception as exc:
                                save_failures.append(type(exc).__name__)
                            next_save=time.monotonic()+.2
                        for owner, job_id, requested in submitted:
                            if job_id in terminal:
                                continue
                            job = queue.get(owner, job_id)
                            if job["status"] in {"ready", "failed", "cancelled"}:
                                terminal[job_id] = {"status": job["status"], "elapsed_seconds": time.monotonic()-requested,
                                    "queue_seconds": (job["started_at"]-job["created_at"]) if job["started_at"] else None,
                                    "render_seconds": (job["finished_at"]-job["started_at"]) if job["started_at"] and job["finished_at"] else None,
                                    "error_code": job.get("error_code"), "version_id": job["version_id"]}
                        time.sleep(.1)
                    for owner, job_id, requested in submitted:
                        if job_id not in terminal:
                            queue.cancel(owner, job_id)
                            terminal[job_id] = {"status": "deadline", "elapsed_seconds": time.monotonic()-requested}
                    stop.set(); sampler.join(timeout=2)
                    elapsed = time.monotonic()-started
                    latencies = [j["elapsed_seconds"] for j in terminal.values()]
                    successes = sum(j["status"] == "ready" for j in terminal.values())
                    row.update(jobs=list(terminal.values()), elapsed_seconds=elapsed,
                        throughput_success_jobs_per_second=successes/elapsed,
                        latency_seconds={"p50": percentile(latencies, .5), "p95": percentile(latencies, .95), "max": max(latencies)},
                        failures=concurrency-successes, failure_rate=(concurrency-successes)/concurrency,
                        cpu_seconds=cpu_seconds()-cpu_start,
                        peak_tree_rss_bytes=max((s[0] for s in samples), default=None),
                        peak_process_count=max((s[1] for s in samples), default=None),
                        minimum_available_memory_bytes=min((s[2] for s in samples if s[2] is not None), default=None),
                        peak_active_workers=max((s[3] for s in samples),default=0),
                        queue_metrics=queue.metrics())
                    row["interactive_save_seconds"]={"count":len(save_latencies),"p50":percentile(save_latencies,.5),"p95":percentile(save_latencies,.95),"max":max(save_latencies) if save_latencies else None,"failures":save_failures}
                    row["acceptance_passed"]=(not row["failures"] and not save_failures and
                        row["peak_active_workers"]<=2 and bool(save_latencies) and
                        row["interactive_save_seconds"]["p95"]<=report["acceptance_targets"]["loaded_save_p95_seconds"] and
                        (row["minimum_available_memory_bytes"] is None or row["minimum_available_memory_bytes"]>=160*1024*1024))
                    report["tiers"].append(row)
                    OUT.write_text(json.dumps(report, indent=2))
                    print(json.dumps({k: v for k, v in row.items() if k != "jobs"}), flush=True)
                    if not row["acceptance_passed"]:
                        report["stopped_reason"] = "acceptance_budget_requires_investigation"
                        break
                if report.get("stopped_reason"):
                    break
        finally:
            queue.close()
    report["status"] = "passed" if not report.get("stopped_reason") else "limited"
    report["measured_successful_jobs"] = sum(sum(j["status"] == "ready" for j in row["jobs"]) for row in report["tiers"])
    OUT.write_text(json.dumps(report, indent=2))
    print(json.dumps({"status": report["status"], "report": str(OUT), "measured_successful_jobs": report["measured_successful_jobs"]}), flush=True)
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(run())

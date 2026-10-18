"""Isolate the Brave-backed source adapters behind a real wall-clock deadline."""
import importlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from observability import setting
from resource_guard import reserve, release, CapacityError

SOURCES = {"tanqeeb": "tanqeeb_search", "bayt": "bayt_search", "jadarat": "jadarat_search"}


def search_source(portal, queries, limit=20):
    if portal not in SOURCES:
        raise ValueError("Unsupported source")
    try:
        reservation = reserve(128)
    except CapacityError:
        return [], [{"code": "SOURCE_CAPACITY", "status": 503, "message": "Source processing is busy"}], 0
    process = None
    try:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), portal],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            output, _ = process.communicate(json.dumps({"queries": queries, "limit": limit}).encode(),
                timeout=setting("SOURCE_TIMEOUT_SECONDS", 90, 5, 120))
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            return [], [{"code": "SOURCE_TIMEOUT", "status": 504, "message": "Source timed out"}], 0
        if process.returncode:
            return [], [{"code": "SOURCE_WORKER_FAILED", "status": 502, "message": "Source exceeded its limits"}], 0
        try:
            data = json.loads(output)
            if not isinstance(data, dict) or not isinstance(data.get("results"), list) or not isinstance(data.get("warnings"), list):
                raise ValueError()
            return data["results"], data["warnings"], 0
        except (ValueError, UnicodeError):
            return [], [{"code": "SOURCE_RESPONSE_INVALID", "status": 502, "message": "Unreadable source response"}], 0
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        release(reservation)


def worker(portal):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (128 * 1024 * 1024, 128 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 31))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    payload = json.loads(sys.stdin.buffer.read(100_000))
    module = importlib.import_module(SOURCES[portal])
    results, warnings, _ = module.search(payload["queries"], limit=payload["limit"])
    print(json.dumps({"results": results[:100], "warnings": warnings[:30]}, ensure_ascii=False))


if __name__ == "__main__":
    worker(sys.argv[1])

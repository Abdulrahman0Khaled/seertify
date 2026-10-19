"""Isolate direct portal adapters behind a wall-clock deadline and per-site circuit."""
import importlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path

from observability import get_monitor, setting
from operational_events import SOURCE_CODES, source_warning
from resource_guard import reserve, release, CapacityError
from portal_http import PortalFailure, route_scope

SOURCES = {"tanqeeb": "tanqeeb_search", "bayt": "bayt_search", "jadarat": "jadarat_search"}


def search_source(portal, queries, limit=20):
    if portal not in SOURCES:
        raise ValueError("Unsupported source")
    # Sites fail independently. Changing the local proxy route creates a new
    # scope; obsolete Brave quota circuits cannot block a direct portal search.
    try:
        scope = route_scope(portal)
    except PortalFailure as error:
        return [], [error.warning(portal)], 0
    monitor = get_monitor()
    wait = monitor.admit(scope, lease_seconds=setting("SOURCE_TIMEOUT_SECONDS", 90, 5, 120) + 5)
    if wait:
        status = 503
        try:
            with monitor.connection() as con:
                row = con.execute("SELECT last_status FROM circuits WHERE scope=?", (scope,)).fetchone()
                if row:
                    status = row[0] or 503
        except (OSError, sqlite3.Error):
            pass
        return [], [source_warning({"code": SOURCE_CODES.get(status, "SOURCE_UNAVAILABLE"),
            "status": status, "provider": portal, "message": "Requests to this source are temporarily paused.",
            "circuit_open": True, "retry_after": wait}, portal)], 0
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
            warnings = [source_warning(value, portal) for value in data["warnings"]]
            if warnings and warnings[0].get("status", 502) not in (400, 422):
                monitor.provider_failed(scope, warnings[0].get("status", 502), wait=warnings[0].get("retry_after"))
            elif not warnings:
                monitor.provider_succeeded(scope)
            return data["results"], warnings, 0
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

"""Bounded parallel portal searches using each installed CLI's actual flags."""
import copy
import json
import re
import shutil
import subprocess
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PORTALS = {"freehire", "linkedin", "jobindex", "jobnet", "jobdanmark", "jobbank"}
_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()
_SEARCH_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="job-portal")
_SLOTS = threading.BoundedSemaphore(24)
CACHE_SECONDS = 300


def build_commands(root, portal, positions, locations, remote, seniority, limit, page, parse_location, country_names):
    if portal not in PORTALS:
        raise ValueError("Unknown job portal")
    cli = Path(root) / ".agents" / "skills" / f"{portal}-search" / "cli" / "src" / "cli.ts"
    if not cli.is_file():
        raise ValueError("This portal is not installed")
    bun = shutil.which("bun")
    if not bun:
        raise ValueError("Bun is required to run the installed job search tools")
    cities, countries, remote_target = [], [], False
    for location in locations:
        iso, city, _, pure_remote = parse_location(location, remote)
        remote_target = remote_target or pure_remote
        if city and city not in cities:
            cities.append(city)
        if iso and iso not in countries:
            countries.append(iso)
    commands = []
    base = [bun, "run", str(cli), "search"]
    # No role text is valid for browse-all on portals which support it.
    for position in positions or [""]:
        cmd = base.copy()
        keyword_flag = {"jobnet": "--search-string", "jobdanmark": "--text", "jobbank": "--key"}.get(portal, "--query")
        if position:
            if position.startswith("-"):
                raise ValueError("A position cannot begin with a CLI option prefix")
            # The self-contained Freehire/LinkedIn parsers require separate argv values.
            cmd.extend([keyword_flag, position])
        elif portal in ("jobindex", "jobbank"):
            raise ValueError("Select a position or complete your profile for this portal")
        if portal == "freehire":
            pools = ["physical"] if cities or countries else []
            if remote_target or remote == "remote":
                pools.append("remote")
            if not pools:
                pools = ["general"]
            for pool in pools:
                variant = cmd.copy()
                if pool == "physical":
                    if cities:
                        variant.extend(["--city", ",".join(cities)])
                    if countries:
                        variant.extend(["--country", ",".join(countries).upper()])
                mode = "remote" if pool == "remote" else remote
                if mode:
                    variant.extend(["--remote", mode])
                if seniority:
                    variant.extend(["--seniority", seniority])
                variant.extend(["--limit", str(limit), "--page", str(page), "--format", "json"])
                commands.append((position, variant))
        elif portal == "linkedin":
            pools = [loc for loc in locations if not parse_location(loc, remote)[3]]
            if remote_target or remote == "remote":
                pools.append("Remote")
            for loc in pools or ["Remote"]:
                iso, city, _, pure_remote = parse_location(loc, remote)
                label = "Remote" if pure_remote else (f"{city}, {country_names.get(iso, '')}".strip(", ") if city and iso else loc)
                variant = cmd + ["--location", label]
                mode = "remote" if pure_remote else remote
                if mode:
                    variant.extend(["--remote", mode])
                variant.extend(["--limit", str(limit), "--page", str(page), "--format", "json"])
                commands.append((position, variant))
        else:
            cmd.extend(["--limit", str(limit), "--format", "json"])
            if portal != "jobbank":
                cmd.extend(["--page", str(page)])
            if portal == "jobnet":
                cmd.extend(["--per-page", str(min(limit, 20))])
            if portal == "jobbank" and remote == "remote":
                cmd.extend(["--remote", "helt"])
            commands.append((position, cmd))
    if len(commands) > 16:
        raise ValueError("Choose fewer positions or locations (maximum 16 search combinations)")
    return commands


def _fetch(root, command):
    key = tuple(command)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            _CACHE.move_to_end(key)
            return copy.deepcopy(cached[1]), True
    proc = subprocess.run(command, cwd=str(root), capture_output=True, text=True, timeout=22)
    if proc.returncode != 0:
        # The CLI emits JSON errors; never send arbitrary stderr/environment paths to the UI.
        try:
            detail = json.loads(proc.stderr).get("code", "SOURCE_ERROR")
        except (ValueError, AttributeError):
            detail = "SOURCE_ERROR"
        raise RuntimeError(f"Portal search failed ({detail})")
    try:
        data = json.loads(proc.stdout)
    except (ValueError, TypeError):
        raise RuntimeError("Portal returned an invalid response") from None
    results = data.get("results", []) if isinstance(data, dict) else data
    if not isinstance(results, list):
        raise RuntimeError("Portal returned an invalid result list")
    # Public source results only: matching and private history are applied later.
    results = [r for r in results[:100] if isinstance(r, dict)]
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic(), results)
        _CACHE.move_to_end(key)
        while len(_CACHE) > 96:
            _CACHE.popitem(last=False)
    return copy.deepcopy(results), False


def run_searches(root, commands):
    """Global pool limits portal pressure even with concurrent users."""
    futures, errors, combined, cache_hits = {}, [], [], 0
    for position, command in commands:
        if not _SLOTS.acquire(blocking=False):
            errors.append({"query": position, "code": "SEARCH_BUSY", "message": "Search capacity is busy. Please try again shortly."})
            continue
        def fetch_and_release(command=command):
            try:
                return _fetch(root, command)
            finally:
                _SLOTS.release()
        futures[_SEARCH_POOL.submit(fetch_and_release)] = position
    for future in as_completed(futures):
        position = futures[future]
        try:
            results, cached = future.result()
            cache_hits += int(cached)
            combined.extend({**item, "search_query": position} for item in results)
        except subprocess.TimeoutExpired:
            errors.append({"query": position, "code": "SOURCE_TIMEOUT", "message": "The job source took too long to respond."})
        except Exception:
            errors.append({"query": position, "code": "SOURCE_ERROR", "message": "The job source is temporarily unavailable."})
    return combined, errors, cache_hits


def run_detail(root, portal, identity):
    """Fetch an installed portal's detail by ID only, never a supplied URL."""
    if portal not in PORTALS or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,179}", str(identity or "")):
        raise ValueError("A supported portal and job identifier are required")
    bun = shutil.which("bun")
    cli = Path(root) / ".agents" / "skills" / f"{portal}-search" / "cli" / "src" / "cli.ts"
    if not bun or not cli.is_file():
        raise ValueError("Job source tools are unavailable")
    command = [bun, "run", str(cli), "detail", str(identity), "--format", "json"]
    key = tuple(command)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return copy.deepcopy(cached[1])
    if not _SLOTS.acquire(blocking=False):
        raise RuntimeError("Job source capacity is busy")
    try:
        def fetch():
            proc = subprocess.run(command, cwd=str(root), capture_output=True, text=True, timeout=22)
            if proc.returncode != 0:
                raise RuntimeError("Job description is temporarily unavailable")
            try:
                data = json.loads(proc.stdout)
            except (TypeError, ValueError):
                raise RuntimeError("Job source returned an invalid description") from None
            if not isinstance(data, dict):
                raise RuntimeError("Job source returned an invalid description")
            with _CACHE_LOCK:
                _CACHE[key] = (time.monotonic(), data)
                _CACHE.move_to_end(key)
                while len(_CACHE) > 96:
                    _CACHE.popitem(last=False)
            return data
        return _SEARCH_POOL.submit(fetch).result()
    finally:
        _SLOTS.release()

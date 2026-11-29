#!/usr/bin/env python3
"""Private, offline application snapshots and isolated restore verification."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("ai-job-search", "zero-cost-guard", "keycloak")

def is_sqlite(path):
    if path.suffix == ".sqlite3":
        return True
    with path.open("rb") as source:
        return source.read(16) == b"SQLite format 3\x00"


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024*1024), b""):
            result.update(chunk)
    return result.hexdigest()


def snapshot(root, destination, *, keycloak=None, guard=None):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    destination.mkdir(parents=True, mode=0o700, exist_ok=False)
    sources = {}
    def include(path, relative):
        if path.is_symlink():
            raise ValueError("Symbolic links cannot enter a snapshot")
        if path.is_file():
            sources[str(relative)] = path
    users = root / "user_spaces"
    if users.exists():
        for path in users.rglob("*"):
            if path.is_symlink():
                raise ValueError("User-space symlink")
            if path.is_file() and not path.name.endswith(("-wal", "-shm", ".lock")):
                include(path, path.relative_to(root))
    for path in root.glob("*.sqlite3"):
        include(path, path.relative_to(root))
    runtime = root / ".runtime"
    if runtime.exists():
        for path in runtime.rglob("*.sqlite3"):
            relative = path.relative_to(runtime)
            if not any(part.startswith(("hermes-", "studio-render")) for part in relative.parts):
                include(path, path.relative_to(root))
        for path in runtime.glob("*.json"):
            include(path, path.relative_to(root))
    for name in (".env", ".runtime/auth/secret.key"):
        include(root / name, name)
    if keycloak:
        keycloak = Path(keycloak)
        for base in ("data/h2", "conf"):
            for path in (keycloak / base).rglob("*"):
                if path.is_symlink():
                    raise ValueError("Keycloak symlink")
                if path.is_file():
                    include(path, Path("keycloak") / path.relative_to(keycloak))
    if guard:
        guard = Path(guard)
        for name in ("zero_cost.db", "api_token", "oracle_usage.json"):
            include(guard / name, Path("guard") / name)
        for path in guard.glob("*.py"):
            include(path, Path("guard") / path.name)
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(),
                "kind": "offline_application_snapshot", "files": [],
                "guard_restore_requires_billing_reconciliation": True}
    expected = sum(path.stat().st_size +
                   (Path(str(path)+"-wal").stat().st_size if Path(str(path)+"-wal").is_file() else 0)
                   for path in sources.values())
    if shutil.disk_usage(destination).free < 10*1024**3 + 3*expected:
        raise ValueError("Snapshot and restore would consume reserved disk space")
    for relative, source in sorted(sources.items()):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        database = is_sqlite(source)
        if database:
            with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(target)) as dst:
                    src.backup(dst)
                    if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("Database integrity failure")
        else:
            shutil.copyfile(source, target)
        target.chmod(0o600)
        manifest["files"].append({"path": relative, "bytes": target.stat().st_size,
                                  "sha256": digest(target), "storage": "sqlite" if database else "file"})
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (destination / "manifest.json").chmod(0o600)
    return manifest


def verify_restore(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    manifest = json.loads((source / "manifest.json").read_text())
    destination.mkdir(parents=True, mode=0o700, exist_ok=False)
    for entry in manifest["files"]:
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("Unsafe snapshot path")
        path = source / relative
        if path.is_symlink() or source not in path.resolve().parents:
            raise ValueError("Unsafe snapshot file")
        if path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
            raise ValueError("Snapshot fingerprint mismatch")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(path, target)
        target.chmod(0o600)
        if entry.get("storage") == "sqlite":
            with closing(sqlite3.connect(target)) as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Restored database integrity failure")
    return len(manifest["files"])

def recover_services():
    state = ROOT / ".runtime" / "hermes-backups" / ".service-state.json"
    if not state.exists():
        return
    active = json.loads(state.read_text())
    if not isinstance(active, list) or any(name not in SERVICES for name in active):
        raise ValueError("Invalid service recovery state")
    if active:
        subprocess.run(["systemctl", "start", *reversed(active)], check=True)
    state.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quiesce", action="store_true")
    parser.add_argument("--verify")
    parser.add_argument("--restore-to")
    parser.add_argument("--recover-services", action="store_true")
    args = parser.parse_args()
    if args.recover_services:
        recover_services()
        return
    if args.verify:
        if not args.restore_to:
            parser.error("--restore-to is required")
        count = verify_restore(args.verify, args.restore_to)
        print(json.dumps({"verified_files": count, "production_data_replaced": False}))
        return
    if not args.quiesce:
        parser.error("--quiesce is required to stop writers consistently")
    if shutil.disk_usage(ROOT).free < 8 * 1024**3:
        raise ValueError("Insufficient backup headroom")
    active = [name for name in SERVICES if subprocess.run(
        ["systemctl", "is-active", "--quiet", name], check=False).returncode == 0]
    base = ROOT / ".runtime" / "hermes-backups"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    state = base / ".service-state.json"
    if state.exists():
        raise ValueError("Previous service recovery is incomplete")
    state.write_text(json.dumps(active))
    state.chmod(0o600)
    destination = base / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8])
    try:
        if active:
            subprocess.run(["systemctl", "stop", *active], check=True)
        manifest = snapshot(ROOT, destination, keycloak=ROOT.parent / "keycloak",
                            guard=ROOT.parent / "zero-cost-guard")
    except BaseException:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    finally:
        recover_services()
    # Verify a full isolated reconstruction before labeling the snapshot usable.
    restore = base / (".restore-" + uuid.uuid4().hex)
    try:
        verify_restore(destination, restore)
    finally:
        shutil.rmtree(restore, ignore_errors=True)
    (destination / "VERIFIED").touch(mode=0o600)
    previous = sorted((p for p in base.iterdir() if p.is_dir() and
                       not p.is_symlink() and (p / "VERIFIED").is_file()),
                      key=lambda p: p.name, reverse=True)
    retained_bytes = 0
    for index, old in enumerate(previous):
        old_size = sum(p.stat().st_size for p in old.rglob("*") if p.is_file())
        if index > 0 and (index >= 8 or retained_bytes + old_size > 20*1024**3):
            shutil.rmtree(old)
        else:
            retained_bytes += old_size
    if retained_bytes > 20*1024**3:
        raise ValueError("Verified snapshot retained but exceeds backup allocation")
    size = sum(p.stat().st_size for p in destination.rglob("*") if p.is_file())
    print(json.dumps({"snapshot": str(destination), "files": len(manifest["files"]),
                      "bytes": size, "verified": True}))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Backup failed: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        raise SystemExit(1) from None

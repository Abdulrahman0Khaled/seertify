#!/usr/bin/env python3
"""حارس مساحة Flixy — يحرّر القرص بحذف الأقدم استخداماً أولاً.

السياسة (بترتيب صارم):
  1. إذا كان المستخدم أقل من الحصة (100 GB) → لا شيء إطلاقاً.
  2. عند بلوغ الحصة → احذف المحتوى الذي شاهده أحدهم، الأقدم مشاهدةً أولاً.
  3. إذا لم يوجد محتوى مشاهَد → احذف الأقدم إضافةً (تاريخ الإضافة).
يتوقف فوراً عند بلوغ المساحة المستهدفة، ويكتب كل عملية في سجل.

الحذف يتم عبر Radarr/Sonarr (فيُزال الملف وسجل المكتبة معاً) ثم تحديث Jellyfin.
التشغيل الافتراضي تجريبي (dry-run)؛ الاستخدام الفعلي: --apply
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ENV_PATH = Path("/opt/media-stack/.env")
LOG_PATH = Path("/home/ubuntu/logs/flixy-cleanup.log")
MEDIA_ROOT = Path("/opt/media-stack/data/media")

QUOTA_GB = float(os.environ.get("FLIXY_QUOTA_GB", "100"))   # المساحة المخصصة لهذا النظام
TARGET_GB = QUOTA_GB * 0.88                                 # عند بلوغ الحصة، احذف حتى تنزل لهذا الحد
MAX_DELETIONS = 5       # سقف لكل تشغيل (حماية من الحذف الجماعي)


def env() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in ENV_PATH.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"{stamp} {message}"
    print(line)
    try:
        with LOG_PATH.open("a") as handle:
            handle.write(line + "\n")
    except PermissionError:
        pass


def api(port: int, key: str, path: str, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/v3{path}", data=data, method=method,
        headers={"X-Api-Key": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw.strip() else None


def jellyfin_played() -> dict[str, str]:
    """آخر مشاهدة لكل مسار ملف، من Jellyfin."""
    creds = env()
    body = json.dumps({"Username": creds.get("JELLYFIN_ADMIN_USER", "admin"),
                       "Pw": creds.get("JELLYFIN_ADMIN_PASS", "")}).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8096/Users/AuthenticateByName", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 'Authorization': 'MediaBrowser Client="cleanup", Device="cli", DeviceId="cleanup1", Version="1.0"'},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        token = json.loads(resp.read())["AccessToken"]
    req = urllib.request.Request(
        "http://127.0.0.1:8096/Items?Recursive=true&IncludeItemTypes=Movie,Series&Fields=Path,LastPlayedDate,DateCreated&Limit=5000",
        headers={"Authorization": f'MediaBrowser Client="cleanup", Device="cli", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=40) as resp:
        items = json.loads(resp.read()).get("Items", [])
    out = {}
    for item in items:
        path = (item.get("Path") or "").rstrip("/")
        played = item.get("LastPlayedDate") or ""
        if path:
            out[path] = played
    return out


def dir_size_gb(root: Path) -> float:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total / 1024 ** 3


def candidates(creds: dict[str, str]) -> list[dict]:
    played = {}
    try:
        played = jellyfin_played()
    except Exception as exc:  # noqa: BLE001
        log(f"jellyfin-unavailable {exc}")

    rows = []
    for label, port, key_name in (("movie", 7878, "RADARR_API_KEY"), ("series", 8989, "SONARR_API_KEY")):
        key = creds.get(key_name, "")
        if not key:
            continue
        try:
            items = api(port, key, "/movie" if label == "movie" else "/series") or []
        except Exception as exc:  # noqa: BLE001
            log(f"{label}-list-failed {exc}")
            continue
        for item in items:
            path = (item.get("path") or "").rstrip("/")
            if not path:
                continue
            last_played = played.get(path, "")
            added = item.get("added") or ""
            rows.append({
                "kind": label, "id": item.get("id"), "title": item.get("title"),
                "path": path, "size": item.get("sizeOnDisk") or 0,
                "played": last_played, "added": added,
            })
    # 1) المشاهَد أولاً والأقدم مشاهدةً أولاً، 2) ثم الأقدم إضافةً
    rows.sort(key=lambda r: (0 if r["played"] else 1, r["played"] or r["added"] or ""))
    return rows


def delete(kind: str, item_id: int, creds: dict[str, str], apply: bool) -> None:
    port, key_name = (7878, "RADARR_API_KEY") if kind == "movie" else (8989, "SONARR_API_KEY")
    if not apply:
        return
    api(port, creds[key_name], f"/{'movie' if kind == 'movie' else 'series'}/{item_id}?deleteFiles=true&addImportExclusion=false", "DELETE")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="حذف فعلي (بدونها: محاكاة)")
    args = parser.parse_args()

    used_gb = dir_size_gb(MEDIA_ROOT)
    free_gb = shutil.disk_usage(MEDIA_ROOT).free / 1024**3
    log(f"start used={used_gb:.1f}GB/{QUOTA_GB}GB free_host={free_gb:.1f}GB apply={args.apply}")

    if used_gb < QUOTA_GB:
        log("no-action quota-ok")
        return 0

    creds = env()
    rows = candidates(creds)
    if not rows:
        log("no-candidates")
        return 1

    freed = 0.0
    deleted = 0
    for row in rows:
        if used_gb - freed <= TARGET_GB or deleted >= MAX_DELETIONS:
            break
        size_gb = (row["size"] or 0) / 1024**3
        marker = "PLAYED" if row["played"] else "UNSEEN"
        log(f"delete[{marker}] {row['kind']} {row['title']} {size_gb:.2f}GB played={row['played'] or '-'} added={row['added']}")
        delete(row["kind"], row["id"], creds, args.apply)
        freed += size_gb
        deleted += 1
        if args.apply:
            used_gb = dir_size_gb(MEDIA_ROOT)

    log(f"done deleted={deleted} freed~{freed:.1f}GB used_now={used_gb:.1f}GB")
    if args.apply and deleted:
        log("note jellyfin-triggers-scan-automatically (Radarr/Sonarr notify it)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

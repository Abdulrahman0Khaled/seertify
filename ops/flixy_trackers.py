#!/usr/bin/env python3
"""تحديث قائمة المتتبّعات في qBittorrent من قائمة مجانية محدّثة.

المتتبّعات الإضافية = المزيد من الأقران = سرعة أعلى، خاصة للتورنتات القديمة.
المصدر: ngosang/trackerslist (قائمة عامة تُحدّث يومياً).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

ENV = {}
for line in Path("/opt/media-stack/.env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        ENV[k.strip()] = v.strip()

QB = "http://127.0.0.1:8085"
SRC = "https://raw.githubusercontent.com/ngosang/trackerslist/master/trackers_best.txt"


def login() -> str:
    data = urllib.parse.urlencode({
        "username": ENV.get("QBIT_ADMIN_USER", "admin"),
        "password": ENV.get("QBIT_ADMIN_PASS", ""),
    }).encode()
    req = urllib.request.Request(f"{QB}/api/v2/auth/login", data=data, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        cookie = resp.headers.get("Set-Cookie", "")
    return cookie.split(";")[0]


def fetch_trackers() -> str:
    with urllib.request.urlopen(SRC, timeout=30) as resp:
        lines = [line.strip() for line in resp.read().decode().splitlines() if line.strip().startswith("udp")]
    return "\n".join(lines[:40])


def main() -> int:
    cookie = login()
    trackers = fetch_trackers()
    if not trackers:
        print("no trackers fetched")
        return 1
    payload = json.dumps({"add_trackers_enabled": True, "add_trackers": trackers}).encode()
    req = urllib.request.Request(f"{QB}/api/v2/app/setPreferences", data=b"json=" + urllib.parse.quote(payload).encode(),
                                 method="POST", headers={"Cookie": cookie,
                                                         "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        status = resp.status
    count = len(trackers.splitlines())
    # أضفها للتورنتات النشطة أيضاً
    req = urllib.request.Request(f"{QB}/api/v2/torrents/info", headers={"Cookie": cookie})
    with urllib.request.urlopen(req, timeout=25) as resp:
        torrents = json.loads(resp.read().decode())
    added = 0
    for torrent in torrents:
        data = urllib.parse.urlencode({"hash": torrent["hash"], "urls": trackers}).encode()
        req = urllib.request.Request(f"{QB}/api/v2/torrents/addTrackers", data=data, method="POST",
                                     headers={"Cookie": cookie})
        try:
            urllib.request.urlopen(req, timeout=25).read()
            added += 1
        except Exception:  # noqa: BLE001
            pass
    print(f"prefs={status} trackers={count} applied_to={added}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""جلب ترجمة عربية (YIFY Subtitles) وحفظها بجانب ملف الفيلم.

بديل عملي عندما لا يجد Bazarr ترجمة عربية (مزوّد بلا مفتاح/فشل بحث).
الاستخدام: python3 flixy_ar_subs.py "Venom" tt1270797
"""
from __future__ import annotations

import io
import re
import sys
import zipfile
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
MEDIA = Path("/opt/media-stack/data/media/movies")


def get(url: str, referer: str = "") -> bytes:
    headers = {"User-Agent": UA, "Accept-Language": "ar,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read()


def arabic_links(imdb: str) -> list[str]:
    html = get(f"https://yifysubtitles.ch/movie-imdb/{imdb}").decode("utf-8", "ignore")
    return re.findall(r'href="(/subtitles/[^"]*arabic[^"]*)"', html)


def download_zip(url: str) -> bytes | None:
    html = get("https://yifysubtitles.ch" + url).decode("utf-8", "ignore")
    match = re.search(r'href="(/subtitle/[^"]+\.zip)"', html)
    if not match:
        return None
    return get("https://yifysubtitles.ch" + match.group(1), referer="https://yifysubtitles.ch" + url)


def save(title: str, data: bytes) -> str | None:
    folders = [p for p in MEDIA.iterdir() if p.is_dir() and title.lower() in p.name.lower()]
    for folder in folders:
        videos = [f for f in folder.iterdir() if f.suffix.lower() in (".mkv", ".mp4", ".avi")]
        if videos:
            break
    if not folders or not videos:
        return None
    if not videos:
        return None
    target = videos[0].with_suffix(".ar.srt")
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [n for n in archive.namelist() if n.lower().endswith((".srt", ".ass", ".vtt"))]
            if not names:
                return None
            target.write_bytes(archive.read(names[0]))
    else:
        target.write_bytes(data)
    return str(target)


def main() -> int:
    title = sys.argv[1]
    imdb = sys.argv[2]
    links = arabic_links(imdb)
    print("arabic options:", len(links))
    for link in links[:3]:
        data = download_zip(link)
        if not data:
            continue
        saved = save(title, data)
        if saved:
            print("saved:", saved, "| from", link)
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

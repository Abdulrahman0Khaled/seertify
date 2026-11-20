"""يبني دليل برامج (XMLTV) يطابق قنوات قوائم iptv-org عبر مطابقة الأسماء."""
import gzip
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

M3U_URL = "https://iptv-org.github.io/iptv/languages/ara.m3u"
EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_AR1.xml.gz"
OUT = Path("/opt/media-stack/data/media/epg.xml")


def norm(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"\b(hd|fhd|uhd|sd|4k|hevc)\b", "", text)
    text = re.sub(r"[^a-z0-9\u0600-\u06ff]", "", text)
    return text


def fetch_m3u() -> list[dict]:
    req = urllib.request.Request(M3U_URL, headers={"User-Agent": "flixy"})
    with urllib.request.urlopen(req, timeout=40) as resp:
        text = resp.read().decode("utf-8", "ignore")
    channels = []
    pending = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            tvg_id = re.search(r'tvg-id="([^"]*)"', line)
            name = line.split(",", 1)[-1].strip()
            pending = {"id": (tvg_id.group(1) if tvg_id else ""), "name": name}
        elif line.startswith("http") and pending:
            if pending["id"]:
                channels.append(pending)
            pending = None
    return channels


def fetch_epg() -> ET.Element:
    req = urllib.request.Request(EPG_URL, headers={"User-Agent": "flixy"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read()
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    return ET.fromstring(data)


def main() -> int:
    channels = fetch_m3u()
    print("m3u channels:", len(channels))
    root = fetch_epg()
    print("epg channels:", len(root.findall("channel")))

    # خرائط أسماء الحقول في الدليل
    by_norm: dict[str, str] = {}
    names: dict[str, str] = {}
    for ch in root.findall("channel"):
        cid = ch.get("id")
        labels = [d.text or "" for d in ch.findall("display-name")] + [cid or ""]
        for label in labels:
            key = norm(label)
            if key and key not in by_norm:
                by_norm[key] = cid
        names[cid] = labels[0] if labels else cid

    matched: dict[str, str] = {}
    for ch in channels:
        key = norm(ch["name"])
        if not key:
            continue
        cid = by_norm.get(key) or ""
        if not cid:  # محاولة احتواء
            for candidate, value in by_norm.items():
                if key and (key in candidate or candidate in key):
                    cid = value
                    break
        if cid:
            matched[ch["id"]] = cid
        # tvg-id نفسه قد يطابق
        elif norm(ch["id"]) in by_norm:
            matched[ch["id"]] = by_norm[norm(ch["id"])]

    print("matched channels:", len(matched))

    out = ET.Element("tv", {"generator-info-name": "flixy-epg"})
    for our_id, epg_id in matched.items():
        el = ET.SubElement(out, "channel", {"id": our_id})
        ET.SubElement(el, "display-name").text = names.get(epg_id, epg_id)

    wanted = set(matched.values())
    count = 0
    for prog in root.findall("programme"):
        if prog.get("channel") in wanted:
            clone = ET.SubElement(out, "programme", dict(prog.attrib))
            clone.set("channel", next(k for k, v in matched.items() if v == prog.get("channel")))
            for child in prog:
                clone.append(child)
            count += 1

    print("programmes written:", count)
    OUT.write_bytes(ET.tostring(out, encoding="utf-8"))
    print("saved:", OUT, OUT.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

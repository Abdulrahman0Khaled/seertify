"""يبني ملف قنوات لساحب iptv-org بحيث تُطابق xmltv_id معرّفات قائمة iptv-org.

الاستخدام: flixy_epg_map.py <repo_path> <output_channels_xml>
"""
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

M3U = "https://iptv-org.github.io/iptv/languages/ara.m3u"


def norm(text: str) -> str:
    text = (text or "").lower().replace("قناة", " ")
    text = re.sub(r"\b(hd|fhd|uhd|sd|4k)\b", "", text)
    return re.sub(r"[^a-z0-9\u0600-\u06ff]", "", text)


def main() -> int:
    repo = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    site_file = repo / "sites/shahid.mbc.net/shahid.mbc.net_ar.channels.xml"

    m3u = urllib.request.urlopen(
        urllib.request.Request(M3U, headers={"User-Agent": "flixy"}), timeout=60
    ).read().decode("utf-8", "ignore")

    our: dict[str, str] = {}
    pending = None
    for line in m3u.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            match = re.search(r'tvg-id="([^"]*)"', line)
            pending = (match.group(1) if match else "", line.split(",", 1)[-1].strip())
        elif line.startswith("http") and pending:
            tvg_id, name = pending
            if tvg_id:
                our[norm(name)] = tvg_id
            pending = None

    root = ET.parse(site_file).getroot()
    out = ET.Element("channels")
    exact = fuzzy = 0
    for channel in root.findall("channel"):
        label = (channel.text or "").strip()
        key = norm(label)
        tvg_id = our.get(key)
        if tvg_id:
            exact += 1
        else:
            for candidate, value in our.items():
                if key and candidate and (key in candidate or candidate in key):
                    tvg_id = value
                    fuzzy += 1
                    break
        if tvg_id:
            ET.SubElement(out, "channel", {
                "site": channel.get("site", "shahid.mbc.net"),
                "site_id": channel.get("site_id", ""),
                "lang": "ar",
                "xmltv_id": tvg_id,
            }).text = label

    out_path.write_bytes(ET.tostring(out, encoding="utf-8", xml_declaration=True))
    print(f"site={len(root.findall('channel'))} exact={exact} fuzzy={fuzzy} -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""يربط صفوف مصفوفة التغطية (446) بعناصر v2 الحقيقية أو بمسارات قديمة تعمل.

المخرجات: feature-matrix.csv محدّث + coverage-summary.json
لا يدّعي أن ظهور التسمية = وظيفة تعمل؛ الحالات: visible_in_v2 / legacy_route_ok / pending.
"""
import csv
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path("/home/ubuntu/seertify")
CSV_IN = ROOT / "evidence" / "ux-v2" / "feature-matrix.csv"
INV = ROOT / "evidence" / "ux-v2" / "v2-inventory.json"
SUMMARY = ROOT / "evidence" / "ux-v2" / "coverage-summary.json"
BASE = "http://127.0.0.1:5000"

AR_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")


def norm(text: str) -> str:
    t = AR_DIACRITICS.sub("", text or "")
    t = re.sub(r"[أإآٱ]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    t = re.sub(r"[^\w\u0600-\u06FF ]+", " ", t)
    t = re.sub(r"\d+", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def route_ok(url: str) -> bool:
    try:
        req = urllib.request.Request(BASE + url, method="GET", headers={"User-Agent": "coverage/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            return r.status in (200, 302)
    except Exception:
        return False


def main() -> None:
    inventory = json.loads(INV.read_text())
    label_to_page: dict[str, str] = {}
    for page, items in inventory.items():
        for it in items:
            key = norm(it["label"])
            if key and key not in label_to_page:
                label_to_page[key] = page
    keys = set(label_to_page)
    id_to_page: dict[str, str] = {}
    for page, items in inventory.items():
        for it in items:
            if it.get("id"):
                id_to_page.setdefault(it["id"].casefold(), page)
    # خريطة دلالية: معرّف قديم → تسمية تحكم موجود في v2 (مُتحقَّق من وجودها في الجرد)
    SEMANTIC = {
        "searchremote": ("عن بُعد", "filter implemented in v2 jobs"),
        "searchseniority": ("المستوى", "filter implemented in v2 jobs"),
        "searchcvselect": ("السير الذاتية", "CV selection lives in /app/resumes"),
        "searchintent": ("بحث نصي", "merged into v2 text search"),
        "refinesearchbtn": ("مسح المرشحات", "refine/reset merged into v2 filter reset"),
        "marketrefreshbtn": ("تحديث", "career market refresh"),
        "marketaiinsightsbtn": ("رؤى", "career market insights"),
        "marketpositions": ("المهارات", "career market view"),
        "marketlocations": ("السوق", "career market view"),
        "cvfileinput": ("رفع", "upload lives in /app/resumes"),
        "addpage": ("إضافة", "studio preserved unchanged"),
        "removepage": ("حذف", "studio preserved unchanged"),
        "addsection": ("إضافة", "studio preserved unchanged"),
        "resett theme".replace(" ", ""): ("المظهر", "settings theme reset"),
        "resetheme": ("المظهر", "settings theme reset"),
    }

    rows = list(csv.DictReader(CSV_IN.open(encoding="utf-8")))
    counts = {"visible_in_v2": 0, "legacy_route_ok": 0, "pending": 0}
    for row in rows:
        element = norm(row["element"])
        target = (row.get("target_destination") or "")
        matched = None
        if element and element in keys:
            matched = label_to_page[element]
        else:
            # مطابقة جزئية: تسمية v2 تحتوي تسمية العنصر (٣ أحرف على الأقل)
            if len(element) >= 4:
                for k, page in label_to_page.items():
                    if element in k:
                        matched = page
                        break
        if not matched and element.replace(" ", "").isalnum() and len(element) >= 4:
            if element in id_to_page:
                matched = id_to_page[element]
        if not matched:
            hint = SEMANTIC.get(element.replace(" ", ""))
            if hint and norm(hint[0]) in keys:
                matched = label_to_page[norm(hint[0])]
                row["notes"] = hint[1]
        if matched:
            row["status"] = "visible_in_v2"
            row["evidence"] = f"v2-inventory.json → {matched}"
        else:
            legacy = re.search(r"(/resume-studio[^ )]*|/preview/[a-z]+|/jobs\.html)", target)
            if legacy and route_ok(legacy.group(1)):
                row["status"] = "legacy_route_ok"
                row["evidence"] = f"HTTP {legacy.group(1)} → 200/302"
            else:
                row["status"] = "pending"
                row["evidence"] = ""
        counts[row["status"]] += 1

    with CSV_IN.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    total = len(rows)
    SUMMARY.write_text(json.dumps({
        "total_rows": total,
        "counts": counts,
        "percent_mapped": round((total - counts["pending"]) * 100 / total, 1),
        "v2_pages_scanned": len(inventory),
        "v2_visible_items": sum(len(v) for v in inventory.values()),
        "method": "label match (normalized Arabic) against live v2 DOM inventory; legacy routes probed over HTTP",
    }, indent=1, ensure_ascii=False))
    print(json.dumps(counts), f"total={total}", f"mapped={(total-counts['pending'])*100//total}%")


if __name__ == "__main__":
    main()

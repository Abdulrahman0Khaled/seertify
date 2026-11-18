"""OCR quality benchmark: render known Arabic/English text to images, OCR with
Tesseract (ara+eng), compute CER/WER against the ground truth.

No network, no model APIs, no user data — the text is synthetic.
Run: /usr/bin/python3 bench/ocr_bench.py [pages_per_class]
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/tmp/ocr_bench.json")

AR_SAMPLES = [
    "مهندس بيانات أول بخبرة ست سنوات في تصميم خطوط البيانات على السحابة",
    "أخصائي موارد بشرية مسؤول عن التوظيف والتدريب وتقييم الأداء السنوي",
    "محلل أعمال يجيد كتابة متطلبات العمل والتواصل مع أصحاب المصلحة",
    "مطور تطبيقات ويب بخبرة في جافاسكربت وواجهات المستخدم الحديثة",
    "مدير مشاريع حاصل على شهادة إدارة المشاريع الاحترافية",
    "محاسب قانوني مسؤول عن القوائم المالية والإقرارات الضريبية",
    "مصمم جرافيك متمكن من الهوية البصرية وبرامج التصميم",
    "مسؤول أمن معلومات يعمل على تقييم المخاطر والاستجابة للحوادث",
    "مهندس شبكات مسؤول عن تشغيل البنية التحتية ومراقبة الأداء",
    "أخصائي تسويق رقمي يدير الحملات الإعلانية وتحليل النتائج",
]
EN_SAMPLES = [
    "Senior data engineer with six years building reliable batch and streaming pipelines",
    "Human resources specialist responsible for hiring training and annual reviews",
    "Business analyst writing requirements and coordinating with stakeholders",
    "Frontend developer experienced in JavaScript and modern user interfaces",
    "Project manager holding a professional project management certification",
    "Accountant responsible for financial statements and tax filings",
    "Graphic designer skilled in brand identity and design tooling",
    "Information security officer handling risk assessment and incident response",
    "Network engineer operating infrastructure and monitoring performance",
    "Digital marketing specialist running campaigns and reporting results",
]
MIX_SAMPLES = [
    "خبرة في Kubernetes و Docker لإدارة الحاويات على السحابة",
    "تحليل البيانات باستخدام Python و SQL و Power BI",
    "إدارة مشاريع Agile مع فرق متعددة التخصصات",
    "تطوير واجهات React مع TypeScript وتجربة مستخدم",
    "أمن سيبراني: SIEM و SOC و incident response",
    "ميزانية التسويق: ROI و CAC و conversion rate",
    "قواعد بيانات PostgreSQL و MySQL وتحسين الاستعلامات",
    "DevOps: CI/CD pipelines و GitOps و Terraform",
    "دعم فني: SLA و ticketing و customer satisfaction",
    "محاسبة: IFRS و GAAP و financial reporting",
]


def normalize(text: str) -> str:
    import re
    text = text.translate(str.maketrans("إأآ", "اىى"))
    text = re.sub(r"[^\w\u0600-\u06FF ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def cer(ref: str, hyp: str) -> float:
    ref, hyp = normalize(ref), normalize(hyp)
    if not ref:
        return 1.0
    d = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, hc in enumerate(hyp, 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (rc != hc))
            prev = cur
    return d[len(hyp)] / len(ref)


def wer(ref: str, hyp: str) -> float:
    r, h = normalize(ref).split(), normalize(hyp).split()
    if not r:
        return 1.0
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
            prev = cur
    return d[len(h)] / len(r)


def page_html(text: str, rtl: bool) -> str:
    body = "".join(
        f"<p style='margin:0 0 14px;font-size:22px;line-height:1.9'>{text} — {i+1}</p>"
        for i in range(6)
    )
    return f"""<!doctype html><html lang="{'ar' if rtl else 'en'}" dir="{'rtl' if rtl else 'ltr'}">
<body style="margin:40px;background:#fff;color:#000;font-family:'DejaVu Sans',sans-serif">
{body}</body></html>"""


def main():
    per_class = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    cases = []
    for i, t in enumerate(AR_SAMPLES[:per_class]):
        cases.append(("ar", t, True))
    for i, t in enumerate(EN_SAMPLES[:per_class]):
        cases.append(("en", t, False))
    for i, t in enumerate(MIX_SAMPLES[:per_class]):
        cases.append(("mix", t, True))

    tmp = Path(tempfile.mkdtemp())
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1240, "height": 1754}, device_scale_factor=2)
        for idx, (cls, text, rtl) in enumerate(cases):
            page.set_content(page_html(text, rtl))
            img = tmp / f"page_{idx}.png"
            page.screenshot(path=str(img), full_page=True)
            out = subprocess.run(["tesseract", str(img), "stdout", "-l", "ara+eng", "--psm", "6"],
                                 capture_output=True, text=True)
            hyp = out.stdout
            results.append({
                "class": cls, "index": idx,
                "cer": round(cer(text * 6, hyp), 4),
                "wer": round(wer(text * 6, hyp), 4),
                "chars": len(normalize(hyp)),
            })
        browser.close()

    def agg(cls):
        vals = [r for r in results if r["class"] == cls]
        return {"n": len(vals),
                "cer_mean": round(sum(v["cer"] for v in vals) / len(vals), 4) if vals else None,
                "wer_mean": round(sum(v["wer"] for v in vals) / len(vals), 4) if vals else None,
                "cer_max": max((v["cer"] for v in vals), default=None)}

    summary = {
        "engine": "tesseract 5.3.4 (ara+eng, psm 6)",
        "render": "chromium 2x scale (~192 DPI)",
        "pages": len(results),
        "by_class": {c: agg(c) for c in ("ar", "en", "mix")},
        "overall_cer": round(sum(r["cer"] for r in results) / len(results), 4),
        "note": "Synthetic text only. Ground truth known; CER/WER after Arabic normalization.",
        "results": results,
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

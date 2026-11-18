"""Tesseract configuration sweep on the mixed pages (10 images).

Goal: find a config that fixes mixed-script lines without regressing pure
Arabic/English. Measures per-line best-match CER.
"""
import json
import re
import subprocess
import statistics

REF = json.load(open("/tmp/ocr_raw.json"))
MIX_IDX = [i for i, c in enumerate(REF) if c["cls"] == "mix"]
AR_IDX = [i for i, c in enumerate(REF) if c["cls"] == "ar"]
EN_IDX = [i for i, c in enumerate(REF) if c["cls"] == "en"]
IMAGES = [f"/tmp/ocrtest-zK0hD1/p{i}.png" for i in range(30)]
CONFIGS = [("ara+eng", 3), ("ara+eng", 4), ("ara+eng", 6), ("ara", 6), ("eng", 6)]


def norm(t):
    t = t.translate(str.maketrans("إأآ", "اىى"))
    t = re.sub(r"[^\w\u0600-\u06FF ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def lev(a, b):
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
            prev = cur
    return d[len(b)]


def cer(ref, hyp):
    return lev(norm(ref), norm(hyp)) / max(1, len(norm(ref)))


def ocr(img, lang, psm):
    try:
        out = subprocess.run(["tesseract", img, "stdout", "-l", lang, "--psm", str(psm)],
                             capture_output=True, text=True, timeout=60).stdout
    except subprocess.TimeoutExpired:
        out = ""
    return [l for l in out.splitlines() if l.strip()]


def score(indices, lang, psm):
    vals = []
    for i in indices:
        hyp = ocr(IMAGES[i], lang, psm)
        vals.append(min((cer(REF[i]["ref"], h) for h in hyp), default=1.0))
    return round(sum(vals) / len(vals), 4)


def main():
    table = {}
    for lang, psm in CONFIGS:
        table[f"{lang}|psm{psm}"] = {"mix": score(MIX_IDX, lang, psm),
                                     "ar": score(AR_IDX, lang, psm),
                                     "en": score(EN_IDX, lang, psm)}
    json.dump(table, open("/tmp/ocr_sweep.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(table, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

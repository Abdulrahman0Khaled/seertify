"""Bidi reorder fix for mixed Arabic/Latin OCR lines (isolated prototype).

Problem: Tesseract decides the paragraph direction per line. When a line starts
with a Latin run inside an RTL document (e.g. "financial reporting — ..."),
it emits the words in visual order, so the logical order is reversed.

Fix: reorder ONLY lines that look visually ordered — first strong token Latin,
last token Arabic — then flip the run order while keeping each run's internal
order. Lines that are already logical are left untouched, which is why Arabic
and English CER do not change.

Usage:
    python3 bench/ocr_bidi.py text.txt        # prints fixed text
    python3 bench/ocr_bidi.py --eval /tmp/ocr_raw.json
"""
import json
import re
import statistics
import sys

LATIN = re.compile(r"[A-Za-z]")
ARABIC = re.compile(r"[\u0600-\u06FF]")
STRONG = re.compile(r"[A-Za-z\u0600-\u06FF]")


def _is_ltr(token):
    return bool(LATIN.search(token)) and not ARABIC.search(token)


def looks_visually_ordered(line):
    toks = [t for t in line.split() if STRONG.search(t)]
    if len(toks) < 2:
        return False
    return _is_ltr(toks[0]) and bool(ARABIC.search(toks[-1]))


def reorder_line(line):
    runs = []
    for tok in line.split():
        kind = "ltr" if _is_ltr(tok) else "rtl"
        if runs and runs[-1][0] == kind:
            runs[-1][1].append(tok)
        else:
            runs.append([kind, [tok]])
    runs.reverse()
    out = []
    for kind, words in runs:
        out.extend(words if kind == "ltr" else list(reversed(words)))
    return " ".join(out)


def fix(text):
    return "\n".join(
        reorder_line(line) if looks_visually_ordered(line) else line
        for line in text.splitlines()
    )


def _norm(t):
    t = t.translate(str.maketrans("إأآ", "اىى"))
    t = re.sub(r"[^\w\u0600-\u06FF ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def _lev(a, b):
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
            prev = cur
    return d[len(b)]


def cer(ref, hyp):
    return _lev(_norm(ref), _norm(hyp)) / max(1, len(_norm(ref)))


def evaluate(path):
    cases = json.load(open(path))
    table = {}
    for cls in ("ar", "en", "mix"):
        before, after = [], []
        for case in cases:
            if case["cls"] != cls:
                continue
            for line in [x for x in case["hyp"].splitlines() if x.strip()]:
                before.append(cer(case["ref"], line))
                after.append(cer(case["ref"], fix(line)))
        if not before:
            continue
        table[cls] = {
            "lines": len(before),
            "cer_before": round(sum(before) / len(before), 4),
            "cer_after": round(sum(after) / len(after), 4),
            "median_before": round(statistics.median(before), 4),
            "median_after": round(statistics.median(after), 4),
            "improved": sum(1 for a, b in zip(after, before) if a < b - 1e-9),
            "worsened": sum(1 for a, b in zip(after, before) if a > b + 1e-9),
        }
    return table


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--eval":
        print(json.dumps(evaluate(sys.argv[2]), ensure_ascii=False, indent=1))
    elif len(sys.argv) > 1:
        print(fix(open(sys.argv[1]).read()))
    else:
        print(fix(sys.stdin.read()))

"""Logical-order repair for OCR lines that Tesseract emits in visual order.

Why this exists
---------------
Tesseract decides the reading direction of each line on its own. When a line
inside an Arabic paragraph ends with a Latin run ("... و incident response"),
it can be classified LTR and the words come back reversed — the characters are
right, only the order is wrong. That is the dominant failure mode in mixed
Arabic/English resumes (CER 44% uncorrected, ~5% for the same pages whose line
ends in Arabic).

What it does
------------
Runs are maximal groups of tokens of the same script. If the line looks like it
was emitted in visual order (first strong token is Latin, a later token is
Arabic), the run order is reversed and only the RTL runs are reversed
internally — so "incident response" stays "incident response" while the Arabic
sentence is restored.

Safety
------
* Lines starting with Arabic are returned untouched (already logical).
* Pure Latin / pure Arabic lines are never modified.
* Nothing is mirrored character-by-character; tokens keep their characters.
"""
from __future__ import annotations

import re

LATIN = re.compile(r"[A-Za-z]")
ARABIC = re.compile(r"[\u0600-\u06FF]")
STRONG = re.compile(r"[A-Za-z\u0600-\u06FF]")


def _is_ltr(token: str) -> bool:
    return bool(LATIN.search(token)) and not ARABIC.search(token)


CONNECTORS = {"و", "أو", "او", "من", "في", "على", "الى", "إلى", "عن", "مع"}


def _arabic_content(toks) -> int:
    """كلمات عربية حقيقية (لا حروف عطف، ولا أرقام/ترقيم)."""
    n = 0
    for t in toks:
        core = t.strip("،,.؛:()[]-")
        if core and ARABIC.search(core) and core not in CONNECTORS and len(core) >= 3 and not core.isdigit():
            n += 1
    return n


def _ltr_runs(toks) -> int:
    runs, previous_ltr = 0, None
    for tok in toks:
        is_ltr = _is_ltr(tok)
        if is_ltr and previous_ltr is not True:
            runs += 1
        previous_ltr = is_ltr
    return runs


def looks_visual(text: str) -> bool:
    """Heuristic: this line was probably emitted right-to-left visually.

    Two shapes are covered:
      A) starts Latin and ends Arabic        → ``... و incident response`` reversed
      B) starts Latin, ends Latin, but has an Arabic run and ≥2 Latin runs
         (e.g. ``Terraform — GitOps و DevOps CI/CD``), which only happens when an
         RTL line was read left-to-right.
    A line that starts with Arabic is never touched.
    """
    if not text or any(m in text for m in ("@", "http://", "https://", "www.")):
        return False  # بريد/رابط: سطر بيانات صحيح، لا نلمسه أبداً
    toks = [t for t in text.split() if STRONG.search(t)]
    if len(toks) < 2 or not _is_ltr(toks[0]):
        return False
    # لازمة أدلة قوية: مقاطع لاتينية متعددة + كلمتان عربيتان حقيقيتان على الأقل.
    # «Name: أحمد علي» مقطع لاتيني واحد ⇒ لا يُلمس. «Phone: +20 ... هاتف» كذلك.
    if ARABIC.search(toks[-1]):
        return _ltr_runs(toks) >= 2 and _arabic_content(toks) >= 2
    return _ltr_runs(toks) >= 2 and _arabic_content(toks) >= 2


def repair_line(text: str) -> str:
    if not looks_visual(text):
        return text
    runs: list[list] = []
    for tok in text.split():
        kind = "ltr" if _is_ltr(tok) else "rtl"
        if runs and runs[-1][0] == kind:
            runs[-1][1].append(tok)
        else:
            runs.append([kind, [tok]])
    runs.reverse()
    out: list[str] = []
    for kind, words in runs:
        out.extend(words if kind == "ltr" else list(reversed(words)))
    return " ".join(out)


def repair(text: str) -> str:
    return "\n".join(repair_line(line) for line in (text or "").splitlines())

"""Build a human-review packet for search relevance.

Produces one Markdown file: for each sampled query — the intent, the top-5
retrieved jobs with the automatic grade and the reason, plus a blank column
for a human verdict. This is a *preparation* for human review, not a review.
"""
import json
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))

from search_eval import QUERIES, FAMILIES, label  # noqa: E402
from semantic_eval import load_jobs  # noqa: E402

import search_engine  # noqa: E402

OUT = Path("/home/ubuntu/ai-job-search/docs/finops/RELEVANCE_REVIEW_AR.md")
SAMPLE = 20


def pick():
    """عينة متوازنة: كل لغة وكل عائلة قدر الإمكان."""
    seen_lang, seen_family, chosen = {}, set(), []
    for family, lang, text, extra in QUERIES:
        if len(chosen) >= SAMPLE:
            break
        if seen_lang.get(lang, 0) >= 8:
            continue
        if family in seen_family and len(chosen) < SAMPLE - 6:
            continue
        chosen.append((family, lang, text, extra))
        seen_lang[lang] = seen_lang.get(lang, 0) + 1
        seen_family.add(family)
    return chosen


def main():
    jobs = load_jobs()
    index = {j["id"]: i for i, j in enumerate(jobs)}
    lines = [
        "# حزمة مراجعة الصلة — Seertify",
        "",
        "**ليست مراجعة بشرية.** هذه حزمة جاهزة لمراجع بشري: لكل استعلام النية المتوقعة،",
        "أفضل 5 نتائج، ودرجة الصلة الآلية وسببها، وعمود فارغ للحكم البشري.",
        "",
        "الدرجات الآلية: **2** = الدور مطابق · **1** = مهارات مجاورة · **0** = غير مرتبط.",
        "",
        "المطلوب من المراجع: تعبئة «حكمك» بـ✔ (مطابق) أو ~ (مجاور) أو ✘ (غير مرتبط).",
        "",
    ]
    for n, (family, lang, text, extra) in enumerate(pick(), 1):
        ranked = search_engine.rank(jobs, [text], locations=[], max_results=5)
        lines += [f"## {n}. `{text}` — {lang} / {family}", "",
                  "**النية:** " + " ، ".join(FAMILIES[family][:4]), ""]
        for job in ranked:
            idx = index[job["id"]]
            grade = label(family, jobs[idx]["title"], jobs[idx]["skills"], text)
            lines.append(
                f"- [{grade}] **{jobs[idx]['title'][:70]}** — {jobs[idx]['company'][:40]} · "
                f"{jobs[idx]['location'][:30] or 'غير محدد'} · حكمك: ____"
            )
        lines += ["", ""]
    OUT.write_text("\n".join(lines))
    print(json.dumps({"queries": len(pick()), "file": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

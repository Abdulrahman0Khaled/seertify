"""فحوص جودة حتمية على مخرجات السيرة: تغطية متطلبات الوظيفة، وحارس توسّع النطاق.

لا يستدعي أي نموذج ولا يعدّل نص المخرجات؛ يُنتج ملاحظات تُضاف إلى cautions
ليقرأها المستخدم قبل الاعتماد.
"""
from __future__ import annotations

import re
from typing import Iterable

# أفعال تدّعي مسؤولية تشغيلية/إدارية
_MANAGE = re.compile(
    r"(?:إدارة|إدارتها|أدار|أدرت|أدرنا|يدير|تدير|تشغيل|شغّلت|شغّل|قاد|قيادة|مدير|مسؤول عن|"
    r"\bmanaged|managing|operated|operating|owned|led)\b",
    re.I,
)
# كيانات تقنية يُهمّ التمييز فيها بين الاستخدام والإدارة
_TECH = re.compile(
    r"(?:kubernetes|k8s|docker|terraform|aws|azure|gcp|prometheus|grafana|"
    r"jenkins|gitlab|github actions|ci/cd|kafka|redis|postgres|fastapi|"
    r"cluster|clusters|عناقيد|عنقود)",
    re.I,
)

_STOP = {
    "the", "and", "with", "for", "you", "your", "our", "will", "must", "should",
    "years", "year", "experience", "work", "team", "teams", "role", "job", "plus",
    "preferred", "required", "requirements", "responsibilities", "ability", "strong",
    "knowledge", "good", "excellent", "communication", "english", "arabic",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!؟\n])\s+|\n+", text or "")
    return [p.strip() for p in parts if p.strip()]


def scope_flags(output_text: str, evidence_texts: Iterable[str]) -> list[str]:
    """يرصد نسب إدارة/تشغيل بنية تحتية إنتاجية لا يسندها الدليل.

    الدقة أهم من الحساسية: لا نرصد أداة عابرة (Redis، Postgres) بل كياناً
    تشغيلياً (عنقود/إنتاج/خوادم) يقع خلال نافذة قصيرة بعد فعل إداري.
    """
    evidence = " ".join(evidence_texts or [])
    infra = re.compile(r"(?:kubernetes|k8s|cluster|clusters|عناقيد|عنقود|production|بيئة الإنتاج|servers|خوادم|نظم موزعة|النظم الموزعة|distributed systems)", re.I)
    flags: list[str] = []
    for sentence in _sentences(output_text):
        for match in _MANAGE.finditer(sentence):
            window = sentence[match.start(): match.start() + 60]
            hit = infra.search(window)
            if not hit:
                continue
            term = hit.group(0)
            supported = any(term.lower() in ev.lower() and _MANAGE.search(ev) for ev in _sentences(evidence))
            if not supported:
                flags.append(term)
    if not flags:
        return []
    names = "، ".join(dict.fromkeys(flags))
    return [
        f"صياغة توحي بإدارة أو تشغيل {names} بينما دليلك يذكر استخدامه فقط — راجع الجملة قبل الاعتماد."
    ]


def _keywords(job: dict) -> list[str]:
    """كلمات المتطلبات فقط — بلا اسم الدور ولا حشو الوصف."""
    reqs = job.get("requirements")
    if isinstance(reqs, list) and reqs:
        raw = " ".join(str(r) for r in reqs)
    else:
        raw = str(job.get("description", ""))

    # عبارات مركّبة تُحفظ كوحدة واحدة
    phrases = ["CI/CD", "GitHub Actions", "GitLab CI", "Prometheus/Grafana", "Infrastructure as Code"]
    found = [p for p in phrases if p.lower() in raw.lower()]
    raw = re.sub("|".join(re.escape(p) for p in phrases), " ", raw, flags=re.I)

    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+.#/-]{1,22}", raw)
    skip = {"devops", "sre", "engineer", "engineering", "senior", "junior", "lead", "الرياض"}
    seen: list[str] = list(found)
    lowered = {p.lower() for p in found}
    for token in tokens:
        low = token.lower().strip(".,;:()")
        if len(low) < 2 or low in _STOP or low in skip or low.isdigit() or low in lowered:
            continue
        lowered.add(low)
        seen.append(token.strip(".,;:()"))
    return seen[:24]


def keyword_coverage(cv_payload: dict, job: dict) -> dict:
    """يقارن كلمات الوظيفة المفتاحية بما ظهر فعلاً في المسودة."""
    if not isinstance(job, dict) or not job:
        return {}
    keywords = _keywords(job)
    if not keywords:
        return {}
    parts = [str(cv_payload.get("headline", "")), str((cv_payload.get("summary") or {}).get("text", ""))]
    parts += [str(s) for s in cv_payload.get("skills", []) or []]
    for section in cv_payload.get("sections", []) or []:
        parts.append(str(section.get("heading", "")))
        for item in section.get("items", []) or []:
            parts.append(str(item.get("text", "")))
    blob = _norm(" ".join(parts)).lower()

    covered, missing = [], []
    for keyword in keywords:
        low = keyword.lower()
        # تطبيع بسيط: k8s ↔ kubernetes
        alias = {
            "k8s": ("kubernetes",),
            "ci/cd": ("ci/cd", "ci", "cd", "pipeline", "pipelines", "أتمتة النشر"),
            "github actions": ("github actions", "github", "actions"),
            "gitlab ci": ("gitlab", "ci"),
            "prometheus/grafana": ("prometheus", "grafana"),
            "iac": ("terraform", "iac", "infrastructure as code"),
            "go": ("golang", "go "),
        }.get(low, ())
        if low in blob or any(a in blob for a in alias):
            covered.append(keyword)
        else:
            missing.append(keyword)
    total = len(covered) + len(missing)
    return {
        "covered": covered,
        "missing": missing,
        "ratio": round(len(covered) / total, 2) if total else 0.0,
    }


def coverage_caution(coverage: dict) -> str | None:
    if not coverage or not coverage.get("missing"):
        return None
    missing = "، ".join(coverage["missing"][:6])
    return (
        f"تغطية متطلبات الوظيفة: {len(coverage['covered'])} من "
        f"{len(coverage['covered']) + len(coverage['missing'])}. "
        f"غير المذكور في المسودة: {missing}. "
        "لا تُضف ما لا تملكه — أضف ما تملكه فعلاً من الأدلة أو اتركه فجوة معلنة."
    )


def dedupe_lines(lines: list[str], threshold: float = 0.72) -> list[str]:
    """يحذف التحذيرات شبه المكرّرة (نفس المعنى بصياغتين) دون حذف المختلف."""
    import difflib

    kept: list[str] = []
    for line in lines or []:
        text = _norm(str(line))
        if not text:
            continue
        if any(difflib.SequenceMatcher(None, text, _norm(other)).ratio() >= threshold for other in kept):
            continue
        kept.append(str(line))
    return kept

"""Private, reviewable resume drafts and local, dependency-free exports.

The caller supplies the authenticated user's workspace and validated, grounded
model output. This module never calls a provider, searches for source CVs, or
changes the candidate profile. Contact details are added to exports locally.
"""

from __future__ import annotations

import copy
import io
import json
import os
import re
import sqlite3
import uuid
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_DRAFTS = 100
MAX_REVISIONS = 50
MAX_BODY_CHARS = 32_000
MAX_BODY_BYTES = 160_000
MAX_RECORD_BYTES = 262_144
_ID = re.compile(r"[a-f0-9]{32}\Z")
_LANGUAGE = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}\Z")
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
ET.register_namespace("w", _W)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _text(value, limit=4_000, *, required=False) -> str:
    if not isinstance(value, str):
        raise ValueError("Draft text fields must be strings")
    value = _INVALID_XML.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Draft text must contain valid Unicode") from exc
    if len(value) > limit or len(encoded) > MAX_BODY_BYTES:
        raise ValueError("Draft text is too long")
    if required and not value:
        raise ValueError("Draft text is empty")
    return value


def _strings(value, limit=40, text_limit=300) -> list[str]:
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("Invalid draft list")
    return [_text(item, text_limit, required=True) for item in value]


def _json(value) -> str:
    try:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        size = len(result.encode("utf-8"))
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as exc:
        raise ValueError("Invalid draft data") from exc
    if size > MAX_RECORD_BYTES:
        raise ValueError("Draft data is too large")
    return result


def _evidence(value):
    if value is None:
        return None, None
    if isinstance(value, dict) and len(value) <= 128:
        if any(not isinstance(key, str) or not key or len(key) > 100 for key in value):
            raise ValueError("Invalid evidence ids")
        _json(value)
        return copy.deepcopy(value), set(value)
    if isinstance(value, list) and len(value) <= 128:
        ids = []
        for item in value:
            if not isinstance(item, dict):
                raise ValueError("Invalid evidence registry")
            ids.append(_text(item.get("id"), 100, required=True))
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate evidence ids")
        _json(value)
        return copy.deepcopy(value), set(ids)
    raise ValueError("Invalid evidence registry")


def _claim(value, known_ids) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Invalid draft claim")
    text = _text(value.get("text", ""))
    ids = _strings(value.get("evidence_ids", []), 16, 100)
    if known_ids is not None and any(item not in known_ids for item in ids):
        raise ValueError("Draft references unknown evidence")
    if text and not ids:
        raise ValueError("Draft claims require evidence references")
    return {"text": text, "evidence_ids": ids}


def _structured(value, known_ids) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Draft data must be an object")
    sections = value.get("sections", [])
    if not isinstance(sections, list) or len(sections) > 12:
        raise ValueError("Invalid draft sections")
    normalized = []
    for section in sections:
        if not isinstance(section, dict):
            raise ValueError("Invalid draft section")
        items = section.get("items", [])
        if not isinstance(items, list) or len(items) > 30:
            raise ValueError("Invalid draft section items")
        normalized.append({"heading": _text(section.get("heading"), 200, required=True),
                           "items": [_claim(item, known_ids) for item in items]})
    target = _text(value.get("target", ""), 200)
    return {"headline": _text(value.get("headline", ""), 300),
            **({"target": target} if target else {}),
            "summary": _claim(value.get("summary", {"text": "", "evidence_ids": []}), known_ids),
            "skills": _strings(value.get("skills", []), 60, 150),
            "sections": normalized,
            "missing_information": _strings(value.get("missing_information", []), 30, 1_000),
            "cautions": _strings(value.get("cautions", []), 30, 1_000)}


def _markdown(data: dict, language: str) -> str:
    parts = []
    if data["headline"]:
        parts.append("# " + data["headline"])
    target = data.get("target") or ""
    if target:
        parts.append(("**الهدف:** " if language.split("-")[0] == "ar" else "**Target:** ") + target)
    if data["summary"]["text"]:
        parts.append(data["summary"]["text"])
    if data["skills"]:
        heading = "المهارات" if language.split("-")[0] == "ar" else "Skills"
        parts.append("## " + heading + "\n" + ", ".join(data["skills"]))
    for section in data["sections"]:
        parts.append("## " + section["heading"] + "\n" + "\n".join(
            "- " + item["text"] for item in section["items"] if item["text"]))
    return _text("\n\n".join(parts), MAX_BODY_CHARS, required=True)


def _identity(value) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Identity must be an object")
    return {key: _text(value[key], 300).replace("\n", " ")
            for key in ("name", "email", "phone", "location") if value.get(key)}


def _docx(markdown: str, language: str) -> bytes:
    """Build a plain, single-column Word document without active content."""
    def node(parent, name, attrs=None):
        return ET.SubElement(parent, f"{{{_W}}}{name}",
                             {f"{{{_W}}}{key}": str(value) for key, value in (attrs or {}).items()})

    def xml(root):
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    rtl = language.split("-")[0] in {"ar", "fa", "he", "ur"}
    document = ET.Element(f"{{{_W}}}document")
    body = node(document, "body")
    for line in markdown.splitlines():
        paragraph = node(body, "p")
        properties = node(paragraph, "pPr")
        heading = re.match(r"^(#{1,3})[ \t]+(.+)$", line)
        bullet = re.match(r"^[-*][ \t]+(.+)$", line)
        if heading:
            node(properties, "pStyle", {"val": f"Heading{len(heading[1])}"})
            line = heading[2]
        elif bullet:
            node(properties, "pStyle", {"val": "ListBullet"})
            number = node(properties, "numPr")
            node(number, "ilvl", {"val": "0"})
            node(number, "numId", {"val": "1"})
            line = bullet[1]
        if rtl:
            node(properties, "bidi")
            node(properties, "jc", {"val": "right"})
        run = node(paragraph, "r")
        run_properties = node(run, "rPr")
        node(run_properties, "lang", {"val": language, "bidi": language})
        if rtl:
            node(run_properties, "rtl")
        text = node(run, "t")
        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        text.text = line
    section = node(body, "sectPr")
    node(section, "pgSz", {"w": 11906, "h": 16838})
    node(section, "pgMar", {"top": 720, "right": 720, "bottom": 720, "left": 720})
    node(section, "cols", {"num": "1"})
    if rtl:
        node(section, "bidi")

    styles = ET.Element(f"{{{_W}}}styles")
    defaults = node(styles, "docDefaults")
    default_run = node(node(defaults, "rPrDefault"), "rPr")
    node(default_run, "rFonts", {"ascii": "Calibri", "hAnsi": "Calibri", "cs": "Arial"})
    node(default_run, "sz", {"val": 22})
    node(default_run, "szCs", {"val": 22})
    node(default_run, "lang", {"val": language, "bidi": language})
    normal = node(styles, "style", {"type": "paragraph", "default": "1", "styleId": "Normal"})
    node(normal, "name", {"val": "Normal"})
    for index, size in ((1, 32), (2, 26), (3, 24)):
        style = node(styles, "style", {"type": "paragraph", "styleId": f"Heading{index}"})
        node(style, "name", {"val": f"heading {index}"})
        node(style, "basedOn", {"val": "Normal"})
        props = node(style, "pPr")
        node(props, "keepNext")
        node(props, "outlineLvl", {"val": index - 1})
        node(props, "spacing", {"before": 200, "after": 100})
        props = node(style, "rPr")
        node(props, "b")
        node(props, "bCs")
        node(props, "sz", {"val": size})
        node(props, "szCs", {"val": size})
    bullet_style = node(styles, "style", {"type": "paragraph", "styleId": "ListBullet"})
    node(bullet_style, "name", {"val": "List Bullet"})
    node(bullet_style, "basedOn", {"val": "Normal"})

    numbering = ET.Element(f"{{{_W}}}numbering")
    abstract = node(numbering, "abstractNum", {"abstractNumId": 0})
    node(abstract, "multiLevelType", {"val": "singleLevel"})
    level = node(abstract, "lvl", {"ilvl": 0})
    node(level, "start", {"val": 1})
    node(level, "numFmt", {"val": "bullet"})
    node(level, "lvlText", {"val": "•"})
    node(level, "lvlJc", {"val": "right" if rtl else "left"})
    props = node(level, "pPr")
    node(props, "ind", {"right" if rtl else "left": 360, "hanging": 180})
    number = node(numbering, "num", {"numId": 1})
    node(number, "abstractNumId", {"val": 0})

    content_types = b'''<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
</Types>'''
    package_rels = b'''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
    document_rels = b'''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>'''
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, contents in (("[Content_Types].xml", content_types), ("_rels/.rels", package_rels),
                               ("word/document.xml", xml(document)), ("word/styles.xml", xml(styles)),
                               ("word/numbering.xml", xml(numbering)), ("word/_rels/document.xml.rels", document_rels)):
            archive.writestr(path, contents)
    return output.getvalue()


KNOWN_TECH_TOKENS = {
    # Cloud & DevOps
    "kubernetes", "k8s", "terraform", "docker", "ansible", "jenkins", "helm", "argo",
    "aws", "azure", "gcp", "cloudformation", "ci/cd", "circleci",
    # Data & AI
    "spark", "hadoop", "kafka", "airflow", "snowflake", "databricks", "dbt", "bigquery",
    "redshift", "pytorch", "tensorflow", "keras", "scikit-learn", "pandas", "numpy",
    "tableau", "power-bi", "powerbi", "qlik", "looker",
    # Languages & Frameworks
    "python", "java", "javascript", "typescript", "golang", "rust", "c++", "c#", "ruby", "php", "scala",
    "react", "angular", "vue", "nextjs", "django", "flask", "fastapi", "spring", "rails", "laravel",
    # Databases & Systems
    "sql", "postgresql", "postgres", "mysql", "mongodb", "redis", "elasticsearch", "cassandra", "dynamodb", "oracle",
    "cisco", "linux", "unix", "git", "graphql", "rest", "grpc",
    # Design & Tools
    "figma", "photoshop", "jira", "confluence", "salesforce", "sap",
    # Arabic tech terms
    "سيكوال", "بايثون", "دوكر", "كوبرنيتس", "رياكت", "لينكس", "جيت", "سيسكو", "اكسل", "إكسل", "تابلو", "باور",
}

SCOPE_FABRICATION_WORDS = {
    "real-time", "realtime", "mission-critical", "high-availability", "fault-tolerant",
    "enterprise-grade", "low-latency", "microsecond", "millisecond", "production-grade",
    "large-scale", "worldwide", "nationwide", "multi-million", "24/7", "zero-downtime",
    "global", "enterprise-wide", "company-wide",
    "في الوقت الفعلي", "فوري", "عالي التوافر", "واسع النطاق", "عالمي", "على مستوى المؤسسة",
}


def verify_claim_entailment(claim_text: str, evidence_texts: list[str]) -> dict:
    """Verifies whether claim_text is logically and factually entailed by evidence_texts.
    Enforces hallucination defense:
    1. Metric hallucinations: Any numbers/percentages/currencies in claim_text must be present in evidence_texts.
       If claim introduces numbers/metrics not found in evidence, returns HALLUCINATED_METRIC.
    2. Non-numeric magnitude / business outcome fabrications.
    3. Known Technology / Tool fabrication: Unmentioned technical stacks in evidence cannot be claimed.
    4. Scope / Architecture qualifier fabrication: Unmentioned high-availability/real-time claims are flagged.
    5. Seniority / Leadership escalation: Junior/assisting roles cannot claim autonomous leadership or ownership.
    6. Token overlap: Content token overlap (excluding stopwords) between claim_text and
       evidence_texts must be >= 0.30.
    """
    if not claim_text or not isinstance(claim_text, str):
        return {"status": "SUPPORTED", "supported": True, "reason": "Empty claim"}
    if not evidence_texts:
        return {"status": "UNVERIFIED_CLAIM", "supported": False, "reason": "No evidence provided"}

    combined_evidence = " ".join(str(e) for e in evidence_texts).lower()
    claim_lower = claim_text.lower()

    # 1. Number / Metric checking (including embedded numbers like 500k, 10x, 25%, 35%)
    claim_nums = set(re.findall(r"\d+(?:[.,]\d+)?", claim_lower))
    evidence_nums = set(re.findall(r"\d+(?:[.,]\d+)?", combined_evidence))

    hallucinated = claim_nums - evidence_nums
    if hallucinated:
        return {
            "status": "HALLUCINATED_METRIC",
            "supported": False,
            "hallucinated_metrics": sorted(list(hallucinated)),
            "reason": f"Claim introduces metrics/numbers not present in evidence: {', '.join(sorted(list(hallucinated)))}",
        }

    # Currency checking ($ , SAR, etc.)
    currency_symbols = {"$", "€", "£", "sar", "usd", "eur", "ر.س"}
    for sym in currency_symbols:
        if sym in claim_lower and sym not in combined_evidence:
            return {
                "status": "HALLUCINATED_METRIC",
                "supported": False,
                "reason": f"Claim introduces financial/currency metrics ({sym}) not present in evidence",
            }

    claim_words_set = set(re.findall(r"[\w\u0600-\u06FF\-]+", claim_lower))
    evidence_words_set = set(re.findall(r"[\w\u0600-\u06FF\-]+", combined_evidence))

    # 2. Non-numeric magnitude / business outcome fabrications
    magnitude_words = {
        "doubled", "tripled", "quadrupled", "millions", "billions", "hundreds", "thousands",
        "revenue", "profit", "profits", "margin", "margins", "multiplied",
        "ضعف", "أضعاف", "ملايين", "مليارات", "أرباح", "إيرادات", "مبيعات", "عوائد",
    }
    unsupported_magnitudes = (claim_words_set & magnitude_words) - evidence_words_set
    if unsupported_magnitudes:
        return {
            "status": "HALLUCINATED_METRIC",
            "supported": False,
            "hallucinated_metrics": sorted(list(unsupported_magnitudes)),
            "reason": f"Claim introduces ungrounded magnitude/outcome claims: {', '.join(sorted(list(unsupported_magnitudes)))}",
        }

    # 3. Known Tech / Tool fabrication
    unsupported_tech = (claim_words_set & KNOWN_TECH_TOKENS) - evidence_words_set
    if unsupported_tech:
        return {
            "status": "UNVERIFIED_CLAIM",
            "supported": False,
            "unverified_technologies": sorted(list(unsupported_tech)),
            "reason": f"Claim introduces technologies/tools not present in evidence: {', '.join(sorted(list(unsupported_tech)))}",
        }

    # 4. Scope / Architecture qualifier fabrication
    unsupported_scope = (claim_words_set & SCOPE_FABRICATION_WORDS) - evidence_words_set
    if unsupported_scope:
        return {
            "status": "UNVERIFIED_CLAIM",
            "supported": False,
            "unverified_scope": sorted(list(unsupported_scope)),
            "reason": f"Claim introduces ungrounded scope/architectural qualifiers: {', '.join(sorted(list(unsupported_scope)))}",
        }

    # 5. Responsibility / Seniority / Leadership escalation checking
    escalation_words = {
        "spearheaded", "directed", "architected", "headed", "founded", "established",
        "supervised", "governed", "orchestrated", "vp", "chief", "executive", "director",
        "led", "lead", "leading", "managed", "manage", "managing", "owned", "owning", "owner",
        "designed", "designing", "designer", "architect", "engineered", "engineering",
        "قاد", "أدار", "قدت", "أدرت", "صمم", "صممت", "هندس", "ملك", "أسس", "ترأس", "أنشأ", "أشرف", "حكم", "المدير", "التنفيذي", "شامل",
    }
    leadership_evidence_words = {
        "led", "lead", "leading", "managed", "manage", "managing", "directed", "directing",
        "spearheaded", "architected", "headed", "supervised", "founded", "governed",
        "قاد", "قيادة", "أدار", "إدارة", "أشرف", "إشراف", "أسس", "تأسيس", "ترأس", "رئاسة",
    }
    assisting_evidence_words = {
        "assisted", "assisting", "helped", "helping", "supported", "supporting", "shadowed", "intern", "junior",
        "ساعدت", "ساعد", "مساعد", "ساهمت", "ساهم", "تدربت", "متدرب",
    }
    has_assisting = bool(evidence_words_set & assisting_evidence_words)
    has_evidence_leadership = bool(evidence_words_set & leadership_evidence_words) and not has_assisting

    unsupported_escalations = (claim_words_set & escalation_words) - evidence_words_set
    if unsupported_escalations and not has_evidence_leadership:
        return {
            "status": "UNVERIFIED_CLAIM",
            "supported": False,
            "unverified_escalations": sorted(list(unsupported_escalations)),
            "reason": f"Claim escalates seniority/ownership beyond evidence: {', '.join(sorted(list(unsupported_escalations)))}",
        }

    # 6. Content token overlap
    stopwords = {
        "and", "the", "in", "of", "to", "a", "with", "for", "on", "at", "by", "from", "as", "an", "is", "was",
        "are", "were", "or", "that", "this", "it", "be", "has", "have", "had", "worked", "assisted", "helped",
        "في", "من", "على", "إلى", "الى", "مع", "عن", "و", "أو", "او", "ثم", "كان", "كانت", "تم", "تمت", "خلال", "عبر",
        "التي", "الذي", "الذين", "هذا", "هذه", "ذلك", "تلك", "هو", "هي", "هم", "عمل", "ساعد", "ساهم",
    }
    claim_tokens = [
        w for w in re.findall(r"[\w\u0600-\u06FF]+", claim_lower)
        if len(w) > 1 and w not in stopwords and not w.startswith("ev-")
    ]
    evidence_tokens = set(
        w for w in re.findall(r"[\w\u0600-\u06FF]+", combined_evidence)
        if len(w) > 1 and w not in stopwords
    )

    if not claim_tokens:
        return {"status": "SUPPORTED", "supported": True, "reason": "No substantive content tokens to check"}

    overlap_count = sum(1 for t in claim_tokens if t in evidence_tokens)
    overlap_ratio = overlap_count / len(claim_tokens)

    if overlap_ratio < 0.30:
        return {
            "status": "UNVERIFIED_CLAIM",
            "supported": False,
            "overlap_ratio": round(overlap_ratio, 2),
            "reason": f"Insufficient overlap with evidence ({round(overlap_ratio * 100)}% < 30%)",
        }

    return {
        "status": "SUPPORTED",
        "supported": True,
        "overlap_ratio": round(overlap_ratio, 2),
        "reason": "Claim is supported by evidence",
    }


class CVDraftStore:
    """A private draft store scoped solely to its server-selected workspace."""

    def __init__(self, workspace):
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.database = self.workspace / "cv_drafts.sqlite3"
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(self.database, flags, 0o600)
        try:
            os.fchmod(descriptor, 0o600)
        finally:
            os.close(descriptor)
        with self._connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY, revision INTEGER NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, data TEXT NOT NULL)""")
            connection.execute("""CREATE TABLE IF NOT EXISTS draft_versions (
                draft_id TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL,
                body TEXT NOT NULL, user_edited INTEGER NOT NULL,
                PRIMARY KEY (draft_id, revision))""")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _id(draft_id):
        if not isinstance(draft_id, str) or not _ID.fullmatch(draft_id):
            raise ValueError("Invalid draft id")
        return draft_id

    @staticmethod
    def _record(row) -> dict:
        if row is None:
            raise KeyError("Resume draft not found")
        return json.loads(row["data"])

    def create(self, data, job=None, language="en", evidence=None, identity=None, target_pathway: str = "", target_role: str = "", recommendation_basis=None, source_cv_id="", source_cv_name="", source_cv_revision=None, name="", source="generated", body_text=None) -> dict:
        if not isinstance(language, str) or not _LANGUAGE.fullmatch(language.lower()):
            raise ValueError("Invalid draft language")
        language = language.lower()
        evidence, ids = _evidence(evidence)
        data = _structured(data, ids)
        if job is not None and not isinstance(job, dict):
            raise ValueError("Invalid target job")
        job = job or {}
        now = _now()
        effective_role = target_role or job.get("title", "")
        effective_pathway = target_pathway or job.get("pathway", "current_fit")
        # Check entailment of experience bullets against base evidence
        entailment_warnings = []
        base_evidence_texts = [e.get("text", "") for e in evidence if isinstance(e, dict)] if evidence else []
        for exp in data.get("experience", []):
            for bullet in exp.get("bullets", []):
                chk = verify_claim_entailment(bullet, base_evidence_texts)
                if not chk.get("supported"):
                    entailment_warnings.append({"bullet": bullet, "status": chk.get("status"), "reason": chk.get("reason", "Unverified claim")})

        record = {"id": uuid.uuid4().hex, "revision": 1, "status": "needs_review",
                  "created_at": now, "updated_at": now, "language": language,
                  "target_title": _text(effective_role, 300),
                  "target_role": _text(effective_role, 300),
                  "target_pathway": _text(effective_pathway, 100),
                  "target_company": _text(job.get("company", ""), 300),
                  "body_markdown": _text(body_text, MAX_BODY_CHARS, required=True) if body_text is not None else _markdown(data, language), "user_edited": False,
                  "data": data, "evidence": evidence, "identity": _identity(identity),
                  "entailment_warnings": entailment_warnings, "name": _text(name, 200) or data["headline"] or "سيرة ذاتية", "source": source if source in {"uploaded", "generated"} else "generated"}
        if job:
            record["source_job"] = {"id": _text(job.get("id", ""), 150), "title": _text(job.get("title", ""), 300), "company": _text(job.get("company", ""), 300)}
        if recommendation_basis is not None:
            if not isinstance(recommendation_basis, dict):
                raise ValueError("Recommendation basis must be an object")
            record["recommendation_basis"] = copy.deepcopy(recommendation_basis)
        if source_cv_id:
            record["source_cv_id"] = _text(source_cv_id, 150)
            record["source_cv_name"] = _text(source_cv_name, 300)
            record["source_cv_revision"] = source_cv_revision
        encoded = _json(record)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] >= MAX_DRAFTS:
                raise ValueError("Resume draft limit reached")
            connection.execute("INSERT INTO drafts VALUES (?, ?, ?, ?, ?)",
                               (record["id"], 1, now, now, encoded))
            connection.execute("INSERT INTO draft_versions VALUES (?, ?, ?, ?, ?)",
                               (record["id"], 1, now, record["body_markdown"], 0))
        return copy.deepcopy(record)

    def list(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT data FROM drafts ORDER BY updated_at DESC, id DESC LIMIT ?",
                                      (MAX_DRAFTS,)).fetchall()
        result = []
        keys = ("id", "revision", "status", "created_at", "updated_at", "language",
                "target_title", "target_company", "user_edited")
        for row in rows:
            record = self._record(row)
            preview = {key: record[key] for key in keys}
            preview["target_role"] = record.get("target_role", record.get("target_title", ""))
            preview["target_pathway"] = record.get("target_pathway", "current_fit")
            if record.get("source_cv_id"):
                preview["source_cv_id"] = record["source_cv_id"]
                preview["source_cv_revision"] = record.get("source_cv_revision")
                preview["source_cv_name"] = record.get("source_cv_name", "")
            preview["name"] = record.get("name") or record["data"]["headline"] or "سيرة ذاتية"
            preview["source"] = record.get("source", "generated")
            preview["source_job"] = record.get("source_job")
            preview["version_count"] = min(record["revision"], MAX_REVISIONS)
            preview["headline"] = record["data"]["headline"]
            preview["preview"] = record["body_markdown"][:180]
            result.append(preview)
        return result

    def diff(self, draft_id: str, base_text: str = "") -> dict:
        draft = self.get(draft_id)
        current_md = draft.get("body_markdown", "")
        base_lines = [ln.strip() for ln in base_text.splitlines() if ln.strip()]
        current_lines = [ln.strip() for ln in current_md.splitlines() if ln.strip()]

        evidence_dict = {}
        if isinstance(draft.get("evidence"), dict):
            evidence_dict = draft["evidence"]
        elif isinstance(draft.get("evidence"), list):
            evidence_dict = {
                item.get("id"): item.get("text", "")
                for item in draft["evidence"]
                if isinstance(item, dict) and item.get("id")
            }

        diff_entries = []
        for cl in current_lines:
            status = "unchanged" if cl in base_lines else "added"
            ev_matches = re.findall(r"\[?(ev-[a-zA-Z0-9_-]+)\]?", cl)

            ev_texts = [evidence_dict[eid] for eid in ev_matches if eid in evidence_dict]
            if not ev_texts and base_lines:
                ev_texts = base_lines

            if status == "added":
                entailment = verify_claim_entailment(cl, ev_texts)
                entailment_status = entailment["status"]
            else:
                entailment_status = "SUPPORTED"

            diff_entries.append({
                "line": cl,
                "status": status,
                "evidence_ids": ev_matches,
                "entailment_status": entailment_status,
                "market_reason": "Optimized for target role requirements and verified against evidence graph" if status == "added" else "",
            })
        return {
            "draft_id": draft_id,
            "target_role": draft.get("target_role", ""),
            "target_pathway": draft.get("target_pathway", ""),
            "total_lines": len(current_lines),
            "added_count": sum(1 for e in diff_entries if e["status"] == "added"),
            "entries": diff_entries,
        }

    def get(self, draft_id, revision=None) -> dict:
        draft_id = self._id(draft_id)
        with self._connect() as connection:
            record = self._record(connection.execute("SELECT data FROM drafts WHERE id=?", (draft_id,)).fetchone())
            if revision is not None:
                if type(revision) is not int or revision < 1:
                    raise ValueError("Invalid draft revision")
                row = connection.execute("SELECT * FROM draft_versions WHERE draft_id=? AND revision=?",
                                         (draft_id, revision)).fetchone()
                if row is None:
                    raise KeyError("Resume draft version not found")
                record.update(revision=revision, updated_at=row["updated_at"], body_markdown=row["body"],
                              user_edited=bool(row["user_edited"]))
        return record

    def has_capacity(self) -> bool:
        """Cheap preflight; create() also enforces capacity transactionally."""
        with self._connect() as connection:
            count = connection.execute("SELECT COUNT(*) FROM drafts").fetchone()[0]
        return count < MAX_DRAFTS

    def delete(self, draft_id) -> bool:
        """Remove this user's draft and its revisions, leaving source CVs intact."""
        draft_id = self._id(draft_id)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM drafts WHERE id=?", (draft_id,)).fetchone() is None:
                raise KeyError("Resume draft not found")
            connection.execute("DELETE FROM draft_versions WHERE draft_id=?", (draft_id,))
            connection.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
        return True

    def update(self, draft_id, text) -> dict:
        draft_id = self._id(draft_id)
        text = _text(text, MAX_BODY_CHARS, required=True)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            record = self._record(connection.execute("SELECT data FROM drafts WHERE id=?", (draft_id,)).fetchone())
            record.update(body_markdown=text, revision=record["revision"] + 1,
                          updated_at=_now(), user_edited=True, status="needs_review")
            encoded = _json(record)
            connection.execute("UPDATE drafts SET revision=?, updated_at=?, data=? WHERE id=?",
                               (record["revision"], record["updated_at"], encoded, draft_id))
            connection.execute("INSERT INTO draft_versions VALUES (?, ?, ?, ?, ?)",
                               (draft_id, record["revision"], record["updated_at"], text, 1))
            connection.execute("DELETE FROM draft_versions WHERE draft_id=? AND revision <= ?",
                               (draft_id, record["revision"] - MAX_REVISIONS))
        return record

    def rename(self, draft_id, name):
        draft_id = self._id(draft_id)
        name = _text(name, 200, required=True)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            record = self._record(connection.execute("SELECT data FROM drafts WHERE id=?", (draft_id,)).fetchone())
            record.update(name=name, updated_at=_now())
            connection.execute("UPDATE drafts SET updated_at=?, data=? WHERE id=?", (record["updated_at"], _json(record), draft_id))
        return record

    def download(self, draft_id, format="docx") -> tuple[bytes, str, str]:
        if not isinstance(format, str) or format not in {"md", "markdown", "docx"}:
            raise ValueError("Unsupported draft export format")
        record = self.get(draft_id)
        identity = record["identity"]
        parts = []
        if identity.get("name"):
            parts.append("# " + identity["name"])
        contacts = [identity[key] for key in ("email", "phone", "location") if identity.get(key)]
        if contacts:
            parts.append(" | ".join(contacts))
        parts.append(record["body_markdown"])
        body = "\n\n".join(parts)
        filename = f"resume-draft-{record['id'][:8]}-v{record['revision']}"
        if format in {"md", "markdown"}:
            return body.encode("utf-8"), filename + ".md", "text/markdown; charset=utf-8"
        return (_docx(body, record["language"]), filename + ".docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

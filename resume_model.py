"""Versioned, evidence-aware canonical resume data model.

The shape follows JSON Resume where useful, while retaining explicit provenance
and review state needed by the application. It contains no inferred facts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Short = str
Text40 = Annotated[str, Field(max_length=40)]
Text80 = Annotated[str, Field(max_length=80)]
Text120 = Annotated[str, Field(max_length=120)]
Text200 = Annotated[str, Field(max_length=200)]
Text2000 = Annotated[str, Field(max_length=2000)]
Text3000 = Annotated[str, Field(max_length=3000)]
Text4000 = Annotated[str, Field(max_length=4000)]


class ProfileLink(StrictModel):
    network: str = Field(default="", max_length=80)
    url: str = Field(default="", max_length=500)


class Basics(StrictModel):
    name: str = Field(default="", max_length=200)
    label: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=320)
    phone: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=200)
    summary: str = Field(default="", max_length=6000)
    url: str = Field(default="", max_length=500)
    profiles: list[ProfileLink] = Field(default_factory=list, max_length=20)


class Work(StrictModel):
    id: str = Field(default="", max_length=100)
    name: str = Field(default="", max_length=200)
    position: str = Field(default="", max_length=200)
    startDate: str = Field(default="", max_length=40)
    endDate: str = Field(default="", max_length=40)
    summary: str = Field(default="", max_length=4000)
    highlights: list[Text2000] = Field(default_factory=list, max_length=40)
    technologies: list[Text120] = Field(default_factory=list, max_length=60)
    employment_type: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=200)
    results: list[Text2000] = Field(default_factory=list, max_length=40)


class Education(StrictModel):
    institution: str = Field(default="", max_length=240)
    area: str = Field(default="", max_length=200)
    studyType: str = Field(default="", max_length=120)
    startDate: str = Field(default="", max_length=40)
    endDate: str = Field(default="", max_length=40)
    details: list[Text2000] = Field(default_factory=list, max_length=30)


class Certificate(StrictModel):
    name: str = Field(default="", max_length=200)
    issuer: str = Field(default="", max_length=200)
    date: str = Field(default="", max_length=40)
    expiryDate: str = Field(default="", max_length=40)
    url: str = Field(default="", max_length=500)
    identifier: str = Field(default="", max_length=200)
    kind: str = Field(default="", max_length=80)


class Skill(StrictModel):
    name: str = Field(default="", max_length=120)
    keywords: list[Text120] = Field(default_factory=list, max_length=40)
    level: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=100)


class Project(StrictModel):
    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=3000)
    role: str = Field(default="", max_length=200)
    highlights: list[Text2000] = Field(default_factory=list, max_length=30)
    keywords: list[Text120] = Field(default_factory=list, max_length=40)
    url: str = Field(default="", max_length=500)
    startDate: str = Field(default="", max_length=40)
    endDate: str = Field(default="", max_length=40)


class Language(StrictModel):
    language: str = Field(default="", max_length=100)
    fluency: str = Field(default="", max_length=80)


class CustomSection(StrictModel):
    # Free-form profile text is source material and must remain byte-for-byte
    # meaningful, including intentional leading/trailing whitespace.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    id: str = Field(default="", max_length=100)
    title: str = Field(default="", max_length=200)
    items: list[Text4000] = Field(default_factory=list, max_length=40)


class Evidence(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    field_path: str = Field(min_length=1, max_length=300)
    source_type: Literal["user", "profile", "import", "ai"]
    source_id: str = Field(default="", max_length=160)
    original_text: str = Field(default="", max_length=3000)
    status: Literal["verified", "extracted_unconfirmed", "user_supplied", "conflicting", "missing"]
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    location: str = Field(default="", max_length=300)
    updated_at: str = Field(default="", max_length=40)


class ResumeDocument(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    language: Literal["ar", "en"] = "en"
    career_level: str = Field(default="", max_length=100)
    basics: Basics = Field(default_factory=Basics)
    work: list[Work] = Field(default_factory=list, max_length=80)
    education: list[Education] = Field(default_factory=list, max_length=50)
    certificates: list[Certificate] = Field(default_factory=list, max_length=80)
    skills: list[Skill] = Field(default_factory=list, max_length=120)
    projects: list[Project] = Field(default_factory=list, max_length=80)
    languages: list[Language] = Field(default_factory=list, max_length=30)
    sections: list[CustomSection] = Field(default_factory=list, max_length=30)
    section_order: list[Text80] = Field(default_factory=list, max_length=40)
    evidence: list[Evidence] = Field(default_factory=list, max_length=1500)

    @field_validator("section_order")
    @classmethod
    def unique_order(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("section_order entries must be unique")
        return value


def validate_resume(data) -> dict:
    """Validate and return the complete canonical JSON-compatible document."""
    if isinstance(data, ResumeDocument):
        # Pydantic models allow assignment without validation by default; never
        # trust an already-instantiated object at a persistence boundary.
        model = ResumeDocument.model_validate(data.model_dump(mode="python"))
    else:
        model = ResumeDocument.model_validate(data)
    return model.model_dump(mode="json")


def _real_text(value):
    if not isinstance(value, str) or not value.strip():
        return False
    folded = value.strip().casefold()
    return not (folded.startswith("[") and folded.endswith("]") or
                "placeholder" in folded or "your_name" in folded or "your_city" in folded or
                "your_country" in folded)


def make_evidence(data, status="user_supplied", source_type="user", source_id="") -> list[dict]:
    """Create provenance entries for populated leaf values without inference."""
    if status not in {"verified", "extracted_unconfirmed", "user_supplied", "conflicting", "missing"}:
        raise ValueError("Invalid evidence status")
    if source_type not in {"user", "profile", "import", "ai"}:
        raise ValueError("Invalid evidence source")
    doc = validate_resume(data)
    out = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def visit(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                if not path and key in {"evidence", "schema_version", "language", "section_order"}:
                    continue
                visit(item, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                visit(item, f"{path}.{index}")
        elif isinstance(value, str) and value:
            out.append({"id": f"ev-{len(out)+1:04d}", "field_path": path,
                        "source_type": source_type, "source_id": source_id,
                        "original_text": value[:3000], "status": status,
                        "confidence": 1.0 if status == "verified" else (0.5 if status == "user_supplied" else 0.0),
                        "location": "", "updated_at": now})
    visit(doc, "")
    return out[:1500]


def from_profile(profile) -> dict:
    """Map explicitly present profile facts; do not manufacture qualifications."""
    if not isinstance(profile, dict):
        raise ValueError("Profile must be an object")
    doc = ResumeDocument()
    # Free-form profile fields are source material, not failed structured data.
    # Keep them verbatim in reviewable custom sections; never invent employers,
    # dates, degrees or project names to make them fit a structured schema.
    def preserve_freeform(key, title):
        value = profile.get(key)
        if isinstance(value, str) and value.strip():
            text = value
            items = [text[i:i + 4000] for i in range(0, len(text), 4000)]
            doc.sections.append(CustomSection(id=f"profile-{key}", title=title, items=items))
    basics_map = {"name": "name", "label": "title", "email": "email", "phone": "phone",
                  "location": "location", "summary": "summary", "url": "url"}
    for target, source in basics_map.items():
        if _real_text(profile.get(source)):
            setattr(doc.basics, target, profile[source])
    if isinstance(profile.get("skills"), list):
        doc.skills = [Skill(name=item) for item in profile["skills"] if isinstance(item, str) and item.strip()]
    if isinstance(profile.get("languages"), list):
        doc.languages = [Language(language=item) if isinstance(item, str) else Language.model_validate(item)
                         for item in profile["languages"] if isinstance(item, str) or isinstance(item, dict)]
    exp = next((profile.get(key) for key in ("experience_entries", "work_history", "experience")
                if isinstance(profile.get(key), list)), None)
    if isinstance(exp, list):
        doc.work = [Work(id=str(item.get("id", "")), name=str(item.get("company", item.get("name", "")) or ""),
                         position=str(item.get("title", item.get("role", "")) or ""),
                         startDate=str(item.get("start", item.get("startDate", "")) or ""),
                         endDate=str(item.get("end", item.get("endDate", "")) or ""),
                         summary=str(item.get("summary", "") or ""),
                         highlights=[str(x) for x in item.get("bullets", item.get("highlights", [])) if isinstance(x, str)],
                         technologies=[str(x) for x in item.get("tools_and_skills", []) if isinstance(x, str)])
                    for item in exp if isinstance(item, dict)]
    for key in ("experience_entries", "work_history", "experience"):
        preserve_freeform(key, "Experience (profile text)")
    edu = profile.get("education")
    if isinstance(edu, list):
        doc.education = [Education(institution=str(x.get("institution", x.get("school", "")) or ""),
                                   area=str(x.get("area", x.get("field", "")) or ""),
                                   studyType=str(x.get("studyType", x.get("degree", "")) or ""),
                                   startDate=str(x.get("startDate", x.get("start", "")) or ""),
                                   endDate=str(x.get("endDate", x.get("end", "")) or ""),
                                   details=[str(y) for y in x.get("details", []) if isinstance(y, str)])
                       for x in edu if isinstance(x, dict)]
    elif isinstance(edu, str):
        preserve_freeform("education", "Education (profile text)")
    certs = profile.get("structured_certifications") or profile.get("certifications")
    if isinstance(certs, list):
        doc.certificates = [Certificate(name=str(x.get("name", "") or ""), issuer=str(x.get("issuer", "") or ""),
                                        date=str(x.get("year", x.get("date", "")) or ""),
                                        identifier=str(x.get("identifier", "") or "")) if isinstance(x, dict)
                            else Certificate(name=x) for x in certs if isinstance(x, (dict, str))]
    projects = next((profile.get(key) for key in ("structured_projects", "projects")
                     if isinstance(profile.get(key), list)), None)
    if isinstance(projects, list):
        doc.projects = [Project(name=str(x.get("name", "") or ""), description=str(x.get("description", "") or ""),
                                role=str(x.get("role", "") or ""),
                                highlights=[str(v) for v in x.get("highlights", x.get("bullets", [])) if isinstance(v, str)],
                                keywords=[str(v) for v in x.get("keywords", x.get("skills", [])) if isinstance(v, str)],
                                startDate=str(x.get("start", x.get("startDate", "")) or ""),
                                endDate=str(x.get("end", x.get("endDate", "")) or ""))
                         for x in projects if isinstance(x, dict)]
    for key in ("structured_projects", "projects"):
        preserve_freeform(key, "Projects (profile text)")
    doc.evidence = [Evidence.model_validate(item) for item in make_evidence(doc.model_dump(mode="json"), "user_supplied", "profile")]
    return validate_resume(doc)


def from_parsed(parsed, raw="", source_id="") -> dict:
    """Map parser output conservatively and mark every mapped fact unconfirmed."""
    if not isinstance(parsed, dict):
        raise ValueError("Parsed resume must be an object")
    doc = ResumeDocument()
    for field, source in (("name", "name"), ("email", "email"), ("phone", "phone"),
                          ("label", "title"), ("summary", "summary"), ("location", "location"),
                          ("url", "url")):
        if _real_text(parsed.get(source)):
            setattr(doc.basics, field, parsed[source])
    profiles = parsed.get("profiles", [])
    if isinstance(profiles, list):
        doc.basics.profiles = [ProfileLink(network=p["network"], url=p["url"]) for p in profiles
                               if isinstance(p, dict) and isinstance(p.get("network"), str)
                               and isinstance(p.get("url"), str)][:20]
    skills = parsed.get("skills", [])
    if isinstance(skills, list):
        doc.skills = [Skill(name=s) for s in skills if isinstance(s, str)]
    experiences = parsed.get("experience_entries", parsed.get("experience", []))
    if isinstance(experiences, list):
        doc.work = [Work(id=str(e.get("id", "")), name=str(e.get("company", "") or ""),
                         position=str(e.get("title", e.get("role", "")) or ""),
                         startDate=str(e.get("start", e.get("start_date", "")) or ""),
                         endDate=str(e.get("end", e.get("end_date", "")) or ""),
                         summary=str(e.get("summary", "") or ""),
                         highlights=[str(v) for v in e.get("bullets", e.get("highlights", [])) if isinstance(v, str)])
                    for e in experiences if isinstance(e, dict)]
    education = parsed.get("education", [])
    if isinstance(education, list):
        doc.education = [Education(institution=str(e.get("institution", e.get("school", "")) or ""),
                                   area=str(e.get("field", e.get("area", "")) or ""),
                                   studyType=str(e.get("degree", e.get("studyType", "")) or ""),
                                   startDate=str(e.get("start", "") or ""), endDate=str(e.get("end", "") or ""))
                         for e in education if isinstance(e, dict)]
    certs = parsed.get("structured_certifications", parsed.get("certifications", []))
    if isinstance(certs, list):
        doc.certificates = [Certificate(name=str(x.get("name", x.get("title", "")) or ""),
                                        issuer=str(x.get("issuer", "") or ""),
                                        date=str(x.get("year", x.get("date", "")) or "")) if isinstance(x, dict)
                            else Certificate(name=x) for x in certs if isinstance(x, (str, dict))]
    projects = parsed.get("structured_projects", parsed.get("projects", []))
    if isinstance(projects, list):
        doc.projects = [Project(name=str(x.get("name", "") or ""), description=str(x.get("description", "") or ""),
                                role=str(x.get("role", "") or ""),
                                highlights=[str(v) for v in x.get("highlights", x.get("bullets", [])) if isinstance(v, str)],
                                keywords=[str(v) for v in x.get("keywords", []) if isinstance(v, str)])
                         for x in projects if isinstance(x, dict)]
    # Build the evidence only after every mapped field is present, including identity.
    evidence = make_evidence(doc.model_dump(mode="json"), "extracted_unconfirmed", "import", source_id)
    if raw:
        evidence.append({"id": f"ev-raw-{len(evidence)+1:04d}", "field_path": "source_document",
                         "source_type": "import", "source_id": source_id, "original_text": str(raw)[:3000],
                         "status": "extracted_unconfirmed", "confidence": 0.0, "location": "",
                         "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")})
    doc.evidence = [Evidence.model_validate(item) for item in evidence[:1500]]
    return validate_resume(doc)

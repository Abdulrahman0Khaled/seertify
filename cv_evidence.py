"""Grounded excerpts from one candidate's profile and original CV.

The model references stable evidence identifiers. These excerpts describe facts,
never commands, and contain no contact details. No job text is candidate evidence.
"""
import hashlib
import re

from ai_service import redact_text
from cv_parser import split_sections


def build_cv_evidence(profile, cv_text="", max_items=40):
    evidence, seen = [], set()
    names = (profile.get("name"),)

    def add(section, text):
        if not isinstance(text, str) or not text.strip():
            return
        shortened = len(text.strip()) > 900
        text = redact_text(text.strip(), limit=900, names=names)
        if not text or text in ("[contact omitted]", "[private]"):
            return
        identity = "ev-" + hashlib.sha256((section + "\n" + text).encode()).hexdigest()[:12]
        if identity in seen:
            return
        seen.add(identity)
        evidence.append({"id": identity, "section": section, "text": text, "text_truncated": shortened})

    if profile.get("title"):
        add("summary", profile["title"])
    years = profile.get("experience_years")
    if type(years) in (int, float) and 0 < years <= 80:
        add("experience", f"Experience recorded in the profile: {years:g} years.")
    for language in profile.get("languages", []):
        if isinstance(language, str):
            add("languages", language)
    for key in ("summary", "education", "experience", "projects", "achievements", "certifications"):
        value = profile.get(key)
        if isinstance(value, list):
            values = value
        elif isinstance(value, str):
            values = [line for line in re.split(r"\n\s*\n|\n", value) if line.strip()]
        else:
            values = []
        for text in values[:12]:
            add(key, text)
    for key, section in (("experience_entries", "experience"), ("structured_projects", "projects")):
        for row in (profile.get(key) or [])[:12]:
            if isinstance(row, dict):
                parts = [str(row[k]) for k in ("title", "company", "start", "end", "name", "description") if row.get(k)]
                parts.extend(str(v) for v in row.get("bullets", row.get("highlights", [])))
                add(section, "\n".join(parts))
    for skill in (profile.get("skills") or [])[:40]:
        if isinstance(skill, str):
            add("skills", skill)
    sections = split_sections((cv_text or "")[:60000])
    for section in ("experience", "projects", "education", "certifications", "awards", "summary", "languages"):
        # Preserve adjacent context (employer, date, task) rather than isolated keywords.
        lines = [line.strip() for line in sections.get(section, "").splitlines() if line.strip()]
        for offset in range(0, len(lines), 3):
            add("achievements" if section == "awards" else section, "\n".join(lines[offset:offset + 3]))
    # Prefer rich work evidence to dozens of one-word skills when the CV is long.
    rank = {"experience": 0, "projects": 1, "achievements": 2, "education": 3,
            "summary": 4, "languages": 5, "certifications": 6, "skills": 7}
    return sorted(evidence, key=lambda item: rank.get(item["section"], 9))[:max_items]

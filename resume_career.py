"""Conservative bridge from Resume Studio data to the existing career engine."""
from __future__ import annotations

from resume_model import validate_resume
from resume_intelligence import _certificate_held, _skill_match


_ALLOWED = {"verified", "user_supplied"}


def confirmed_profile(document) -> dict:
    """Return only current, explicitly confirmed resume facts in career-engine shape.

    Evidence is checked by exact field path and exact original text. Omitted fields
    stay omitted; this helper never computes duration or adds learning milestones.
    """
    doc = validate_resume(document)
    entries = {}
    for item in doc.get("evidence", []):
        if isinstance(item, dict) and item.get("status") in _ALLOWED:
            # Keep the first matching record; ambiguous duplicate provenance is
            # not enough to upgrade a field.
            entries.setdefault(item.get("field_path"), item)

    def confirmed(path, value):
        ev = entries.get(path)
        return isinstance(value, str) and bool(value.strip()) and ev and ev.get("original_text") == value

    out = {}
    basics = doc.get("basics", {})
    for field in ("name", "email", "phone", "location"):
        if confirmed(f"basics.{field}", basics.get(field)):
            out[field] = basics[field]
    if confirmed("basics.label", basics.get("label")):
        out["title"] = basics["label"]
    if confirmed("basics.summary", basics.get("summary")):
        out["summary"] = basics["summary"]

    skills = []
    for i, skill in enumerate(doc.get("skills", [])):
        name = skill.get("name", "")
        path = f"skills.{i}.name"
        if (confirmed(path, name) and
                _skill_match(path, name, name) and
                name.casefold() not in {s.casefold() for s in skills}):
            skills.append(name)
    if skills:
        out["skills"] = skills

    experiences = []
    for i, item in enumerate(doc.get("work", [])):
        row = {}
        mapping = (("name", "company"), ("position", "title"),
                   ("startDate", "start"), ("endDate", "end"))
        for field, target in mapping:
            value = item.get(field, "")
            if confirmed(f"work.{i}.{field}", value):
                row[target] = value
        for field in ("highlights", "results"):
            values = [value for j, value in enumerate(item.get(field, []))
                      if confirmed(f"work.{i}.{field}.{j}", value)]
            if values:
                row.setdefault("bullets", []).extend(values)
        technologies = [value for j, value in enumerate(item.get("technologies", []))
                        if confirmed(f"work.{i}.technologies.{j}", value)
                        and _skill_match(f"work.{i}.technologies.{j}", value, value)]
        if technologies:
            row["tools_and_skills"] = technologies
        if row:
            experiences.append(row)
    if experiences:
        out["experience_entries"] = experiences

    projects = []
    for i, item in enumerate(doc.get("projects", [])):
        row = {}
        for field in ("name", "description", "role", "url", "startDate", "endDate"):
            value = item.get(field, "")
            if confirmed(f"projects.{i}.{field}", value):
                row[field] = value
        highlights = [value for j, value in enumerate(item.get("highlights", []))
                      if confirmed(f"projects.{i}.highlights.{j}", value)]
        if highlights:
            row["highlights"] = highlights
        keywords = [value for j, value in enumerate(item.get("keywords", []))
                    if confirmed(f"projects.{i}.keywords.{j}", value)
                    and _skill_match(f"projects.{i}.keywords.{j}", value, value)]
        if keywords:
            row["keywords"] = keywords
        if row:
            projects.append(row)
    if projects:
        out["structured_projects"] = projects

    certifications = []
    structured_certifications = []
    for i, item in enumerate(doc.get("certificates", [])):
        name = item.get("name", "")
        if not confirmed(f"certificates.{i}.name", name) or not _certificate_held(doc, name):
            continue
        row = {"name": name}
        for field, target in (("issuer", "issuer"), ("date", "year"), ("identifier", "identifier")):
            value = item.get(field, "")
            if confirmed(f"certificates.{i}.{field}", value):
                row[target] = value
        certifications.append(name)
        structured_certifications.append(row)
    if certifications:
        out["certifications"] = certifications
        out["structured_certifications"] = structured_certifications

    education = []
    for i, item in enumerate(doc.get("education", [])):
        row = {}
        for field in ("institution", "area", "studyType", "startDate", "endDate"):
            value = item.get(field, "")
            if confirmed(f"education.{i}.{field}", value):
                row[field] = value
        details = [value for j, value in enumerate(item.get("details", []))
                   if confirmed(f"education.{i}.details.{j}", value)]
        if details:
            row["details"] = details
        if row:
            education.append(row)
    if education:
        out["education"] = education

    languages = []
    for i, item in enumerate(doc.get("languages", [])):
        row = {}
        for field in ("language", "fluency"):
            value = item.get(field, "")
            if confirmed(f"languages.{i}.{field}", value):
                row[field] = value
        if row:
            languages.append(row)
    if languages:
        out["languages"] = languages
    freeform = {"profile-experience": "experience", "profile-projects": "projects",
                "profile-education": "education", "profile-achievements": "achievements"}
    for i, section in enumerate(doc.get("sections", [])):
        values = [v for j, v in enumerate(section.get("items", []))
                  if confirmed(f"sections.{i}.items.{j}", v)]
        key = freeform.get(section.get("id"))
        if key and values and key not in out:
            out[key] = "\n".join(values)
        if section.get("id") == "profile-experience-years" and values:
            try:
                years = float(values[0])
                if 0 <= years <= 80:
                    out["experience_years"] = years
            except ValueError:
                pass
    return out

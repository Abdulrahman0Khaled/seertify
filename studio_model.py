"""Safe visual document schema and transactional, allowlisted editor commands.

Professional facts live in ``content``; elements contain presentation and stable
field references. Templates and rich text are data, never executable HTML.
"""
from __future__ import annotations

import copy
import math
import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from resume_model import validate_resume
from resume_store import ResumeError, ResumeStore
from studio_templates import BUILTIN_TEMPLATES


def new_id(prefix="el"):
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


class SafeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ElementStyle(SafeModel):
    font_family: str = "Arial"
    font_size: float = Field(default=14, ge=8, le=96)
    font_weight: int = Field(default=400, ge=100, le=900)
    color: str = "#183048"
    background: str = "transparent"
    align: Literal["start", "end", "left", "right", "center", "justify"] = "start"
    direction: Literal["rtl", "ltr", "auto"] = "ltr"
    line_height: float = Field(default=1.4, ge=1, le=3)
    letter_spacing: float = Field(default=0, ge=-2, le=12)
    border_width: float = Field(default=0, ge=0, le=16)
    border_color: str = "#cbd5e1"
    italic: bool = False
    underline: bool = False
    padding: float = Field(default=0, ge=0, le=50)
    border_radius: float = Field(default=0, ge=0, le=40)
    text_indent: float = Field(default=0, ge=0, le=120)

    @field_validator("font_family")
    @classmethod
    def safe_font(cls, value):
        if not re.fullmatch(r"[\w ,'-]{1,100}", value, re.UNICODE):
            raise ValueError("Unsafe font family")
        return value

    @field_validator("color", "background", "border_color")
    @classmethod
    def safe_color(cls, value):
        if not re.fullmatch(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?|transparent", value):
            raise ValueError("Use a hexadecimal color")
        return value


class ElementLayout(SafeModel):
    x: float = Field(default=48, ge=0, le=4000)
    y: float = Field(default=48, ge=0, le=6000)
    width: float = Field(default=698, ge=1, le=4000)
    height: float = Field(default=48, ge=1, le=6000)
    column: int = Field(default=0, ge=0, le=3)


class Page(SafeModel):
    id: str = Field(default_factory=lambda: new_id("page"), pattern=r"^[A-Za-z0-9_-]{1,100}$")
    width: float = Field(default=794, ge=200, le=4000)
    height: float = Field(default=1123, ge=200, le=6000)


class Section(SafeModel):
    id: str = Field(default_factory=lambda: new_id("section"), pattern=r"^[A-Za-z0-9_-]{1,100}$")
    title: str = Field(default="", max_length=200)
    order: int = Field(default=0, ge=0, le=10000)
    visible: bool = True


def safe_url(value, image=False):
    if not value:
        return value
    # User pictures are bounded embedded bitmaps. Remote images would leak
    # private document access and create server-side fetch hazards at export.
    if image and re.fullmatch(r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]{1,2000000}", value):
        return value
    if not image and re.match(r"^(https?://|mailto:|tel:)", value, re.I) and not re.search(r"[\s<>\"']", value):
        return value
    raise ValueError("Unsupported URL")


def validate_rich_text(value, text=""):
    if value is None:
        return None
    count = 0
    leaves = []
    def visit(node, depth=0):
        nonlocal count
        count += 1
        if count > 3000 or depth > 16 or not isinstance(node, dict):
            raise ValueError("Rich text is too complex")
        kind = node.get("type")
        if kind not in {"doc", "paragraph", "text", "heading", "hardBreak", "bulletList", "orderedList", "listItem"}:
            raise ValueError("Unsupported rich text node")
        if set(node) - {"type", "text", "content", "marks", "attrs"}:
            raise ValueError("Unsupported rich text data")
        attrs = node.get("attrs") or {}
        if not isinstance(attrs, dict) or set(attrs) - {"level", "textAlign", "start"}:
            raise ValueError("Unsupported paragraph attributes")
        if "level" in attrs and attrs["level"] not in range(1, 7):
            raise ValueError("Invalid heading level")
        if "textAlign" in attrs and attrs["textAlign"] not in {None, "left", "right", "center", "justify", "start", "end"}:
            raise ValueError("Invalid alignment")
        if "start" in attrs and (type(attrs["start"]) is not int or not 0 <= attrs["start"] <= 10000):
            raise ValueError("Invalid list start")
        if kind == "text":
            if not isinstance(node.get("text"), str) or len(node["text"]) > 20000:
                raise ValueError("Invalid rich text")
            leaves.append(node["text"])
        for mark in node.get("marks", []):
            if not isinstance(mark, dict) or set(mark) - {"type", "attrs"}:
                raise ValueError("Invalid rich text mark")
            mark_kind = mark.get("type")
            mark_attrs = mark.get("attrs") or {}
            if mark_kind not in {"bold", "italic", "underline", "strike", "textStyle", "link"} or not isinstance(mark_attrs, dict):
                raise ValueError("Unsupported rich text mark")
            if mark_kind == "textStyle":
                if set(mark_attrs) - {"color", "fontFamily", "fontSize"}:
                    raise ValueError("Unsupported text style")
                if mark_attrs.get("color"):
                    ElementStyle(color=mark_attrs["color"])
                if mark_attrs.get("fontFamily"):
                    ElementStyle(font_family=mark_attrs["fontFamily"])
                if mark_attrs.get("fontSize") and not re.fullmatch(r"(?:[89]|[1-8][0-9]|9[0-6])(?:\.\d+)?(?:px|pt)", str(mark_attrs["fontSize"])):
                    raise ValueError("Invalid font size")
            elif mark_kind == "link":
                if set(mark_attrs) - {"href", "target", "rel", "class"}:
                    raise ValueError("Unsupported link attributes")
                safe_url(mark_attrs.get("href", ""))
                # Force non-executable, predictable link behavior.
                mark["attrs"] = {"href": mark_attrs.get("href", ""), "target": "_blank", "rel": "noopener noreferrer"}
            elif mark_attrs:
                raise ValueError("Unsupported mark attributes")
        children = node.get("content", [])
        if not isinstance(children, list):
            raise ValueError("Invalid rich text children")
        for child in children:
            visit(child, depth + 1)
        if kind in {"paragraph", "heading", "hardBreak", "listItem"}:
            leaves.append("\n")
    value = copy.deepcopy(value)
    if not isinstance(value, dict) or value.get("type") != "doc":
        raise ValueError("Rich text root must be doc")
    visit(value)
    if re.sub(r"\s+", "", "".join(leaves)) != re.sub(r"\s+", "", text):
        raise ValueError("Rich text and plain text must contain the same words")
    return value


class FlowFragment(SafeModel):
    page_id: str
    start: int = Field(ge=0, le=20000)
    end: int = Field(ge=1, le=20000)
    layout: ElementLayout


class Element(SafeModel):
    id: str = Field(default_factory=new_id, pattern=r"^[A-Za-z0-9_-]{1,100}$")
    type: Literal["text", "heading", "line", "shape", "image"] = "text"
    text: str = Field(default="", max_length=20000)
    page_id: str
    section_id: str = ""
    field_path: str = Field(default="", max_length=300)
    source_reference_ids: list[str] = Field(default_factory=list, max_length=100)
    reading_order: int = Field(default=0, ge=0, le=10000)
    style: ElementStyle = Field(default_factory=ElementStyle)
    layout: ElementLayout = Field(default_factory=ElementLayout)
    rich_text: dict | None = None
    url: str = Field(default="", max_length=2000100)
    flow_fragments: list[FlowFragment] = Field(default_factory=list, max_length=50)
    page_break_before: bool = False
    visible: bool = True

    @model_validator(mode="after")
    def safe_content(self):
        self.__dict__["rich_text"] = validate_rich_text(self.rich_text, self.text)
        safe_url(self.url, image=self.type == "image")
        return self


class DocumentLayout(SafeModel):
    mode: Literal["ats", "free"] = "ats"
    columns: list[float] = Field(default_factory=lambda: [1], min_length=1, max_length=4)
    gap: float = Field(default=24, ge=0, le=100)
    padding: float = Field(default=48, ge=8, le=180)

    @field_validator("columns")
    @classmethod
    def column_widths(cls, value):
        if any(v <= 0 or v > 1 for v in value) or abs(sum(value) - 1) > .02:
            raise ValueError("Column fractions must be positive and sum to one")
        return value


class DesignTokens(SafeModel):
    composition: Literal["linear", "sidebar", "balanced", "labelled"] = "linear"
    heading_font: str = "Arial"
    heading_size: float = Field(default=19, ge=10, le=40)
    name_size: float = Field(default=32, ge=16, le=64)
    header_align: Literal["start", "center", "end"] = "start"
    heading_treatment: Literal["plain", "rule", "tint", "bar"] = "plain"
    accent: str = "#183048"
    block_gap: float = Field(default=7, ge=0, le=40)
    section_gap: float = Field(default=15, ge=0, le=80)

    @model_validator(mode="after")
    def safe_tokens(self):
        ElementStyle(font_family=self.heading_font, color=self.accent)
        return self


class SourceReference(SafeModel):
    id: str = Field(max_length=100)
    source_id: str = Field(default="", max_length=160)
    page_number: int | None = Field(default=None, ge=1, le=100)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    text: str = Field(default="", max_length=20000)
    method: str = Field(default="", max_length=80)


class StudioDocument(SafeModel):
    schema_version: Literal["1.0"] = "1.0"
    document_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    version_id: int = Field(default=1, ge=1)
    language: Literal["ar", "en"] = "en"
    pages: list[Page] = Field(min_length=1, max_length=50)
    sections: list[Section] = Field(default_factory=list, max_length=100)
    elements: list[Element] = Field(default_factory=list, max_length=1500)
    content: dict
    styles: dict = Field(default_factory=dict)
    layout: DocumentLayout = Field(default_factory=DocumentLayout)
    source_references: list[SourceReference] = Field(default_factory=list, max_length=2000)
    template_id: str = Field(default="ats-classic", max_length=100)
    agent_operations: list[dict] = Field(default_factory=list, max_length=200)
    warnings: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def references(self):
        self.__dict__["content"] = validate_resume(self.content)
        pages = {p.id for p in self.pages}
        sections = {s.id for s in self.sections}
        sources = {s.id for s in self.source_references}
        if len(pages) != len(self.pages) or len(sections) != len(self.sections) or len(sources) != len(self.source_references) or len({e.id for e in self.elements}) != len(self.elements):
            raise ValueError("Document identifiers must be unique")
        for element in self.elements:
            if element.page_id not in pages or (element.section_id and element.section_id not in sections) or not set(element.source_reference_ids) <= sources:
                raise ValueError("Element references a missing page, section, or source")
            if element.flow_fragments:
                cursor = 0
                for fragment in element.flow_fragments:
                    if fragment.start != cursor or fragment.end <= cursor or fragment.page_id not in pages:
                        raise ValueError("Invalid continuation range")
                    cursor = fragment.end
                if cursor != len(element.text):
                    raise ValueError("Continuation ranges must preserve the whole paragraph")
            if element.field_path:
                if not re.fullmatch(r"(?:basics|work|education|certificates|skills|projects|languages|sections)(?:\.[A-Za-z_][A-Za-z0-9_]*|\.\d+)+", element.field_path):
                    raise ValueError("Invalid professional field reference")
                try:
                    current = self.content
                    for part in element.field_path.split("."):
                        current = current[int(part) if isinstance(current, list) else part]
                    if isinstance(current, str) and current == element.text.strip():
                        element.__dict__["text"] = current
                    elif not isinstance(current, str) or current != element.text:
                        raise ValueError("Professional field and element text differ")
                except (KeyError, IndexError, TypeError) as exc:
                    raise ValueError("Professional field does not exist") from exc
        if self.styles:
            self.__dict__["styles"] = DesignTokens.model_validate(self.styles).model_dump()
        return self


def validate_studio_document(value):
    return StudioDocument.model_validate(value).model_dump(mode="json")


def from_resume(resume, resume_id, sources=None):
    """Build editable, flow-based blocks without inventing missing career facts."""
    content = validate_resume(resume)
    doc = {"document_id": resume_id, "content": content, "language": content["language"],
           "pages": [{"id": "page-1"}], "sections": [], "elements": [], "warnings": [
               "The document is reconstructed as editable text; original typography is approximate."]}
    page_index, y, order = 1, 48, 0
    labels = {"basics": "البيانات الشخصية", "work": "الخبرات", "education": "التعليم", "skills": "المهارات", "certificates": "الشهادات", "projects": "المشاريع", "languages": "اللغات", "sections": "أقسام إضافية"} if content["language"] == "ar" else {"basics": "Profile", "work": "Experience", "education": "Education", "skills": "Skills", "certificates": "Certifications", "projects": "Projects", "languages": "Languages", "sections": "Additional sections"}
    direction = "rtl" if content["language"] == "ar" else "ltr"
    def append(text, path, section_id, heading=False):
        nonlocal page_index, y, order
        height = max(28, (len(text) // 85 + text.count("\n") + 1) * 22 + 8)
        if y + height > 1070:
            page_index += 1
            doc["pages"].append({"id": f"page-{page_index}"})
            y = 48
        order += 1
        doc["elements"].append({"id": "field-" + path.replace(".", "-") if path else new_id(), "type": "heading" if heading else "text", "text": text,
            "page_id": f"page-{page_index}", "section_id": section_id, "field_path": path,
            "reading_order": order, "style": {"direction": direction, "font_size": 19 if heading else 14, "font_weight": 700 if heading else 400},
            "layout": {"x": 48, "y": y, "width": 698, "height": height}})
        y += height + 6
    def leaves(value, path):
        if isinstance(value, dict):
            for key, val in value.items():
                if key != "id":
                    yield from leaves(val, f"{path}.{key}")
        elif isinstance(value, list):
            for index, val in enumerate(value):
                yield from leaves(val, f"{path}.{index}")
        elif isinstance(value, str) and value:
            yield path, value
    keys = list(dict.fromkeys(["basics"] + [k for k in content["section_order"] if k in labels] + list(labels)))
    for key in keys:
        values = list(leaves(content[key], key))
        if not values:
            continue
        section_id = f"section-{key}"
        doc["sections"].append({"id": section_id, "title": labels[key], "order": len(doc["sections"])})
        if key != "basics":
            append(labels[key], "", section_id, True)
        for path, text in values:
            append(text, path, section_id, path == "basics.name")
    return validate_studio_document(doc)


def validate_template(value):
    if not isinstance(value, dict) or set(value) - {"id", "name", "description", "schema_version", "layout", "style", "elements", "pages", "sections", "tokens", "category", "languages", "ats"}:
        raise ValueError("Unsupported template data")
    if not isinstance(value.get("name"), str) or not 1 <= len(value["name"].strip()) <= 120:
        raise ValueError("Template name is required")
    result = {"id": str(value.get("id") or new_id("template")), "name": value["name"].strip(),
              "description": str(value.get("description", ""))[:400], "schema_version": "1.0",
              "layout": DocumentLayout.model_validate(value.get("layout", {})).model_dump(),
              "style": ElementStyle.model_validate(value.get("style", {})).model_dump()}
    if "tokens" in value:
        result["tokens"] = DesignTokens.model_validate(value["tokens"]).model_dump()
    result["category"] = str(value.get("category", "Personal"))[:80]
    result["languages"] = [v for v in value.get("languages", ["ar", "en"]) if v in {"ar", "en"}]
    result["ats"] = value.get("ats") is True and len(result["layout"]["columns"]) == 1
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", result["id"]):
        raise ValueError("Invalid template identifier")
    # Semantic field paths preserve reusable geometry without professional text.
    if "elements" in value:
        result["pages"] = [Page.model_validate(p).model_dump() for p in value.get("pages", [{"id": "page-1"}])][:50]
        result["sections"] = [Section.model_validate(s).model_dump() for s in value.get("sections", [])][:100]
        result["elements"] = []
        for item in value["elements"][:1500]:
            item = copy.deepcopy(item)
            item.update(text="", rich_text=None, source_reference_ids=[])
            if item.get("field_path") and not re.fullmatch(r"(?:basics|work|education|certificates|skills|projects|languages|sections)(?:\.[A-Za-z_][A-Za-z0-9_]*|\.\d+)+", item["field_path"]):
                raise ValueError("Invalid template field binding")
            result["elements"].append(Element.model_validate(item).model_dump())
    return result


def get_element(doc, element_id):
    for element in doc["elements"]:
        if element["id"] == element_id:
            return element
    raise ResumeError("Element not found", 404, "ELEMENT_NOT_FOUND")


def reflow_document(document, *, preserve_blank_pages=True):
    """Estimate readable text flow using existing page sizes and column ratios.

    Actual font metrics are verified by the browser/export renderer. This layout
    pass preserves all text and reports a block too tall for a printable page.
    """
    doc = copy.deepcopy(document)
    if not doc.get("styles"):
        doc["styles"] = DesignTokens().model_dump()
    if doc.get("styles"):
        from studio_layout import compose_document
        return compose_document(doc, preserve_blank_pages=preserve_blank_pages)
    layout = DocumentLayout.model_validate(doc["layout"]).model_dump()
    padding, gap, columns = layout["padding"], layout["gap"], layout["columns"]
    original_pages = doc["pages"]
    pages = [original_pages[0]]
    page_index, column_index, y = 0, 0, padding
    for element in sorted(doc["elements"], key=lambda el: el["reading_order"]):
        if element.get("page_break_before") and y > padding:
            page_index += 1
            column_index, y = 0, padding
            pages.append(original_pages[page_index] if page_index < len(original_pages) else {**original_pages[0], "id": new_id("page")})
        page = pages[page_index]
        available = page["width"] - 2 * padding - gap * (len(columns) - 1)
        width = max(30, available * columns[column_index])
        font = element["style"]["font_size"]
        if element["type"] in {"text", "heading"}:
            capacity = max(1, width / (font * .58))
            lines = sum(max(1, math.ceil(len(line) / capacity)) for line in element["text"].split("\n"))
            height = max(font * element["style"]["line_height"] + 8,
                         lines * font * element["style"]["line_height"] + 8)
        elif element["type"] == "line":
            height = max(2, element["style"]["border_width"] + 4)
        else:
            height = element["layout"]["height"]
        if y + height > page["height"] - padding and y > padding:
            column_index += 1
            y = padding
            if column_index >= len(columns):
                column_index = 0
                page_index += 1
                pages.append(original_pages[page_index] if page_index < len(original_pages)
                             else {**original_pages[0], "id": new_id("page")})
            page = pages[page_index]
            available = page["width"] - 2 * padding - gap * (len(columns) - 1)
            width = max(30, available * columns[column_index])
            if element["type"] in {"text", "heading"}:
                capacity = max(1, width / (font * .58))
                height = sum(max(1, math.ceil(len(line) / capacity)) for line in element["text"].split("\n")) * font * element["style"]["line_height"] + 8
        x = padding + sum(available * fraction + gap for fraction in columns[:column_index])
        element["page_id"] = page["id"]
        element["layout"].update(x=x, y=y, width=width, height=min(height, 6000), column=column_index)
        y += height + (12 if element["type"] == "heading" else 6)
        if height > page["height"] - 2 * padding:
            warning = "A paragraph is taller than a page; split it manually before exporting."
            if warning not in doc["warnings"]:
                doc["warnings"].append(warning)
    # Preserve intentionally blank pages instead of deleting them on text edits.
    if preserve_blank_pages:
        for page in original_pages:
            if page["id"] not in {p["id"] for p in pages}:
                pages.append(page)
    doc["pages"] = pages
    return doc


def _write_field(content, path, text):
    if not path:
        return
    target = content
    parts = path.split(".")
    for part in parts[:-1]:
        target = target[int(part) if isinstance(target, list) else part]
    target[int(parts[-1]) if isinstance(target, list) else parts[-1]] = text


def _attach_career_text(doc, element):
    """Keep manually inserted text in the same professional content model."""
    if element["field_path"] or not element["text"] or element["type"] not in {"text", "heading"}:
        return
    section_id = element["section_id"] or "studio-additions"
    sections = doc["content"]["sections"]
    index = next((i for i, section in enumerate(sections) if section["id"] == section_id), None)
    if index is None:
        visual_section = next((s for s in doc["sections"] if s["id"] == section_id), None)
        index = len(sections)
        sections.append({"id": section_id, "title": visual_section["title"] if visual_section else "", "items": []})
    item_index = len(sections[index]["items"])
    sections[index]["items"].append(element["text"])
    element["field_path"] = f"sections.{index}.items.{item_index}"


TOOL_FIELDS = {
    "replace_text": {"element_id", "text", "start", "end", "rich_text"}, "insert_text": {"element_id", "text", "start"},
    "add_element": {"element"}, "delete_element": {"element_id"}, "add_section": {"section", "page_id", "text"},
    "delete_section": {"section_id"}, "move_element": {"element_id", "page_id", "x", "y", "column"},
    "resize_element": {"element_id", "width", "height"}, "set_element_style": {"element_id", "style"},
    "set_columns": {"columns", "gap"}, "reorder_sections": {"section_ids"}, "apply_template": {"template_id"},
    "add_page": {"page"}, "delete_page": {"page_id", "delete_contents"}, "set_mode": {"mode"},
    "set_layout": {"layout"}, "fit_pages": {"page_count"}, "create_template": {"template"},
    "set_document_theme": {"tokens", "style"}, "set_page_size": {"size"},
    "set_section_visibility": {"section_id", "visible"},
    "set_element_visibility": {"element_id", "visible"},
    "reorder_elements": {"element_ids"},
    "reset_element_style": {"element_id"},
    "set_page_break": {"element_id", "enabled"},
}


def apply_operations(document, operations, templates=None, agent=False):
    """Validate the entire batch before returning any change for persistence."""
    doc = validate_studio_document(copy.deepcopy(document))
    previous_elements = {e["id"]: copy.deepcopy(e) for e in doc["elements"]}
    old_content = copy.deepcopy(doc["content"])
    if not isinstance(operations, list) or not 1 <= len(operations) <= 100:
        raise ResumeError("Supply 1–100 editor operations", 422, "INVALID_OPERATIONS")
    changes, warnings = [], []
    templates = copy.deepcopy(templates or BUILTIN_TEMPLATES)
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError("Invalid operation")
        tool = operation.get("tool")
        if tool not in TOOL_FIELDS or set(operation) - ({"tool"} | TOOL_FIELDS[tool]):
            raise ResumeError("Unsupported editor operation", 422, "INVALID_OPERATION")
        op = operation
        element = get_element(doc, op["element_id"]) if "element_id" in op else None
        change = {"tool": tool}
        if element and element.get("flow_fragments") and tool in {"move_element","resize_element"}:
            raise ResumeError("Continued paragraphs use linked page flow. Edit typography, margins or columns to resize them.",422,"CONTINUED_PARAGRAPH_LAYOUT")
        if element:
            change.update(element_id=element["id"], before=copy.deepcopy(element))
        if tool in {"replace_text", "insert_text"}:
            before = element["text"]
            value = op["text"]
            if not isinstance(value, str):
                raise ValueError("Text must be a string")
            start, end = op.get("start", 0), op.get("end", len(before))
            if tool == "insert_text":
                end = start
            if type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(before):
                raise ResumeError("Selection range is no longer valid", 409, "SELECTION_CONFLICT")
            after = before[:start] + value + before[end:]
            if agent:
                from resume_intelligence import validate_rewrite, protected_resume_facts
                evidence = [ev for ev in doc["content"].get("evidence", []) if ev.get("field_path") == element["field_path"] and ev.get("status") in {"verified", "user_supplied"} and ev.get("original_text") == before]
                if not evidence:
                    raise ResumeError("Confirm the source paragraph's professional facts before AI rewriting", 422, "EVIDENCE_CONFIRMATION_REQUIRED")
                result = validate_rewrite(before[start:end], value, evidence, protected_resume_facts(doc["content"]))
                if not result["accepted"]:
                    raise ResumeError("AI text changes failed the professional fact checks: " + ", ".join(result["reasons"]), 422, "UNSUPPORTED_FACTS")
            element["text"] = after
            element["rich_text"] = op.get("rich_text")
            _attach_career_text(doc, element)
            _write_field(doc["content"], element["field_path"], after)
        elif tool == "add_element":
            item = copy.deepcopy(op["element"])
            item.setdefault("reading_order", max([e["reading_order"] for e in doc["elements"]] or [0]) + 1)
            element = Element.model_validate(item).model_dump()
            if agent and (element["text"] or element["field_path"]):
                raise ResumeError("AI cannot insert unsupported career facts", 422, "UNSUPPORTED_FACTS")
            _attach_career_text(doc, element)
            doc["elements"].append(element)
            change["element_id"] = element["id"]
        elif tool == "delete_element":
            if element["field_path"]:
                _write_field(doc["content"], element["field_path"], "")
            doc["elements"].remove(element)
            warnings.append("Deleted content is recoverable from version history.")
        elif tool == "add_section":
            if agent and op.get("text"):
                raise ResumeError("Add verified career information manually before asking AI to rewrite it", 422, "UNSUPPORTED_FACTS")
            section_labels = {"projects", "skills", "experience", "education", "certifications", "languages", "publications", "awards", "volunteering", "interests", "summary", "المشاريع", "المهارات", "الخبرات", "التعليم", "الشهادات", "اللغات", "المنشورات", "الجوائز", "التطوع", "الاهتمامات", "الملخص المهني"}
            if agent and str(op["section"].get("title", "")).strip().casefold() not in section_labels:
                raise ResumeError("AI may add an empty standard section; career claims must be supplied by you", 422, "UNSUPPORTED_FACTS")
            section = Section.model_validate({**op["section"], "order": len(doc["sections"])}).model_dump()
            doc["sections"].append(section)
            page_id = op.get("page_id", doc["pages"][-1]["id"])
            item = Element(page_id=page_id, section_id=section["id"], type="heading", text=section["title"], reading_order=len(doc["elements"]), style=ElementStyle(font_size=19, font_weight=700)).model_dump()
            doc["elements"].append(item)
            if op.get("text"):
                added = Element(page_id=page_id, section_id=section["id"], text=op["text"], reading_order=len(doc["elements"]), layout=ElementLayout(y=100)).model_dump()
                _attach_career_text(doc, added)
                doc["elements"].append(added)
            change["section_id"] = section["id"]
        elif tool == "delete_section":
            sid = op["section_id"]
            if sid not in {s["id"] for s in doc["sections"]}:
                raise ResumeError("Section not found", 404, "SECTION_NOT_FOUND")
            for el in doc["elements"]:
                if el["section_id"] == sid and el["field_path"]:
                    _write_field(doc["content"], el["field_path"], "")
            doc["sections"] = [s for s in doc["sections"] if s["id"] != sid]
            doc["elements"] = [e for e in doc["elements"] if e["section_id"] != sid]
            warnings.append("This proposal deletes a section; review it before applying.")
        elif tool == "move_element":
            if "page_id" in op:
                element["page_id"] = op["page_id"]
            element["layout"].update({key: op[key] for key in ("x", "y", "column") if key in op})
            if "column" in op and "x" not in op:
                columns = doc["layout"]["columns"]
                column = op["column"]
                if type(column) is not int or not 0 <= column < len(columns):
                    raise ValueError("Add the target column before moving content into it")
                page = next(p for p in doc["pages"] if p["id"] == element["page_id"])
                padding, gap = doc["layout"]["padding"], doc["layout"]["gap"]
                available = page["width"] - 2 * padding - gap * (len(columns) - 1)
                element["layout"].update(x=padding + sum(available * fraction + gap for fraction in columns[:column]), width=max(1, available * columns[column]))
        elif tool == "resize_element":
            element["layout"].update(width=op["width"], height=op["height"])
        elif tool == "set_element_style":
            element["style"] = ElementStyle.model_validate({**element["style"], **op["style"]}).model_dump()
        elif tool == "reset_element_style":
            reset, _, _ = apply_operations(doc, [{"tool": "apply_template", "template_id": doc["template_id"]}], templates)
            element["style"] = copy.deepcopy(get_element(reset, element["id"])["style"])
            element["rich_text"] = None
        elif tool == "set_page_break":
            if doc["layout"]["mode"] != "ats":
                raise ValueError("Flow page breaks require ATS mode; move elements to pages in free mode")
            if type(op["enabled"]) is not bool:
                raise ValueError("Page break must be boolean")
            element["page_break_before"] = op["enabled"]
        elif tool == "set_columns":
            doc["layout"].update(columns=op["columns"], gap=op.get("gap", doc["layout"]["gap"]))
        elif tool == "reorder_sections":
            ids = op["section_ids"]
            if not isinstance(ids, list) or len(ids) != len(set(ids)) or set(ids) != {s["id"] for s in doc["sections"]}:
                raise ValueError("Supply every section identifier exactly once")
            doc["sections"].sort(key=lambda s: ids.index(s["id"]))
            for index, section in enumerate(doc["sections"]):
                section["order"] = index
            doc["elements"].sort(key=lambda e: (ids.index(e["section_id"]) if e["section_id"] in ids else -1, e["reading_order"]))
            for index, el in enumerate(doc["elements"]):
                el["reading_order"] = index
        elif tool == "reorder_elements":
            ids = op["element_ids"]
            if not isinstance(ids, list) or len(ids) != len(set(ids)) or set(ids) != {e["id"] for e in doc["elements"]}:
                raise ValueError("Supply every element identifier exactly once")
            for el in doc["elements"]:
                el["reading_order"] = ids.index(el["id"])
        elif tool == "apply_template":
            template = next((t for t in templates if t["id"] == op["template_id"]), None)
            if template is None:
                raise ResumeError("Template not found", 404, "TEMPLATE_NOT_FOUND")
            template = validate_template(template)
            doc["layout"] = template["layout"]
            doc["template_id"] = template["id"]
            doc["styles"] = template.get("tokens", {})
            for el in doc["elements"]:
                style = {**el["style"], **template["style"]}
                # Typography defaults must not turn Arabic paragraphs LTR or
                # erase an intentional direction on a mixed-language block.
                style["direction"] = el["style"]["direction"]
                if el["type"] == "heading":
                    style.update(font_size=20, font_weight=700)
                if doc["styles"]:
                    tokens = doc["styles"]
                    if el["type"] == "heading":
                        style.update(font_family=tokens["heading_font"], font_size=tokens["heading_size"], color=tokens["accent"])
                        treatment = tokens["heading_treatment"]
                        style.update(background=tokens["accent"] if treatment == "bar" else "#f0f3f5" if treatment == "tint" else "transparent",
                                     border_width=1 if treatment == "rule" else 0, border_color=tokens["accent"])
                        if treatment == "bar":
                            style["color"] = "#ffffff"
                    if el["section_id"] == "section-basics":
                        style["align"] = tokens["header_align"]
                        if el["field_path"] == "basics.name":
                            style.update(font_size=tokens["name_size"], background="transparent", border_width=0, color=tokens["accent"])
                el["style"] = style
            # Saved scaffolds bind existing text by semantic field path. Reusing
            # a design never copies another resume's personal facts.
            for page in template.get("pages", []):
                if page["id"] not in {p["id"] for p in doc["pages"]}:
                    doc["pages"].append(page)
            for section in template.get("sections", []):
                if section["id"] not in {s["id"] for s in doc["sections"]}:
                    doc["sections"].append(section)
            bindings = {el["field_path"]: el for el in doc["elements"] if el["field_path"]}
            for scaffold in template.get("elements", []):
                match = bindings.get(scaffold["field_path"]) if scaffold["field_path"] else None
                if match:
                    for key in ("layout", "style", "page_id", "reading_order"):
                        match[key] = copy.deepcopy(scaffold[key])
                    if scaffold["section_id"]:
                        match["section_id"] = scaffold["section_id"]
                else:
                    placeholder = copy.deepcopy(scaffold)
                    placeholder.update(id=new_id(), field_path="", text="", rich_text=None, source_reference_ids=[])
                    doc["elements"].append(placeholder)
        elif tool == "create_template":
            template = validate_template(op["template"])
            if any(t["id"] == template["id"] for t in templates):
                raise ResumeError("Use a new template identifier", 409, "TEMPLATE_CONFLICT")
            if agent and template.get("elements"):
                raise ResumeError("AI templates may define validated styles and layout only", 422, "INVALID_TEMPLATE")
            templates.append(template)
            change["template_id"] = template["id"]
        elif tool == "fit_pages":
            page_count = op["page_count"]
            if type(page_count) is not int or not 1 <= page_count <= 10:
                raise ValueError("Choose 1–10 target pages")
            best = reflow_document(doc, preserve_blank_pages=False)
            for padding, font_scale, line_height in ((40, 1, 1.35), (32, .95, 1.25), (24, .9, 1.2), (24, .85, 1.15)):
                if len(best["pages"]) <= page_count and not any(el["layout"]["y"] + el["layout"]["height"] > next(p for p in best["pages"] if p["id"] == el["page_id"])["height"] - best["layout"]["padding"] for el in best["elements"]):
                    break
                candidate = copy.deepcopy(doc)
                candidate["layout"].update(mode="ats", padding=padding, gap=min(16, candidate["layout"]["gap"]))
                if candidate["styles"]:
                    candidate["styles"].update(block_gap=min(3, candidate["styles"]["block_gap"]), section_gap=min(9, candidate["styles"]["section_gap"]))
                for el in candidate["elements"]:
                    if el["type"] in {"text", "heading"}:
                        el["style"]["font_size"] = max(16 if el["type"] == "heading" else 11, round(el["style"]["font_size"] * font_scale, 1))
                        el["style"]["line_height"] = min(el["style"]["line_height"], line_height)
                best = reflow_document(candidate, preserve_blank_pages=False)
            oversized = any(el["layout"]["y"] + el["layout"]["height"] > next(p for p in best["pages"] if p["id"] == el["page_id"])["height"] - best["layout"]["padding"] for el in best["elements"])
            if len(best["pages"]) > page_count or oversized:
                warnings.append("The requested page count could not be achieved without removing content or reducing text below a readable size. All experience text is preserved; review the compacted preview.")
            else:
                warnings.append("Page fit uses estimated font metrics; review PDF pagination before sharing.")
            doc = best
        elif tool == "add_page":
            doc["pages"].append(Page.model_validate(op.get("page", {})).model_dump())
        elif tool == "delete_page":
            pid = op["page_id"]
            if pid not in {p["id"] for p in doc["pages"]} or len(doc["pages"]) == 1:
                raise ValueError("The document must retain at least one page")
            contents = [e for e in doc["elements"] if e["page_id"] == pid]
            if contents and op.get("delete_contents") is not True:
                raise ResumeError("Move the page contents first or explicitly delete them", 422, "PAGE_NOT_EMPTY")
            for el in contents:
                if el["field_path"]:
                    _write_field(doc["content"], el["field_path"], "")
            doc["elements"] = [e for e in doc["elements"] if e["page_id"] != pid]
            doc["pages"] = [p for p in doc["pages"] if p["id"] != pid]
            if contents:
                warnings.append("This operation deletes the page contents.")
        elif tool == "set_mode":
            if doc["layout"]["mode"] != op["mode"]:
                warnings.append("Changing modes may reflow positions and page breaks; review the preview.")
            doc["layout"]["mode"] = op["mode"]
        elif tool == "set_layout":
            doc["layout"].update(op["layout"])
        elif tool == "set_document_theme":
            doc["styles"] = DesignTokens.model_validate({**doc["styles"], **op.get("tokens", {})}).model_dump()
            for el in doc["elements"]:
                if "style" in op:
                    overrides = {k: v for k, v in op["style"].items() if k != "font_size" or el["type"] != "heading"}
                    el["style"] = ElementStyle.model_validate({**el["style"], **overrides}).model_dump()
                if el["type"] == "heading" and "accent" in op.get("tokens", {}):
                    if el["style"]["background"] != "transparent" and doc["styles"]["heading_treatment"] == "bar" and el["field_path"] != "basics.name":
                        el["style"].update(background=doc["styles"]["accent"], color="#ffffff")
                    else:
                        el["style"]["color"] = doc["styles"]["accent"]
                    el["style"]["border_color"] = doc["styles"]["accent"]
        elif tool == "set_page_size":
            sizes = {"A4": (794, 1123), "Letter": (816, 1056)}
            if op["size"] not in sizes:
                raise ValueError("Choose A4 or Letter")
            for page in doc["pages"]:
                page["width"], page["height"] = sizes[op["size"]]
        elif tool == "set_element_visibility":
            if type(op["visible"]) is not bool:
                raise ValueError("Visibility must be boolean")
            element["visible"] = op["visible"]
        elif tool == "set_section_visibility":
            if type(op["visible"]) is not bool:
                raise ValueError("Visibility must be boolean")
            section = next((s for s in doc["sections"] if s["id"] == op["section_id"]), None)
            if not section:
                raise ValueError("Unknown section")
            section["visible"] = op["visible"]
        if element and tool != "delete_element":
            change["after"] = copy.deepcopy(element)
        changes.append(change)
    for item in doc["elements"]:
        item["flow_fragments"] = []
    ResumeStore._refresh_provenance(old_content, doc["content"], source_id="studio-agent-approved" if agent else "studio-user-edit")
    for evidence in doc["content"]["evidence"]:
        evidence["original_text"] = evidence["original_text"][:3000]
    doc["warnings"] = list(dict.fromkeys(doc["warnings"] + warnings))[-50:]
    doc = validate_studio_document(doc)
    flow_tools = {"replace_text", "insert_text", "set_element_style", "reset_element_style", "set_page_break", "set_columns", "reorder_sections", "reorder_elements", "apply_template", "set_mode", "set_layout", "add_section", "delete_section", "set_document_theme", "set_page_size", "set_section_visibility", "set_element_visibility", "delete_element", "add_element"}
    free_scaffold = doc["layout"]["mode"] == "free" and any(op["tool"] == "apply_template" and any(t["id"] == op["template_id"] and t.get("elements") for t in templates) for op in operations)
    continued_edit = any(previous_elements.get(op.get("element_id"),{}).get("flow_fragments") and op["tool"] in {"replace_text","insert_text","set_element_style","reset_element_style","set_page_break"} for op in operations)
    did_reflow = False
    if (doc["layout"]["mode"] == "ats" and any(op["tool"] in flow_tools for op in operations) or continued_edit or any(op["tool"]=="set_mode" for op in operations)
            or any(op["tool"] in {"apply_template", "set_columns"} for op in operations) and not free_scaffold):
        if not any(op["tool"] in {"move_element", "resize_element", "add_page", "delete_page"} for op in operations):
            doc = reflow_document(doc)
            did_reflow = True
    if not did_reflow:
        for el in doc["elements"]:
            prior = previous_elements.get(el["id"])
            if prior and all(el[k] == prior[k] for k in ("text","rich_text","layout","style","page_id")):
                el["flow_fragments"] = prior["flow_fragments"]
    doc["warnings"]=[w for w in doc["warnings"] if not w.startswith("Layout:")]
    for el in doc["elements"]:
        if not el.get("visible",True):
            continue
        if el["style"]["font_size"]<11:
            doc["warnings"].append("Layout: Small text may be difficult to read.")
        if el["layout"]["width"] < 80:
            doc["warnings"].append("Layout: Narrow columns may make text difficult to read.")
        def luminance(color):
            if len(color)==4:
                color="#"+"".join(c*2 for c in color[1:])
            if len(color)!=7:
                return None
            values=[int(color[i:i+2],16)/255 for i in (1,3,5)]
            values=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in values]
            return sum(v*w for v,w in zip(values,(.2126,.7152,.0722)))
        foreground=luminance(el["style"]["color"])
        background=luminance(el["style"]["background"] if el["style"]["background"]!="transparent" else "#ffffff")
        if foreground is not None and background is not None and (max(foreground,background)+.05)/(min(foreground,background)+.05)<3:
            doc["warnings"].append("Layout: Text contrast is low. Choose a darker text or lighter background.")
    doc["warnings"]=list(dict.fromkeys(doc["warnings"]))[-50:]
    return validate_studio_document(doc), changes, warnings

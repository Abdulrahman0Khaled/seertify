"""Immutable, searchable PDF and its canonical page pixels.

Only the PDF renderer lays out the document. Every page shown by the approved
preview and the PNG download is rasterized from those exact PDF bytes. This
module accepts an isolated, empty staging directory; publication and scheduling
belong to the render job service.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import io
import json
import math
import platform
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from resume_documents import DocumentError

ROOT = Path(__file__).resolve().parent
SCHEMA_VERSION = "1.0"
RASTER_SCALE = 1.5  # PDF points to pixels; independent of display DPR and zoom.
MAX_RASTER_PIXELS = 40_000_000
MAX_ARTIFACT_BYTES = 10_000_000


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _file_sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache(maxsize=1)
def _engine_description():
    versions = {name: importlib.metadata.version(name) for name in
                ("weasyprint", "pypdfium2", "Pillow", "pypdf")}
    code = {name: _file_sha(ROOT / name) for name in
            ("studio_canonical.py", "studio_documents.py", "studio_fonts.py", "studio_flow.py", "studio_model.py")}
    bundled = {path.name: _file_sha(path) for path in sorted((ROOT / "static/redesign/fonts").glob("*.ttf"))}
    # Fontconfig may supply Latin fonts and per-glyph fallbacks. Include the
    # complete local font set, rather than fingerprinting only the primary face.
    # This command reads local configuration, never a document-controlled URL.
    system = []
    try:
        result = subprocess.run(["fc-list", "--format=%{file}\n"], check=True, capture_output=True, text=True, timeout=10)
        for name in sorted(set(result.stdout.splitlines())):
            path = Path(name)
            if path.is_file():
                system.append({"name": path.name, "sha256": _file_sha(path)})
    except (OSError, subprocess.SubprocessError):
        # Fontconfig is required by the existing renderer. Without a trustworthy
        # inventory an artifact could be cached under an incorrect font identity.
        raise DocumentError("The rendering font inventory is unavailable.", 503, "FONT_INVENTORY_UNAVAILABLE") from None
    if not system or not bundled:
        raise DocumentError("Required rendering fonts are unavailable.", 503, "FONT_INVENTORY_UNAVAILABLE")
    return {"schema_version": SCHEMA_VERSION, "renderer": "weasyprint-searchable-pdf/pdfium-pages",
            "raster_scale": RASTER_SCALE, "versions": versions, "code": code,
            "bundled_fonts": bundled, "system_fonts_sha256": _sha(_json(system)),
            "system_font_count": len(system), "platform": platform.platform(),
            "machine": platform.machine(), "python": platform.python_version()}


def engine_identity():
    """Fingerprint renderer code, fonts, dependencies and raster configuration."""
    return _sha(_json(_engine_description()))


def artifact_identity(document):
    """Deterministic identity for a validated immutable document revision."""
    from studio_model import validate_studio_document
    doc = validate_studio_document(document)
    return _sha(_json({"engine_version": engine_identity(), "document": doc}))


@lru_cache(maxsize=256)
def _resolve_font(family, weight, italic):
    requested = family.strip().strip("'\"")
    if requested in {"IBM Plex Sans Arabic", "Studio Arabic"}:
        filename = "plex-arabic-semibold.ttf" if requested == "IBM Plex Sans Arabic" and weight >= 500 else "plex-arabic-regular.ttf"
        path = ROOT / "static/redesign/fonts" / filename
        return {"requested": requested, "font_weight": weight, "italic": italic,
                "resolved": "IBM Plex Sans Arabic", "source": "bundled",
                "file_sha256": _file_sha(path), "substituted": False}
    style = ("Bold" if weight >= 600 else "Regular") + (" Italic" if italic else "")
    try:
        result = subprocess.run(["fc-match", "--format=%{family}|%{file}", "--", requested + ":style=" + style],
                                check=True, capture_output=True, text=True, timeout=5)
        resolved, filename = result.stdout.split("|", 1)
        path = Path(filename)
        if not resolved or not path.is_file():
            raise ValueError("Unresolved font")
    except (OSError, subprocess.SubprocessError, ValueError):
        raise DocumentError("A document font could not be resolved.", 503, "FONT_RESOLUTION_UNAVAILABLE") from None
    generic = requested in {"sans-serif", "serif", "monospace", "system-ui"}
    return {"requested": requested, "font_weight": weight, "italic": italic,
            "resolved": resolved, "source": "fontconfig", "file_sha256": _file_sha(path),
            "substituted": not generic and requested.casefold() not in {part.strip().casefold() for part in resolved.split(",")}}


def _font_resolutions(document):
    requests = set()
    for element in document["elements"]:
        if element["type"] not in {"text", "heading"}:
            continue
        style = element["style"]
        base = (style["font_family"], style["font_weight"], style["italic"])
        requests.add(base)

        def walk(node, current):
            family, weight, italic = current
            for mark in node.get("marks", []):
                if mark["type"] == "bold":
                    weight = max(weight, 700)
                elif mark["type"] == "italic":
                    italic = True
                elif mark["type"] == "textStyle":
                    family = mark.get("attrs", {}).get("fontFamily", family)
            if node.get("type") == "text":
                requests.add((family, weight, italic))
            for child in node.get("content", []):
                walk(child, (family, weight, italic))

        if element.get("rich_text"):
            walk(element["rich_text"], base)
    return [dict(_resolve_font(*entry)) for entry in sorted(requests)]


def _pdf_font_inventory(pdf):
    from pypdf import PdfReader
    entries = {}
    for page in PdfReader(io.BytesIO(pdf)).pages:
        for reference in (page.get("/Resources", {}).get("/Font") or {}).values():
            font = reference.get_object()
            name = str(font.get("/BaseFont", ""))
            descendants = font.get("/DescendantFonts")
            actual = descendants[0].get_object() if descendants else font
            descriptor = actual.get("/FontDescriptor")
            embedded = []
            if descriptor:
                descriptor = descriptor.get_object()
                for key in ("/FontFile", "/FontFile2", "/FontFile3"):
                    if descriptor.get(key):
                        embedded.append(_sha(descriptor[key].get_object().get_data()))
            entries[name] = {"base_font": name, "embedded": bool(embedded), "embedded_sha256": embedded}
    return [entries[key] for key in sorted(entries)]


def _pixel_sha(image):
    # Include mode/dimensions, so identical byte streams with different geometry
    # cannot be treated as the same approved page.
    return _sha(_json({"mode": image.mode, "size": list(image.size)}) + image.tobytes())


def _blob_entry(blob, name):
    return {"file": name, "sha256": _sha(blob), "bytes": len(blob)}


def build_artifact(document, output_dir):
    """Build one searchable PDF, page PNGs, joined PNG and an identity manifest.

    No browser screenshot, local filesystem URL, remote asset fetch or second
    PDF layout occurs here. The caller must atomically publish the completed
    staging directory, and delete it after any failure.
    """
    from PIL import Image
    import pypdfium2
    from studio_documents import render_studio_document
    from studio_model import validate_studio_document

    started = time.monotonic()
    doc = validate_studio_document(document)
    hidden = {section["id"] for section in doc["sections"] if not section.get("visible", True)}
    page_geometry = {page["id"]: page for page in doc["pages"]}
    for element in doc["elements"]:
        if element["type"] not in {"image", "shape", "line"} or element["section_id"] in hidden or not element.get("visible", True):
            continue
        geometry = element["layout"]
        page = page_geometry[element["page_id"]]
        if geometry["x"] + geometry["width"] > page["width"] + 2 or geometry["y"] + geometry["height"] > page["height"] + 2:
            raise DocumentError("A graphic extends beyond its approved page.", 422, "LAYOUT_OVERFLOW")
    identity = artifact_identity(doc)
    directory = Path(output_dir)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or any(directory.iterdir()):
        raise DocumentError("The artifact staging directory must be empty.", 409, "ARTIFACT_DIRECTORY_CONFLICT")

    font_resolutions = _font_resolutions(doc)
    artifact = render_studio_document(doc, "pdf")
    pdf = artifact["blob"]
    pdf_fonts = _pdf_font_inventory(pdf)
    if any(not font["embedded"] for font in pdf_fonts):
        raise DocumentError("A PDF font was not embedded.", 422, "FONT_EMBEDDING_MISMATCH")
    (directory / "document.pdf").write_bytes(pdf)
    pages = []
    source = pypdfium2.PdfDocument(pdf)
    sheet = None
    try:
        if len(source) != len(doc["pages"]):
            raise DocumentError("Rendered page count differs from the document.", 422, "CANONICAL_PAGE_MISMATCH")
        dimensions = []
        for index in range(len(source)):
            page = source[index]
            try:
                width, height = page.get_size()
            finally:
                page.close()
            expected = doc["pages"][index]
            if abs(width - expected["width"] * .75) > .1 or abs(height - expected["height"] * .75) > .1:
                raise DocumentError("Rendered page size differs from the document.", 422, "CANONICAL_PAGE_MISMATCH")
            dimensions.append((math.ceil(width * RASTER_SCALE), math.ceil(height * RASTER_SCALE)))
        width = max(size[0] for size in dimensions)
        height = sum(size[1] for size in dimensions)
        if sum(w * h for w, h in dimensions) > MAX_RASTER_PIXELS or width * height > MAX_RASTER_PIXELS:
            raise DocumentError("Approved pages exceed the raster pixel budget.", 422, "PREVIEW_TOO_LARGE")
        sheet = Image.new("RGB", (width, height), "white")
        offset = 0
        for index, (pixel_width, pixel_height) in enumerate(dimensions):
            page = source[index]
            bitmap = None
            image = None
            try:
                bitmap = page.render(scale=RASTER_SCALE)
                image = bitmap.to_pil().convert("RGB")
                if image.size != (pixel_width, pixel_height):
                    raise DocumentError("Unexpected raster geometry.", 422, "CANONICAL_PAGE_MISMATCH")
                name = f"page-{index + 1}.png"
                image.save(directory / name, format="PNG")
                pixel_hash = _pixel_sha(image)
                with Image.open(directory / name) as decoded:
                    if _pixel_sha(decoded.convert("RGB")) != pixel_hash:
                        raise DocumentError("Page encoding changed approved pixels.", 422, "CANONICAL_PIXEL_MISMATCH")
                sheet.paste(image, (0, offset))
                entry = _blob_entry((directory / name).read_bytes(), name)
                entry.update({"page_number": index + 1, "page_id": doc["pages"][index]["id"],
                              "width": doc["pages"][index]["width"], "height": doc["pages"][index]["height"],
                              "pixel_width": pixel_width, "pixel_height": pixel_height,
                              "offset_y": offset, "pixel_sha256": pixel_hash})
                pages.append(entry)
                offset += pixel_height
            finally:
                if image is not None:
                    image.close()
                if bitmap is not None:
                    bitmap.close()
                page.close()
        sheet.save(directory / "document.png", format="PNG")
        with Image.open(directory / "document.png") as decoded:
            for entry in pages:
                crop = decoded.crop((0, entry["offset_y"], entry["pixel_width"], entry["offset_y"] + entry["pixel_height"]))
                try:
                    if _pixel_sha(crop.convert("RGB")) != entry["pixel_sha256"]:
                        raise DocumentError("Joined PNG differs from approved pages.", 422, "CANONICAL_PIXEL_MISMATCH")
                finally:
                    crop.close()
    finally:
        if sheet is not None:
            sheet.close()
        source.close()
    png = (directory / "document.png").read_bytes()
    if len(png) > MAX_ARTIFACT_BYTES:
        raise DocumentError("PNG exceeds the artifact byte budget.", 413, "EXPORT_TOO_LARGE")
    validation = {key: value for key, value in artifact["validation"].items() if key != "extracted_text"}
    font_warnings = [f"Font '{entry['requested']}' resolved to '{entry['resolved']}' on the rendering server."
                     for entry in font_resolutions if entry["substituted"]]
    manifest = {"schema_version": SCHEMA_VERSION, "artifact_id": identity,
                "engine_version": engine_identity(), "engine": _engine_description(),
                "document_id": doc["document_id"], "version_id": doc["version_id"],
                "input_sha256": _sha(_json(doc)), "pages": pages, "page_count": len(pages),
                "pdf": _blob_entry(pdf, "document.pdf"), "png": _blob_entry(png, "document.png"),
                "raster_scale": RASTER_SCALE, "text_layer": True, "pixel_verified": True,
                "font_resolutions": font_resolutions, "pdf_fonts": pdf_fonts, "font_warnings": font_warnings,
                "font_resolution_scope": "Requested primary faces use fontconfig/bundled mappings; embedded PDF inventory records the actual final glyph fonts, including fallbacks.",
                "validation": validation, "build_seconds": round(time.monotonic() - started, 6)}
    (directory / "manifest.json").write_bytes(_json(manifest))
    return manifest

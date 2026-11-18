"""Isolated geometry/OCR worker. No network, user paths, or arbitrary commands."""
from __future__ import annotations

import base64
import io
import json
import math
import re
import sys
import unicodedata


MAX_LAYOUT_LINES = 1000


def _check_layout_line_count(count):
    if count > MAX_LAYOUT_LINES:
        raise ValueError("DOCUMENT_LINE_LIMIT")


def _rtl_word(text):
    """Restore logical order for an Arabic word emitted in visual glyph order.

    Keep combining marks attached to their base character. Latin words and
    numbers are left intact; only strong RTL words are reversed.
    """
    direction = next((unicodedata.bidirectional(ch) for ch in text
                      if unicodedata.bidirectional(ch) in {"L", "R", "AL"}), "")
    # Some PDF extractors attach a leading plus to the left of an LTR phone
    # number because the surrounding line is RTL.
    if re.fullmatch(r"\d+[+]", text):
        return "+" + text[:-1]
    if direction not in {"R", "AL"}:
        return text
    clusters = []
    for char in text:
        if unicodedata.combining(char) and clusters:
            clusters[-1] += char
        else:
            clusters.append(char)
    return "".join(reversed(clusters))


def _normalized_token(text):
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", text).casefold(), flags=re.UNICODE)


def _native_line_match(row, native_lines, used_native_lines):
    """Choose a pypdf text line only when its lexical coverage is clear.

    Geometry words from some PDF engines are in visual order. We use pypdf's
    line text as the source sequence only when every substantial geometry
    token is present directly or as a reversed RTL word. Coordinates remain
    the pdfplumber union box for the matched words.
    """
    words = [word["text"] for word in row if _normalized_token(word["text"])]
    total = sum(len(_normalized_token(word)) for word in words)
    if not total:
        return None
    best = (0.0, None)
    for line_index, line in enumerate(native_lines):
        if line_index in used_native_lines:
            continue
        normalized_line = _normalized_token(line)
        if not normalized_line or total / len(normalized_line) < .80:
            continue
        covered, used_ranges = 0, []
        for word in words:
            token = _normalized_token(word)
            candidates = {token}
            reversed_word = _normalized_token(_rtl_word(word))
            if reversed_word != token:
                candidates.add(reversed_word)
            found = None
            for candidate in candidates:
                if not candidate:
                    continue
                for match in re.finditer(re.escape(candidate), normalized_line):
                    span = match.span()
                    if all(span[1] <= start or span[0] >= end for start, end in used_ranges):
                        found = span
                        break
                if found:
                    break
            if found:
                used_ranges.append(found)
                covered += len(token)
        score = covered / total
        if score > best[0]:
            best = (score, (line_index, line))
    return best[1] if best[0] >= .90 else None


def unicodedata_normalize(value):
    import unicodedata
    return unicodedata.normalize("NFKC", value or "")


def _clean_extracted(text, row=None):
    """Normalise PDF/OCR text: presentation forms -> standard Arabic, and
    restore separators when a cell-based row was glued by the native parser."""
    import unicodedata
    text = unicodedata.normalize("NFKC", text or "").replace("\u200f", "").replace("\u200e", "")
    if row and len(row) > 1 and " " not in text.strip():
        # الحالة الوحيدة الموثوقة: نص بلا أي فاصل مع وجود عدة كلمات.
        words = [unicodedata_normalize(w["text"]) for w in sorted(row, key=lambda w: float(w["x0"]))]
        text = " ".join(words)
    return text


def _cell_text(chars):
    """نص الخلية بإحداثيات الحروف: ترتيب منطقي عربي، وأرقام/لاتيني كما هي."""
    if not chars:
        return ""
    import unicodedata
    arabic = sum(1 for c in chars if "\u0600" <= c["text"] <= "\u06ff")
    latin = sum(1 for c in chars if c["text"].isascii() and c["text"].isalpha())
    rtl = arabic >= latin
    lines = {}
    for ch in chars:
        lines.setdefault(round(ch["top"] / 4), []).append(ch)
    out = []
    for _, cs in sorted(lines.items()):
        cs.sort(key=lambda c: c["x0"], reverse=rtl)
        line = "".join(c["text"] for c in cs)
        if rtl:
            # الفرز التنازلي يقلب كل مقطع غير عربي؛ نعيده بقلبه مرة أخرى.
            # الفئة تشمل الأرقام العربية والهندية والبريد والروابط والوقت.
            line = re.sub(r"[0-9A-Za-z\u0660-\u0669][0-9A-Za-z.+#/\-@:\u0660-\u0669]*",
                          lambda m: m.group(0)[::-1], line)
        out.append(line)
    text = unicodedata.normalize("NFKC", " ".join(out))
    return " ".join(text.split())


def _table_lines(page):
    """صفوف الجداول في PDF نصي كسطور مفصولة بـ«|»، مع حدودها."""
    found, boxes = [], []
    try:
        tables = page.find_tables()
    except Exception:  # noqa: BLE001 - الكشف إضافة، لا يُسقط الاستخراج
        return found, boxes
    for table in tables:
        rows = []
        for row in table.rows:
            cells = []
            positions = []
            for cell in row.cells:
                if not cell:
                    cells.append("")
                    positions.append(None)
                    continue
                x0, top, x1, bottom = cell
                inside = [c for c in page.chars
                          if c["x0"] >= x0 - 0.5 and c["x1"] <= x1 + 0.5
                          and c["top"] >= top - 0.5 and c["bottom"] <= bottom + 0.5]
                cells.append(_cell_text(inside))
                positions.append(cell[0])  # x0 للخلية
            if any(cells):
                rows.append((cells, positions))
        if not rows:
            continue
        # ترتيب الأعمدة يُحسم بالإحداثيات لا بترتيب pdfplumber:
        # يمين→يسار للعربية، يسار→يمين لغيرها (اتجاه الصفحة لا محتوى الخلية).
        # اتجاه الجدول يُستنتج من ترويسته: ترويسة عربية ⇒ أعمدة يمين→يسار،
        # حتى لو كانت معظم الخلايا أسماء إنجليزية أو أرقاماً.
        header = rows[0][0]
        header_arabic = sum(1 for c in header if any("\u0600" <= ch <= "\u06ff" for ch in c))
        rtl = header_arabic > 0
        ordered_rows = []
        for cells, positions in rows:
            idx = sorted(range(len(cells)),
                         key=lambda i: (positions[i] if positions[i] is not None else 0),
                         reverse=rtl)
            ordered_rows.append([cells[i] for i in idx])
        rows = ordered_rows
        x0, top, x1, bottom = table.bbox
        for index, r in enumerate(rows):
            row_top = table.rows[index].bbox[1] if index < len(table.rows) else top
            row_bottom = table.rows[index].bbox[3] if index < len(table.rows) else bottom
            found.append({"row": [c for c in r], "bbox": (x0, row_top, x1, row_bottom)})
        boxes.append((x0, top, x1, bottom))
    return found, boxes


def _ocr(image, number=1):
    import pytesseract
    from PIL import ImageOps
    languages = pytesseract.get_languages(config="")
    language = "+".join(x for x in ("eng", "ara") if x in languages)
    if not language:
        raise ValueError("LOCAL_OCR_UNAVAILABLE")
    image = ImageOps.exif_transpose(image).convert("RGB")
    if image.width * image.height > 20_000_000:
        raise ValueError("IMAGE_PIXEL_LIMIT")
    data = pytesseract.image_to_data(image, lang=language, config="--psm 3",
                                    output_type=pytesseract.Output.DICT, timeout=24)
    groups = {}
    for i, text in enumerate(data["text"]):
        if not text.strip() or float(data["conf"][i]) < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        groups.setdefault(key, []).append({"text": text, "x": data["left"][i], "y": data["top"][i],
            "width": data["width"][i], "height": data["height"][i], "confidence": float(data["conf"][i])/100})
    scale = 794 / image.width
    lines = []
    for words in groups.values():
        x, y = min(w["x"] for w in words), min(w["y"] for w in words)
        width = max(w["x"]+w["width"] for w in words)-x
        height = max(w["y"]+w["height"] for w in words)-y
        raw_text = " ".join(w["text"] for w in words)
        try:
            import bidi_fix
            fixed_text = bidi_fix.repair_line(raw_text)
        except Exception:  # noqa: BLE001 - الإصلاح تحسين، لا يُسقط الاستخراج
            fixed_text = raw_text
        lines.append({"text": fixed_text, "raw_text": raw_text,
                      "bidi_repaired": fixed_text != raw_text,
            "bbox": [round(v*scale, 2) for v in (x,y,width,height)],
            "font_size": round(max(10, min(32, height*scale)), 2),
            "confidence": sum(w["confidence"] for w in words)/len(words), "method": "tesseract"})
        _check_layout_line_count(len(lines))
    return {"page_number": number, "width": 794, "height": round(image.height*scale, 2), "lines": lines}


def _column_boundary(words, width, height):
    """Detect a persistent gutter with substantial overlapping text on both sides."""
    if len(words) < 24:
        return None
    candidates = []
    for step in range(30, 76):
        x = width * step / 100
        left = [w for w in words if w["x1"] <= x]
        right = [w for w in words if w["x0"] >= x]
        crossing = len(words) - len(left) - len(right)
        if min(len(left), len(right)) < max(12, len(words) * .12) or crossing > max(2, len(words) * .025):
            continue
        ly = [w["top"] for w in left]; ry = [w["top"] for w in right]
        overlap = min(max(ly), max(ry)) - max(min(ly), min(ry))
        if overlap < height * .15 or len({round(y / 5) for y in ly}) < 4 or len({round(y / 5) for y in ry}) < 4:
            continue
        candidates.append((crossing, abs(step - 50), x))
    return min(candidates)[2] if candidates else None


def process(blob, extension, allow_ocr=True):
    if extension in {"png", "jpg", "jpeg", "webp"}:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 20_000_000
        with Image.open(io.BytesIO(blob)) as image:
            image.verify()
        with Image.open(io.BytesIO(blob)) as image:
            page = _ocr(image)
            _check_layout_line_count(len(page["lines"]))
            return {"pages": [page], "method": "tesseract"}
    if extension != "pdf":
        return {"pages": [], "method": "structured"}
    import pdfplumber
    from pypdf import PdfReader
    native_pages = PdfReader(io.BytesIO(blob)).pages
    pages = []
    with pdfplumber.open(io.BytesIO(blob)) as pdf:
        if len(pdf.pages) > 15:
            raise ValueError("PDF_PAGE_LIMIT")
        for number, page in enumerate(pdf.pages, 1):
            if len(page.chars) > 100_000:
                raise ValueError("TEXT_TOO_LARGE")
            scale = 794 / float(page.width)
            native_text = native_pages[number-1].extract_text() or ""
            native_lines = [line.strip() for line in native_text.splitlines() if line.strip()]
            words = page.extract_words(extra_attrs=["fontname", "size"])
            table_lines, table_boxes = _table_lines(page)
            if table_boxes:
                # كلمات الجداول تُقرأ عبر الخلايا، فلا تُكرَّر في التدفق العادي.
                def _in_table(w):
                    return any(b[0] - 1 <= w["x0"] and w["x1"] <= b[2] + 1
                               and b[1] - 1 <= w["top"] and w["bottom"] <= b[3] + 1
                               for b in table_boxes)
                words = [w for w in words if not _in_table(w)]
            boundary = _column_boundary(words, float(page.width), float(page.height))
            rows = []
            for word in sorted(words, key=lambda w: (round(float(w["top"])/3),float(w["x0"]))):
                if not word["text"].strip():
                    continue
                row = next((r for r in reversed(rows[-5:]) if abs(r[0]["top"]-word["top"])<3 and
                            (boundary is None or (r[0]["x0"] < boundary) == (word["x0"] < boundary)) and
                            word["x0"]-r[-1]["x1"] < 65), None)
                if row is None:
                    rows.append([word])
                else:
                    row.append(word)
            if boundary is not None:
                # Keep full-width material above both columns first, then read
                # each column top-to-bottom instead of alternating by row.
                left_y = [r[0]["top"] for r in rows if r[0]["x0"] < boundary]
                right_y = [r[0]["top"] for r in rows if r[0]["x0"] >= boundary]
                start = max(min(left_y), min(right_y))
                rows.sort(key=lambda r: (0 if r[0]["top"] < start else (1 if r[0]["x0"] < boundary else 2), r[0]["top"], r[0]["x0"]))
            lines = []
            used_native_lines = set()
            for row in rows:
                x,y = min(w["x0"] for w in row),min(w["top"] for w in row)
                w,h = max(wd["x1"] for wd in row)-x,max(wd["bottom"] for wd in row)-y
                native_match = _native_line_match(row, native_lines, used_native_lines)
                method = "native_pypdf_text+pdfplumber_geometry"
                if native_match is None:
                    # Preserve the parser's visible word order and original
                    # codepoints when the native text cannot be aligned.
                    text = " ".join(wd["text"] for wd in sorted(row, key=lambda item: float(item["x0"])))
                    method = "pdfplumber_geometry_approximate"
                else:
                    native_index, text = native_match
                    used_native_lines.add(native_index)
                text = _clean_extracted(text, row)
                lines.append({"text":text,"bbox":[round(v*scale,2) for v in (x,y,w,h)],
                    "font_size":round(float(row[0]["size"])*scale,2),
                    "font_weight":700 if "bold" in row[0]["fontname"].lower() else 400,
                    "method":method,"confidence":1.0 if method.startswith("native_") else 0.65,
                    **({} if method.startswith("native_") else {"warning":"Text order is approximate because pypdf text could not be aligned to this geometry row."})})
            # صفوف الجداول تُضاف كوحدة واحدة: كل صف سطر، والخلايا مفصولة بـ«|».
            for item in table_lines:
                bx0, btop, bx1, bbottom = item["bbox"]
                lines.append({"text": " | ".join(item["row"]),
                              "bbox": [round(v*scale, 2) for v in (bx0, btop, bx1 - bx0, bbottom - btop)],
                              "font_size": 12.0, "font_weight": 400,
                              "method": "pdfplumber_table", "confidence": 1.0,
                              "cells": item["row"]})
            if table_lines:
                # الجداول تُدمج بترتيبها الرأسي؛ غيابها يعني احترام ترتيب الأعمدة المحسوب.
                lines.sort(key=lambda l: (round(l["bbox"][1], 1), l["bbox"][0]))
            _check_layout_line_count(sum(len(p["lines"]) for p in pages) + len(lines))
            if not lines and allow_ocr:
                import pypdfium2
                doc = pypdfium2.PdfDocument(blob)
                try:
                    image = doc[number-1].render(scale=2).to_pil()
                    pages.append(_ocr(image,number))
                finally:
                    doc.close()
            else:
                pages.append({"page_number":number,"width":794,"height":round(float(page.height)*scale,2),"lines":lines,"columns_detected":2 if boundary is not None else 1})
    _check_layout_line_count(sum(len(p["lines"]) for p in pages))
    return {"pages":pages,"method":"local_layout"}


if __name__ == "__main__":
    # Limit the entire parser including OCR subprocesses; parent also enforces wall time.
    import os
    import resource
    os.environ["OMP_THREAD_LIMIT"] = "1"
    resource.setrlimit(resource.RLIMIT_AS,(2_147_483_648,2_147_483_648))
    resource.setrlimit(resource.RLIMIT_CPU,(45,45))
    try:
        data=json.loads(sys.stdin.buffer.read(8_000_000))
        blob=base64.b64decode(data["blob"],validate=True)
        if data.get("convert_pdf") and data["extension"] in {"png","jpg","jpeg","webp"}:
            from PIL import Image, ImageOps
            Image.MAX_IMAGE_PIXELS=20_000_000
            with Image.open(io.BytesIO(blob)) as source:
                image=ImageOps.exif_transpose(source).convert("RGB")
                if image.width*image.height>20_000_000:
                    raise ValueError("IMAGE_PIXEL_LIMIT")
                buffer=io.BytesIO();image.save(buffer,format="PDF",resolution=144)
                result={"pdf":base64.b64encode(buffer.getvalue()).decode()}
        else:
            result=process(blob,data["extension"],data.get("allow_ocr",True))
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    except Exception as exc:
        code=str(exc) if isinstance(exc,ValueError) and re.fullmatch(r"[A-Z_]+",str(exc)) else "LAYOUT_PROCESSING_FAILED"
        print(json.dumps({"error":code}))

"""Semantic, bilingual template composition over stable document elements.

Text is never truncated to fit. The export renderer checks actual used boxes;
this conservative pass supplies editable geometry rather than claiming typeset
font metrics. Logical reading_order is independent of visual columns.
"""
import math


def compose_document(doc, *, preserve_blank_pages=True):
    from studio_model import DesignTokens, DocumentLayout, new_id
    layout = DocumentLayout.model_validate(doc["layout"]).model_dump()
    tokens = DesignTokens.model_validate(doc["styles"]).model_dump()
    padding, gutter, columns = layout["padding"], layout["gap"], layout["columns"]
    original = doc["pages"]
    for element in doc["elements"]:
        element["flow_fragments"] = []
    pages = [original[0]]
    rtl = doc["language"] == "ar"
    hidden = {s["id"] for s in doc["sections"] if not s.get("visible", True)}
    ordered = sorted((e for e in doc["elements"] if e["section_id"] not in hidden and e.get("visible", True)), key=lambda e: e["reading_order"])
    composition = tokens["composition"] if len(columns) == 2 else "linear"

    def page(index):
        while len(pages) <= index:
            pages.append(original[len(pages)] if len(pages) < len(original) else {**original[0], "id": new_id("page")})
        return pages[index]

    def height(el, width):
        if el["type"] not in {"text", "heading"}:
            return max(4, el["style"]["border_width"] + 4) if el["type"] == "line" else el["layout"]["height"]
        s = el["style"]
        if el.get("rich_text"):
            from studio_flow import measured_lines
            lines = measured_lines(el,width)
            return sum(line[1] for line in lines) + max(line[1] for line in lines) + 10 + s["border_width"]*2 + s["padding"]*2
        # Allow for font fallback, diacritics, borders and mixed-script runs.
        advance = s["font_size"] * .64 + max(0, s["letter_spacing"])
        chars = max(1, (width - 6 - s["padding"] * 2 - s["text_indent"]) / advance)
        lines = sum(max(1, math.ceil(len(v) / chars)) for v in el["text"].split("\n"))
        return lines * s["font_size"] * s["line_height"] + 10 + s["border_width"] * 2 + s["padding"] * 2

    def place(el, index, x, y, width, column=0):
        h = height(el, width)
        el["page_id"] = page(index)["id"]
        el["layout"].update(x=x, y=y, width=width, height=min(h, 6000), column=column)
        return h

    def flow(el, index, x, y, width, column=0):
        h = height(el, width)
        usable = page(index)["height"] - padding * 2
        if el.get("page_break_before") and y > padding:
            index, y = index + 1, padding
        if el["type"] not in {"text", "heading"} or h < usable * .7:
            if y + h > page(index)["height"] - padding and y > padding:
                index, y = index + 1, padding
            return index, y + place(el,index,x,y,width,column) + tokens["block_gap"]
        from studio_flow import measured_lines
        lines = measured_lines(el,width)
        # Reserve two measured lines for browser/font-fallback wrapping variance.
        # This creates space; no overflow is clipped or text omitted.
        overhead = 10 + max(line[1] for line in lines) * 2 + el["style"]["padding"] * 2 + el["style"]["border_width"] * 2
        fragments, start, line_index = [], 0, 0
        while line_index < len(lines):
            available = page(index)["height"] - padding - y - overhead
            if lines[line_index][1] > available and y > padding:
                index, y = index + 1, padding
                continue
            used, end = 0, start
            while line_index < len(lines) and used + lines[line_index][1] <= available:
                end, line_height = lines[line_index]
                used += line_height
                line_index += 1
            if end == start:
                raise ValueError("Font, padding or column width leaves no room for one text line")
            fragments.append({"page_id":page(index)["id"],"start":start,"end":end,"layout":{"x":x,"y":y,"width":width,"height":used+overhead,"column":column}})
            start = end
            y += used + overhead + tokens["block_gap"]
            if line_index < len(lines):
                index, y = index + 1, padding
        if len(fragments) == 1:
            el["page_id"], el["layout"] = fragments[0]["page_id"], fragments[0]["layout"]
        else:
            el["flow_fragments"] = fragments
            el["page_id"], el["layout"] = fragments[0]["page_id"], fragments[0]["layout"].copy()
        return index, y

    full = original[0]["width"] - padding * 2
    header = [e for e in ordered if e["section_id"] == "section-basics"]
    rest = [e for e in ordered if e not in header]
    index, y = 0, padding
    identity = [e for e in header if e["field_path"] in {"basics.name", "basics.label"}]
    contacts = [e for e in header if e["field_path"] and e["field_path"] not in {"basics.name", "basics.label", "basics.summary"}]
    narrative = [e for e in header if e not in identity and e not in contacts]
    for el in identity:
        index, y = flow(el,index,padding,y,full)
    # Contact fields share a row while retaining individual stable bindings.
    # This avoids wasting a full paragraph for every phone/URL/city.
    for start in range(0, len(contacts), 3):
        row = contacts[start:start+3]
        width = (full - 16 * (len(row)-1)) / len(row)
        row_height = max(height(el, width) for el in row)
        if (y + row_height > page(index)["height"] - padding or any(e.get("page_break_before") for e in row)) and y > padding:
            index, y = index + 1, padding
        for col, el in enumerate(row):
            x = padding + col * (width+16)
            if rtl:
                x = original[0]["width"] - padding - col * (width+16) - width
            place(el, index, x, y, width)
        y += row_height + tokens["block_gap"]
    for el in narrative:
        index, y = flow(el,index,padding,y,full)
    visual_header = identity + contacts + narrative
    for order, el in enumerate(visual_header + rest):
        el["reading_order"] = order
    y += tokens["section_gap"]
    starts = [y, y]
    indices = [index, index]

    def col_geometry(column):
        if composition == "linear":
            return padding, full
        available = full - gutter
        width = available * columns[column]
        x = padding + (available * columns[0] + gutter if column else 0)
        if rtl:
            x = original[0]["width"] - padding - (x - padding) - width
        return x, width

    groups = []
    for el in rest:
        if not groups or groups[-1][0]["section_id"] != el["section_id"]:
            groups.append([])
        groups[-1].append(el)
    for group in groups:
        secondary = group[0]["section_id"] in {"section-skills", "section-languages", "section-certificates"}
        column = 1 if composition == "sidebar" and secondary else 0
        if composition == "balanced":
            column = min(range(2), key=lambda c: (indices[c], starts[c]))
        if composition == "labelled":
            column = 1
        x, width = col_geometry(column)
        current, pos = indices[column], starts[column]
        if group[0].get("page_break_before") and pos > padding:
            current, pos = current + 1, padding
        # Keep a section heading with the first body block when they fit together.
        need = height(group[0],width) + tokens["block_gap"]
        if len(group)>1:
            first=group[1]
            first_lines=first["style"]["font_size"] * first["style"]["line_height"] * 2 + first["style"]["padding"] * 2 + 12
            need += min(height(first,width),first_lines) + tokens["block_gap"]
        if pos + need > page(current)["height"] - padding and need < page(current)["height"] - 2 * padding:
            current, pos = current + 1, padding
        rail_heading = composition == "labelled" and group[0]["type"] == "heading"
        if rail_heading:
            rail_x, rail_width = col_geometry(0)
            rail_h = place(group[0], current, rail_x, pos, rail_width)
            body_start = pos
        for el in group[1:] if rail_heading else group:
            current, pos = flow(el,current,x,pos,width,column)
        if rail_heading and current == indices[column]:
            pos = max(pos, body_start + rail_h)
        indices[column], starts[column] = current, pos + tokens["section_gap"]
    # Hidden blocks retain content and stable IDs and need a retained page reference.
    needed = {e["page_id"] for e in doc["elements"] if e["section_id"] in hidden}
    if preserve_blank_pages:
        needed.update(p["id"] for p in original)
    for p in original:
        if p["id"] in needed and p["id"] not in {v["id"] for v in pages}:
            pages.append(p)
    doc["pages"] = pages
    return doc

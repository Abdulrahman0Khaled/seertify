"""Prototype v2: rebuild table cells from character coordinates.

Sorting characters by x position (descending for RTL, ascending for LTR) gives
the logical order directly — no character mirroring, no word reversal guesses.
"""
import unicodedata

import pdfplumber


def cell_text(chars):
    if not chars:
        return ""
    arabic = sum(1 for c in chars if "\u0600" <= c["text"] <= "\u06ff")
    latin = sum(1 for c in chars if c["text"].isascii() and c["text"].isalpha())
    rtl = arabic >= latin
    lines = {}
    for ch in chars:
        lines.setdefault(round(ch["top"] / 4), []).append(ch)
    out = []
    import re
    for _, cs in sorted(lines.items()):
        cs.sort(key=lambda c: c["x0"], reverse=rtl)
        line = "".join(c["text"] for c in cs)
        if rtl:
            # الفرز التنازلي يقلب المقاطع اللاتينية والأرقام: نعيدها لترتيبها.
            line = re.sub(r"[0-9A-Za-z][0-9A-Za-z.+#/\-]*",
                          lambda m: m.group(0)[::-1], line)
        out.append(line)
    text = " ".join(out)
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.split())


def tables(path):
    result = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.find_tables():
                rows = []
                for row in table.rows:
                    cells = []
                    for cell in row.cells:
                        if not cell:
                            cells.append("")
                            continue
                        x0, top, x1, bottom = cell
                        inside = [c for c in page.chars
                                  if c["x0"] >= x0 - 0.5 and c["x1"] <= x1 + 0.5
                                  and c["top"] >= top - 0.5 and c["bottom"] <= bottom + 0.5]
                        cells.append(cell_text(inside))
                    if any(cells):
                        rows.append(cells)
                if rows:
                    arabic_cells = sum(1 for r in rows for c in r
                                       if any("\u0600" <= ch <= "\u06ff" for ch in c))
                    total = sum(len(r) for r in rows) or 1
                    if arabic_cells / total > 0.5:
                        rows = [list(reversed(r)) for r in rows]
                    result.append(rows)
    return result


if __name__ == "__main__":
    for path in ("/tmp/pdf_layout/table_ar.pdf", "/tmp/pdf_layout/table_en.pdf"):
        print("==", path)
        for t in tables(path):
            for row in t:
                print("   ", row)

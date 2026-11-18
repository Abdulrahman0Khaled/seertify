"""Cell-level accuracy of Arabic/English table extraction from text PDFs.

Ground truth is generated alongside the PDFs (bench/pdf_tables_gen.js), so the
score is exact: how many cells match, how many rows keep their cell order.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/ubuntu/ai-job-search")
import studio_processing as sp  # noqa: E402

OUT = Path("/tmp/table_accuracy.json")


def extract(path):
    result = sp.process(open(path, "rb").read(), "pdf")
    rows = []
    for page in result["pages"]:
        for line in page["lines"]:
            if line.get("method") == "pdfplumber_table":
                rows.append(line["cells"])
    return rows


def norm(cell):
    return " ".join((cell or "").split()).strip()


def main():
    truth = json.load(open("/tmp/pdf_tables/truth.json"))
    per_doc, cells_ok, cells_total, rows_ok, rows_total = {}, 0, 0, 0, 0
    for doc in truth:
        got = extract(f"/tmp/pdf_tables/{doc['name']}.pdf")
        want = [[norm(c) for c in r] for r in doc["rows"]]
        got = [[norm(c) for c in r] for r in got]
        # الصفوف/الخلايا الزائدة أو الناقصة تُحتسب خطأً صريحاً، لا تُتجاهل.
        doc_cells = sum(len(r) for r in want)
        matched = 0
        for wr, gr in zip(want, got):
            matched += sum(1 for a, b in zip(wr, gr) if a == b)
            matched -= max(0, len(gr) - len(wr))  # خلايا زائدة
        surplus_rows = max(0, len(got) - len(want))
        missing_rows = max(0, len(want) - len(got))
        row_match = sum(1 for wr, gr in zip(want, got) if wr == gr) - surplus_rows
        doc_penalty = surplus_rows + missing_rows
        cells_total_extra = sum(max(0, len(r) - len(wr)) for r, wr in zip(got, want))
        cells_ok += max(0, matched)
        cells_total += doc_cells + cells_total_extra
        rows_ok += max(0, row_match)
        rows_total += len(want) + doc_penalty
        per_doc[doc["name"]] = {
            "cells": f"{matched}/{doc_cells}",
            "rows": f"{row_match}/{len(want)}",
            "extracted_rows": len(got),
        }
    summary = {
        "cell_accuracy": round(cells_ok / max(1, cells_total), 4),
        "row_accuracy": round(rows_ok / max(1, rows_total), 4),
        "cells": f"{cells_ok}/{cells_total}",
        "rows": f"{rows_ok}/{rows_total}",
        "per_doc": per_doc,
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

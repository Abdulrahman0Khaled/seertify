"""Small reproducible synthetic benchmark; not an import accuracy corpus."""
import json
import resource
import statistics
import time
from copy import deepcopy

from resume_documents import TEMPLATES, ingest_document, render_document
from tests.test_resume_documents import sample_resume


def main():
    rows = []
    for language in ("en", "ar", "mixed"):
        document = sample_resume("ar" if language != "en" else "en")
        document["basics"]["profiles"] = [{"network": "GitHub", "url": "https://example.invalid/portfolio"}]
        if language == "mixed":
            document["work"][0]["highlights"] = ["طورت واجهات Python REST API بنسبة موثقة 20٪"]
        for template in TEMPLATES:
            started = time.perf_counter()
            result = render_document(deepcopy(document), "docx", template["id"])
            rows.append({"language": language, "template": template["id"],
                         "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                         "bytes": len(result["blob"]), "status": result["validation"]["status"],
                         "all_facts_retained": result["validation"]["checks"]["resume_facts_present"]})
    imports = []
    fixture = ("Maya Synthetic\nSoftware Engineer\nsynthetic@example.invalid\nSummary\n"
               "Built Python services and reporting tools.\nExperience\n"
               "Engineer at Example Labs\n2020 - 2024\nSkills\nPython, SQL, REST APIs\n").encode()
    for _ in range(3):
        started = time.perf_counter()
        result = ingest_document(fixture, "synthetic.txt")
        imports.append({"elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                        "status": result["extraction"]["status"],
                        "source_bytes_retained": result["source_blob"] == fixture})
    print(json.dumps({"synthetic_docx_matrix": rows, "docx_cases": len(rows),
        "retention_checks_passed": sum(row["all_facts_retained"] for row in rows),
        "median_docx_ms": round(statistics.median(row["elapsed_ms"] for row in rows), 2),
        "isolated_txt_imports": imports,
        "parser_child_peak_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "limits": "Single local run, synthetic inputs; no PDF conversion, OCR, visual DOCX rendering, or human-reviewed import accuracy measured."},
        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

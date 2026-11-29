"""Real canonical PDF/page matrix across every bundled template and language.

Run with the studio Python environment from repository root. Evidence uses only
synthetic career content and is retained under .runtime/canonical-template-matrix.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

from studio_canonical import build_artifact, engine_identity
from studio_model import apply_operations, from_resume
from studio_templates import BUILTIN_TEMPLATES
from tests.test_studio_builder import GuidedStudioTests


def main():
    run = str(time.time_ns())
    output = Path(".runtime/canonical-template-matrix") / run
    output.mkdir(parents=True)
    report_path = Path("docs/resume-studio/canonical-acceptance/template-report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fixture = GuidedStudioTests()
    fixture.setUp()
    results = []
    started = time.monotonic()
    try:
        for language in ("ar", "en"):
            content = copy.deepcopy(fixture.content)
            content["language"] = language
            if language == "ar":
                content["basics"].update(name="ليلى التجريبية", label="مهندسة برمجيات Python",
                                         summary="خبرة في بناء خدمات آمنة وواجهات API وتحسين الأداء بالتعاون مع فرق متعددة التخصصات. خبرة عملية في Python وSQL، واختبار جودة الأنظمة وتوثيق النتائج.")
                content["work"][0]["highlights"] = ["طورت خدمات Python واختبارات آلية لضمان جودة المخرجات.", "حسنت زمن الاستجابة بنسبة 20٪ وأعددت تقارير قياس الأداء."]
            else:
                content["basics"].update(name="Layla Synthetic", label="Senior Software Engineer",
                                         summary="Built secure Python services and API integrations with cross-functional research teams. Measured operational performance, reviewed data quality and documented engineering results.")
                content["work"][0]["highlights"] = ["Developed Python services and automated output-quality checks.", "Reduced measured latency by 20 percent and documented performance evidence."]
            source = from_resume(content, "d" * 32)
            for template in BUILTIN_TEMPLATES:
                case = {"template": template["id"], "language": language}
                case_started = time.monotonic()
                try:
                    doc, _, _ = apply_operations(source, [{"tool": "apply_template", "template_id": template["id"]}])
                    artifact_dir = output / f"{language}-{template['id']}"
                    manifest = build_artifact(doc, artifact_dir)
                    case.update(status="passed", artifact_id=manifest["artifact_id"], pages=manifest["page_count"],
                                artifact_dir=str(artifact_dir), text_layer=manifest["text_layer"],
                                exact_page_pixels=manifest["pixel_verified"], pdf_bytes=manifest["pdf"]["bytes"],
                                png_bytes=manifest["png"]["bytes"], font_warnings=manifest["font_warnings"],
                                embedded_fonts=len(manifest["pdf_fonts"]))
                except Exception as exc:
                    case.update(status="failed", error_code=getattr(exc, "code", type(exc).__name__), error=str(exc)[:400])
                case["seconds"] = round(time.monotonic() - case_started, 6)
                results.append(case)
                print(json.dumps(case, ensure_ascii=False), flush=True)
    finally:
        fixture.tearDown()
    passed = sum(case["status"] == "passed" for case in results)
    report = {"status": "passed" if passed == len(results) == len(BUILTIN_TEMPLATES) * 2 else "failed",
              "engine_version": engine_identity(), "synthetic_only": True,
              "cases": results, "passed": passed, "failed": len(results) - passed,
              "total_seconds": round(time.monotonic() - started, 6), "artifacts": str(output),
              "validation": "Searchable PDF text preservation, embedded fonts, fixed page geometry, PNG page/combined exact decoded pixel identity; no browser screenshot comparison in this matrix."}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

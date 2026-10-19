# Open-source evaluation

Observed through GitHub Releases/Tags REST API and official PyPI project metadata on **2026-10-19**. These are observed version values, not a claim that each is the latest release. This is a shortlist review, not a complete dependency/SBOM or legal audit. “License” is repository/package metadata; transitive dependency licenses need a pinned-environment scan before release.

| Project | Observed stable/tag; license; Python | Decision and operational note |
|---|---|---|
| [Docling](https://github.com/docling-project/docling) | 2.140.0; MIT; Python ≥3.10 | Do not install in request service now: standard meta-package pulls model/PyTorch dependencies; models and RAM/disk cost need measured isolated worker evaluation. |
| [MarkItDown](https://github.com/microsoft/markitdown) | 0.1.8; MIT; Python ≥3.10 | Optional comparison/fallback only. Core is smaller; PDF/DOCX extras add parser dependencies. Extracts content, not layout. |
| [python-docx](https://github.com/python-openxml/python-docx) | 1.2.0 (PyPI; no GitHub release); MIT; Python ≥3.9 | Adopt for editable DOCX; `lxml` and `typing_extensions` are direct dependencies. Does not itself solve all Word constructs or visual fidelity. |
| [pdfplumber](https://github.com/jsvine/pdfplumber) | 0.11.10; MIT; PyPI Python ≥3.8 | Adopt as optional PDF text/layout inspection. Runtime deps include pinned `pdfminer.six`, Pillow and `pypdfium2`; memory bounded by upload/page limits. |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | 5.5.3; Apache-2.0; native C++ | Not installed/available as a service. Native build/runtime and Leptonica matter; only invoke if operations deploy it. |
| [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) | 4.1.0 tag; Apache-2.0; model data | Not downloaded. Model storage and latency need measurement; test `ara`/`eng` mixed content before support claims. |
| [Pydantic](https://github.com/pydantic/pydantic) | 2.14.1; MIT; Python ≥3.10 | Adopted for typed validation. `pydantic-core` is a compiled direct dependency; pin and scan its dependency closure. |
| [JSON Resume](https://github.com/jsonresume/jsonresume.org) | Active monorepo, MIT; JS/JSON Schema | Use schema as interoperability reference; implement/validate the needed shape locally. No need to add Node runtime to Flask. Former `resume-schema` repo is archived. |
| [Gotenberg](https://github.com/gotenberg/gotenberg) | 8.38.1; MIT; Go service/container | Conditional PDF sidecar only. Chromium/LibreOffice increase resources and attack surface; isolate, authenticate, deny outbound access, bound size/time, pin image and verify returned PDF. |
| [python-docx-template](https://github.com/elapouya/python-docx-template) | 0.20.2; LGPL-2.1-only; Python ≥3.7 | Not adopted initially: licensing review required; Jinja templates must not execute untrusted content. python-docx plus fixed templates is simpler. |
| [RenderCV](https://github.com/rendercv/rendercv) | 2.8; MIT; Python ≥3.12 | Reference for schema-driven output, not integrated; its Typst/font and renderer stack is larger and template fit/Arabic need PoC. |
| [Resume Matcher](https://github.com/srbhr/resume-matcher) | 1.3.0; Apache-2.0; Python 3.13+ in release guidance | Reference product only. Full Node/Python app, storage and provider surface do not fit a narrow Flask feature. |
| [Reactive Resume](https://github.com/reactive-resume/reactive-resume) | 6.0.4; MIT; Node 24 / pnpm monorepo | UX/product reference only; independent app stack includes PostgreSQL and storage choices, so do not duplicate it inside this platform. |
| [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | 3.14.6; MIT; Python ≥3.11 | Defer. Existing deterministic matching may suffice; add only if a measured matching gap justifies a compiled dependency and benchmark. |

Only the selected lightweight Python dependencies were installed in the isolated `.runtime/resume-venv`: Pydantic 2.14.1, python-docx 1.2.0, pdfplumber 0.11.9 (pinned; upstream 0.11.10 observed), with system-site-packages enabled. No Docling, OCR model/binary, Docker image or PDF service was installed or run. Docling standard extras and Gotenberg sidecar costs remain deployment decisions. PyMuPDF/fitz was not found in the proposed dependency set; if introduced, its AGPL/commercial licensing must be reviewed separately.

The follow-up OCR increment reuses the installed `google-genai` 2.31.0 transport
for direct Gemini (optional `requirements-ocr.txt`) or existing requests-based
OpenRouter native PDF input. No local vision model/GPU is required. OCR
dependency/provider validation is separate from the local library shortlist;
see [external processing](EXTERNAL_PROCESSING.md). No live provider accuracy or
billing benchmark was run.

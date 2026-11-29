"""Local document-extraction benchmark (no network, no model).

Creates a synthetic Arabic/English PDF and DOCX in /tmp, measures text-extraction
latency and whether OCR would be required (text layer present or not).
"""
import json
import time
import zlib
from pathlib import Path

OUT = "/tmp/doc_bench.json"
TMP = Path("/tmp/docbench")
TMP.mkdir(exist_ok=True)

AR = "مهندس بيانات أول بخبرة ست سنوات في تحليل البيانات وسحابة AWS وKubernetes. " * 40
EN = "Senior data engineer with six years building pipelines on AWS and Kubernetes. " * 40


def make_pdf(path: Path, text: str) -> None:
    """Minimal one-page PDF with a real text layer (no dependencies)."""
    content = f"BT /F1 10 Tf 40 780 Td ({text[:1500]}) Tj ET".encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def main():
    result = {}

    pdf = TMP / "sample.pdf"
    make_pdf(pdf, AR + " " + EN)

    try:
        import fitz  # PyMuPDF
        t = time.perf_counter()
        doc = fitz.open(str(pdf))
        text = "".join(page.get_text() for page in doc)
        ms = (time.perf_counter() - t) * 1000
        result["pdf"] = {"engine": "pymupdf", "ms": round(ms, 2), "chars": len(text),
                         "text_layer": len(text.strip()) > 20, "pages": doc.page_count}
        doc.close()
    except Exception as e:
        result["pdf"] = {"error": f"{type(e).__name__}: {e}"[:160]}

    # DOCX: build a minimal valid docx in-memory
    try:
        import docx  # python-docx
        d = docx.Document()
        d.add_paragraph(AR)
        d.add_paragraph(EN)
        docx_path = TMP / "sample.docx"
        d.save(str(docx_path))
        t = time.perf_counter()
        doc2 = docx.Document(str(docx_path))
        txt = "\n".join(p.text for p in doc2.paragraphs)
        ms = (time.perf_counter() - t) * 1000
        result["docx"] = {"engine": "python-docx", "ms": round(ms, 2), "chars": len(txt)}
    except Exception as e:
        result["docx"] = {"error": f"{type(e).__name__}: {e}"[:160]}

    # tesseract availability (OCR engine, not executed)
    import shutil
    result["tesseract_available"] = bool(shutil.which("tesseract"))
    if result["tesseract_available"]:
        import subprocess
        v = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[:1]
        result["tesseract_version"] = v
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
        result["tesseract_langs"] = [x for x in langs if len(x) <= 5][:12]

    json.dump(result, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

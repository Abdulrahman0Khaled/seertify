#!/usr/bin/env python3
"""يبني حزمة أدلة قابلة للمراجعة المستقلة + manifest.sha256."""
import hashlib
import json
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/seertify")
SRC = ROOT / "evidence" / "ux-v2"
OUT_ZIP = ROOT / "SEERTIFY-UX-V2-EVIDENCE.zip"
PKG = ROOT / "evidence" / "_pkg"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    if PKG.exists():
        shutil.rmtree(PKG)
    PKG.mkdir(parents=True)

    # 1) نسخ الأدلة (بدون أسرار)
    for item in SRC.rglob("*"):
        if item.is_file() and item.suffix in {".md", ".json", ".csv", ".png", ".txt", ".log", ".webm"}:
            dest = PKG / item.relative_to(SRC)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)

    # 1b) سجلات Codex والتحقق
    logs = ROOT / "evidence" / "logs"
    if logs.exists():
        (PKG / "logs").mkdir(exist_ok=True)
        for f in sorted(logs.glob("*.log")):
            shutil.copy2(f, PKG / "logs" / f.name)

    # 2) التقرير + لقطات قبل/بعد
    shutil.copy2(ROOT / "SEERTIFY-UX-V2-FINAL-REPORT.md", PKG / "SEERTIFY-UX-V2-FINAL-REPORT.md")

    # 3) نتائج الاختبارات الحقيقية
    tests = subprocess.run(
        ["/tmp/seertify-venv/bin/python", "-m", "pytest", "-o", "addopts=", "-q",
         "tests/test_ux_v2_shell.py", "tests/test_ux_v2_home.py", "tests/test_ux_v2_resumes.py",
         "tests/test_ux_v2_applications.py", "tests/test_ux_v2_career.py",
         "tests/test_ux_v2_security.py", "tests/test_ux_v2_settings_admin.py", "--tb=no"],
        cwd=ROOT, capture_output=True, text=True)
    (PKG / "tests").mkdir(exist_ok=True)
    (PKG / "tests" / "pytest-ux-v2.txt").write_text(tests.stdout + tests.stderr)

    # 4) معلومات الإصدار
    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "branch": git("branch", "--show-current"),
        "head": git("rev-parse", "HEAD"),
        "head_subject": git("log", "-1", "--format=%s"),
        "base_commit": "a82a97d920a505652261ac6e21e7c9fbc648c63a",
        "status": git("status", "--porcelain"),
        "pytest": tests.stdout.strip().splitlines()[-1] if tests.stdout.strip() else "",
    }
    (PKG / "VERSION.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))

    # 5) manifest
    rows = []
    for f in sorted(PKG.rglob("*")):
        if f.is_file():
            rows.append(f"{sha(f)}  {f.relative_to(PKG)}")
    (PKG / "manifest.sha256").write_text("\n".join(rows) + "\n")

    # 6) zip
    if OUT_ZIP.exists():
        OUT_ZIP.unlink()
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(PKG.rglob("*")):
            if f.is_file():
                z.write(f, f"SEERTIFY-UX-V2-EVIDENCE/{f.relative_to(PKG)}")

    print(f"{OUT_ZIP} — {OUT_ZIP.stat().st_size/1e6:.2f} MB, {len(rows)} files")
    print(meta["pytest"])


if __name__ == "__main__":
    main()

"""حارس CI: يفشل إن لم تُجمع اختبارات كافية.

السبب: الـworkflow كان يشغّل `unittest discover` على مشروع اختباراته pytest،
فيمرّ CI أخضر وهو لا ينفّذ شيئًا. هذا الحارس يمنع تكرار «نجاح وهمي».
"""

import re
import subprocess
import sys

MIN_TESTS = 100

result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests", "--collect-only", "-q", "-p", "no:cacheprovider"],
    capture_output=True, text=True, timeout=300,
)
out = (result.stdout or "") + (result.stderr or "")

# pytest -q --collect-only يطبع سطرًا لكل ملف بصيغة "path: N"، أو "path::test" لكل اختبار.
per_file = [int(n) for n in re.findall(r":\s*(\d+)\s*$", out, flags=re.M)]
node_ids = [line for line in out.splitlines() if "::" in line]
count = sum(per_file) if per_file else len(node_ids)

print(f"collected tests: {count} (minimum {MIN_TESTS})")
if result.returncode != 0:
    print("::error::pytest collection failed — see the log above")
    sys.exit(1)
if count < MIN_TESTS:
    print("::error::pytest collected too few tests — the suite is not actually running")
    sys.exit(1)
sys.exit(0)

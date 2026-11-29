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
out = result.stdout + result.stderr
match = re.findall(r"(\d+)\s+tests?\s+collected", out)
count = int(match[-1]) if match else len([line for line in out.splitlines() if "::" in line])
print(f"collected tests: {count} (minimum {MIN_TESTS})")
if count < MIN_TESTS:
    print("::error::pytest collected too few tests — the suite is not actually running")
    sys.exit(1)
sys.exit(0)

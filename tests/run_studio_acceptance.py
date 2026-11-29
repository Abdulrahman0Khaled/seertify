#!/usr/bin/env python3
"""Run the isolated Resume Studio backend suite and write fresh evidence."""
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
MODULES=["tests.test_studio_documents","tests.test_studio_editor","tests.test_studio_closure",
         "tests.test_studio_canonical","tests.test_studio_render_queue","tests.test_studio_render_routes",
         "tests.test_studio_builder","tests.test_studio_processing"]


def main():
    started=time.monotonic()
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(MODULES))
    report={"modules":MODULES,"tests":result.testsRun,"failures":[str(t) for t,_ in result.failures],
            "errors":[str(t) for t,_ in result.errors],"skipped":[(str(t),reason) for t,reason in result.skipped],
            "elapsed_seconds":round(time.monotonic()-started,3),"status":"passed" if result.wasSuccessful() else "failed"}
    target=Path(__file__).resolve().parents[1]/"docs/resume-studio/canonical-acceptance/unit-report.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2))
    print(json.dumps(report))
    return 0 if result.wasSuccessful() else 1


if __name__=="__main__":
    raise SystemExit(main())

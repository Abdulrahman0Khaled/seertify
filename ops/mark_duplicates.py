#!/usr/bin/env python3
"""Mark archive duplicates, retaining every row and its original ID."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from job_archive import JobArchive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "job_archive.sqlite3")
    args = parser.parse_args()
    print(json.dumps(JobArchive(args.db).dedupe_mark()))


if __name__ == "__main__":
    main()

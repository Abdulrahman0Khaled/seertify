#!/usr/bin/env python3
"""Fill missing archive cities in bounded, restartable transactions."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from job_archive import JobArchive, extract_city


def backfill(archive, batch_size=500):
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    scanned = updated = 0
    last = 0
    while True:
        with archive._connect() as con:
            rows = con.execute("SELECT rowid, * FROM jobs WHERE rowid>? AND TRIM(COALESCE(city,''))='' ORDER BY rowid LIMIT ?",
                               (last, batch_size)).fetchall()
            if not rows:
                break
            for row in rows:
                city = extract_city(row["location"], row["title"], row["description"])
                if city:
                    con.execute("UPDATE jobs SET city=? WHERE job_id=?", (city, row["job_id"]))
                    updated += 1
            scanned += len(rows)
            last = rows[-1]["rowid"]
    return {"scanned": scanned, "updated": updated}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "job_archive.sqlite3")
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    print(json.dumps(backfill(JobArchive(args.db), args.batch_size)))


if __name__ == "__main__":
    main()

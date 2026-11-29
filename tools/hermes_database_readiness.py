#!/usr/bin/env python3
"""Read-only SQL capability checks. Never provisions accounts or tables."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from configure_hermes_databases import read, oracle_connect, mysql_connect


def inspect():
    report = {"checked_at": datetime.now(timezone.utc).isoformat(),
              "mode": "read_only", "production_switch": False}
    try:
        with oracle_connect(read("autonomous.json")) as conn:
            cur = conn.cursor()
            cur.execute("SELECT PRIVILEGE FROM SESSION_PRIVS")
            privileges = sorted(row[0] for row in cur)
            cur.execute("SELECT COUNT(*) FROM USER_TABLES")
            tables = cur.fetchone()[0]
            cur.execute("SELECT DEFAULT_TABLESPACE FROM USER_USERS")
            tablespace = cur.fetchone()[0]
            cur.execute("SELECT TABLESPACE_NAME,MAX_BYTES FROM USER_TS_QUOTAS")
            quotas = [{"tablespace": row[0], "max_bytes": row[1]} for row in cur]
            cur.execute("SELECT VECTOR_DISTANCE(TO_VECTOR('[1,0]'),TO_VECTOR('[1,0]'),COSINE) FROM DUAL")
            vector = abs(float(cur.fetchone()[0])) < 1e-8
            report["autonomous"] = {"connected": True, "privileges": privileges,
                "owned_tables": tables, "default_tablespace": tablespace,
                "quotas": quotas, "vector_scalar_test": vector,
                "index_ready": False}
    except Exception as error:
        report["autonomous"] = {"connected": False, "error_type": type(error).__name__}
    try:
        with mysql_connect(read("mysql.json")) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()")
                tables = cur.fetchone()[0]
                cur.execute("SHOW SESSION STATUS LIKE %s", ("Ssl_version",))
                tls = cur.fetchone()[1]
            report["mysql"] = {"connected": True, "tables": tables, "tls": tls,
                               "migration_applied": False}
    except Exception as error:
        report["mysql"] = {"connected": False, "error_type": type(error).__name__}
    return report


if __name__ == "__main__":
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    report = inspect()
    target = Path(__file__).resolve().parents[1] / ".runtime/hermes-db-stage-readiness.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump(report, output, indent=2)
    print(json.dumps(report))
    raise SystemExit(0 if all(report.get(name, {}).get("connected")
                             for name in ("autonomous", "mysql")) else 1)

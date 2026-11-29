"""Conservative, cross-user application limits for external model requests.

Amounts are configured-rate reservations, never a statement of provider billing.
Reservations are retained after failures and are not refunded automatically.
"""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from pathlib import Path
import os
import sqlite3
import time
import tempfile


class GlobalBudgetExceeded(RuntimeError):
    pass


def _settings():
    daily = os.environ.get("AI_GLOBAL_DAILY_USD_LIMIT")
    monthly = os.environ.get("AI_GLOBAL_MONTHLY_USD_LIMIT")
    if daily is None and monthly is None:
        if os.environ.get("AI_REQUIRE_GLOBAL_BUDGET", "").lower() in {"1", "true", "yes"}:
            raise GlobalBudgetExceeded("Global budget configuration is missing")
        return None
    try:
        values = [Decimal(x) for x in (daily, monthly)]
        if any(not x.is_finite() or x < 0 or x > 1000 for x in values):
            raise ValueError()
        limits = [int((x * 1_000_000_000).to_integral_value(rounding=ROUND_FLOOR)) for x in values]
    except (ValueError, TypeError, InvalidOperation):
        raise GlobalBudgetExceeded("Global AI limits require valid daily and monthly amounts") from None
    path = Path(os.environ.get("AI_GLOBAL_BUDGET_DB",
        str(Path(__file__).resolve().parent / ".runtime" / "global-ai-budget.sqlite3")))
    return path, limits


def _connect(path):
    require_existing = _strict_ledger()
    if require_existing and (not path.is_file() or path.is_symlink()):
        raise GlobalBudgetExceeded("Persistent budget ledger is missing")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    path.chmod(0o600)
    if require_existing:
        try:
            db.execute("SELECT reservation_id,day,month,nanousd,created FROM reservations LIMIT 0")
        except sqlite3.Error:
            db.close()
            raise GlobalBudgetExceeded("Persistent budget ledger is invalid") from None
    db.execute("""CREATE TABLE IF NOT EXISTS reservations(
        reservation_id TEXT PRIMARY KEY, day TEXT NOT NULL, month TEXT NOT NULL,
        nanousd INTEGER NOT NULL CHECK(nanousd>=0), created REAL NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS budget_days ON reservations(day)")
    db.execute("CREATE INDEX IF NOT EXISTS budget_months ON reservations(month)")
    db.execute("""CREATE TABLE IF NOT EXISTS budget_incidents(
        reservation_id TEXT PRIMARY KEY, reserved INTEGER NOT NULL, observed INTEGER NOT NULL)""")
    return db


def _strict_ledger():
    return os.environ.get("AI_GLOBAL_BUDGET_REQUIRE_EXISTING", "").lower() in {"1", "true", "yes"}


def _checkpoint_path():
    return Path(os.environ.get("AI_GLOBAL_BUDGET_CHECKPOINT_FILE",
        str(Path.home()/".config/hermes-budget/global-ai-checkpoint.json")))


def _write_checkpoint(path, total):
    import json
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".checkpoint-", dir=path.parent)
    try:
        with os.fdopen(fd,"w") as output:
            json.dump({"version":1,"total_nanousd":total},output)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary,path)
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def initialize_checkpoint(database, checkpoint):
    """Explicit operator bootstrap; never called by request admission."""
    if checkpoint.exists():
        raise GlobalBudgetExceeded("Checkpoint already exists")
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=rw",uri=True)) as db:
        total=db.execute("SELECT coalesce(sum(nanousd),0) FROM reservations").fetchone()[0]
    _write_checkpoint(checkpoint,total)


def _check_checkpoint(db, *, increment=0):
    if not _strict_ledger():
        return
    import json
    path=_checkpoint_path()
    try:
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError()
        recorded=json.loads(path.read_text())
        watermark=recorded["total_nanousd"]
        if recorded.get("version")!=1 or type(watermark) is not int or watermark<0:
            raise ValueError()
    except (OSError,ValueError,TypeError,KeyError):
        raise GlobalBudgetExceeded("Budget checkpoint requires reconciliation") from None
    total=db.execute("SELECT coalesce(sum(nanousd),0) FROM reservations").fetchone()[0]
    if total<watermark:
        raise GlobalBudgetExceeded("Restored budget ledger requires reconciliation")
    # Durable watermark BEFORE SQLite commit: a crash can close admission,
    # never reopen capacity that might have been spent.
    if increment:
        _write_checkpoint(path,total+increment)


def reserve(reservation_id, nanousd):
    settings = _settings()
    if settings is None:
        return
    if type(nanousd) is not int or nanousd < 0 or not reservation_id:
        raise GlobalBudgetExceeded("Invalid global reservation")
    path, limits = settings
    now = datetime.now(timezone.utc)
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _check_checkpoint(db)
        if db.execute("SELECT 1 FROM budget_incidents LIMIT 1").fetchone():
            raise GlobalBudgetExceeded("Reported model cost requires review")
        existing = db.execute("SELECT nanousd FROM reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
        if existing:
            if existing[0] != nanousd:
                raise GlobalBudgetExceeded("Reservation identity mismatch")
            return
        used_day = db.execute("SELECT coalesce(sum(nanousd),0) FROM reservations WHERE day=?", (day,)).fetchone()[0]
        used_month = db.execute("SELECT coalesce(sum(nanousd),0) FROM reservations WHERE month=?", (month,)).fetchone()[0]
        if used_day + nanousd > limits[0] or used_month + nanousd > limits[1]:
            raise GlobalBudgetExceeded("The platform AI reservation limit has been reached")
        _check_checkpoint(db,increment=nanousd)
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?)",
                   (reservation_id, day, month, nanousd, time.time()))


def reconcile(reservation_id, observed_nanousd):
    settings=_settings()
    if settings is None:return
    if type(observed_nanousd) is not int or observed_nanousd<0:
        raise GlobalBudgetExceeded("Invalid observed cost")
    with closing(_connect(settings[0])) as db,db:
        db.execute("BEGIN IMMEDIATE")
        _check_checkpoint(db)
        row=db.execute("SELECT nanousd FROM reservations WHERE reservation_id=?",(reservation_id,)).fetchone()
        if row and observed_nanousd>row[0]:
            _check_checkpoint(db,increment=observed_nanousd-row[0])
            db.execute("UPDATE reservations SET nanousd=? WHERE reservation_id=?",(observed_nanousd,reservation_id))
            db.execute("INSERT OR IGNORE INTO budget_incidents VALUES(?,?,?)",
                       (reservation_id,row[0],observed_nanousd))


def status():
    settings = _settings()
    if settings is None:
        return {"enabled": False}
    path, limits = settings
    now = datetime.now(timezone.utc)
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    with closing(_connect(path)) as db:
        _check_checkpoint(db)
        blocked=bool(db.execute("SELECT 1 FROM budget_incidents LIMIT 1").fetchone())
        used = [db.execute("SELECT coalesce(sum(nanousd),0) FROM reservations WHERE " + field + "=?",
                           (value,)).fetchone()[0] for field, value in [("day", day), ("month", month)]]
    return {"enabled": True, "cost_review_required":blocked, "daily_usd_limit": limits[0] / 1e9,
            "monthly_usd_limit": limits[1] / 1e9, "daily_reserved_usd": used[0] / 1e9,
            "monthly_reserved_usd": used[1] / 1e9, "currency": "USD",
            "scope": "platform_since_activation", "accounting": "conservative_configured_rate_reservations"}

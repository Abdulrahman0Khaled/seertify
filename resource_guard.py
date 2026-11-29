"""Conservative memory admission for concurrent child processes in each worker."""
import threading
import os
import fcntl
from contextlib import contextmanager
from pathlib import Path

_lock = threading.Lock()
_reserved_mb = 0


class Reservation(int):
    """Numeric compatibility token retaining a host-wide admission lock."""


def _claim_slot():
    directory = Path(os.environ.get("RESOURCE_GUARD_ROOT",
        str(Path(__file__).resolve().parent / ".runtime" / "resource-slots")))
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    limit = int(os.environ.get("RESOURCE_GLOBAL_SLOTS", "4"))
    if not 1 <= limit <= 32:
        raise CapacityError("Invalid resource capacity")
    for index in range(limit):
        descriptor = os.open(directory / str(index), os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return descriptor
        except BlockingIOError:
            os.close(descriptor)
        except BaseException:
            os.close(descriptor)
            raise
    raise CapacityError("Host processing capacity is busy")


class CapacityError(RuntimeError):
    pass


def available_mb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise OSError("Memory information is unavailable")


def reserve(megabytes):
    global _reserved_mb
    if type(megabytes) is not int or megabytes <= 0:
        raise CapacityError("Invalid memory reservation")
    with _lock:
        try:
            free = available_mb()
        except (OSError, ValueError):
            # Child limits and bounded concurrency still apply on other OSes.
            free = 4096
        headroom = int(os.environ.get("RESOURCE_MEMORY_HEADROOM_MB", "128"))
        if headroom < 128:
            raise CapacityError("Invalid memory headroom")
        if free < _reserved_mb + megabytes + headroom:
            raise CapacityError("Insufficient memory headroom for this operation")
        descriptor = _claim_slot()
        token = Reservation(megabytes)
        token.descriptor = descriptor
        token.owner_pid = os.getpid()
        _reserved_mb += megabytes
    return token


def release(megabytes):
    global _reserved_mb
    with _lock:
        if isinstance(megabytes, Reservation):
            if megabytes.owner_pid != os.getpid() or megabytes.descriptor is None:
                return
            os.close(megabytes.descriptor)
            megabytes.descriptor = None
        _reserved_mb -= megabytes


@contextmanager
def memory_budget(megabytes):
    amount = reserve(megabytes)
    try:
        yield
    finally:
        release(amount)

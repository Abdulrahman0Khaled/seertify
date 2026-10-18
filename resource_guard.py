"""Conservative memory admission for concurrent child processes in each worker."""
import threading
from contextlib import contextmanager
from pathlib import Path

_lock = threading.Lock()
_reserved_mb = 0


class CapacityError(RuntimeError):
    pass


def available_mb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise OSError("Memory information is unavailable")


def reserve(megabytes):
    global _reserved_mb
    with _lock:
        try:
            free = available_mb()
        except (OSError, ValueError):
            # Child limits and bounded concurrency still apply on other OSes.
            free = 4096
        if free < _reserved_mb + megabytes + 128:
            raise CapacityError("Insufficient memory headroom for this operation")
        _reserved_mb += megabytes
    return megabytes


def release(megabytes):
    global _reserved_mb
    with _lock:
        _reserved_mb -= megabytes


@contextmanager
def memory_budget(megabytes):
    amount = reserve(megabytes)
    try:
        yield
    finally:
        release(amount)

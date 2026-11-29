"""Bound document parsing in a disposable process, never the web process."""
import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

from cv_parser import CVExtractionError
from observability import setting
from resource_guard import CapacityError, reserve, release


_SLOTS = threading.BoundedSemaphore(1)


class CVExtractionLimit(CVExtractionError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def extract_text(path):
    if not _SLOTS.acquire(blocking=True, timeout=10):
        raise CVExtractionLimit("CV_EXTRACTION_BUSY", "Document processing is currently busy.")
    process = None
    reservation = None
    try:
        try:
            reservation = reserve(setting("CV_PARSE_MEMORY_MB", 512, 128, 1024))
        except CapacityError:
            raise CVExtractionLimit("CV_EXTRACTION_BUSY", "Document processing is currently busy.") from None
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        timeout = setting("CV_PARSE_TIMEOUT_SECONDS", 15, 2, 60)
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise CVExtractionLimit("CV_EXTRACTION_TIMEOUT", "The document took too long to process.") from None
        if process.returncode != 0:
            raise CVExtractionLimit("CV_EXTRACTION_RESOURCE_LIMIT", "The document exceeded its processing limits.")
        try:
            result = json.loads(output)
        except (ValueError, UnicodeError):
            raise CVExtractionLimit("CV_EXTRACTION_FAILED", "The document could not be processed.") from None
        if not isinstance(result, dict) or not result.get("ok") or not isinstance(result.get("text"), str):
            code = result.get("code", "CV_EXTRACTION_FAILED") if isinstance(result, dict) else "CV_EXTRACTION_FAILED"
            raise CVExtractionLimit(code, "The document could not be processed within its limits.")
        return result["text"]
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        _SLOTS.release()
        if reservation is not None:
            release(reservation)


def worker(path):
    import resource
    timeout = setting("CV_PARSE_TIMEOUT_SECONDS", 15, 2, 60)
    memory = setting("CV_PARSE_MEMORY_MB", 512, 128, 1024) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout + 1))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    from cv_library import MAX_TEXT_CHARS, validate_docx_archive
    from cv_parser import extract_text as parse_text
    try:
        path = Path(path)
        if path.suffix.lower() == ".docx":
            validate_docx_archive(path)
        text = parse_text(path)
        if len(text) > MAX_TEXT_CHARS:
            result = {"ok": False, "code": "CV_TEXT_TOO_LARGE"}
        else:
            result = {"ok": True, "text": text}
    except MemoryError:
        result = {"ok": False, "code": "CV_EXTRACTION_RESOURCE_LIMIT"}
    except Exception:
        result = {"ok": False, "code": "CV_EXTRACTION_FAILED"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    worker(sys.argv[1])

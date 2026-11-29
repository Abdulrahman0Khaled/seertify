"""Bounded, optional generation of private, in-memory opportunity emblems."""
from functools import lru_cache
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import threading

ROOT = Path(__file__).resolve().parent
_CAPACITY = threading.BoundedSemaphore(2)
logger = logging.getLogger(__name__)


class CloudUnavailable(Exception):
    pass


@lru_cache(maxsize=128)
def _render(description, identity):
    executable = Path(os.environ.get('WORDCLOUD_PYTHON', str(ROOT / '.runtime/wordcloud-venv/bin/python')))
    if not executable.is_file():
        raise CloudUnavailable()
    if not _CAPACITY.acquire(timeout=.1):
        raise CloudUnavailable('busy')
    try:
        result = subprocess.run([str(executable), str(ROOT/'tools/design/cloud_worker.py')],
                                input=json.dumps({'description': description, 'identity': identity}),
                                capture_output=True, text=True, timeout=12, check=True,
                                cwd=str(ROOT))
        if len(result.stdout) > 300000:
            raise CloudUnavailable()
        cloud = json.loads(result.stdout)
        if not isinstance(cloud, dict) or not all(isinstance(cloud.get(theme), str) and cloud[theme].startswith('data:image/png;base64,') for theme in ('light', 'dark')):
            raise CloudUnavailable()
        return {**cloud, 'available': True}
    except (OSError, ValueError, subprocess.SubprocessError):
        logger.warning('Opportunity cloud rendering unavailable')
        raise CloudUnavailable()
    finally:
        _CAPACITY.release()


def cloud_for_job(job):
    description = str(job.get('description') or '')[:16000].strip()
    if not description:
        return {'available': False}
    # Identity and layout depend only on supplied job data, never candidate data.
    identity = hashlib.sha256((str(job.get('title') or '')[:240] + '\n' + description).encode()).hexdigest()
    try:
        return _render(description, identity)
    except CloudUnavailable:
        return {'available': False}

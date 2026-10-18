"""User-owned recommendation decisions; preferences never establish qualifications."""
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

MAX_CHOICES = 500
KINDS = {'skill', 'certification', 'project', 'advice'}


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


class RecommendationChoices:
    def __init__(self, workspace):
        self.path = Path(workspace) / 'recommendation_choices.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS choices (id TEXT PRIMARY KEY, cv_id TEXT NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL, data TEXT NOT NULL)')

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    def list(self, cv_id=None):
        with self._connect() as db:
            rows = db.execute('SELECT data FROM choices' + (' WHERE cv_id=?' if cv_id is not None else '') + ' ORDER BY updated_at DESC, id', (cv_id,) if cv_id is not None else ()).fetchall()
        return [json.loads(row['data']) for row in rows]

    def decide(self, item, status):
        if status not in ('accepted', 'rejected'):
            raise ValueError('Choose accepted or rejected')
        if not isinstance(item.get('kind'), str) or item.get('kind') not in KINDS or not isinstance(item.get('name'), str) or not 1 <= len(item['name'].strip()) <= 500:
            raise ValueError('Invalid recommendation')
        cv_id = item.get('source_cv_id') or ''
        if not isinstance(cv_id, str) or (cv_id and not re.fullmatch(r'[a-f0-9]{32}', cv_id)):
            raise ValueError('Invalid source CV')
        identity = hashlib.sha256(json.dumps([cv_id, item['kind'], normalized(item['name'])], ensure_ascii=False).encode()).hexdigest()[:32]
        now = datetime.now(timezone.utc).isoformat()
        record = {**item, 'id': identity, 'status': status, 'updated_at': now}
        with self._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT data FROM choices WHERE id=?', (identity,)).fetchone()
            if not old and db.execute('SELECT COUNT(*) FROM choices').fetchone()[0] >= MAX_CHOICES:
                raise ValueError('Recommendation collection is full; remove an old item first')
            record['created_at'] = json.loads(old['data'])['created_at'] if old else now
            encoded = json.dumps(record, ensure_ascii=False, allow_nan=False)
            if len(encoded.encode()) > 64000:
                raise ValueError('Recommendation details are too large')
            db.execute('INSERT INTO choices VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at, data=excluded.data', (identity, cv_id, status, now, encoded))
        return record

    def remove(self, identity):
        if not isinstance(identity, str) or not re.fullmatch(r'[a-f0-9]{32}', identity):
            raise ValueError('Invalid recommendation ID')
        with self._connect() as db:
            result = db.execute('DELETE FROM choices WHERE id=?', (identity,))
            if not result.rowcount: raise KeyError('Recommendation not found')


def apply_choices(priorities, choices, accepted_only=False):
    """Filter fresh observed requirements by explicit decisions, never by stored counts."""
    accepted = [item for item in choices if item['status'] == 'accepted']
    rejected = {(item['kind'], normalized(item['name'])) for item in choices if item['status'] == 'rejected'}
    wanted = {(('skill' if item['kind'] == 'project' else item['kind']), normalized(item.get('target_skill') or item['name'])) for item in accepted}
    eligible = [item for item in priorities if (item['kind'], normalized(item['name'])) not in rejected]
    if wanted or accepted_only:
        eligible = [item for item in eligible if (item['kind'], normalized(item['name'])) in wanted]
    return eligible


def preference_context(choices):
    accepted = [item for item in choices if item['status'] == 'accepted']
    if not accepted: return None
    return {'source': 'saved_user_choices', 'meaning': 'Preferences, not evidence of skills or completed projects. Mandatory job requirements still apply.',
            'accepted': [{'kind': item['kind'], 'name': item['name'], 'label': item.get('label', item['name']), 'target_skill': item.get('target_skill')} for item in accepted[:40]]}

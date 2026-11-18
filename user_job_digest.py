"""Opt-in Telegram job digests; no candidate fields enter outgoing messages."""
import hashlib
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from telegram_alerts import bot_request, TelegramDeliveryError


def digest_token():
    # بوت المنصة أولاً (ملف البيئة المحلي 600)، ثم متغير البيئة، ثم بوت التنزيل القديم
    for name in ('PLATFORM_BOT_TOKEN',):
        value = os.environ.get(name, '').strip()
        if value:
            return value
    # متغيرات البيئة تسبق الملفات: أوضح للأتمتة والاختبار، وتمنع تسرّب أسرار الملف.
    token = os.environ.get('BOT_TOKEN', '').strip()
    if token:
        return token
    env_path = Path(__file__).with_name('.env')
    if env_path.is_file():
        for line in env_path.read_text(encoding='utf-8').splitlines():
            match = re.match(r'^\s*(?:export\s+)?PLATFORM_BOT_TOKEN\s*=\s*(.*?)\s*$', line)
            if match:
                return match.group(1).strip().strip('\"\'')
    path = Path.home() / 'downloader' / '.env'
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            match = re.match(r'^\s*(?:export\s+)?BOT_TOKEN\s*=\s*(.*?)\s*$', line)
            if match:
                return match[1].strip().strip('\"\'')
    return ''


def telegram(method, payload):
    token = digest_token()
    if not token:
        raise TelegramDeliveryError(401)
    return bot_request(method, payload, token=token)


def archive_jobs(archive, job_id=None):
    # Only archived postings can be bundled or sent, never client-supplied facts.
    with archive._connect() as con:
        if job_id is not None:
            row = con.execute('SELECT * FROM jobs WHERE job_id=?', (job_id,)).fetchone()
            return dict(row) if row else None
        return [dict(row) for row in con.execute('''SELECT * FROM jobs
            WHERE COALESCE(is_duplicate,0)=0 AND (deadline='' OR deadline IS NULL OR deadline>=?)
            ORDER BY last_seen_at DESC LIMIT 1000''', (datetime.now(timezone.utc).date().isoformat(),))]


def matching_jobs(jobs, profile, eligible=None):
    from resume_intelligence import analyze_resume
    from resume_model import validate_resume, make_evidence
    # Structured confirmed skills only. Never copy profile prose into the digest.
    skills = [{'name': s} for s in profile.get('skills', []) if isinstance(s, str)]
    doc = validate_resume({'skills': skills, 'evidence': make_evidence({'skills': skills}, 'verified', 'user')})
    ranked = []
    for job in jobs:
        if eligible is not None and not eligible(job, profile):
            continue
        url = job.get('url') or ''
        if urlsplit(url).scheme not in {'https', 'http'} or not urlsplit(url).hostname:
            continue
        match = analyze_resume(doc, job)['job_match']['supported']['skills']
        if match:
            ranked.append((len(match), {k: str(job.get(k) or '') for k in ('title', 'company', 'url')}))
    ranked.sort(key=lambda row: row[0], reverse=True)
    selected, seen = [], set()
    for _, job in ranked:
        key = (job['title'].casefold(), job['company'].casefold())
        if key in seen:
            continue
        seen.add(key)
        job['reason'] = 'توافق المهارات المطلوبة في الإعلان مع المهارات المؤكدة في حسابك.'
        selected.append(job)
        if len(selected) == 5:
            break
    return selected


class UserJobDigest:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript('''CREATE TABLE IF NOT EXISTS digest_accounts(
                user_id TEXT PRIMARY KEY, chat_id TEXT UNIQUE, subscribed INTEGER NOT NULL DEFAULT 0,
                nonce_hash TEXT, expires REAL, issued REAL);
                CREATE TABLE IF NOT EXISTS digest_cursor(id INTEGER PRIMARY KEY, offset INTEGER NOT NULL);
                INSERT OR IGNORE INTO digest_cursor VALUES(1,0);
                CREATE TABLE IF NOT EXISTS digest_attempts(
                day TEXT, user_id TEXT, state TEXT, PRIMARY KEY(day,user_id));''')
        self.path.chmod(0o600)

    def connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        return con

    def status(self, user_id):
        with self.connect() as con:
            row = con.execute('SELECT chat_id,subscribed FROM digest_accounts WHERE user_id=?', (user_id,)).fetchone()
            return {'linked': bool(row and row['chat_id']), 'subscribed': bool(row and row['subscribed'])}

    def begin_link(self, user_id, request_bot=telegram):
        bot = request_bot('getMe', {})
        nonce = secrets.token_urlsafe(24)
        with self.connect() as con:
            con.execute('''INSERT INTO digest_accounts(user_id,nonce_hash,expires,issued) VALUES(?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET nonce_hash=excluded.nonce_hash,
                expires=excluded.expires,issued=excluded.issued''',
                (user_id, hashlib.sha256(nonce.encode()).hexdigest(), time.time()+600, time.time()))
        return {'url': 'https://t.me/' + bot['username'] + '?start=' + nonce, 'expires_in': 600}

    def complete_link(self, user_id, request_bot=telegram):
        error = 'افتح رابط الربط واضغط Start في تيليجرام أولاً.'
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row = con.execute('SELECT * FROM digest_accounts WHERE user_id=?', (user_id,)).fetchone()
            if row and not row['nonce_hash'] and row['chat_id'] and row['subscribed']:
                return {'linked': True, 'subscribed': True}
            if not row or not row['nonce_hash'] or row['expires'] < time.time():
                raise ValueError('ابدأ ربط تيليجرام من جديد؛ انتهت صلاحية الرابط.')
            # Consume the shared queue for all pending links, so confirming one
            # account cannot lose another account's /start update.
            for _ in range(5):
                offset = con.execute('SELECT offset FROM digest_cursor WHERE id=1').fetchone()[0]
                updates = request_bot('getUpdates', {'offset': offset, 'limit': 100,
                    'timeout': 0, 'allowed_updates': ['message']}) or []
                for update in updates:
                    if type(update.get('update_id')) is int:
                        con.execute('UPDATE digest_cursor SET offset=MAX(offset,?) WHERE id=1', (update['update_id']+1,))
                    msg = update.get('message', {})
                    chat = msg.get('chat', {})
                    parts = msg.get('text', '').split()
                    if (chat.get('type') != 'private' or msg.get('from', {}).get('is_bot') or
                            len(parts) != 2 or parts[0].split('@')[0] != '/start' or not chat.get('id')):
                        continue
                    pending = con.execute('SELECT * FROM digest_accounts WHERE nonce_hash=? AND expires>=?',
                        (hashlib.sha256(parts[1].encode()).hexdigest(), time.time())).fetchone()
                    if not pending or msg.get('date', 0) < int(pending['issued']):
                        continue
                    try:
                        con.execute('UPDATE digest_accounts SET chat_id=?,subscribed=1,nonce_hash=NULL WHERE user_id=?',
                                    (str(chat['id']), pending['user_id']))
                    except sqlite3.IntegrityError:
                        if pending['user_id'] == user_id:
                            error = 'حساب تيليجرام مربوط بحساب آخر.'
                if len(updates) < 100:
                    break
            linked = con.execute('SELECT * FROM digest_accounts WHERE user_id=?', (user_id,)).fetchone()
            success = linked['chat_id'] and linked['subscribed'] and not linked['nonce_hash']
        if success:
            return {'linked': True, 'subscribed': True}
        raise ValueError(error)

    def unsubscribe(self, user_id):
        with self.connect() as con:
            con.execute('UPDATE digest_accounts SET subscribed=0,nonce_hash=NULL WHERE user_id=?', (user_id,))
        return self.status(user_id)

    def deliver(self, jobs, profile_for, request_bot=telegram, day=None, eligible=None):
        day = day or datetime.now(timezone.utc).date().isoformat()
        result = {'sent': 0, 'failed': 0}
        with self.connect() as con:
            accounts = con.execute('SELECT user_id FROM digest_accounts WHERE subscribed=1 AND chat_id IS NOT NULL ORDER BY user_id').fetchall()
        for account in accounts:
            user_id = account['user_id']
            selected = matching_jobs(jobs, profile_for(user_id), eligible=eligible)
            if not selected:
                continue
            # Commit the attempt before network I/O: crashes/retries cannot exceed
            # the global daily ceiling or send a second daily digest to this user.
            with self.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                row = con.execute('SELECT * FROM digest_accounts WHERE user_id=? AND subscribed=1 AND chat_id IS NOT NULL', (user_id,)).fetchone()
                count = con.execute('SELECT COUNT(*) FROM digest_attempts WHERE day=?', (day,)).fetchone()[0]
                if not row or count >= 200:
                    continue
                inserted = con.execute('INSERT OR IGNORE INTO digest_attempts VALUES(?,?,?)', (day, user_id, 'reserved')).rowcount
                if not inserted:
                    continue
            # Serialize with unsubscribe, and recheck after reservation.
            with self.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                row = con.execute('SELECT * FROM digest_accounts WHERE user_id=? AND subscribed=1 AND chat_id IS NOT NULL', (user_id,)).fetchone()
                if not row:
                    continue
                entries = []
                for job in selected:
                    entry = '\n'.join([job['title'][:180], job['company'][:120], job['reason'], job['url']])
                    if len(('\n\n'.join([*entries, entry])).encode('utf-16-le')) <= 7800:
                        entries.append(entry)
                if not entries:
                    continue
                text = '\n\n'.join(entries)
                try:
                    request_bot('sendMessage', {'chat_id': row['chat_id'], 'text': text,
                        'link_preview_options': {'is_disabled': True}})
                    state = 'sent'
                except TelegramDeliveryError:
                    state = 'failed'
                con.execute('UPDATE digest_attempts SET state=? WHERE day=? AND user_id=?', (state, day, user_id))
                result[state] += 1
        return result

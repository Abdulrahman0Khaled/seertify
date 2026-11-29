#!/usr/bin/env python3
"""Local, fail-closed provisioning of Hermes SQL application accounts.

Run with ~/.config/hermes-db/venv/bin/python. No ADMIN password is saved.
"""
import argparse
import getpass
import io
import json
import os
from pathlib import Path
import secrets
import socket
import stat
import sys
import tempfile
import warnings
import zipfile

ROOT = Path.home() / '.config/hermes-db'

def save(name, data):
    fd, temp = tempfile.mkstemp(prefix='.pending-', dir=ROOT)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(data, out, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, ROOT / name)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def read(name):
    path = ROOT / name
    if not path.exists():
        return None
    if path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise RuntimeError('Private configuration must be a regular 0600 file')
    return json.loads(path.read_text())

def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        value = getpass.getpass(prompt)
    if not value:
        raise RuntimeError('Empty password rejected')
    return value

def reachable(host, port):
    with socket.create_connection((host, port), timeout=5):
        pass

def wallet():
    config = read('wallet-secret.json')
    if config:
        return config
    source = Path(input('Official Hermes instance-wallet ZIP path: ').strip()).expanduser()
    password = hidden('Wallet download password (hidden): ')
    # Import only the two Thin-driver files; never extract arbitrary ZIP paths.
    with zipfile.ZipFile(io.BytesIO(source.read_bytes())) as archive:
        contents = {n: archive.read(n) for n in ('ewallet.pem', 'tnsnames.ora')}
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    load_pem_private_key(contents['ewallet.pem'], password.encode())
    if b'hermesdb_low' not in contents['tnsnames.ora']:
        raise RuntimeError('Wallet does not contain hermesdb_low')
    dest = ROOT / 'wallet'
    dest.mkdir(mode=0o700, exist_ok=True)
    if dest.is_symlink():
        raise RuntimeError('Wallet directory cannot be a symlink')
    dest.chmod(0o700)
    for name, content in contents.items():
        fd = os.open(dest / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as out:
            out.write(content)
    config = {'wallet_location': str(dest), 'wallet_password': password}
    save('wallet-secret.json', config)
    return config

def oracle_connect(config):
    import oracledb
    return oracledb.connect(**config, tcp_connect_timeout=10, retry_count=0,
                           ssl_server_dn_match=True)

def autonomous(verify=False):
    reachable('adb.me-jeddah-1.oraclecloud.com', 1522)
    config = read('autonomous.json')
    if not verify:
        w = wallet()
        base = dict(dsn='hermesdb_low', config_dir=w['wallet_location'], **w)
        admin = hidden('كلمة مرور Oracle ADMIN الحالية (مخفية ولا تُحفظ): ')
        with oracle_connect(dict(user='ADMIN', password=admin, **base)) as conn:
            cur = conn.cursor()
            cur.execute("SELECT SYS_CONTEXT('USERENV','SESSION_USER') FROM DUAL")
            if cur.fetchone() != ('ADMIN',):
                raise RuntimeError('Unexpected Oracle administrator identity')
            cur.execute("SELECT COUNT(*) FROM DBA_USERS WHERE USERNAME='JOB_APP'")
            exists = cur.fetchone()[0]
            if exists and config is None:
                raise RuntimeError('JOB_APP exists without local credentials; no reset performed')
            if not exists:
                config = dict(user='JOB_APP', password='Hm9!'+secrets.token_hex(10), **base)
                # Save before DDL so interrupted runs retain the generated credential.
                save('autonomous.json', config)
                cur.execute('CREATE USER JOB_APP IDENTIFIED BY "'+config['password']+'"')
            cur.execute('GRANT CREATE SESSION TO JOB_APP')
            cur.execute("SELECT PRIVILEGE FROM DBA_SYS_PRIVS WHERE GRANTEE='JOB_APP'")
            if {r[0] for r in cur} != {'CREATE SESSION'}:
                raise RuntimeError('Unexpected JOB_APP privileges; manual review required')
            cur.execute("SELECT GRANTED_ROLE FROM DBA_ROLE_PRIVS WHERE GRANTEE='JOB_APP'")
            if cur.fetchall():
                raise RuntimeError('Unexpected JOB_APP roles; manual review required')
        del admin
    if config is None or config.get('user') != 'JOB_APP':
        raise RuntimeError('Application configuration missing or unexpected user')
    with oracle_connect(config) as conn:
        cur = conn.cursor()
        cur.execute('SELECT 1 FROM DUAL')
        assert cur.fetchone() == (1,)
        cur.execute("SELECT SYS_CONTEXT('USERENV','SESSION_USER'), SYS_CONTEXT('USERENV','NETWORK_PROTOCOL') FROM DUAL")
        user, protocol = cur.fetchone()
        assert user == 'JOB_APP' and protocol.lower() == 'tcps'
    return {'sql': 'PASS', 'query': 'SELECT 1 FROM DUAL', 'result': 1, 'user': 'JOB_APP', 'transport': 'mTLS/TCPS'}

def mysql_connect(config):
    import pymysql
    import ssl
    import hashlib
    config = dict(config)
    fingerprint = config.pop('tls_server_sha256', None)
    if fingerprint:
        # The exact leaf certificate is the trust anchor, not an arbitrary CA.
        # TLS verifies possession of its private key before authentication.
        cert = config.pop('tls_server_cert')
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.check_hostname = False  # SYSTEM certificate has no DNS/IP SAN.
        context.verify_mode = ssl.CERT_REQUIRED
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        context.load_verify_locations(cafile=cert)
        der = ssl.PEM_cert_to_DER_cert(Path(cert).read_text())
        if hashlib.sha256(der).hexdigest() != fingerprint:
            raise RuntimeError('Pinned certificate file changed')
        conn = pymysql.connect(**config, ssl=context, connect_timeout=5,
                               read_timeout=10, write_timeout=10)
        if hashlib.sha256(conn._sock.getpeercert(binary_form=True)).hexdigest() != fingerprint:
            conn.close()
            raise RuntimeError('Server certificate pin mismatch')
        return conn
    return pymysql.connect(**config, connect_timeout=5, read_timeout=10, write_timeout=10,
                           ssl_verify_cert=True, ssl_verify_identity=True)


def mysql(verify=False):
    host = '10.0.0.235'
    reachable(host, 3306)  # Do not collect secrets while the endpoint is unreachable.
    config = read('mysql.json')
    if not verify:
        # GetDbSystem does not expose adminUsername: ask for the confirmed setting.
        admin_user = input('اسم إدارة MySQL الفعلي كما اخترته عند الإنشاء: ').strip()
        if not admin_user:
            raise RuntimeError('An actual admin username is required')
        tls = read('mysql-tls.json')
        if tls is None:
            import ssl
            import hashlib
            pending = ROOT / 'mysql-server-pending.pem'
            if not pending.is_file():
                raise RuntimeError('Pending server certificate is missing')
            der = ssl.PEM_cert_to_DER_cert(pending.read_text())
            fingerprint = hashlib.sha256(der).hexdigest()
            print('شهادة MySQL الحالية لا تتضمن اسم مضيف أو SAN صالحًا للتحقق من العنوان.')
            print('بصمة SHA256 للشهادة المعروضة عبر الشبكة الخاصة: ' + fingerprint)
            print('المطلوب قرار ثقة أولي بهذه الشهادة؛ مصدرها الاتصال الخاص وليست موثقة بمصدر مستقل.')
            print('الموافقة تثبت الشهادة نفسها؛ أي تغير لاحق يمنع الاتصال، مع استمرار التحقق والتشفير TLS.')
            if input('للموافقة على تثبيت هذه الشهادة اكتب موافق، وإلا اضغط Enter للإيقاف: ').strip() != 'موافق':
                raise RuntimeError('Certificate trust decision required')
            dest = ROOT / 'mysql-server-pinned.pem'
            fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as out:
                out.write(pending.read_bytes())
            tls = dict(tls_server_cert=str(dest), tls_server_sha256=fingerprint)
            save('mysql-tls.json', tls)
        base = dict(host=host, port=3306, charset='utf8mb4', **tls)
        password = hidden('كلمة مرور إدارة MySQL الحالية (مخفية ولا تُحفظ): ')
        with mysql_connect(dict(user=admin_user, password=password, **base)) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT CURRENT_USER()')
                actual = cur.fetchone()[0]
                if actual.split('@')[0] != admin_user:
                    raise RuntimeError('Authenticated administrator identity differs')
                cur.execute("SELECT User,Host FROM mysql.user WHERE User='job_app'")
                accounts = cur.fetchall()
                if accounts and (config is None or accounts != (('job_app', '10.0.0.157'),)):
                    raise RuntimeError('job_app exists without local credentials; no reset performed')
                cur.execute('CREATE DATABASE IF NOT EXISTS hermes_jobs CHARACTER SET utf8mb4')
                if not accounts:
                    config = dict(user='job_app', password='Hm9!'+secrets.token_hex(20), database='hermes_jobs', **base)
                    save('mysql.json', config)
                    cur.execute("CREATE USER 'job_app'@'10.0.0.157' IDENTIFIED BY %s REQUIRE SSL", (config['password'],))
                cur.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON hermes_jobs.* TO 'job_app'@'10.0.0.157'")
        del password
    if config is None or config.get('user') != 'job_app':
        raise RuntimeError('Application configuration missing or unexpected user')
    with mysql_connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
            assert cur.fetchone() == (1,)
            cur.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
            assert cur.fetchone()[1]
            cur.execute('SHOW GRANTS FOR CURRENT_USER')
            grants = [r[0] for r in cur.fetchall()]
            for grant in grants:
                import re
                if grant.startswith('GRANT USAGE ON *.* '):
                    continue
                match = re.fullmatch(r"GRANT ([A-Z, ]+) ON `hermes_jobs`\.\* TO .+", grant)
                if not match or set(match[1].split(', ')) - {'SELECT', 'INSERT', 'UPDATE', 'DELETE'} or 'GRANT OPTION' in grant:
                    raise RuntimeError('Unexpected application grants')
    return {'sql': 'PASS', 'query': 'SELECT 1', 'result': 1, 'user': 'job_app', 'transport': 'TLS with exact server-certificate pin' if config.get('tls_server_sha256') else 'TLS certificate and identity verified'}

def record_results(results):
    """Record only fixed result fields, never exception text or connection data."""
    from datetime import datetime, timezone, timedelta
    stamp = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec='seconds')
    save('last-check.json', {'checked_at': stamp, 'databases': results})
    repo = Path(__file__).resolve().parents[1]
    lines = ['\n\n### نتيجة تشغيل أداة الاتصال — ' + stamp]
    for name, result in results.items():
        if result['sql'] == 'PASS':
            lines.append('- ' + name + ': نجح تسجيل دخول مستخدم التطبيق والاستعلام = 1؛ ' + result['transport'] + '.')
        else:
            lines.append('- ' + name + ': لم يثبت نجاح SQL؛ نوع العائق: ' + result['error_type'] +
                         ('، رمز: ' + str(result['error_code']) if 'error_code' in result else '') + '.')
    lines.append('الأداة لا تحفظ كلمات مرور الإدارة ولا تغير إعدادات الإنتاج أو موارد OCI.')
    for name in ('HERMES_DATABASE_CONNECTION_SETUP_AR.md', 'HERMES_IMPLEMENTATION_STATUS_AR.md'):
        with (repo / 'docs' / name).open('a') as out:
            out.write('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=['autonomous', 'mysql', 'both', 'verify'])
    args = parser.parse_args()
    if args.kind != 'verify' and (not sys.stdin.isatty() or not sys.stderr.isatty()):
        raise SystemExit('شغّل الأداة مباشرة في Terminal محلي لإدخال كلمات المرور بشكل مخفي.')
    os.umask(0o077)
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if ROOT.is_symlink():
        raise SystemExit('Private root cannot be a symlink')
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    ROOT.chmod(0o700)
    import fcntl
    lock = open(ROOT / '.setup.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    results = {}
    for name, action in [('autonomous', autonomous), ('mysql', mysql)]:
        if args.kind not in (name, 'both', 'verify'):
            continue
        try:
            results[name] = action(args.kind == 'verify')
        except (Exception, KeyboardInterrupt) as exc:
            # Never emit exception text/tracebacks: drivers may include SQL or credentials.
            results[name] = {'sql': 'NOT_READY', 'error_type': type(exc).__name__}
            first = exc.args[0] if exc.args else None
            code = first if isinstance(first, int) else getattr(first, 'code', None)
            if isinstance(code, int):
                results[name]['error_code'] = code
            print(name + ': غير جاهز (' + type(exc).__name__ + '). لم تُسجل تفاصيل قد تحتوي أسرارًا.')
        else:
            print(name + ': نجح الاتصال والاستعلام، والاتصال مشفر ومتحقق منه.')
    record_results(results)
    if any(r['sql'] != 'PASS' for r in results.values()):
        raise SystemExit(1)

if __name__ == '__main__':
    main()

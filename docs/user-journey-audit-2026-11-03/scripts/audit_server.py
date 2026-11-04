"""Disposable audit host. Identity and external source boundaries are synthetic."""
import sys, os, json, socket, tempfile, atexit
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
import tests
os.environ['AI_ENABLED']='false'
import web_app
from flask import request
from werkzeug.serving import make_server
# No external network, even if a code path accidentally tries a provider.
_connect=socket.socket.connect
def local_only(self,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','::1','localhost'):
        raise OSError('AUDIT_EXTERNAL_NETWORK_BLOCKED')
    return _connect(self,address)
socket.socket.connect=local_only

def identity():
    uid=request.headers.get('X-Audit-User','alice')
    if uid=='anonymous':return None
    return {'id':'audit-'+uid,'name':'Audit '+uid,'email':uid+'@example.test','is_admin':uid=='admin','is_owner':False}
web_app.get_current_user=identity
JOBS=[{'id':'current','title':'Python Engineer','company':'Example Current','location':'Riyadh','description':'Python SQL APIs. Requires 3 years experience.','skills':['Python','SQL'],'date':'2026-10-22','url':'https://example.test/jobs/current'},
 {'id':'expired','title':'Python Engineer','company':'Example Expired','location':'Riyadh','description':'Python SQL APIs. Requires 3 years experience.','skills':['Python','SQL'],'date':'2020-01-01','deadline':'2020-02-01','url':'https://example.test/jobs/expired'},
 {'id':'latest','title':'Java Architect','company':'Example Latest','location':'Jeddah','description':'Java architecture. Requires 15 years experience.','skills':['Java'],'date':'2026-10-23','url':'https://example.test/jobs/latest'}]
# Replace external acquisition only; normalization, scoring, persistence remain real.
def sources(root,commands):
    jobs=[dict(j) for j in JOBS]+[dict(JOBS[0])]
    if any('NoSuchAuditRole' in str(c) for c in commands):jobs=[]
    return jobs,[],0
web_app.run_searches=sources
web_app.run_detail=lambda root,portal,identity:{'description':next((j['description'] for j in JOBS if j['id']==identity),'')}
web_app.app.config.update(TESTING=False)
for uid in ('alice','bob'):
    user={'id':'audit-'+uid,'name':'Audit '+uid,'email':uid+'@example.test'}
    web_app.save_profile(user,{'name':'Audit '+uid,'title':'Python Engineer','skills':['python','sql'],'experience_years':4,'languages':['English'],'summary':'Built Python APIs.','experience':'Software Engineer at Example 2022-2026.'})
out=ROOT/'docs/user-journey-audit-2026-11-03/evidence'
(out/'route-map.json').write_text(json.dumps([{'path':str(r),'methods':sorted(r.methods-{'HEAD','OPTIONS'}),'endpoint':r.endpoint} for r in web_app.app.url_map.iter_rules()],indent=2))
server=make_server('127.0.0.1',0,web_app.app,threaded=True)
print(json.dumps({'url':f'http://127.0.0.1:{server.server_port}'}),flush=True)
server.serve_forever()

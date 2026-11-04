import sys,os,json,traceback,cProfile,pstats,io
from pathlib import Path
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root));import tests
os.environ['AI_ENABLED']='false'
import web_app
from unittest.mock import patch
out=root/'docs/comprehensive-product-audit/evidence'
u={'id':'diagnostic','name':'Audit Diagnostic','email':'diagnostic@example.test','is_admin':False}
web_app.app.config['TESTING']=True
web_app.get_current_user=lambda:u
client=web_app.app.test_client()
web_app.save_profile(u,{'name':'Audit','title':'Python Engineer','skills':['python'],'target_roles':['Python Engineer']})
try:
 with web_app.app.test_request_context('/api/career-insights',method='POST',json={}):web_app.api_career_insights.__wrapped__(u)
except Exception:(out/'career-traceback.txt').write_text(traceback.format_exc())
# Warm local API profile, no network and no provider calls.
client.get('/api/tracker')
prof=cProfile.Profile();prof.enable()
for _ in range(10):client.get('/api/tracker')
prof.disable();prof.dump_stats(str(out/'tracker-profile.pstats'))
s=io.StringIO();pstats.Stats(prof,stream=s).strip_dirs().sort_stats('cumtime').print_stats(40)
(out/'tracker-profile.txt').write_text(s.getvalue())
# Reproduce image import in the document processor directly, offline.
from tests.verify_visual_documents import make_png
from studio_documents import import_studio_document
try:
 r=import_studio_document(make_png(),'audit.png',processing_mode='local')
 (out/'png-import.json').write_text(json.dumps({'ok':True,'extraction':r.get('extraction')},default=str,ensure_ascii=False,indent=2))
except Exception:(out/'png-import-traceback.txt').write_text(traceback.format_exc())
# Check origin defense with a real studio route, and status validation independently.
checks=[]
for method,payload,path in [('POST',{},'/api/studio/builder/drafts'),('POST',{'company':'Example','role':'Engineer','status':'nonsense'},'/api/tracker')]:
 r=client.open(path,method=method,json=payload,headers={'Origin':'https://external.invalid','Sec-Fetch-Site':'cross-site'})
 checks.append({'path':path,'status':r.status_code,'body':r.json})
(out/'diagnostic-checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
print('diagnostics saved')

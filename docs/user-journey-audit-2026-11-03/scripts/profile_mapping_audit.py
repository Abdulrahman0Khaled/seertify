import json,sys,urllib.request
from pathlib import Path
out=Path(__file__).resolve().parents[1]/'evidence';base=sys.argv[1]
def call(method,path,data=None):
 req=urllib.request.Request(base+path,method=method,data=json.dumps(data).encode() if data is not None else None,headers={'X-Audit-User':'mapping','Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=30) as r:return {'status':r.status,'body':json.loads(r.read())}
source={'name':'Mapping Audit','title':'Engineer','experience':'Worked at Example as Engineer from 2022 to 2026. Built Python APIs.','education':'Bachelor of Computer Science, Example University, 2021.','projects':'Built the Synthetic Portal in Python in 2024.'}
result={'source':source,'save':call('POST','/api/profile',source),'read':call('GET','/api/profile'),'created':call('POST','/api/resumes',{'from_profile':True,'title':'Mapping Verification'}),'builder':call('GET','/api/studio/builder/profile')}
(out/'profile-mapping.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print('mapping evidence saved')

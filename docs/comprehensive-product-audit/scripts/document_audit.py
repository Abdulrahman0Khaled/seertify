import sys, json, time, urllib.request, urllib.error
from pathlib import Path
base=sys.argv[1];out=Path(__file__).resolve().parents[1]/'evidence';rows=[]
def req(method,path,data=None):
 t=time.perf_counter();request=urllib.request.Request(base+path,method=method,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json','X-Audit-User':'documents'})
 try:r=urllib.request.urlopen(request,timeout=60)
 except urllib.error.HTTPError as e:r=e
 blob=r.read();rows.append({'method':method,'path':path,'format':data.get('format') if isinstance(data,dict) else None,'status':r.status,'ms':(time.perf_counter()-t)*1000,'bytes':len(blob),'validation':r.headers.get('X-Studio-Validation')});return blob
req('POST','/api/profile',{'name':'Synthetic Audit','title':'Python Engineer','summary':'Built Python services.','skills':['Python','SQL'],'experience':'Software Engineer at Example 2022-2026.'})
item=json.loads(req('POST','/api/resumes',{'from_profile':True,'title':'Synthetic Audit Document'}));uid=item['id']
doc=json.loads(req('GET',f'/api/studio/resumes/{uid}'));version=doc.get('document',doc).get('version_id',1)
for fmt in ['docx','pdf','png','html','json']:
 blob=req('POST',f'/api/studio/resumes/{uid}/export',{'format':fmt,'version_id':version})
 (out/('audit-export.'+fmt)).write_bytes(blob)
(out/'document-operations.json').write_text(json.dumps(rows,indent=2));print(json.dumps(rows,indent=2))

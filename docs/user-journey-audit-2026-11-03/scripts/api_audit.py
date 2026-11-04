import sys,json,time,urllib.request,urllib.error,statistics,concurrent.futures
from pathlib import Path
base=sys.argv[1];out=Path(__file__).resolve().parents[1]/'evidence';results=[]
def call(method,path,data=None,user='alice',headers=None):
    req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,method=method,headers={'Content-Type':'application/json','X-Audit-User':user,**(headers or {})})
    start=time.perf_counter()
    try:r=urllib.request.urlopen(req,timeout=60)
    except urllib.error.HTTPError as e:r=e
    raw=r.read()
    try:body=json.loads(raw)
    except:body={'bytes':len(raw)}
    item={'method':method,'path':path,'status':r.status,'ms':round((time.perf_counter()-start)*1000,2),'body':body};results.append(item);return item
call('POST','/api/search',{'portal':'freehire','queries':['Engineer'],'tailored':False,'personalized':False})
call('POST','/api/search',{'portal':'freehire','queries':['Engineer'],'locations':['Riyadh']})
call('POST','/api/search',{'portal':'freehire','queries':['NoSuchAuditRole']})
call('POST','/api/search',{'portal':'invalid','queries':[]})
job={'id':'saved','title':'Audit Saved','company':'Example','portal':'freehire','url':'https://example.test/jobs/saved'}
a=call('POST','/api/bookmarks',{'job':job});call('POST','/api/bookmarks',{'job':job});call('GET','/api/bookmarks');call('GET','/api/bookmarks',user='bob')
call('DELETE','/api/bookmarks/'+a['body']['bookmark']['id']);call('GET','/api/bookmarks')
call('POST','/api/tracker',{'company':'Audit Example','role':'Audit Engineer','notes':'one, two\nثلاثة'})
a=call('GET','/api/tracker');rev=a['body']['revision']
call('PUT','/api/tracker/0',{'status':'interview'},headers={'If-Match':rev});call('PUT','/api/tracker/0',{'status':'hired'},headers={'If-Match':rev});call('GET','/api/tracker');call('GET','/api/tracker',user='bob');call('DELETE','/api/tracker/0');call('GET','/api/tracker')
# Invalid states and repeated submissions probe product semantics.
call('POST','/api/tracker',{'company':'Audit Duplicate','role':'Engineer','status':'unrecognised'})
call('POST','/api/tracker',{'company':'Audit Duplicate','role':'Engineer','status':'unrecognised'});call('GET','/api/tracker')
for p in ['/api/salary?company=Microsoft','/api/salary?company=NoSuchAuditCompany','/api/career/hub','/api/career/roadmap','/api/cvs','/api/studio/capabilities','/api/admin/users','/api/admin/ai/provider']:
    call('GET',p)
for p in ['/api/profile','/api/bookmarks','/api/tracker','/api/admin/users','/api/studio/documents']:
    call('GET',p,user='anonymous')
for p,data in [('/api/evaluate',{'job':job}),('/api/career-insights',{}),('/api/generate-cover-letter',{'job':job}),('/api/cv/review',{}),('/api/search/refine',{'intent':'Python roles'})]:call('POST',p,data)
# Same-origin protection comparison (no real cookies in this fixture).
call('POST','/api/profile',{'name':'Audit Cross Origin'},headers={'Origin':'https://external.invalid','Sec-Fetch-Site':'cross-site'})
call('POST','/api/studio/documents',{},headers={'Origin':'https://external.invalid','Sec-Fetch-Site':'cross-site'})
# Local bounded concurrency only; 40 cheap reads, 4 clients. No production traffic.
load=[]
def sample(i):
    r=call('GET','/api/tracker',user='load'+str(i%4));return {k:r[k] for k in ('status','ms')}
t=time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:load=list(pool.map(sample,range(40)))
elapsed=time.perf_counter()-t
lat=sorted(r['ms'] for r in load)
(out/'api-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
(out/'bounded-concurrency.json').write_text(json.dumps({'environment':'loopback disposable threaded Werkzeug; synthetic tiny datasets','requests':40,'clients':4,'elapsed_s':elapsed,'throughput_rps':40/elapsed,'error_rate':sum(r['status']>=400 for r in load)/40,'p50_ms':statistics.median(lat),'p95_ms':lat[37],'p99_ms':lat[39],'samples':load},indent=2))
print(json.dumps({'cases':len(results),'unexpected_5xx':[r['path'] for r in results if r['status']>=500]},indent=2))

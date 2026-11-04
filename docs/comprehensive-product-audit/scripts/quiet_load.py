import urllib.request,time,json,concurrent.futures,statistics,sys
from pathlib import Path
base=sys.argv[1];out=Path(__file__).resolve().parents[1]/'evidence'
def sample(i):
 start=time.perf_counter()
 try:
  with urllib.request.urlopen(urllib.request.Request(base+'/api/tracker',headers={'X-Audit-User':'quiet'+str(i%4)}),timeout=15) as r:status=r.status;r.read()
 except Exception:status=0
 return {'status':status,'ms':(time.perf_counter()-start)*1000}
for i in range(4):sample(i)
start=time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(sample,range(40)))
elapsed=time.perf_counter()-start;lat=sorted(x['ms'] for x in rows)
(out/'bounded-concurrency-quiet.json').write_text(json.dumps({'environment':'Isolated loopback threaded Werkzeug; 40 warm tiny tracker reads at 4 clients; no other audit browser or unit suite intentionally running','requests':40,'clients':4,'elapsed_s':elapsed,'rps':40/elapsed,'p50_ms':statistics.median(lat),'p95_ms':lat[37],'p99_ms':lat[39],'errors':sum(x['status']!=200 for x in rows),'samples':rows},indent=2))
print('load evidence saved')

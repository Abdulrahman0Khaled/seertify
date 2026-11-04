"""Six quiet health samples through both loopback and the published tunnel."""
import urllib.request,json,time
from pathlib import Path
out=Path(__file__).resolve().parents[1]/'evidence'/'health-window.json'
samples=[]
for i in range(6):
 row={'sample':i+1,'time':time.time(),'checks':[]}
 for base in ('http://127.0.0.1:5000','https://references-refugees-ages-twisted.trycloudflare.com'):
  start=time.monotonic()
  try:
   with urllib.request.urlopen(base+'/health/ready',timeout=8) as r:d=json.load(r);row['checks'].append({'base':base,'status':r.status,'body':d,'ms':round((time.monotonic()-start)*1000)})
  except Exception as e:row['checks'].append({'base':base,'error':type(e).__name__})
 samples.append(row);out.write_text(json.dumps(samples,indent=2))
 if i<5:time.sleep(10)
print(json.dumps({'samples':len(samples),'all_ready':all(c.get('status')==200 and c.get('body',{}).get('status')=='ok' for s in samples for c in s['checks'])}))

"""Run isolated acceptance journeys sequentially, preserving each result."""
import json,os,subprocess,time
from pathlib import Path
root=Path(__file__).resolve().parents[3]
out=root/'docs/stability-release-2026-11-03/evidence'
env={**os.environ,'NODE_PATH':'/home/ubuntu/.npm-global/lib/node_modules/n8n/node_modules','PLAYWRIGHT_CHROMIUM_EXECUTABLE':'/usr/local/bin/chromium','BROWSER_REAL_STYLES':'1','RESUME_BROWSER_LIVE_AI':'false','RESUME_VERIFY_LIVE_AI':'false'}
checks=['browser_ui_smoke.cjs','browser_ai_workflows.cjs','browser_mobile_workflows.cjs','browser_visual_resume_studio.cjs','browser_guided_resume_studio.cjs']
results=[]
for name in checks:
 start=time.monotonic()
 try:
  with (out/(name+'.log')).open('w') as f:r=subprocess.run(['node','tests/'+name],cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=300)
  result={'name':name,'exit':r.returncode,'seconds':round(time.monotonic()-start,1)}
 except subprocess.TimeoutExpired:result={'name':name,'exit':'timeout','seconds':round(time.monotonic()-start,1)}
 results.append(result);(out/'browser-suite.json').write_text(json.dumps(results,indent=2));print(json.dumps(result),flush=True)
 if result['exit']!=0:break
raise SystemExit(any(r['exit']!=0 for r in results))

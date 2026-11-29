"""Two controlled synthetic calls: same builder request, only array grammar differs."""
from pathlib import Path
import sys,json,copy
from dataclasses import replace
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from app_config import load_environment
load_environment(ROOT/'.env')
from ai_service import AIConfig,AIService
config=replace(AIConfig.from_env(provider='gemini'),daily_usd=.02,daily_calls=2,max_attempts=1,reasoning_enabled=False,max_output_tokens=2000)
import tests  # Isolate notifications/monitoring; the explicit config is retained in memory.
from studio_builder import extract_with_provider

def projection(value):
 if isinstance(value,list):return [projection(x) for x in value]
 if not isinstance(value,dict):return value
 result={k:projection(v) for k,v in value.items() if not (k=='maxItems' and value.get('type')=='array')}
 if value.get('type')=='array' and 'maxItems' in value:
  result['description']=(result.get('description','')+' Return at most '+str(value['maxItems'])+' items.').strip()
 return result

class Service(AIService):
 projected=False
 def _call_gemini(self,config,system,user,schema,limit):
  return super()._call_gemini(config,system,user,projection(schema) if self.projected else schema,limit)
service=Service(ROOT/'.runtime/stability-schema-probe.sqlite3',config=config)
text='Name: Mira Synthetic; Title: Software Engineer; Summary: Built Python services with a team. I worked as Engineer at Synthetic Labs from 2021 to 2024.'
results=json.loads((ROOT/'docs/stability-release-2026-11-03/evidence/schema-probe.json').read_text()) if '--projected-only' in sys.argv else []
for projected in ((True,) if '--projected-only' in sys.argv else (False,True)):
 service.projected=projected
 try:
  result=extract_with_provider(service,'synthetic-schema-probe',text,{'language':'en'})
  row={'array_limits_in_provider_schema':not projected,'status':'PASS','mode':result['mode'],'paths':[p['path'] for p in result['proposals']],'usage':result.get('usage')}
 except Exception as e:
  row={'array_limits_in_provider_schema':not projected,'status':'FAIL','code':getattr(e,'code',None),'provider_code':getattr(e,'provider_code',None),'usage':getattr(e,'usage',None)}
 results.append(row);print(json.dumps(row),flush=True)
 (ROOT/'docs/stability-release-2026-11-03/evidence/schema-probe.json').write_text(json.dumps(results,indent=2))

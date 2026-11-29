"""Measured real SQLite/Flask concurrency and rendering, isolated synthetic owner."""
import concurrent.futures,copy,json,os,platform,statistics,tempfile,time
from pathlib import Path
from tests.test_studio_builder import GuidedStudioTests
from studio_documents import render_studio_document,import_studio_document
from studio_agent import plan_document_edit
from resume_store import ResumeError

OUT=Path('.runtime/ai-resume-studio-verification/closure-reliability.json')
def main():
    f=GuidedStudioTests();f.setUp();report={'environment':{'python':platform.python_version(),'machine':platform.machine(),'cpu_count':os.cpu_count(),'platform':platform.platform()},'external_services':False}
    try:
        content=copy.deepcopy(f.content);content['work']=[{'name':f'Synthetic Company {i}','position':'Engineer','highlights':[f'Built Python services for synthetic project {i}.','Reviewed data with the team.']} for i in range(35)]
        t=time.perf_counter();item=f.store.resumes.create(content,title='Reliability synthetic');doc=f.store.get(item['id']);report['initial_large_document']={'seconds':time.perf_counter()-t,'elements':len(doc['elements']),'pages':len(doc['pages'])}
        t=time.perf_counter();word=render_studio_document(doc,'docx')['blob'];imported=import_studio_document(word,'large-synthetic.docx');assert 'Synthetic Company 34' in imported['extraction']['text'];assert imported['source_blob']==word
        report['large_docx_import']={'seconds':time.perf_counter()-t,'bytes':len(word),'extracted_characters':len(imported['extraction']['text']),'last_entry_retained':True,'original_bytes_preserved':True,'external_ocr':False}
        times=[];target=doc['elements'][0]['id']
        for i in range(120):
            t=time.perf_counter();doc=f.store.update(item['id'],doc['version_id'],[{'tool':'set_element_style','element_id':target,'style':{'italic':i%2==0}}]);times.append(time.perf_counter()-t)
        assert len(f.store.versions(item['id']))==121
        report['120_versions']={'median_seconds':statistics.median(times),'p95_seconds':sorted(times)[int(len(times)*.95)-1],'total_seconds':sum(times),'versions_retained':len(f.store.versions(item['id'])),'history_list_limit':2000}
        ref={'resume_id':item['id'],'version_id':1};t=time.perf_counter();changes=f.store.compare(ref,{'resume_id':item['id'],'version_id':doc['version_id']});report['compare_oldest_to_latest']={'seconds':time.perf_counter()-t,'changes':len(changes['changes'])}
        version=doc['version_id']
        def competing(i):
            t=time.perf_counter()
            with f.client.application.test_client() as client:
                r=client.patch('/api/studio/resumes/'+item['id'],json={'version_id':version,'operations':[{'tool':'set_element_style','element_id':target,'style':{'font_weight':400+i*10}}]})
            return {'status':r.status_code,'seconds':time.perf_counter()-t}
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:attempts=list(pool.map(competing,range(16)))
        assert sum(r['status']==200 for r in attempts)==1;assert sum(r['status']==409 for r in attempts)==15
        report['16_simultaneous_writes']={'attempts':attempts,'one_commit_15_conflicts':True}
        # Immutable export snapshot while a subsequent version is committed.
        snapshot=f.store.get(item['id']);t=time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            future=pool.submit(render_studio_document,snapshot,'pdf')
            latest=f.store.update(item['id'],snapshot['version_id'],[{'tool':'set_element_style','element_id':target,'style':{'color':'#102030'}}])
            artifact=future.result()
        assert snapshot['version_id']+1==latest['version_id'];assert not artifact['validation']['missing_element_ids'];report['export_during_write']={'seconds':time.perf_counter()-t,'bytes':len(artifact['blob']),'pages':len(snapshot['pages']),'snapshot_consistent':True}
        # Repeated actual local structured planner proposals: approve and preserve facts.
        before=copy.deepcopy(latest['content']);t=time.perf_counter()
        for i in range(8):
            plan=plan_document_edit(None,'alice',latest,'اجعل التصميم أكثر رسمية')
            proposal=f.store.preview(item['id'],latest['version_id'],plan['operations'],agent=True)
            latest=f.store.decision(item['id'],proposal['proposal_id'],latest['version_id'],apply=True)
        assert latest['content']==before;report['8_repeated_agent_edits']={'seconds':time.perf_counter()-t,'provider':'local exact presentation planner','facts_preserved':True}
        report['status']='passed'
    finally:f.tearDown()
    OUT.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()

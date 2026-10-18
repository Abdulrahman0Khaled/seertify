// Recommendation explanations -> grounded CV -> review, evidence and export. Mocked providers.
const {chromium}=require('@playwright/test'),assert=require('node:assert/strict'),http=require('node:http'),path=require('node:path');
const {spawnSync}=require('node:child_process');
(async()=>{
 const repo=path.resolve(__dirname,'..');
 const extracted=spawnSync('python3',['-c',"import ast,pathlib;t=ast.parse(pathlib.Path('web_app.py').read_text());print(next(ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='HTML_TEMPLATE' for x in n.targets)))"],{cwd:repo,encoding:'utf8'});
 assert.equal(extracted.status,0,extracted.stderr);
 const server=http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout,repo));await new Promise(r=>server.listen(0,'127.0.0.1',r));
 let browser;
 try{
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,headless:true,args:['--no-sandbox']});
  for(const width of [1360,390]){
   const context=await browser.newContext({viewport:{width,height:900},hasTouch:width===390});
   const page=await context.newPage(),requests=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
   const cvId='a'.repeat(32),draftId='b'.repeat(32); let choices=[];
   const support={source:'observed_postings',level:'moderate',supporting_jobs:3,sample_jobs:5,percent:60,company_count:2,title_count:2,required_jobs:2,preferred_jobs:1,unspecified_jobs:0,negated_jobs:1,eligible_for_cv_targeting:true,known_publication_dates:2,last_observed:'2026-10-18',titles:[{title:'Data Engineer',jobs:2},{title:'Analytics Engineer',jobs:1}],portals:[{portal:'fixture',jobs:3}],examples:[{title:'Data Engineer',company:'Example',url:'https://example.test/jobs/1',snippet:'Docker required <img src=x onerror=alert(1)>',posted_at:'2026-10-17',portals:['fixture']},{title:'Analytics Engineer',company:'Other',url:'javascript:alert(1)',snippet:'Docker preferred',portals:['fixture']}]};
   const sample={denominator:5,jobs:5,positions:['Data Engineer'],locations:['Riyadh'],days:90,generated_at:'2026-10-18',portals:[{portal:'fixture',jobs:5}],company_count:2,title_count:2};
   const report={sample,recommendations:[{kind:'skill',name:'docker',jobs:4,percent:80,required_jobs:2,preferred_jobs:1,support,action:'Document evidence'},{kind:'skill',name:'python',jobs:5,percent:100,support,action:'Highlight evidence'}],skill_demand:[{skill:'python',percent:100,not_evidenced:false,support},{skill:'docker',percent:80,not_evidenced:true,support}],certification_demand:[],job_examples:[]};
   const cv={id:cvId,name:'My Original CV',filename:'original.txt',size:1000,parsed:{title:'Data Engineer',skills:['python'],suggested_queries:['Data Engineer']}};
   let draft=null;
   const generated={headline:'Data Engineer',summary:{text:'Built Python pipelines.',evidence_ids:['ev-work']},skills:['python'],sections:[{heading:'Experience',items:[{text:'Built Python pipelines.',evidence_ids:['ev-work']}]}],missing_information:['وثّق خبرة Docker قبل إضافتها'],cautions:['Review every fact.']};
   await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());if(url.hostname!=='127.0.0.1')return route.abort();if(!url.pathname.startsWith('/api/'))return route.continue();
    const body=req.postData()?JSON.parse(req.postData()):{};requests.push({path:url.pathname,method:req.method(),body});
    const reply=data=>route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
    if(url.pathname==='/api/recommendations/choices'){
     if(req.method()==='POST'){
      const id=(body.name==='docker'?'c':'d').repeat(32);
      choices=choices.filter(item=>item.id!==id);
      choices.push({...body,id,source_cv_id:cvId,source_cv_name:cv.name,scope:{positions:body.positions,locations:body.locations,days:body.days},support});
     }
     return reply({items:choices});
    }
    if(url.pathname.startsWith('/api/recommendations/choices/')){choices=choices.filter(item=>item.id!==url.pathname.split('/').pop());return reply({items:choices});}
    if(url.pathname==='/api/cv/drafts/from-recommendations'){
     await new Promise(r=>setTimeout(r,100));
     draft={id:draftId,source_cv_id:cvId,source_cv_name:cv.name,body_markdown:'# Data Engineer\n\nBuilt Python pipelines.',target_role:'Data Engineer',revision:1,data:generated,evidence:[{id:'ev-work',section:'experience',text:'Built Python pipelines.'}],recommendation_basis:{sample,priorities:[{kind:'skill',name:'python',candidate_recorded:true,included_in_draft:true,support},{kind:'skill',name:'docker',candidate_recorded:false,included_in_draft:false,support}],coverage:{supported_priorities:2,recorded_before:1,mentioned_in_draft:1}}};
     return reply({ok:true,data:generated,draft,ai:{enabled:true,used:true}});
    }
    if(url.pathname===`/api/cv/drafts/${draftId}`){if(req.method()==='PUT'){draft.body_markdown=body.body_markdown;draft.revision++;}return reply({ok:true,draft});}
    if(url.pathname===`/api/cv/drafts/${draftId}/download`)return route.fulfill({contentType:'text/markdown',body:draft.body_markdown});
    const fixtures={
     '/api/auth/me':{authenticated:true,user:{id:'rec-test',name:'Test Candidate',email:'test@example.test'}},
     '/api/profile':{name:'Test Candidate',title:'Data Engineer',skills:['python'],target_roles:['Data Engineer']},
     '/api/cv':{has_cv:true,cv,active_cv_id:cvId,cvs:[cv]},'/api/cvs':{cvs:[cv],active_cv_id:cvId},
     '/api/cv/drafts':{drafts:draft?[draft]:[]},'/api/ai/status':{configured:true,enabled:true},
     '/api/bookmarks':{bookmarks:[]},'/api/preferences':{suggested_queries:['Data Engineer']},
     '/api/market/insights':{ok:true,report},'/api/tracker':{applications:[],stats:{}},
     '/api/career/hub':{success:true,target_role:'Data Engineer',readiness:{readiness_score:50},recommendations:{certifications:[{certification:'Reference cert',candidate_eligible:true,market_demand_percent:80}],proof_projects:[]}},
    };return reply(fixtures[url.pathname]||{success:true});
   });
   await page.goto(`http://127.0.0.1:${server.address().port}`,{waitUntil:'networkidle'});
   await page.waitForFunction(()=>selectedCVId==='a'.repeat(32));
   await page.locator('#marketInsightsPanel > summary').click();
   await page.locator('#marketPositions').fill('Data Engineer');await page.locator('#marketLocations').fill('Riyadh');
   await page.locator('#marketRefreshBtn').click();await page.locator('#marketInsightsBox').waitFor({state:'visible'});
   assert((await page.locator('#marketInsightsContent').textContent()).includes('3 / 5'));
   assert((await page.locator('#marketInsightsContent').textContent()).includes('دعم متوسط'));
   await page.locator('#marketInsightsContent .recommendation-support summary').first().click();
   assert((await page.locator('#marketInsightsContent').textContent()).includes('Analytics Engineer'));
   assert.equal(await page.locator('#marketInsightsContent img').count(),0);
   assert.equal(await page.locator('#marketInsightsContent a[href^="javascript:"]').count(),0);
   assert.equal(requests.filter(r=>r.path==='/api/cv/drafts/from-recommendations').length,0);
   const decisions=page.locator('#marketInsightsContent [data-recommendation-choice]');
   assert.equal(await decisions.count(),2);
   await decisions.nth(0).locator('.rec-accept').click();
   await page.waitForFunction(()=>document.getElementById('acceptedRecommendationsBtn').textContent.includes('(1)'));
   await decisions.nth(1).locator('.rec-accept').click();
   await page.waitForFunction(()=>document.getElementById('acceptedRecommendationsBtn').textContent.includes('(2)'));
   await decisions.nth(0).locator('.rec-reject').click();
   await page.waitForFunction(()=>document.getElementById('acceptedRecommendationsBtn').textContent.includes('(1)'));
   await page.locator('#acceptedRecommendationsBtn').click();
   assert(await page.locator('#acceptedRecommendationsModal').isVisible());
   assert.equal(await page.locator('#acceptedRecommendationsList article').count(),1);
   await page.locator('#rejectedRecommendationsSummary').click();
   await page.locator('#rejectedRecommendationsList button').click();
   await page.waitForFunction(()=>document.querySelectorAll('#rejectedRecommendationsList article').length===0);
   await page.locator('#closeAcceptedRecommendations').click();
   await decisions.nth(0).locator('.rec-accept').click();
   await page.waitForFunction(()=>document.getElementById('acceptedRecommendationsBtn').textContent.includes('(2)'));
   assert.equal(requests.filter(r=>r.path==='/api/cv/drafts/from-recommendations').length,0);
   await page.reload({waitUntil:'networkidle'});
   await page.waitForFunction(()=>selectedCVId==='a'.repeat(32) && document.getElementById('acceptedRecommendationsBtn').textContent.includes('(2)'));
   await page.locator('#acceptedRecommendationsBtn').click();
   assert.equal(await page.locator('#acceptedRecommendationsList article').count(),2);
   assert.equal(await page.locator('#acceptedRecommendationsList img').count(),0);
   await page.locator('#generateAcceptedCVBtn').click();
   await page.waitForFunction(()=>currentCVDraft?.id==='b'.repeat(32));
   assert.equal(requests.filter(r=>r.path==='/api/cv/drafts/from-recommendations').length,1);
   const payload=requests.find(r=>r.path==='/api/cv/drafts/from-recommendations').body;
   assert.equal(payload.use_accepted_only,true);assert.equal(payload.cv_id,cvId);assert.deepEqual(payload.positions,['Data Engineer']);assert.deepEqual(payload.locations,['Riyadh']);
   assert(await page.locator('#cvDraftBox').isVisible());
   assert((await page.locator('#cvRecommendationBasis').textContent()).includes('تحتاج دليلاً أو تطويراً'));
   assert(!(await page.locator('#cvDraftEditor').inputValue()).toLowerCase().includes('docker'));
   assert.equal(await page.locator('#cvRecommendationBasis img').count(),0);
   await page.locator('#cvRecommendationBasis [onclick^="documentRecommendationEvidence("]').click();
   assert(await page.locator('#careerElicitationModal').isVisible());assert.equal(await page.locator('#elicitSkillName').inputValue(),'docker');
   await page.keyboard.press('Escape');
   await page.locator('#langToggle').click();assert((await page.locator('#cvRecommendationBasis').textContent()).includes('Needs evidence'));
   await page.locator('#langToggle').click();
   await page.locator('#cvDraftEditor').fill('# Data Engineer\n\nEdited Python experience.');
   await page.locator('#saveCVDraftBtn').click();await page.waitForFunction(()=>!cvDraftDirty);
   const download=page.waitForEvent('download');await page.locator('#downloadCVMarkdownBtn').click();assert.equal((await download).suggestedFilename(),'cv-draft.md');
   assert.equal(requests.filter(r=>r.path==='/api/cv/drafts/from-recommendations').length,1);
   await page.locator('#cvDraftSelect').selectOption(draftId);await page.waitForFunction(()=>currentCVDraft?.recommendation_basis?.coverage.recorded_before===1);
   await page.locator('#cvRecommendationBasis').scrollIntoViewIfNeeded();
   await page.screenshot({path:`/tmp/recommendation-cv-${width}.png`,fullPage:false});
   await page.locator('#tab-career').click();await page.waitForFunction(()=>document.getElementById('careerCertRecommendationsList').textContent.includes('Reference cert'));
   assert((await page.locator('#careerCertRecommendationsList').textContent()).includes('مرجع تخصص'));
   assert(!(await page.locator('#careerCertRecommendationsList').textContent()).includes('طلب السوق: 80%'));
   await page.evaluate(()=>resetAIWorkflows());
   assert((await page.locator('#acceptedRecommendationsBtn').textContent()).includes('(0)'));
   assert.equal(await page.locator('#acceptedRecommendationsList article').count(),0);
   assert.equal(errors.length,0,errors.join('\n'));await context.close();
  }
  console.log('PASS: persistent add/reject/undo choices, accepted collection and generation; recommendation evidence, safe quotations, sample counts, generation, missing evidence, language, persistence and export at desktop/mobile widths.');
 }finally{if(browser)await browser.close();await new Promise(r=>server.close(r));}
})().catch(error=>{console.error(error);process.exit(1);});

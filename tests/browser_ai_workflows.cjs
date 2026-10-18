// NODE_PATH=/path/to/playwright/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome node tests/browser_ai_workflows.cjs
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const {chooseCustomRoles} = require('./browser_helpers.cjs');
const path = require('node:path');
const http = require('node:http');
const {spawnSync} = require('node:child_process');

(async () => {
  const repo = path.resolve(__dirname, '..');
  const extracted = spawnSync('python3', ['-c', "import ast,pathlib; tree=ast.parse(pathlib.Path('web_app.py').read_text()); print(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HTML_TEMPLATE' for t in n.targets)))"], {cwd:repo,encoding:'utf8'});
  assert.equal(extracted.status,0,extracted.stderr);
  const server = http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout,repo));
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const browser = await chromium.launch({...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),headless:true,args:['--no-sandbox']});
  const width=Number(process.env.BROWSER_WIDTH || 1360), realStyles=process.env.BROWSER_REAL_STYLES==='1';
  const context = await browser.newContext({viewport:{width,height:1000},...(width<641?{isMobile:true,hasTouch:true}: {})});
  const page = await context.newPage(); const errors=[]; page.on('pageerror',error=>errors.push(error.message));
  let account='alice',configured=false,bookmarks=[],slowReview=false;
  const requests=[], drafts=new Map();
  const jobs = Array.from({length:5},(_,index)=>({id:String(index+1),bookmark_id:`job-${index+1}`,portal:'freehire',title:index===0?'AI Engineer <img src=x onerror=alert(1)>':`Engineer ${index+1}`,company:'Example',location:'Remote',url:`https://jobs.example.org/${index+1}`,description:'Python and SQL required. 3 years of experience.',skills:['Python','SQL']}));
  const user=()=>account ? {id:account,name:account,email:`${account}@example.org`} : null;
  const paidPaths = new Set(['/api/cv/review','/api/cv/drafts','/api/jobs/compare','/api/search/refine','/api/career-insights']);
  const paidCount=()=>requests.filter(req=>paidPaths.has(req.path)&&req.method==='POST').length;
  const fulfill=(route,data,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
  await context.route('**/*',async route=>{
    const req=route.request(), url=new URL(req.url());
    if (realStyles && ['cdn.tailwindcss.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname)) return route.continue();
    if(url.hostname==='cdn.tailwindcss.com') return route.fulfill({contentType:'text/javascript',body:"window.tailwind={};const style=document.createElement('style');style.textContent='.hidden{display:none!important}.fixed{position:fixed}.inset-0{inset:0}button,a{display:inline-block;padding:8px}textarea{display:block}';document.head.appendChild(style);"});
    if(url.hostname!=='127.0.0.1') return route.fulfill({body:'External site'});
    if(!url.pathname.startsWith('/api/')) return route.continue();
    const body=req.postData()?JSON.parse(req.postData()):{};
    requests.push({path:url.pathname,method:req.method(),body,account});
    if(url.pathname==='/api/auth/me')return fulfill(route,{authenticated:!!account,user:user()});
    if(url.pathname==='/api/auth/logout'){account=null;return fulfill(route,{success:true});}
    if(url.pathname==='/api/ai/status')return fulfill(route,{configured});
    if(url.pathname==='/api/profile')return fulfill(route,req.method()==='POST'?{success:true}:{name:account,title:'AI Engineer',skills:['python'],experience:'Engineer, Example, 2023–2026. Built Python services.',projects:'Built a data pipeline.',achievements:'Reduced runtime by 20%.',certifications:['Python course']});
    if(url.pathname==='/api/cv')return fulfill(route,{has_cv:false});
    if(url.pathname==='/api/tracker')return fulfill(route,{applications:[],stats:{}});
    if(url.pathname==='/api/preferences')return fulfill(route,{personalization_enabled:true,suggested_queries:['AI Engineer'],history_count:0});
    if(url.pathname==='/api/bookmarks'){if(req.method()==='POST')bookmarks.push({...body,id:body.bookmark_id,job_id:body.id});return fulfill(route,{bookmarks});}
    if(url.pathname==='/api/search')return fulfill(route,{results:jobs,meta:{queries_used:body.queries}});
    if(url.pathname==='/api/search/refine')return fulfill(route,{ok:true,data:{positions:['Data Engineer','AI Engineer <script>window.pwned=1</script>'],keywords:['Python','SQL <img src=x onerror=alert(1)>'],rationale:'Consider adjacent roles <img src=x onerror=alert(1)>',missing_information:['Preferred industry?']},ai:{used:true,cached:true}});
    if(url.pathname==='/api/jobs/compare')return fulfill(route,{ok:true,data:{summary:'Prioritize confirmed experience <script>window.pwned=1</script>',comparisons:body.jobs.map((job,index)=>({job_id:job.bookmark_id,job,score:index===0?null:80-index,fit_band:index===0?'Blocked':'Good fit',score_source:index===0?'requirement_gate':'local_estimate',eligibility_gate:index===0?'PASS':'UNKNOWN',language_gate:index===0?'FAIL':'UNKNOWN',location_gate:index===0?'FLAG':'UNKNOWN',gate_notes:index===0?{eligibility:'Work permission confirmed',language:'Required German is not documented <img src=x onerror=alert(1)>',location:'Confirm onsite availability'}:{},strengths:['Python'],gaps:['SQL evidence missing'],tradeoffs:['Growth is promising; salary is unknown.'],best_for:'Developing data engineering experience'})),recommended_order:body.jobs.map(job=>job.bookmark_id).reverse(),questions_to_resolve:['Confirm salary and location'],cautions:['Requirements are incomplete <img src=x onerror=alert(1)>']},ai:{used:true}});
    if(url.pathname==='/api/cv/review'){
      if(slowReview)await new Promise(resolve=>setTimeout(resolve,350));
      return fulfill(route,{ok:true,data:{summary:slowReview?'Secret Alice review':'Make achievements clearer <script>window.pwned=1</script>',strengths:['Python'],issues:[{section:'Experience',issue:'Impact is not clear',suggestion:'Use your measured 20% result.',evidence_ids:['profile.achievements']}],keyword_coverage:{covered:['Python'],missing:['SQL']},missing_information:['Confirm education dates'],cautions:['Do not invent experience']},ai:{used:true}});
    }
    if(url.pathname==='/api/cv/drafts'){
      if(req.method()==='GET')return fulfill(route,{drafts:[...drafts.values()].filter(draft=>draft.owner===account).map(draft=>({id:draft.id,headline:draft.data.headline,updated_at:'2026-10-14'}))});
      const draft={id:'draft-alice',owner:account,status:'needs_review',revision:1,body_markdown:'# Alice\n\nPython engineer <script>window.pwned=1</script>',data:{headline:'Python engineer',missing_information:['Add education'],cautions:['Review every fact'],summary:{text:'Python engineer',evidence_ids:['profile.experience']},sections:[]},evidence:[{id:'profile.experience',section:'Experience',text:'Built Python services <img src=x onerror=alert(1)>'}]};drafts.set(draft.id,draft);return fulfill(route,{ok:true,data:draft.data,draft,ai:{used:true}});
    }
    if(url.pathname.startsWith('/api/cv/drafts/')){
      const id=url.pathname.split('/')[4],draft=drafts.get(id);
      if(req.method()==='DELETE'){drafts.delete(id);return fulfill(route,{success:true});}
      if(url.pathname.endsWith('/download'))return route.fulfill({contentType:url.searchParams.get('format')==='docx'?'application/vnd.openxmlformats-officedocument.wordprocessingml.document':'text/markdown',headers:{'Content-Disposition':'attachment; filename="cv-draft.'+url.searchParams.get('format')+'"'},body:draft.body_markdown});
      if(req.method()==='PUT'){draft.body_markdown=body.text;draft.revision++;draft.user_edited=true;}
      return fulfill(route,{draft});
    }
    if(url.pathname==='/api/career-insights')return fulfill(route,{ok:true,data:{summary:'Plan',strengths:['Python'],skill_gaps:['SQL'],next_steps:['Build a pipeline'],suggested_positions:['Data Engineer'],cautions:[]},ai:{used:true}});
    return fulfill(route,{success:true});
  });

  await page.goto(`http://127.0.0.1:${server.address().port}/`,{waitUntil:'networkidle'});
  await page.waitForFunction(()=>Array.isArray(window.lastSearchResults));
  await page.locator('#searchPortal').selectOption('freehire');
  assert.equal(paidCount(),0); assert(await page.locator('#reviewCVBtn').isDisabled());assert(await page.locator('#refineSearchBtn').isDisabled());
  await chooseCustomRoles(page,'Python Engineer');await page.locator('#searchGeneralBtn').click();await page.waitForFunction(()=>window.lastSearchResults?.length===5);
  for(let i=0;i<4;i++)await page.locator('#searchResultsGrid .comparison-checkbox').nth(i).check();
  assert(await page.locator('#searchResultsGrid .comparison-checkbox').nth(4).isDisabled()); assert.equal(paidCount(),0);
  await page.locator('#searchResultsGrid article').first().locator('.h-save[aria-pressed]').click();await page.waitForFunction(()=>document.getElementById('bookmarksBadge').textContent==='1');
  await page.locator('#tab-bookmarks').click();await page.waitForFunction(()=>document.querySelectorAll('#bookmarksGrid article').length===1);
  assert(await page.locator('#bookmarksGrid .comparison-checkbox').isChecked());
  await page.locator('#bookmarksGrid .comparison-checkbox').uncheck(); assert.equal(await page.locator('#comparisonChoices > span').count(),3);assert.equal(paidCount(),0);
  await page.locator('#bookmarksGrid .comparison-checkbox').check();assert.equal(await page.locator('#comparisonChoices > span').count(),4);
  await page.reload({waitUntil:'networkidle'});await page.waitForFunction(()=>document.querySelectorAll('#comparisonChoices > span').length===4);assert.equal(await page.locator('#comparisonChoices > span').count(),4);assert.equal(paidCount(),0);
  configured=true;await page.evaluate(async()=>loadAIStatus());
  await page.locator('#compareJobsBtn').click();await page.waitForFunction(()=>document.querySelectorAll('#comparisonResults tbody tr').length===4);
  assert.equal(paidCount(),1);assert.equal(await page.locator('#comparisonResults script,#comparisonResults img').count(),0);
  assert((await page.locator('#comparisonResults').textContent()).includes('Confirm salary and location'));
  const comparisonText=await page.locator('#comparisonResults').textContent();
  for(const status of ['PASS','FAIL','FLAG','UNKNOWN'])assert(comparisonText.includes(status));
  assert(comparisonText.includes('Required German is not documented'));assert(comparisonText.includes('Confirm onsite availability'));assert(!comparisonText.includes('local_estimate'));assert(!comparisonText.includes('requirement_gate'));
  const preferredTitle=requests.filter(req=>req.path==='/api/jobs/compare').at(-1).body.jobs.at(-1).title;
  assert((await page.locator('#comparisonResults tbody tr').first().textContent()).includes(preferredTitle));
  await page.locator('#comparisonResults tbody tr').first().locator('button').nth(1).click();
  assert(await page.locator('#cvUseSelectedJob').isChecked());assert((await page.locator('#cvTargetLabel').textContent()).includes(preferredTitle));assert.equal(paidCount(),1);
  await page.locator('#reviewCVBtn').click();await page.waitForFunction(()=>!document.getElementById('cvReviewBox').classList.contains('hidden'));
  assert.equal(requests.filter(req=>req.path==='/api/cv/review').at(-1).body.job.title,preferredTitle);assert.equal(await page.locator('#cvReviewBox script,#cvReviewBox img').count(),0);
  await page.locator('#generateCVBtn').click();await page.waitForFunction(()=>document.getElementById('cvDraftEditor').value.startsWith('# Alice'));
  assert((await page.locator('#cvDraftStatus').textContent()).includes('مراجعتك'));assert.equal(await page.locator('#cvDraftBox script,#cvDraftBox img').count(),0);
  await page.locator('#cvDraftEditor').fill('# Alice\n\nEdited honest CV');const modelCalls=paidCount();
  await page.locator('#saveCVDraftBtn').click();await page.waitForFunction(()=>document.getElementById('cvDraftStatus').textContent.includes('تم حفظ'));
  assert.equal(drafts.get('draft-alice').body_markdown,'# Alice\n\nEdited honest CV');assert.equal(paidCount(),modelCalls);
  await page.locator('#cvDraftEditor').fill('# Alice\n\nLatest edited CV');
  const downloadPromise=page.waitForEvent('download');await page.locator('#downloadCVDocxBtn').click();assert.equal((await downloadPromise).suggestedFilename(),'cv-draft.docx');
  assert.equal(drafts.get('draft-alice').body_markdown,'# Alice\n\nLatest edited CV');assert.equal(paidCount(),modelCalls);
  await page.locator('#cvDraftSelect').selectOption('draft-alice');await page.waitForTimeout(80);assert.equal(paidCount(),modelCalls);
  await page.locator('#tab-search').click();await page.evaluate(()=>{selectedLocations=[{value:'Riyadh',label:'Riyadh'}];syncLocationUI();document.getElementById('searchRemote').value='hybrid';document.querySelector('[name="searchModeOption"][value="general"]').checked=true;});
  await chooseCustomRoles(page,'Python Engineer');await page.locator('#searchIntent').evaluate(node=>node.closest('details').open=true);await page.locator('#searchIntent').fill('I want a data role using Python');
  await page.locator('#refineSearchBtn').click();await page.waitForFunction(()=>!document.getElementById('searchRefinementBox').classList.contains('hidden'));
  assert.equal(await page.locator('#searchQuery').inputValue(),'Python Engineer');assert.equal(await page.locator('#searchRefinementBox script,#searchRefinementBox img').count(),0);
  assert.equal(await page.locator('#searchRefinementKeywords > span').count(),2);assert((await page.locator('#searchRefinementKeywords').textContent()).includes('Python'));
  assert.deepEqual(requests.filter(req=>req.path==='/api/search/refine').at(-1).body.filters,{locations:['Riyadh'],remote:'hybrid',seniority:'',portal:await page.locator('#searchPortal').inputValue()});
  const searchCalls=requests.filter(req=>req.path==='/api/search').length;
  await page.locator('#searchRefinementBox button').click();await page.waitForFunction(()=>!searchInFlight);assert.equal(requests.filter(req=>req.path==='/api/search').length,searchCalls+1);
  assert.equal(await page.locator('#rolePreview > span').count(),2);assert.equal(await page.locator('#searchResultsGrid img,#rolePreview script').count(),0);
  assert(!(await page.locator('#searchQuery').inputValue()).includes('Python'));assert.equal(requests.filter(req=>req.path==='/api/profile'&&req.method==='POST').length,0);
  assert.equal(await page.locator('#searchRemote').inputValue(),'hybrid');assert.equal(await page.evaluate(()=>getSelectedSearchMode()),'general');assert.deepEqual(await page.evaluate(()=>selectedLocations.map(item=>item.value)),['Riyadh']);
  await page.locator('#tab-profile').click();await page.locator('#careerInsightsBtn').click();await page.waitForFunction(()=>document.getElementById('careerInsightsContent').textContent.includes('Data Engineer'));
  const beforeRecommendation=paidCount();await page.locator('#careerInsightsContent button').first().click();assert.equal(await page.locator('#searchQuery').inputValue(),'Data Engineer');assert.equal(paidCount(),beforeRecommendation);assert.equal(requests.filter(req=>req.path==='/api/search').length,searchCalls+1);
  await page.locator('#tab-profile').click();const beforeDeletion=paidCount();page.once('dialog',dialog=>dialog.accept());await page.locator('#deleteCVDraftBtn').click();await page.waitForFunction(()=>document.getElementById('cvDraftBox').classList.contains('hidden'));
  assert.equal(drafts.size,0);assert.equal(paidCount(),beforeDeletion);assert.equal(requests.filter(req=>req.path==='/api/cv'&&req.method==='DELETE').length,0);
  slowReview=true;await page.locator('#reviewCVBtn').click();
  account='bob';configured=false;await page.evaluate(async()=>{currentUser={id:'bob',name:'Bob',email:'bob@example.org'};await initializeUser();});await page.waitForTimeout(450);
  assert(await page.locator('#cvReviewBox').isHidden());assert(await page.locator('#cvDraftBox').isHidden());assert(await page.locator('#comparisonPanel').isHidden());assert.equal(await page.locator('#cvDraftEditor').inputValue(),'');assert(await page.locator('#reviewCVBtn').isDisabled());
  assert(!(await page.locator('#cvReviewContent').textContent()).includes('Secret Alice'));assert.equal(await page.evaluate(()=>window.currentComparisonRows.length),0);
  account='alice';configured=true;await page.evaluate(async()=>{currentUser={id:'alice',name:'Alice'};await initializeUser();});assert.equal(await page.locator('#comparisonChoices > span').count(),4);
  await page.evaluate(()=>handleLogout());await page.waitForFunction(()=>document.getElementById('loginOverlay') && !document.getElementById('loginOverlay').classList.contains('hidden'));
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('ai_job_search_compare:alice')),null);
  assert.equal(await page.evaluate(()=>window.pwned),undefined);assert.deepEqual(errors,[]);
  console.log('AI workflow browser tests passed: explicit paid actions, comparison limit/restoration, safe generated content, CV review/edit/export, filter-preserving search suggestions, career actions, and account reset.');
  await browser.close();await new Promise(resolve=>server.close(resolve));
})().catch(error=>{console.error(error);process.exit(1);});

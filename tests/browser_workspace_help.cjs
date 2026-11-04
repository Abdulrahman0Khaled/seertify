// Contextual help and shortened journeys. All APIs are disposable fixtures; no paid calls.
const {chromium}=require('@playwright/test');
const assert=require('node:assert/strict');
const http=require('node:http');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
(async()=>{
 const repo=path.resolve(__dirname,'..');
 const html=spawnSync('python3',['-c',"import ast,pathlib;from jinja2 import Template;t=ast.parse(pathlib.Path('web_app.py').read_text());print(Template(next(ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='HTML_TEMPLATE' for x in n.targets))).render())"],{cwd:repo,encoding:'utf8'});
 assert.equal(html.status,0,html.stderr);
 const server=http.createServer(require('./browser_helpers.cjs').applicationHandler(html.stdout,repo));
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,headless:true,args:['--no-sandbox','--disable-webgl','--disable-gpu','--disable-dev-shm-usage','--renderer-process-limit=1']});
  for(const mobile of [false,true]){
   const context=await browser.newContext({viewport:{width:mobile?390:1360,height:900},hasTouch:mobile,isMobile:mobile});
   const page=await context.newPage(),requests=[],errors=[];
   let detailsAvailable=true;
   const job={id:'help-job',title:'Data Engineer',company:'Example',description:'Build Python data pipelines, maintain SQL databases and deploy reliable analytics. Required: Python and SQL.',skills:['python','sql'],portal:'fixture',url:'https://example.test/jobs/1'};
   page.on('pageerror',err=>errors.push(err.message));
   await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.hostname!=='127.0.0.1')return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    const body=req.postData()?JSON.parse(req.postData()):{};
    requests.push({path:url.pathname,body,method:req.method()});
    const fixtures={
     '/api/auth/me':{authenticated:true,user:{id:'help-test',name:'Help Test',email:'help@example.test',is_admin:true}},
     '/api/profile':{name:'Help Test',title:'Data Analyst',skills:['python','sql'],target_roles:['Data Engineer']},
     '/api/cv':{has_cv:false},'/api/cvs':{cvs:[]},'/api/cv/drafts':{drafts:[]},
     '/api/bookmarks':{bookmarks:[]},'/api/preferences':{personalization_enabled:false,suggested_queries:['Data Engineer']},
     '/api/ai/status':{configured:true},'/api/admin/users':{users:[]},
     '/api/tracker':{applications:[{_id:1,company:'Example',role:'Data Engineer',status:'drafted',notes:'Fixture'}],stats:{total:1,drafted:1}},
     '/api/search':{results:[job]},
     '/api/evaluate':{score:70,tech_score:80,exp_score:65,career_score:70,strengths:['Python'],gaps:['Docker']},
     '/api/career/hub':{success:true,target_role:'Data Engineer',readiness:{readiness_score:65},pathways:{}},
     '/api/market/insights':{ok:true,report:{sample:{jobs:0},skill_demand:[],certification_demand:[]}},
     '/api/salary':{results:[]},
    };
    if(url.pathname==='/api/jobs/detail')return route.fulfill({contentType:'application/json',body:JSON.stringify(detailsAvailable?{available:true,job}:{available:false,warning:'Paste full requirements to continue'})});
    return route.fulfill({contentType:'application/json',body:JSON.stringify(fixtures[url.pathname]||{success:true})});
   });
   await page.goto(`http://127.0.0.1:${server.address().port}`,{waitUntil:'networkidle'});
   await page.waitForFunction(()=>document.getElementById('headerUserName').textContent==='Help Test');
   await page.waitForFunction(()=>window.WorkspaceHelp);
   const tooltip=page.locator('#workspaceTooltip');
   assert.equal(await page.locator('#workspaceHelpToggle,.workspace-help-hint').count(),0);
   const before=requests.filter(r=>r.method!=='GET').length;
   if(!mobile){
    await page.locator('#advancedSearch').evaluate(node=>node.open=true);
    // Familiar controls have no hint. Only ambiguous settings explain themselves, after a pause.
    await page.locator('#searchPortal').hover();
    await page.waitForTimeout(1250);
    assert(await tooltip.isHidden());
    assert.equal(await page.locator('#searchPortal').getAttribute('data-help-key'),null);
    assert.equal(await page.locator('#rolesDropdownTrigger').getAttribute('aria-describedby'),'rolesHelp');
    await page.locator('#searchMinScore').hover();
    await page.waitForTimeout(400);
    assert(await tooltip.isHidden(),'Passing over a control must not immediately show a hint');
    await tooltip.waitFor({state:'visible'});
    assert((await tooltip.textContent()).includes('الحد المحدد'));
    await tooltip.hover();await page.waitForTimeout(200);assert(await tooltip.isVisible());
    await page.keyboard.press('Escape');assert(await tooltip.isHidden());
    // Moving away before the delay cancels the pending hint.
    await page.locator('#searchMinScore').hover();
    await page.waitForTimeout(300);await page.locator('#searchPortal').hover();
    await page.waitForTimeout(1100);assert(await tooltip.isHidden());
    await page.keyboard.press('Tab');await page.locator('#searchMinScore').focus();
    assert(await tooltip.isHidden());await tooltip.waitFor({state:'visible'});
    assert((await page.locator('#searchMinScore').getAttribute('aria-describedby')).includes('workspace-help-minScore'));
    // Narrow layouts remove help entirely; restoring a desktop viewport re-enables it.
    await page.setViewportSize({width:390,height:900});
    await page.waitForFunction(()=>!document.getElementById('workspaceTooltip')&&!document.querySelector('[data-help-key]'));
    await page.setViewportSize({width:1360,height:900});
    await page.waitForFunction(()=>document.getElementById('searchMinScore').dataset.helpKey==='minScore');
   }else{
    assert.equal(await tooltip.count(),0);
    assert.equal(await page.locator('[data-help-key]').count(),0);
    await page.locator('#rolesDropdownTrigger').tap();
    assert.equal(await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded'),'true');
    await page.locator('#rolesDoneBtn').tap();
    assert.equal(await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded'),'false');
    await page.locator('#locationDropdownTrigger').tap();
    assert(await page.locator('#locationDropdownPanel').isVisible());
    await page.keyboard.press('Escape');
   }
   assert.equal(requests.filter(r=>r.method!=='GET').length,before,'Help must never submit requests');
   await page.locator('#langToggle').click();
   if(!mobile){
    await page.keyboard.press('Tab');await page.locator('#searchMinScore').focus();
    await tooltip.waitFor({state:'visible'});assert((await tooltip.textContent()).includes('threshold'));
    const bounds=await tooltip.boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=1360);
   }
   await page.locator('#langToggle').click();
   // Suggested-role application starts exactly one search and preserves the user's filters.
   await page.evaluate(()=>{refinedPositions=['Data Engineer'];selectedLocations=[{value:'Riyadh',label:'الرياض'}];syncLocationUI();document.getElementById('searchRemote').value='hybrid';document.getElementById('searchIntent').closest('details').open=true;document.getElementById('searchRefinementBox').classList.remove('hidden');});
   await page.locator('#useRefinedRolesBtn').click();
   await page.waitForFunction(()=>!searchInFlight&&window.lastSearchResults?.length===1);
   assert.equal(requests.filter(r=>r.path==='/api/search').length,1);
   assert.deepEqual(requests.find(r=>r.path==='/api/search').body.locations,['Riyadh']);
   assert.equal(requests.find(r=>r.path==='/api/search').body.remote,'hybrid');
   assert.equal(await page.locator('[onclick^="evaluateFromCard("]').getAttribute('data-help-key'),null);
   // One explicit click both navigates and evaluates; reading results alone never evaluated them.
   assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,0);
   await page.locator('[onclick^="evaluateFromCard("]').click();
   await page.waitForFunction(()=>window.currentEvaluation && document.getElementById('evalScoreNumber').textContent==='70%');
   assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,1);
   assert(await page.locator('#evalResultCard').isVisible());
   await page.locator('#evalJobDesc').press('Control+Enter');
   await page.waitForFunction(()=>!evaluationInFlight);
   assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,2);
   // Missing details route the user to paste requirements, without evaluating invented content.
   await page.evaluate(()=>{switchTab('search');window.lastSearchResults=[{title:'Incomplete role',company:'Example',portal:'fixture'}];renderSearchResults(window.lastSearchResults);});
   detailsAvailable=false;
   await page.locator('[onclick^="evaluateFromCard("]').click();
   await page.waitForFunction(()=>document.getElementById('jobDetailStatus').textContent.includes('Paste full requirements'));
   assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,2);
   // Copy-and-analyze now uses the actual selected location, with one local request.
   await page.evaluate(()=>{switchTab('search');document.getElementById('marketInsightsPanel').open=true;});
   await page.locator('[onclick="useSearchMarketFilters()"]').click();
   await page.waitForFunction(()=>!marketInFlight);
   assert.equal(requests.filter(r=>r.path==='/api/market/insights').length,1);
   assert.deepEqual(requests.find(r=>r.path==='/api/market/insights').body.locations,['Riyadh']);
   assert.equal(requests.find(r=>r.path==='/api/market/insights').body.use_ai,false);
   assert(await page.locator('#marketInsightsBox').isVisible());
   // Keyboard search and dialog fields remain normal, without help intercepting input.
   await page.locator('#searchCompany').evaluate(node=>node.closest('details').open=true);
   await page.locator('#searchCompany').fill('Example');await page.locator('#searchCompany').press('Enter');
   await page.waitForFunction(()=>!searchInFlight);
   assert.equal(requests.filter(r=>r.path==='/api/search').length,2);
   await page.locator('#tab-tracker').click();
   await page.locator('#trackerTableBody select').waitFor();
   assert((await page.locator('#trackerTableBody select option:checked').textContent()).includes('لم أقدّم'));
   await page.locator('[onclick="openAddTrackerModal()"]').click();
   await page.keyboard.press('Tab');await page.locator('#addTrackCompany').focus();
   await page.locator('#addTrackCompany').fill('Example');
   assert.equal(await page.locator('#addTrackCompany').inputValue(),'Example');
   assert.equal(await page.locator('#addTrackCompany').getAttribute('data-help-key'),null);
   await page.keyboard.press('Escape');
   await page.locator('#tab-search').click();
   if(mobile){
    await page.setViewportSize({width:320,height:844});
    assert.equal(await tooltip.count(),0);assert.equal(await page.locator('[data-help-key]').count(),0);
   }else{
    // Late-rendered result scores get the same selective explanation.
    await page.evaluate(()=>{const score=document.createElement('span');score.id='dynamicHelpScore';score.className='h-fit';score.textContent='70%';document.getElementById('searchBasics').append(score);});
    await page.waitForFunction(()=>document.getElementById('dynamicHelpScore')?.dataset.helpKey==='fit');
    await page.locator('#dynamicHelpScore').scrollIntoViewIfNeeded();await page.waitForTimeout(200);
    await page.locator('#dynamicHelpScore').hover();await tooltip.waitFor({state:'visible'});
    assert((await tooltip.textContent()).includes('لا يمثل احتمال القبول'));
    await page.keyboard.press('Escape');
   }
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:`/tmp/workspace-help-${mobile?'mobile':'desktop'}.png`,fullPage:false});
   assert.equal(errors.length,0,errors.join('\n'));
   await context.close();
  }
  console.log('PASS: selective desktop help after a delay, cancellation, Arabic/English, keyboard, no mobile hints, dynamic scores; search/evaluate/tracker workflows stay direct.');
 }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exit(1);});

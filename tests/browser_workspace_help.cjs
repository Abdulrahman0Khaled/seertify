// Contextual help and shortened journeys. All APIs are disposable fixtures; no paid calls.
const {chromium}=require('@playwright/test');
const assert=require('node:assert/strict');
const http=require('node:http');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
(async()=>{
 const repo=path.resolve(__dirname,'..');
 const html=spawnSync('python3',['-c',"import ast,pathlib;t=ast.parse(pathlib.Path('web_app.py').read_text());print(next(ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='HTML_TEMPLATE' for x in n.targets)))"],{cwd:repo,encoding:'utf8'});
 assert.equal(html.status,0,html.stderr);
 const server=http.createServer(require('./browser_helpers.cjs').applicationHandler(html.stdout,repo));
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 let browser;
 try{
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,headless:true,args:['--no-sandbox']});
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
   await page.waitForFunction(()=>document.getElementById('searchPortal').dataset.helpKey);
   const tooltip=page.locator('#workspaceTooltip');
   const before=requests.filter(r=>r.method!=='GET').length;
   if(!mobile){
    await page.locator('#searchPortal').hover();
    await tooltip.waitFor({state:'visible'});
    assert((await tooltip.textContent()).includes('المصدر'));
    await tooltip.hover();await page.waitForTimeout(200);assert(await tooltip.isVisible());
    await page.keyboard.press('Escape');assert(await tooltip.isHidden());
    await page.locator('#rolesDropdownTrigger').focus();
    assert(await tooltip.isVisible());
    const described=await page.locator('#rolesDropdownTrigger').getAttribute('aria-describedby');
    assert(described.includes('rolesHelp'));assert(described.includes('workspace-help-roles'));
   }
   assert.equal(requests.filter(r=>r.method!=='GET').length,before,'Help must never submit requests');
   // All static, non-hidden fields have specific contextual descriptions.
   const uncovered=await page.locator('input:not([type=hidden]),select,textarea').evaluateAll(nodes=>nodes.filter(n=>!n.dataset.helpKey).map(n=>n.id||n.name));
   assert.deepEqual(uncovered,[],'Every form field is covered');
   // Touch/inspection mode explains both mouse and keyboard actions without executing them.
   await page.locator('#workspaceHelpToggle').click();
   await page.locator('#searchGeneralBtn').click();
   assert(await tooltip.isVisible());
   assert.equal(requests.filter(r=>r.path==='/api/search').length,0);
   assert.equal(await page.locator('#workspaceHelpToggle').getAttribute('aria-pressed'),'true');
   const bounds=await tooltip.boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=(mobile?390:1360));
   // The exit button stays available after scrolling on mobile.
   await page.locator('#searchGeneralBtn').scrollIntoViewIfNeeded();
   assert(await page.locator('#workspaceHelpToggle').isVisible());
   await page.locator('#workspaceHelpToggle').click();assert(await tooltip.isHidden());
   await page.locator('#langToggle').click();
   await page.keyboard.press('Tab');await page.locator('#searchPortal').focus();assert((await tooltip.textContent()).includes('source'));
   await page.locator('#langToggle').click();
   // Suggested-role application starts exactly one search and preserves the user's filters.
   await page.evaluate(()=>{refinedPositions=['Data Engineer'];selectedLocations=[{value:'Riyadh',label:'الرياض'}];syncLocationUI();document.getElementById('searchRemote').value='hybrid';document.getElementById('searchIntent').closest('details').open=true;document.getElementById('searchRefinementBox').classList.remove('hidden');});
   await page.locator('#useRefinedRolesBtn').click();
   await page.waitForFunction(()=>!searchInFlight&&window.lastSearchResults?.length===1);
   assert.equal(requests.filter(r=>r.path==='/api/search').length,1);
   assert.deepEqual(requests.find(r=>r.path==='/api/search').body.locations,['Riyadh']);
   assert.equal(requests.find(r=>r.path==='/api/search').body.remote,'hybrid');
   await page.waitForFunction(()=>document.querySelector('[onclick^="evaluateFromCard("]').dataset.helpKey==='evaluateDirect');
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
   // Keyboard search on a normal field is one action; dialog help stays inside its modal.
   await page.locator('#searchCompany').evaluate(node=>node.closest('details').open=true);
   await page.locator('#searchCompany').fill('Example');await page.locator('#searchCompany').press('Enter');
   await page.waitForFunction(()=>!searchInFlight);
   assert.equal(requests.filter(r=>r.path==='/api/search').length,2);
   await page.locator('#tab-tracker').click();
   await page.waitForFunction(()=>document.querySelector('#trackerTableBody select')?.dataset.helpKey);
   assert((await page.locator('#trackerTableBody select option:checked').textContent()).includes('لم أقدّم'));
   await page.locator('[onclick="openAddTrackerModal()"]').click();
   await page.keyboard.press('Tab');await page.locator('#addTrackCompany').focus();
   await page.locator('#addTrackerModal #workspaceTooltip').waitFor({state:'visible'});
   assert.equal(await tooltip.evaluate(n=>n.inert),false);
   await page.keyboard.press('Escape');
   await page.locator('#tab-search').click();
   await page.keyboard.press('Tab');await page.locator('#searchPortal').focus();
   if(mobile){await page.setViewportSize({width:320,height:844});await page.locator('#workspaceHelpToggle').focus();await page.locator('#searchPortal').focus();}
   assert(await tooltip.isVisible());
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:`/tmp/workspace-help-${mobile?'mobile':'desktop'}.png`,fullPage:false});
   assert.equal(errors.length,0,errors.join('\n'));
   await context.close();
  }
  console.log('PASS: workspace help in Arabic/English, keyboard/touch, all fields, dynamic cards, modal help, passive inspection and shortened workflows.');
 }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exit(1);});

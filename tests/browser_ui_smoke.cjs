// Run with: NODE_PATH=/path/to/playwright/node_modules node tests/browser_ui_smoke.cjs
// Optionally set PLAYWRIGHT_CHROMIUM_EXECUTABLE to an installed Chromium binary.
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const {chooseCustomRoles} = require('./browser_helpers.cjs');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const {spawnSync} = require('node:child_process');
(async () => {
 const repo = path.resolve(__dirname, '..');
 const extracted = spawnSync('python3', ['-c', "import ast,pathlib; tree=ast.parse(pathlib.Path('web_app.py').read_text()); print(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HTML_TEMPLATE' for t in n.targets)))"], {cwd:repo,encoding:'utf8'});
 assert.equal(extracted.status,0,extracted.stderr);
 const server = http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout,repo));
 await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
 const baseUrl = `http://127.0.0.1:${server.address().port}/`;
 const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
 const browser = await chromium.launch({...(executablePath ? {executablePath} : {}),headless:true,args:['--no-sandbox']});
 const width=Number(process.env.BROWSER_WIDTH || 1360), realStyles=process.env.BROWSER_REAL_STYLES==='1';
 const context = await browser.newContext({viewport:{width,height:980},...(width<641?{isMobile:true,hasTouch:true}: {})});
 const page = await context.newPage(); const errors=[]; page.on('pageerror',e => errors.push(e.message));
 const requests=[]; let bookmarks=[]; let authMeMode='ok'; let refreshes=0; let activity401=0; let evaluationBlocked=false;
 const jobs=[{id:'1',bookmark_id:'job-one',title:'AI Engineer <img src=x onerror=alert(1)>',company:"O'Reilly",location:'Remote',portal:'freehire',url:'https://jobs.example.org/1',description:'Python engineer. 3 years experience.',skills:['Python','LLM'],fit_score:80}, {id:'2',bookmark_id:'job-two',title:'Data Engineer',company:'Safe Co',portal:'freehire',location:'Riyadh',url:'javascript:alert(1)',description:''}];
 const fulfill=(route,data,status=200) => route.fulfill({status,contentType:'application/json',body:JSON.stringify(data)});
 await context.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url());
  if (realStyles && ['cdn.tailwindcss.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname)) return route.continue();
    if (url.hostname==='cdn.tailwindcss.com') return route.fulfill({contentType:'text/javascript',body:"window.tailwind={}; const sheet=document.createElement('style'); sheet.textContent='.hidden{display:none!important}.fixed{position:fixed}.inset-0{inset:0}button,a{display:inline-block;padding:8px}textarea{display:block}'; document.head.appendChild(sheet);"});
  if (url.hostname!=='127.0.0.1') return route.fulfill({contentType:'text/html',body:'<html>External job</html>'});
  if(!url.pathname.startsWith('/api/')) return route.continue();
  const body=req.postData() ? JSON.parse(req.postData()) : {}; requests.push({path:url.pathname,method:req.method(),body,headers:req.headers()});
  if(url.pathname==='/api/auth/me') return fulfill(route,authMeMode==='outage'?{code:'AUTH_UNAVAILABLE',error:'Temporarily unavailable'}:{authenticated:true,user:{id:'alice',name:'Alice',email:'alice@example.org'}},authMeMode==='outage'?503:200);
  if(url.pathname==='/api/auth/refresh'){refreshes++;await new Promise(r=>setTimeout(r,50));return fulfill(route,{success:true,user:{id:'alice',name:'Alice'}});}
  if(url.pathname==='/api/profile')return fulfill(route,{name:'Alice',title:'AI Engineer',skills:['python'],experience_years:3});
  if(url.pathname==='/api/cv')return fulfill(route,{has_cv:false});
  if(url.pathname==='/api/tracker')return fulfill(route,req.method()==='POST'?{success:true}:{applications:[],stats:{}});
  if(url.pathname==='/api/preferences')return fulfill(route,{personalization_enabled:true,history_count:bookmarks.length,suggested_queries:['AI Engineer','Data Engineer']});
  if(url.pathname==='/api/ai/status')return fulfill(route,{configured:false});
  if(url.pathname==='/api/bookmarks'){
   if(req.method()==='POST'){bookmarks.push({...body,id:body.bookmark_id,job_id:body.id});return fulfill(route,{bookmark:bookmarks.at(-1)});}return fulfill(route,{bookmarks});
  }
  if(url.pathname.startsWith('/api/bookmarks/')){bookmarks=bookmarks.filter(j=>j.id!==url.pathname.split('/').at(-1));return fulfill(route,{success:true});}
  if(url.pathname==='/api/activity'){if(activity401>0){activity401--;return fulfill(route,{error:'Expired'},401);}return fulfill(route,{success:true});}
  if(url.pathname==='/api/jobs/detail'){await new Promise(resolve=>setTimeout(resolve,180));return fulfill(route,{available:true,job:{...body.job,description:'Full source requirements: SQL and Python <script>alert(1)</script>'}});}
  if(url.pathname==='/api/search')return fulfill(route,{results:jobs.map(j=>({...j})),meta:{queries_used:body.queries.length?body.queries:['AI Engineer','Data Engineer'],personalized:body.personalized,warnings:[{query:'x',code:'PARTIAL',message:'One source unavailable'}]}});
  if(url.pathname==='/api/evaluate')return fulfill(route,evaluationBlocked ? {score:null,tech_score:null,exp_score:null,career_score:null,fit_band:'Blocked',language_gate:'FAIL',gate_notes:['Required language missing'],strengths:[],gaps:['Required language missing'],ai:{used:false}} : {score:80,tech_score:80,exp_score:70,career_score:85,fit_band:'Strong Fit',fit_band_ar:'توافق قوي',badge_color:'emerald',strengths:['Python'],gaps:['SQL'],matched_skills:['python'],ai:{used:false,code:'NOT_CONFIGURED'}});
  if(url.pathname==='/api/career-insights')return fulfill(route,{ok:true,data:{summary:'Improve skills using real projects.',strengths:['Python'],skill_gaps:['SQL'],next_steps:['Build a small pipeline'],suggested_positions:['AI Engineer'],cautions:['Validate your preferences']},ai:{used:false}});
  if(url.pathname==='/api/generate-cover-letter')return fulfill(route,{cover_letter:'Honest draft <script>alert(1)</script>',ai:{used:false}});
  if(url.pathname==='/api/interview')return fulfill(route,{ok:true,data:{questions:[{question:'Why this role?',answer_outline:'Use true examples.',evidence:['Python project']}],candidate_questions:['How does the team work?'],preparation_plan:['Prepare STAR examples'],gaps:['SQL'],cautions:['Review facts']},ai:{used:false}});
  return fulfill(route,{success:true});
 });
 await page.goto(baseUrl,{waitUntil:'networkidle'});
 await page.waitForFunction(()=>Array.isArray(window.lastSearchResults));
 assert(await page.locator('#loginOverlay').isHidden());assert.equal(requests.filter(r=>r.path==='/api/search').length,0);assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,0);
 await chooseCustomRoles(page,'AI Engineer, Data Engineer\nAI Engineer،Python Developer');
 assert.equal(await page.locator('#rolePreview > span').count(),3);
 await page.locator('#searchGeneralBtn').click();await page.waitForFunction(()=>window.lastSearchResults?.length===2);
 assert.deepEqual(requests.filter(r=>r.path==='/api/search').at(-1).body.queries,['AI Engineer','Data Engineer','Python Developer']);
 assert.equal(await page.locator('#searchResultsGrid img').count(),0);
 assert.equal(await page.locator('#searchResultsGrid a[href^="javascript:"]').count(),0);
 assert((await page.locator('#resultsCountText').textContent()).includes('One source unavailable'));
 await page.locator('#searchResultsGrid article').first().locator('.h-save[aria-pressed]').click();await page.waitForFunction(()=>document.getElementById('bookmarksBadge').textContent==='1');
 await page.locator('#tab-bookmarks').click();await page.waitForFunction(()=>document.querySelectorAll('#bookmarksGrid article').length===1);
 await page.locator('#tab-search').click();assert.equal(await page.locator('#searchResultsGrid article').count(),2);
 const popupPromise=page.waitForEvent('popup');await page.locator('#searchResultsGrid article').first().locator('a').last().click();const popup=await popupPromise;await popup.waitForLoadState();assert.equal(page.url(),baseUrl);assert.equal(await page.locator('#searchResultsGrid article').count(),2);await popup.close();
 await page.evaluate(()=>trackFromSearch(0));assert.equal(requests.filter(r=>r.path==='/api/tracker'&&r.method==='POST').at(-1).body.status,'drafted');
 await page.evaluate(()=>{viewJobDetail(1);populateEvaluator(window.lastSearchResults[1]);});
 await page.locator('#evalJobDesc').fill('My own pasted requirements');
 await page.waitForFunction(()=>window.lastSearchResults[1].description.startsWith('Full source requirements'));
 assert.equal(requests.filter(r=>r.path==='/api/jobs/detail').length,1);
 assert.equal(await page.locator('#evalJobDesc').inputValue(),'My own pasted requirements');
 assert.equal(await page.locator('#modalBody script').count(),0);await page.evaluate(()=>closeModal());
 await page.evaluate(()=>sendToEvaluator(0));assert.equal(requests.filter(r=>r.path==='/api/evaluate').length,0);
 await page.locator('#evalBtn').click();await page.waitForFunction(()=>!!window.currentEvaluation);assert.equal(requests.filter(r=>r.path==='/api/evaluate').at(-1).body.semantic,true);
 await page.locator('#coverLetterBtn').click();await page.waitForFunction(()=>document.getElementById('coverLetterText').value.length>0);assert.equal(await page.locator('#coverLetterBox script').count(),0);
 await page.locator('#interviewBtn').click();await page.waitForFunction(()=>document.querySelector('#interviewContent details'));assert((await page.locator('#interviewContent').textContent()).includes('Why this role?'));
 evaluationBlocked=true;await page.locator('#evalBtn').click();await page.waitForFunction(()=>window.currentEvaluation?.gatesFailed);assert(await page.locator('#coverLetterBtn').isDisabled());assert.equal(await page.locator('#evalScoreNumber').textContent(),'—');evaluationBlocked=false;
 await page.locator('#tab-profile').click();await page.waitForFunction(()=>document.getElementById('profName').value==='Alice');
 await page.locator('#profTargetRoles').fill('AI Engineer, Data Engineer');await page.locator('#profDesiredLocations').fill('Riyadh\nRemote');await page.locator('#profLanguages').fill('Arabic: native\nEnglish: professional');
 await page.locator('#profileForm button[type="submit"]').click();await page.waitForTimeout(80);
 const savedProfile=requests.filter(r=>r.path==='/api/profile'&&r.method==='POST').at(-1).body;assert.deepEqual(savedProfile.target_roles,['AI Engineer','Data Engineer']);assert.deepEqual(savedProfile.languages,['Arabic: native','English: professional']);assert.deepEqual(savedProfile.desired_locations,['Riyadh','Remote']);
 assert.equal(requests.filter(r=>r.path==='/api/career-insights').length,0);await page.locator('#careerInsightsBtn').click();await page.waitForFunction(()=>document.getElementById('careerInsightsContent').textContent.includes('Build a small pipeline'));
 await page.locator('#tab-search').click();await page.reload({waitUntil:'networkidle'});await page.waitForFunction(()=>document.querySelectorAll('#searchResultsGrid article').length===2);assert.equal(await page.locator('#searchResultsGrid article').count(),2);assert.equal(requests.filter(r=>r.path==='/api/search').length,1);
 await page.locator('#discoverForMeBtn').click();await page.waitForFunction(()=>window.lastSearchMeta?.personalized===true);assert.equal(requests.filter(r=>r.path==='/api/search').at(-1).body.personalized,true);assert.deepEqual(requests.filter(r=>r.path==='/api/search').at(-1).body.queries,[]);
 await page.locator('#langToggle').click();assert.equal(await page.locator('#discoverForMeBtn').textContent(),'Find jobs for me');
 activity401=2;await page.evaluate(()=>Promise.all([apiFetch('/api/activity',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({type:'view'})}),apiFetch('/api/activity',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({type:'view'})})]));assert.equal(refreshes,1);
 authMeMode='outage';await page.evaluate(()=>keepSessionAlive());assert(await page.locator('#loginOverlay').isHidden());assert((await page.locator('#sessionStatus').textContent()).includes('temporarily unavailable'));
 assert(requests.every(r=>!r.headers.authorization));assert.equal(errors.length,0,errors.join('\n'));
 console.log('Browser smoke passed: multi-role, malicious content, safe new tabs, bookmarks, draft tracker, explicit AI actions, restoration, personalized discovery, English, single-flight refresh, outage preservation.');
 await browser.close(); await new Promise(resolve=>server.close(resolve));
})().catch(error=>{console.error(error);process.exit(1);});

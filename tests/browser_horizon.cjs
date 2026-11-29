// Visual/integration checks against the disposable Flask fixture; no real account data or paid AI.
const {chromium}=require('@playwright/test');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const path=require('node:path');
const fs=require('node:fs');
(async()=>{
 const repo=path.resolve(__dirname,'..');
 const server=spawn(process.env.RESUME_BROWSER_PYTHON || 'python3',['tests/fixtures/mobile_ui_server.py'],{cwd:repo,stdio:['ignore','pipe','pipe']});
 let log='',browser;server.stderr.on('data',data=>log+=data);
 try{
  const fixture=await new Promise((resolve,reject)=>{const lines=readline.createInterface({input:server.stdout});lines.once('line',line=>resolve(JSON.parse(line)));server.once('exit',code=>reject(new Error(`fixture ${code}: ${log}`)));});
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||'/usr/local/bin/chromium',headless:true,args:['--no-sandbox']});
  const context=await browser.newContext({viewport:{width:1440,height:1050},reducedMotion:'reduce'}),page=await context.newPage();
  const errors=[],requests=[];page.on('pageerror',error=>errors.push(error.message));page.on('request',r=>requests.push({url:r.url(),method:r.method()}));
  const samples=JSON.parse(fs.readFileSync(path.join(repo,'static/redesign/jobs.json'),'utf8')).map((job,index)=>({...job,portal:['tanqeeb','bayt','jadarat','linkedin'][index],location:job.city,fit_score:job.score,matched_skills:job.skills.slice(0,2),url:'https://example.org/jobs/'+job.id,company_applications:index===0?3:0}));
  await context.route('**/api/search',route=>route.fulfill({contentType:'application/json',body:JSON.stringify({results:samples,meta:{}})}));
  await context.route('**/api/admin/users',route=>route.fulfill({contentType:'application/json',body:JSON.stringify({users:[]})}));
  await page.goto(fixture.url,{waitUntil:'networkidle'});
  await page.waitForFunction(()=>document.getElementById('headerUserName').textContent);
  await page.evaluate(samples=>{currentUser.is_admin=true;document.getElementById('tab-admin').classList.remove('hidden');document.getElementById('tab-admin').classList.add('flex');renderSearchResults(samples);},samples);
  await page.locator('.job-card').first().scrollIntoViewIfNeeded();
  await page.waitForFunction(()=>document.querySelector('.h-cloud')?.dataset.state==='ready',{timeout:30000});
  assert.equal(await page.locator('.job-card .h-tailor').count(),4);assert.equal(await page.locator('.job-card .h-apply').count(),4);assert.equal(await page.locator('.h-cloud').count(),4);
  assert.equal(await page.locator('.h-cloud').first().evaluate(el=>getComputedStyle(el).backgroundColor),'rgba(0, 0, 0, 0)');
  assert.equal(await page.locator('.h-cloud').first().evaluate(el=>getComputedStyle(el).borderTopWidth),'0px');
  assert.equal(await page.locator('.h-cloud-stage').first().evaluate(el=>getComputedStyle(el).animationName),'none');
  await page.locator('.h-save').first().click();await page.waitForFunction(()=>document.getElementById('bookmarksBadge').textContent==='1');assert.equal(await page.locator('#horizonSavedCount').textContent(),'1');
  const cloudBefore=await page.locator('.h-cloud-light').first().getAttribute('src');
  await page.locator('#tab-bookmarks').click();await page.waitForFunction(()=>document.querySelector('#bookmarksGrid .h-cloud')?.dataset.state==='ready');assert.equal(await page.locator('#bookmarksGrid .h-cloud-light').getAttribute('src'),cloudBefore);
  await page.locator('#tab-search').click();
  await page.locator('#toast').waitFor({state:'hidden'});
  await page.evaluate(()=>window.scrollTo(0,0));await page.evaluate(()=>document.fonts.ready);
  await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/search-light.png'),fullPage:false});
  await page.locator('.job-card').first().screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/job-card.png')});
  await page.evaluate(()=>{toggleDarkMode();window.scrollTo(0,0);});await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/search-dark.png')});
  await page.evaluate(()=>toggleDarkMode());
  for(const tab of ['evaluator','bookmarks','tracker','salary','profile','admin']){
   await page.evaluate(tab=>{switchTab(tab,false);window.scrollTo(0,0);},tab);await page.waitForTimeout(150);
   assert(await page.locator('#content-'+tab).isVisible());
   await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,`docs/horizon-rollout/${tab}.png`)});
  }
  for(const width of [320,390,768,1024,1440,1920]){
   await page.setViewportSize({width,height:1000});
   for(const language of ['ar','en']){
    await page.evaluate(language=>{isArabic=language==='ar';applyLanguage();},language);
    for(const tab of ['search','evaluator','bookmarks','tracker','salary','profile','admin']){
     await page.evaluate(tab=>switchTab(tab,false),tab);
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`${tab} overflow: ${width}/${language}`);
    }
   }
   if(width===390){await page.evaluate(()=>{isArabic=true;applyLanguage();switchTab('search',false);renderSearchResults(window.lastSearchResults,window.lastSearchMeta||{});window.scrollTo(0,0);});await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/mobile-search.png')});await page.locator('.job-card').first().screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/mobile-job-card.png')});}
  }
  await page.setViewportSize({width:1440,height:1000});await page.evaluate(()=>{isArabic=true;applyLanguage();showLoginOverlay();});await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/horizon-rollout/login.png')});
  // Actual optional rendering must never invoke paid AI endpoints.
  assert(!requests.some(r=>/\/api\/(evaluate|generate-cover-letter|cv\/drafts|career-insights)/.test(r.url)&&r.method==='POST'));
  assert(!requests.some(r=>!r.url.startsWith(fixture.url)),'All UI assets are served locally');
  assert.deepEqual(errors,[]);
  console.log('Horizon rollout passed: real authenticated cloud API + bookmark persistence; deterministic transparent marks; direct apply/tailor actions; seven tabs at six widths in Arabic/English; both themes; local fonts/assets; no paid AI calls.');
 }finally{if(browser)await browser.close();server.kill('SIGTERM');}
})().catch(error=>{console.error(error);process.exit(1)});

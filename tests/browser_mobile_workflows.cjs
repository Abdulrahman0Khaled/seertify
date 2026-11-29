// NODE_PATH=/path/to/playwright/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome node tests/browser_mobile_workflows.cjs
// Real Flask CV/profile/tracker/bookmark APIs; authentication and AI enrichment use a disposable fixture.
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');
const fs = require('node:fs/promises');
(async () => {
 const server=spawn(process.env.RESUME_BROWSER_PYTHON || 'python3',['tests/fixtures/mobile_ui_server.py'],{cwd:path.resolve(__dirname,'..'),stdio:['ignore','pipe','pipe']});
 let log=''; server.stderr.on('data',data=>log+=data);
 let browser;
 try {
  const fixture=await new Promise((resolve,reject)=>{const lines=readline.createInterface({input:server.stdout});lines.once('line',line=>{try{resolve(JSON.parse(line));}catch(e){reject(e);}});server.once('exit',code=>reject(new Error(`Fixture exited ${code}: ${log}`)));});
  browser=await chromium.launch({...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),headless:true,args:['--no-sandbox']});
  for (const width of (process.env.AXE_SOURCE ? [390] : [320,390])) {
   const context=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true,acceptDownloads:true});
   const page=await context.newPage(),errors=[]; page.on('pageerror',e=>errors.push(e.message));
   const uploads=[];page.on('request',r=>{if(new URL(r.url()).pathname==='/api/cv'&&r.method()==='POST') uploads.push(r);});
   await page.goto(fixture.url,{waitUntil:'networkidle'});
   await page.locator('#tab-profile').tap(); await page.waitForFunction(()=>document.getElementById('profName').value);
   await page.locator('#cvUploadBtn').tap();assert.equal(await page.locator('#cvUploadFeedback').getAttribute('data-state'),'error');assert.equal(uploads.length,0);
   const input=page.locator('#cvFileInput');
   // Tapping the native input must invoke the OS file chooser, including on narrow touch layouts.
   const chooser=page.waitForEvent('filechooser'); await input.tap(); await (await chooser).setFiles({name:'bad.exe',mimeType:'application/octet-stream',buffer:Buffer.from('invalid')});
   await page.locator('#cvUploadBtn').tap(); assert.equal(uploads.length,0); assert.equal(await page.locator('#cvUploadFeedback').getAttribute('data-state'),'error');
   for(const [name,buffer] of [['empty.txt',Buffer.alloc(0)],['huge.txt',Buffer.alloc(5*1024*1024+1)]]) {
    await input.setInputFiles({name,mimeType:'text/plain',buffer}); await page.locator('#cvUploadBtn').tap();assert.equal(uploads.length,0);
   }
   // The backend must reject a falsely named PDF and leave the control ready for retry.
   await input.setInputFiles({name:'broken.pdf',mimeType:'application/pdf',buffer:Buffer.from('not a PDF')});
   await page.locator('#cvUploadBtn').tap();await page.waitForFunction(()=>document.getElementById('cvUploadFeedback').dataset.state==='error');assert(await page.locator('#cvUploadBtn').isEnabled());
   for (const extension of ['txt','docx','pdf']) {
    await page.locator('#cvUploadName').fill(`Mobile ${width} ${extension}`);
    await page.locator('#cvUploadRoles').fill('Software Engineer, Backend Engineer');
    await input.setInputFiles(path.join(fixture.fixtures,`resume.${extension}`));
    const upload=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/cv'&&r.request().method()==='POST');
    await page.locator('#cvUploadBtn').tap();const response=await upload; assert.equal(response.status(),200,await response.text());
    await page.waitForFunction(()=>document.getElementById('cvUploadFeedback').dataset.state==='success');
    assert(await page.locator('#cvUploadBtn').isEnabled());assert(await input.isEnabled());
    assert((await page.locator('#profileCVSelect option:checked').textContent()).includes(`Mobile ${width} ${extension}`));
    const download=page.waitForEvent('download');await page.locator('#downloadOriginalCVBtn').tap();const file=await download; assert.equal(file.suggestedFilename(),`resume.${extension}`);
    assert.deepEqual(await fs.readFile(await file.path()),await fs.readFile(path.join(fixture.fixtures,`resume.${extension}`)));
   }
   await page.locator('#renameCVBtn').tap();assert(await page.locator('#renameCVModal').isVisible());await page.locator('#renameCVName').fill(`My mobile CV ${width}`);
   await page.locator('#renameCVRoles').fill('One, Two, Three, Four, Five');await page.locator('#saveCVDetailsBtn').tap();assert((await page.locator('#renameCVError').textContent()).length>0);
   await page.locator('#renameCVRoles').fill('Software Engineer');await page.locator('#saveCVDetailsBtn').tap();await page.waitForFunction(()=>document.getElementById('renameCVModal').classList.contains('hidden'));
   await page.waitForFunction(name=>document.querySelector('#profileCVSelect option:checked').textContent.includes(name),`My mobile CV ${width}`);
   await page.locator('#renameCVBtn').tap();await page.locator('#renameCVModal button[type="button"]').tap();assert(await page.locator('#renameCVModal').isHidden());
   const options=await page.locator('#profileCVSelect option').evaluateAll(nodes=>nodes.map(n=>n.value));
   await page.locator('#profileCVSelect').selectOption(options[0]);await page.waitForFunction(()=>!cvContextChanging);assert.equal(await page.locator('#profileCVSelect').inputValue(),options[0]);
   await page.locator('#assessCVBtn').tap();await page.waitForFunction(()=>!document.getElementById('cvAssessmentBox').classList.contains('hidden'));assert((await page.locator('#cvAssessmentContent').textContent()).length>20);
   await page.locator('#profName').fill('Jane Mobile');const profileSaved=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/profile'&&r.request().method()==='POST');await page.locator('#profileForm button[type="submit"]').tap();assert.equal((await profileSaved).status(),200);
   await page.locator('.cv-upload-controls').locator('..').screenshot({path:`/tmp/mobile-upload-${width}.png`});
   await page.screenshot({path:`/tmp/mobile-profile-${width}.png`,fullPage:true});
   // Preserve the selected CV when adding an inactive variant.
   await page.locator('#cvActivateUpload').uncheck();await input.setInputFiles(path.join(fixture.fixtures,'resume.txt'));await page.locator('#cvUploadBtn').tap();await page.waitForFunction(()=>document.getElementById('cvUploadFeedback').dataset.state==='success');assert.equal(await page.locator('#profileCVSelect').inputValue(),options[0]);
   await page.locator('#cvUploadSuccessActions button').tap();assert(await page.locator('#content-search').isVisible());
   // Real tracker create/update/filter/delete through touch controls and mobile cards.
   await page.locator('#tab-tracker').tap();await page.locator('button[onclick="openAddTrackerModal()"]').tap();
   await page.locator('#addTrackCompany').fill('Mobile Example');await page.locator('#addTrackRole').fill('Software Engineer');await page.locator('#addTrackNotes').fill('A detailed note that remains readable on a small phone screen.');
   await page.locator('#addTrackerModal button[type="submit"]').tap();await page.waitForFunction(()=>document.querySelector('#trackerTableBody select'));
   await page.locator('#trackerTableBody select').selectOption('interview');await page.waitForFunction(()=>document.getElementById('statInterview').textContent==='1');
   await page.locator('#trackerSearchInput').fill('no-match');assert.equal(await page.locator('#trackerTableBody select').count(),0);await page.locator('#trackerSearchInput').fill('Mobile');
   await page.locator('#trackerStatusFilter').selectOption('offer');assert.equal(await page.locator('#trackerTableBody select').count(),0);await page.locator('#trackerStatusFilter').selectOption('interview');assert.equal(await page.locator('#trackerTableBody select').count(),1);
   await page.screenshot({path:`/tmp/mobile-tracker-${width}.png`,fullPage:true});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   page.once('dialog',d=>d.accept());await page.locator('#trackerTableBody button').tap();await page.waitForFunction(()=>document.getElementById('statTotal').textContent==='0');
   await page.locator('#tab-profile').tap();page.once('dialog',d=>d.accept());await page.locator('button[onclick="deleteUserCV()"]').tap();await page.waitForFunction(id=>document.querySelector('#profileCVSelect').value!==id,options[0]);
   await page.locator('#langToggle').tap();await page.locator('#cvUploadBtn').tap();assert((await page.locator('#cvUploadFeedback').textContent()).includes('Choose'));
   await page.locator('button[onclick="toggleDarkMode()"]').tap();assert(await page.locator('html').evaluate(e=>e.classList.contains('dark')));
   if (process.env.AXE_SOURCE) {
    await page.addScriptTag({path:process.env.AXE_SOURCE});
    const violations=[];
    await page.request.post(fixture.url+'/api/tracker',{data:{company:'Audit Example',role:'Software Engineer',status:'interview'}});
    await page.evaluate(()=>renderSearchResults([{id:'audit-job',title:'Software Engineer',company:'Example',url:'https://example.test/job',location:'Remote',description:'Python software role for accessibility checks.',skills:['Python'],portal:'fixture',fit_score:75}]));
    for (const dark of [false,true]) {
     await page.evaluate(value=>document.documentElement.classList.toggle('dark',value),dark);
    for (const language of ['ar','en']) {
     await page.evaluate(lang=>{isArabic=lang==='ar';applyLanguage();},language);
     for(const tab of ['search','profile','tracker','evaluator','salary','bookmarks']) {
      await page.locator(`#tab-${tab}`).tap();
      await page.waitForTimeout(250);
      const report=await page.evaluate(()=>axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}}));
      for(const v of report.violations)violations.push({dark,language,tab,id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))});
     }
    }
    }
    await fs.writeFile('/tmp/mobile-accessibility-audit.json',JSON.stringify(violations,null,2));
    assert.deepEqual(violations,[], 'WCAG audit: /tmp/mobile-accessibility-audit.json');
   }
   assert.deepEqual(errors,[]);await context.close();console.log(`Touch workflows ${width}px passed: native file chooser; invalid/empty/oversize/rejected files; real TXT/DOCX/PDF upload and byte-identical downloads; rename, switch, assessment, inactive upload, profile save; tracker create/status/filter/delete; CV deletion; language and theme.`);
  }
 } finally {if(browser)await browser.close();server.kill('SIGTERM');}
})().catch(e=>{console.error(e);process.exitCode=1;});

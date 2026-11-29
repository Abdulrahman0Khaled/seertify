// NODE_PATH=/path/to/playwright/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome node tests/browser_multiselect.cjs
const {chromium,expect}=require('@playwright/test');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const path=require('node:path');
(async()=>{
 const server=spawn(process.env.RESUME_BROWSER_PYTHON || 'python3',['tests/fixtures/mobile_ui_server.py'],{cwd:path.resolve(__dirname,'..'),stdio:['ignore','pipe','pipe']});
 let log='',browser;server.stderr.on('data',data=>log+=data);
 try{
  const fixture=await new Promise((resolve,reject)=>{readline.createInterface({input:server.stdout}).once('line',line=>resolve(JSON.parse(line)));server.once('exit',code=>reject(new Error(`Fixture exited ${code}: ${log}`)));});
  browser=await chromium.launch({...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),headless:true,args:['--no-sandbox']});
  for(const width of (process.env.BROWSER_WIDTH ? [Number(process.env.BROWSER_WIDTH)] : [320,390,768,1360])){
   const context=await browser.newContext({viewport:{width,height:900},hasTouch:true,isMobile:width<641});
   const page=await context.newPage(),errors=[],searches=[];page.on('pageerror',error=>errors.push(error.message));
   await page.route('**/api/search',route=>{searches.push(JSON.parse(route.request().postData()));return route.fulfill({contentType:'application/json',body:JSON.stringify({results:[],meta:{}})});});
   await page.goto(fixture.url,{waitUntil:'networkidle'});await page.waitForFunction(()=>Array.isArray(window.lastSearchResults));
   assert.equal(await page.locator('#searchPortal').inputValue(),'all');
   for(const language of ['ar','en']){
    if((await page.locator('html').getAttribute('lang'))!==language)await page.locator('#langToggle').tap();
    if(await page.locator('#clearRolesBtn').isVisible())await page.locator('#clearRolesBtn').tap();
    if(await page.locator('#clearLocationsBtn').isVisible())await page.locator('#clearLocationsBtn').tap();
    const before=searches.length;
    await page.locator('#rolesDropdownTrigger').tap();assert.equal(await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded'),'true');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'roleSearchInput');
    const panel=page.locator('#rolesDropdownPanel');assert(await panel.evaluate(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight;}));
    const aiRole = page.locator('.role-checkbox[data-role="AI Engineer"]');
    const aiLabel = page.locator('label').filter({has:aiRole});
    await aiLabel.locator('span').first().tap();assert(await aiRole.isChecked());
    await aiLabel.locator('span').first().tap();assert(!(await aiRole.isChecked()));
    // The entire row, including the padding away from the checkbox, selects once.
    const rowBounds = await aiLabel.boundingBox();
    await aiLabel.tap({position:{x:rowBounds.width / 2,y:rowBounds.height / 2}});assert(await aiRole.isChecked());
    await aiRole.uncheck();assert(!(await aiRole.isChecked()));
    await aiRole.focus();await page.keyboard.press('Space');assert(await aiRole.isChecked());
    await page.locator('.role-checkbox[data-role="Data Engineer"]').check();
    await page.locator('#roleSearchInput').fill(language==='ar'?'مهندس برمجيات':'Software Engineer');
    assert.equal(await page.locator('#roleOptionsList .role-checkbox').count(),1);
    await page.locator('#roleSearchInput').fill('Quantum Gardener، مدير برامج');await page.locator('#addCustomRoleBtn').tap();
    assert.equal(await page.locator('#rolePreview > span').count(),4);
    assert(await page.locator('.role-checkbox[data-role="Software Engineer"]').isDisabled());
    await page.locator('label').filter({has:page.locator('.role-checkbox[data-role="Software Engineer"]')}).locator('span').first().tap({force:true});
    assert(!(await page.locator('.role-checkbox[data-role="Software Engineer"]').isChecked()));
    assert.equal(await page.locator('#rolePreview > span').count(),4);
    await page.locator('#roleSearchInput').fill('Fifth Role');await page.locator('#addCustomRoleBtn').tap();assert((await page.locator('#rolesSelectionError').textContent()).length>0);assert.equal(await page.locator('#rolePreview > span').count(),4);
    await page.locator('#rolesDoneBtn').tap();await page.locator('#rolePreview > span').first().locator('button').tap();assert.equal(await page.locator('#rolePreview > span').count(),3);
    await page.locator('#rolesDropdownTrigger').tap();assert(await page.locator('.role-checkbox[data-role="AI Engineer"]').isEnabled());assert(!(await page.locator('.role-checkbox[data-role="AI Engineer"]').isChecked()));
    await page.locator('#roleSearchInput').fill('<img src=x onerror=alert(1)>');await page.locator('#roleSearchInput').press('Enter');assert.equal(await page.locator('#rolePreview img,#roleOptionsList img').count(),0);
    await page.locator('#rolesDoneBtn').tap();await page.locator('#rolePreview > span').last().locator('button').tap();
    await page.locator('#rolesDropdownTrigger').tap();await page.locator('.role-checkbox[data-role="Software Engineer"]').check();
    await page.locator('#roleSearchInput').press('Escape');assert.equal(await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded'),'false');assert.equal(await page.evaluate(()=>document.activeElement.id),'rolesDropdownTrigger');
    await page.locator('#rolesDropdownTrigger').tap();await page.locator('#locationDropdownTrigger').tap();assert(await panel.isHidden());
    // All location labels point to their own checkbox, including nested labels.
    assert(await page.locator('#locationOptionsList label').evaluateAll(labels=>labels.every(label=>label.control===label.querySelector('input'))));
    for(const value of ['Remote','Saudi Arabia','Riyadh']){
     await page.locator('#locationSearchInput').fill(value);
     const checkbox=page.locator(`.location-checkbox[value="${value}"]`),label=page.locator('label').filter({has:checkbox});
     await page.evaluate(()=>{window.locationChanges=0;document.getElementById('locationOptionsList').onchange=()=>window.locationChanges++;});
     await label.locator('span').first().click();assert(await checkbox.isChecked());
     assert.equal(await page.locator('#locationDropdownTrigger').getAttribute('aria-expanded'),'true');
     await label.locator('span').first().tap();assert(!(await checkbox.isChecked()));
     assert.equal(await page.evaluate(()=>window.locationChanges),2,'Text selection toggles exactly once per click');
     const bounds=await label.boundingBox();
     await label.tap({position:{x:bounds.width / 2,y:bounds.height / 2}});assert(await checkbox.isChecked());
     await page.evaluate(()=>{window.choiceEvents=[];if(!window.choiceTrace){window.choiceTrace=true;for(const name of ['keydown','keyup','click','change','focusin','focusout'])document.addEventListener(name,event=>window.choiceEvents.push({type:event.type,target:event.target.outerHTML?.slice(0,220),active:document.activeElement?.outerHTML?.slice(0,100),checked:event.target.checked,key:event.key,prevented:event.defaultPrevented}),true);}});
     await checkbox.press('Space');try{await expect(checkbox).not.toBeChecked();}catch(error){console.log(JSON.stringify({width,language,value,events:await page.evaluate(()=>window.choiceEvents)}));throw error;}
    }
    await page.locator('#locationSearchInput').fill('');
    await page.locator('.location-checkbox[value="Riyadh"]').check();await page.locator('.location-checkbox[value="Jeddah"]').check();
    await page.locator('#locationSearchInput').fill('Tokyo');await page.locator('#locationSearchInput').press('Enter');assert.equal(await page.locator('#selectedLocationsPills > span').count(),3);
    await page.locator('#locationSearchInput').fill('tokyo');await page.locator('#locationSearchInput').press('Enter');assert.equal(await page.locator('#selectedLocationsPills > span').count(),3);
    assert(await page.locator('#locationDropdownPanel').evaluate(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight;}));
    await page.screenshot({path:`/tmp/multiselect-${width}-${language}-locations.png`});
    await page.locator('#locationDropdownPanel button[onclick="closeLocationDropdown(true)"]').tap();
    await page.locator('#advancedSearch > summary').click();
    for(const value of ['general','tailored']){
     const radio=page.locator(`[name="searchModeOption"][value="${value}"]`),label=page.locator('label').filter({has:radio});
     assert(await label.evaluate(element=>element.control===element.querySelector('input')));
     await label.locator('span').click();assert(await radio.isChecked());
     await label.locator('span').tap();assert(await radio.isChecked(),'Repeated radio text taps keep the mode selected');
    }
    const locationPref=page.locator('#matchLocationPref'),prefLabel=page.locator('label').filter({has:locationPref});
    await locationPref.check();
    await prefLabel.locator('span').click();assert(!(await locationPref.isChecked()));
    await prefLabel.locator('span').tap();assert(await locationPref.isChecked());
    await locationPref.uncheck();await locationPref.focus();await page.keyboard.press('Space');assert(await locationPref.isChecked());
    await page.locator('#advancedSearch > summary').click();
    assert.equal(searches.length,before,'Selecting options never runs search automatically');
    await page.locator('#searchGeneralBtn').tap();await page.waitForFunction(()=>!searchInFlight);
    assert.equal(searches.at(-1).portal,'all');
    const expectedRoles=['Data Engineer','Quantum Gardener','مدير برامج','Software Engineer'];
    assert.deepEqual(searches.at(-1).queries,expectedRoles);assert.deepEqual(searches.at(-1).locations,['Riyadh','Jeddah','Tokyo']);
    await page.locator('#searchPortal').selectOption('linkedin');
    await page.locator('#searchGeneralBtn').tap();await page.waitForFunction(()=>!searchInFlight);
    assert.equal(searches.at(-1).portal,'linkedin');
    await page.reload({waitUntil:'networkidle'});await page.waitForFunction(()=>Array.isArray(window.lastSearchResults));
    assert.equal(await page.locator('#searchPortal').inputValue(),'linkedin');
    await page.locator('#searchPortal').selectOption('all');
    assert.equal(await page.locator('#rolePreview > span').count(),4);assert.equal(await page.locator('#selectedLocationsPills > span').count(),3);
    await page.locator('#rolesDropdownTrigger').tap();assert(await page.locator('.role-checkbox[data-role="Data Engineer"]').isChecked());
    await page.screenshot({path:`/tmp/multiselect-${width}-${language}-roles.png`});
    await page.locator('#clearRolesBtn').tap();assert.equal(await page.locator('#rolePreview > span').count(),0);assert(!(await page.locator('.role-checkbox[data-role="Data Engineer"]').isChecked()));
    await page.locator('#rolesDoneBtn').tap();await page.locator('#clearLocationsBtn').tap();assert.equal(await page.locator('#selectedLocationsPills > span').count(),0);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   }
   assert.deepEqual(errors,[]);await context.close();console.log(`Multi-select ${width}px Arabic/English passed: presets, custom titles/cities, limit, removal, clear, duplicates, safe text, keyboard, popup geometry, exact search payload, reload restoration.`);
  }
 }finally{if(browser)await browser.close();server.kill('SIGTERM');}
})().catch(error=>{console.error(error);process.exitCode=1;});

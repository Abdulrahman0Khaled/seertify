// Real disposable APIs; exercise startup with storage denied and mobile WebKit.
// NODE_PATH=<playwright node_modules> node tests/browser_runtime_compat.cjs
const {chromium, webkit} = require('@playwright/test');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');

(async () => {
  const server = spawn('/usr/bin/python3', ['tests/fixtures/mobile_ui_server.py'], {
    cwd:path.resolve(__dirname, '..'), stdio:['ignore','pipe','pipe']
  });
  let log = '', browser;
  server.stderr.on('data', data => { log = (log + data).slice(-6000); });
  try {
    const fixture = await new Promise((resolve,reject) => {
      readline.createInterface({input:server.stdout}).once('line', line => resolve(JSON.parse(line)));
      server.once('exit', code => reject(new Error(`Fixture ${code}: ${log}`)));
    });
    for (const engine of (process.env.BROWSER_ENGINES || 'chromium,webkit').split(',')) {
      browser = await (engine === 'webkit' ? webkit : chromium).launch(engine === 'webkit' ? {} : {
        executablePath:'/usr/local/bin/chromium', args:['--no-sandbox','--disable-webgl','--disable-gpu','--disable-dev-shm-usage']
      });
      const context = await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true,reducedMotion:'reduce'});
      context.setDefaultTimeout(60000);
      const page = await context.newPage();
      const errors = [], paid = [];
      const waitFor = fn => page.waitForFunction(fn, undefined, {polling:100});
      page.on('pageerror', error => {errors.push(error.message);console.error(`${engine}: ${error.message}`);});
      page.on('request', request => {
        if(request.method()==='POST' && /\/api\/(evaluate|generate-cover-letter|career-insights|studio\/agent)/.test(request.url())) paid.push(request.url());
      });
      // Privacy settings may throw when the storage property itself is accessed.
      await context.addInitScript(() => {
        for (const name of ['localStorage','sessionStorage']) Object.defineProperty(window,name,{
          configurable:true, get(){throw new DOMException('Storage disabled','SecurityError');}
        });
      });
      const open = async route => {
        console.log(`${engine}: opening ${route}`);
        await page.goto(fixture.url + route,{waitUntil:'domcontentloaded',timeout:60000});
      };
      for(const route of ['/','/preview/search']) {
        await open(route);
        await waitFor(() => document.getElementById('headerUserName').textContent && document.getElementById('workspaceLoading').classList.contains('hidden'));
        await page.locator('#langToggle').click();
        assert.equal(await page.locator('html').getAttribute('lang'),'en');
        await page.evaluate(() => toggleDarkMode());
        await page.locator('#rolesDropdownTrigger').click();
        await page.locator('#roleSearchInput').fill('Python');
        assert(await page.locator('#rolesDropdownPanel').isVisible());
        await page.evaluate(() => closeRolesDropdown());
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }
      await waitFor(() => window.AfaqScene?.state.ready);
      await page.evaluate(() => document.getElementById('orbit-stage').scrollIntoView({block:'center'}));
      await waitFor(() => window.AfaqScene.state.inView);
      console.log(`${engine}: checking scene motion`);
      assert.equal(await page.evaluate(() => window.AfaqScene.state.webgl),false,'Mobile uses the CSS aurora');
      await page.emulateMedia({reducedMotion:'no-preference'});
      await waitFor(() => !matchMedia('(prefers-reduced-motion: reduce)').matches);
      await waitFor(() => !document.getElementById('orbitMotion').disabled);
      await page.locator('#orbitMotion').click();
      await waitFor(() => window.AfaqScene.state.elapsed > 0);
      await page.evaluate(() => window.AfaqDesign.setMotion(false));
      const elapsed = await page.evaluate(() => window.AfaqScene.state.elapsed);
      await page.waitForTimeout(200);
      assert.equal(await page.evaluate(() => window.AfaqScene.state.elapsed),elapsed);
      await page.emulateMedia({reducedMotion:'reduce'});
      await waitFor(() => document.getElementById('orbitMotion').disabled);
      await page.evaluate(() => window.AfaqDesign.setMotion(true));
      assert.equal(await page.evaluate(() => window.AfaqScene.state.motion),false);
      await page.setViewportSize({width:844,height:390});
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.setViewportSize({width:390,height:844});
      for(const route of ['/resume-studio?design=orbit','/resume-studio/visual?design=orbit']) {
        await open(route);
        await page.locator(route.startsWith('/resume-studio/visual') ? '#emptyNew' : '#newResume').waitFor();
        const small = await page.locator('input:visible:not([type=checkbox]):not([type=color]):not([type=range]),select:visible,textarea:visible').evaluateAll(nodes => nodes.filter(node => parseFloat(getComputedStyle(node).fontSize)<16).map(node => node.id));
        assert.deepEqual(small,[],`${engine}: small mobile fields in ${route}`);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        if(route.startsWith('/resume-studio/visual')) {
          await page.locator('#emptyNew').click();
          await page.locator('.document-element').first().waitFor();
          await waitFor(() => window.visualStudio.pendingCount===0 && document.getElementById('saveState').textContent.includes('محفوظ'));
          await page.locator('#exportButton').click();
          assert(await page.locator('#exportDialog').isVisible());
          await page.evaluate(() => document.getElementById('exportDialog').close());
        }
      }
      assert.deepEqual(errors,[]);
      assert.deepEqual(paid,[]);
      console.log(`${engine}: storage-denied startup, search controls, language/theme, motion, mobile editor fields, document save and export dialog passed.`);
      await context.close(); await browser.close(); browser = null;
    }
  } finally { await browser?.close(); server.kill(); }
})().catch(error => {console.error(error);process.exitCode=1;});

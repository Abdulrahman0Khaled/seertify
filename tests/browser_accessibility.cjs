// NODE_PATH=/path/to/playwright/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/path/to/chrome node tests/browser_accessibility.cjs
// Set BROWSER_REAL_STYLES=1 to inspect real CDN styles; all application APIs remain synthetic.
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const path = require('node:path');
const http = require('node:http');
const {spawnSync} = require('node:child_process');

(async () => {
  const repo = path.resolve(__dirname, '..');
  const extracted = spawnSync('/usr/bin/python3', ['-c', "import ast,pathlib; tree=ast.parse(pathlib.Path('web_app.py').read_text()); print(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HTML_TEMPLATE' for t in n.targets)))"], {cwd:repo,encoding:'utf8'});
  assert.equal(extracted.status, 0, extracted.stderr);
  const server = http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout,repo));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await chromium.launch({...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),headless:true,args:['--no-sandbox']});
  const realStyles = process.env.BROWSER_REAL_STYLES === '1';
  const errors = [], mutations = [];
  try {
    for (const width of (realStyles ? [320, 390, 768, 1024, 1360, 1920] : [1360, 390])) {
      const context = await browser.newContext({viewport:{width,height:900}});
      await context.route('**/*', async route => {
        const req = route.request(), url = new URL(req.url());
        if (url.hostname !== '127.0.0.1') {
          if (realStyles && ['cdn.tailwindcss.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname)) return route.continue();
          if (url.hostname === 'cdn.tailwindcss.com') return route.fulfill({contentType:'text/javascript',body:"window.tailwind={};const s=document.createElement('style');s.textContent='.hidden{display:none!important}.fixed{position:fixed}.inset-0{inset:0}button,a{display:inline-block;padding:8px}textarea{display:block}';document.head.appendChild(s);"});
          return route.abort();
        }
        if (!url.pathname.startsWith('/api/')) return route.continue();
        if (req.method() !== 'GET' && url.pathname !== '/api/jobs/cloud') mutations.push({path:url.pathname,method:req.method()});
        const fixtures = {
          '/api/jobs/cloud': {available:false},
          '/api/auth/me': {authenticated:true,user:{id:'accessibility-test',name:'Test User',is_admin:true}},
          '/api/profile': {name:'Test User',title:'Engineer',skills:['Python']},
          '/api/tracker': {applications:[],stats:{}},
          '/api/cv': {has_cv:false}, '/api/cvs': {cvs:[]},
          '/api/cv/drafts': {drafts:[]}, '/api/bookmarks': {bookmarks:[]},
          '/api/preferences': {personalization_enabled:false,history_count:0,suggested_queries:[]},
          '/api/ai/status': {configured:false}, '/api/admin/users': {users:[]},
        };
        return route.fulfill({contentType:'application/json',body:JSON.stringify(fixtures[url.pathname] || {success:true})});
      });
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(`http://127.0.0.1:${server.address().port}/`, {waitUntil:'networkidle'});
      await page.waitForFunction(() => document.getElementById('headerUserName')?.textContent === 'Test User');
      if (realStyles) assert.equal(await page.locator('#mainTabs').evaluate(element => getComputedStyle(element).display), 'flex', 'Real Tailwind styles must load for visual checks');
      for (const language of ['ar','en']) {
        await page.evaluate(language => {isArabic = language === 'ar'; applyLanguage(); switchTab('search', false);}, language);
        assert.equal(await page.locator('html').getAttribute('dir'), language === 'ar' ? 'rtl' : 'ltr');
        assert.equal(await page.locator('#advancedSearch').getAttribute('open'), null);
        assert(await page.locator('#searchGeneralBtn').isVisible());
        assert(await page.locator('#searchTailoredBtn').isVisible());
        await page.locator('#advancedSearch > summary').click();
        assert(await page.locator('#searchRemote').isVisible());
        await page.locator('#advancedSearch > summary').click();
        if (realStyles) {
          for (const tab of ['search','evaluator','bookmarks','tracker','salary','profile','admin']) {
            await page.evaluate(tab => switchTab(tab, false), tab);
            assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${tab} fits ${width}px in ${language}`);
            await page.locator(`#tab-${tab}`).evaluate(element => element.scrollIntoView({block:'nearest',inline:'nearest'}));
            const navigationRect = await page.locator(`#tab-${tab}`).evaluate(element => { const r = element.getBoundingClientRect(); return {left:r.left,right:r.right,width:r.width,scrollLeft:element.parentElement.scrollLeft,clientWidth:element.parentElement.clientWidth}; });
            assert(navigationRect.left >= -1 && navigationRect.right <= width + 1, `${tab} navigation link fits ${width}px in ${language}: ${JSON.stringify(navigationRect)}`);
          }
          const wasDark = await page.locator('html').evaluate(element => element.classList.contains('dark'));
          await page.evaluate(() => {switchTab('search', false);toggleDarkMode();});
          assert.equal(await page.locator('html').evaluate(element => element.classList.contains('dark')), !wasDark, 'Theme toggle changes the current theme');
          await page.evaluate(() => toggleDarkMode());
        }
        const trigger = page.locator('#locationDropdownTrigger');
        await trigger.focus(); await page.keyboard.press('Enter');
        assert.equal(await trigger.getAttribute('aria-expanded'), 'true');
        assert.equal(await page.evaluate(() => document.activeElement.id), 'locationSearchInput');
        await page.locator('.location-checkbox[value="Riyadh"]').check();
        assert.equal(await page.locator('#locationDropdownTrigger button').count(), 0, 'Location controls must not nest interactive buttons');
        assert(await page.locator('#selectedLocationsPills button').getAttribute('aria-label'));
        await page.keyboard.press('Escape');
        assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
        assert.equal(await page.evaluate(() => document.activeElement.id), 'locationDropdownTrigger');
        await page.keyboard.press('Space');
        assert.equal(await trigger.getAttribute('aria-expanded'), 'true');
        await page.keyboard.press('Escape');

        assert.equal(await page.locator('#mainTabs').getAttribute('role'), 'navigation');
        assert.equal(await page.locator('#mainTabs [role="tab"]').count(), 0, 'Navigation links must not retain tab semantics');
        for (const tab of ['search','evaluator','bookmarks','tracker','salary','career','profile','admin']) {
          const link = page.locator(`#tab-${tab}`);
          assert.equal(await link.evaluate(element => element.tagName), 'A', `${tab} is a navigation link`);
          assert.equal(await link.getAttribute('href'), `/preview/${tab}`);
          assert(await link.evaluate(element => element.tabIndex >= 0), `${tab} can receive keyboard focus`);
        }
        assert.equal(await page.locator('#tab-search').getAttribute('aria-current'), 'page');
        await page.locator('#tab-evaluator').focus();
        assert.equal(await page.evaluate(() => document.activeElement.id), 'tab-evaluator');

        await page.evaluate(() => renderSearchResults([{id:'fixture',title:'Example Engineer',company:'Example Company',location:'Riyadh',description:'Synthetic posting used only for interface checks.',skills:['Python'],portal:'fixture'}]));
        const details = page.locator('#searchResultsGrid button[onclick^="viewJobDetail"]');
        await details.click();
        assert.equal(await page.locator('#detailModal').getAttribute('role'), 'dialog');
        assert(await page.locator('main').evaluate(element => element.inert));
        const first = await page.evaluate(() => dialogFocusable(activeDialog)[0] === document.activeElement);
        assert(first, 'Dialog receives focus');
        await page.keyboard.press('Shift+Tab');
        assert(await page.evaluate(() => dialogFocusable(activeDialog).at(-1) === document.activeElement));
        await page.keyboard.press('Tab');
        assert(await page.evaluate(() => dialogFocusable(activeDialog)[0] === document.activeElement));
        await page.evaluate(() => document.getElementById('tab-search').focus());
        assert(await page.evaluate(() => activeDialog.contains(document.activeElement)), 'Background cannot receive focus');
        if (realStyles) {
          await page.screenshot({path:`/tmp/ai-job-accessibility-${width}-${language}-dialog.png`});
          assert(await page.locator('#detailModal > div').evaluate(element => {const r=element.getBoundingClientRect();return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;}), 'Dialog stays within viewport');
        }
        await page.keyboard.press('Escape');
        assert(await page.locator('#detailModal').isHidden());
        assert(await details.evaluate(element => element === document.activeElement), 'Closing returns focus to the opener');
        assert.equal(await page.locator('main').evaluate(element => element.inert), false);

        await page.evaluate(() => {switchTab('tracker', false);openAddTrackerModal();});
        assert.equal(await page.evaluate(() => document.activeElement.id), 'addTrackCompany');
        assert.equal(await page.locator('label[for="addTrackCompany"]').count(), 1);
        for (const id of ['profName','profTitle','profEmail','profPhone','profExp','profSummary'])
          assert.equal(await page.locator(`label[for="${id}"]`).count(), 1, `${id} has an associated label`);
        await page.keyboard.press('Escape'); assert(await page.locator('#addTrackerModal').isHidden());
        await page.evaluate(() => {switchTab('admin', false);openCreateUserModal();});
        assert.equal(await page.evaluate(() => document.activeElement.id), 'newFirstName');
        await page.keyboard.press('Escape'); assert(await page.locator('#createUserModal').isHidden());

        await page.evaluate(() => {switchTab('search', false);showLoginOverlay();});
        assert.equal(await page.evaluate(() => document.activeElement.id), 'loginEmail');
        assert.equal(await page.locator('label[for="loginEmail"]').count(), 1);
        await page.keyboard.press('Shift+Tab'); assert.equal(await page.evaluate(() => document.activeElement.id), 'loginSubmitBtn');
        await page.keyboard.press('Tab'); assert.equal(await page.evaluate(() => document.activeElement.id), 'loginEmail');
        await page.keyboard.press('Escape'); assert(await page.locator('#loginOverlay').isVisible(), 'Escape cannot expose an unauthenticated workspace');
        await page.evaluate(() => hideLoginOverlay());
        assert.equal(await page.locator('main').evaluate(element => element.inert), false);
        if (realStyles) {
          await page.screenshot({path:`/tmp/ai-job-accessibility-${width}-${language}-search.png`});
          assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Search page has no horizontal page overflow');
        }
      }
      await context.close();
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(mutations, [], 'Accessibility checks do not submit user data or invoke AI');
    console.log(`Accessibility browser checks passed in Arabic/English (${realStyles ? 'real styles: 320–1920px' : 'synthetic styles: 390/1360px'}): keyboard locations, RTL navigation links, dialog focus containment/restoration, inert background, form labels, non-dismissible login${realStyles ? ', real CSS viewport checks' : ''}.`);
  } finally {
    await browser.close(); await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {console.error(error);process.exit(1);});

// Check page navigation against the real app with disposable user data.
const {finishNewResume} = require('./browser_helpers.cjs');
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');

(async () => {
  const repo = path.resolve(__dirname, '..');
  const server = spawn(process.env.RESUME_BROWSER_PYTHON || 'python3', ['tests/fixtures/mobile_ui_server.py'], {cwd: repo, stdio: ['ignore', 'pipe', 'pipe']});
  let log = '', browser;
  server.stderr.on('data', data => { log = (log + data).slice(-8000); });
  try {
    const fixture = await new Promise((resolve, reject) => {
      readline.createInterface({input: server.stdout}).once('line', line => resolve(JSON.parse(line)));
      server.once('exit', code => reject(new Error(`Fixture ${code}: ${log}`)));
    });
    browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, headless: true, args: ['--no-sandbox', '--disable-webgl', '--disable-gpu', '--disable-dev-shm-usage', '--renderer-process-limit=1']});
    let context = await browser.newContext({viewport: {width: 1440, height: 1050}, reducedMotion: 'reduce'});
    let page = await context.newPage();
    const errors = [], paidRequests = [], searchRequests = [];
    const observe = currentPage => {
      currentPage.on('pageerror', error => errors.push(error.message));
      currentPage.on('request', request => {
        if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/search') searchRequests.push(request.url());
        if (request.method() === 'POST' && /\/api\/(evaluate|generate-cover-letter|cv\/drafts|career-insights|studio\/agent)/.test(request.url())) paidRequests.push(request.url());
      });
    };
    observe(page);
    const open = async destination => {
      await page.goto(fixture.url + '/preview/' + destination, {waitUntil: 'networkidle'});
      await page.waitForFunction(() => document.getElementById('workspaceLoading').classList.contains('hidden') && document.getElementById('headerUserName').textContent);
      await page.waitForFunction(destination => document.body.dataset.workspaceTab === destination && !document.getElementById('content-' + destination).classList.contains('hidden'), destination);
      assert.equal(await page.locator('.tab-content:not(.hidden)').getAttribute('id'), 'content-' + destination);
      assert.equal(await page.locator('#mainTabs [aria-current="page"]').getAttribute('id'), 'tab-' + destination);
      assert.equal(await page.locator('#mainTabs [role="tab"]').count(), 0);
      assert.equal(await page.locator('[role="dialog"]:visible').count(), 0);
    };
    await open('search');
    assert(!(await page.locator('#tab-admin').isVisible()));
    assert.equal(await page.locator('#searchPortal option').count(), 12);
    assert.equal(await page.locator('#resumeStudioLink').getAttribute('href'), '/resume-studio/visual?design=orbit');
    await page.waitForFunction(() => window.AfaqScene?.state.ready);
    assert(await page.locator('#constellation').isVisible());
    assert.equal(await page.locator('#workspaceHelpToggle,.workspace-help-hint').count(), 0);
    assert.equal(await page.locator('#orbitPrimaryAction').textContent(), 'ابحث عن وظيفة');
    assert.equal(await page.locator('#orbitPrimaryAction').getAttribute('href'), '#searchBasics');
    assert.equal(await page.locator('#orbitSecondaryAction').getAttribute('href'), '/resume-studio/visual?design=orbit');
    await page.locator('#orbitPrimaryAction').click();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'rolesDropdownTrigger');
    assert.deepEqual(searchRequests, [], 'The main search link opens the filters without submitting a search');
    assert.equal(await page.locator('#mainTabs> .tab-btn>i:visible,.fa-wand-magic-sparkles:visible,.fa-bolt:visible,.agent-symbol:visible,.welcome-star:visible').count(), 0);
    assert(!(await page.locator('[data-i18n="static_44"]').textContent()).includes('✨'));
    await page.locator('#searchPortal').selectOption('bayt');
    await page.locator('#advancedSearch').evaluate(element => { element.open = true; });
    await page.locator('#searchRemote').selectOption('remote');
    await page.locator('#searchCompany').fill('Example Company');
    await page.locator('#searchCompany').dispatchEvent('change');
    await page.evaluate(() => { setSearchRoles(['Software Engineer', 'Data Analyst']); addLocationSelection('Riyadh', 'الرياض'); });
    await page.locator('#tab-profile').click();
    await page.waitForURL('**/preview/profile');
    await page.waitForFunction(() => document.body.dataset.workspaceTab === 'profile' && document.getElementById('workspaceLoading').classList.contains('hidden'));
    await page.reload({waitUntil: 'networkidle'});
    await page.waitForFunction(() => document.body.dataset.workspaceTab === 'profile' && !document.getElementById('content-profile').classList.contains('hidden'));
    assert.equal(await page.locator('.tab-content:not(.hidden)').getAttribute('id'), 'content-profile');
    assert(await page.locator('.orbit-primary-link').isVisible());
    assert.equal(await page.locator('#orbitPrimaryAction').getAttribute('href'), '/resume-studio/visual?design=orbit');
    await page.goBack({waitUntil: 'networkidle'});
    await page.waitForFunction(() => document.body.dataset.workspaceTab === 'search');
    assert.equal(await page.locator('#searchPortal').inputValue(), 'bayt');
    assert.equal(await page.locator('#searchRemote').inputValue(), 'remote');
    assert.equal(await page.locator('#searchCompany').inputValue(), 'Example Company');
    assert.equal(await page.locator('#searchQuery').inputValue(), 'Software Engineer, Data Analyst');
    assert.equal(await page.evaluate(() => selectedLocations.length), 1);
    // In-app actions still carry context while updating the page URL and history.
    await page.evaluate(() => switchTab('evaluator'));
    await page.waitForURL('**/preview/evaluator');
    await page.goBack();
    await page.waitForFunction(() => document.body.dataset.workspaceTab === 'search');
    const studioLink = await page.locator('#resumeStudioLink').getAttribute('href');
    const studioResponse = await context.request.get(fixture.url + studioLink);
    assert.equal(studioResponse.status(), 200);
    assert((await studioResponse.text()).includes('canvasViewport'));
    console.log('Page links, saved filters, workflow history and the existing resume editor passed.');
    for (const destination of ['evaluator', 'bookmarks', 'tracker', 'salary', 'career', 'profile']) await open(destination);
    await page.goto(fixture.url + '/preview/admin', {waitUntil: 'networkidle'});
    await page.waitForURL('**/preview/search');
    assert.equal((await context.request.get(fixture.url + '/preview/unknown')).status(), 404);
    // Page bodies reuse the original controls; preview styling never loads on /.
    const original = await context.request.get(fixture.url);
    assert(!(await original.text()).includes('orbit-refinements.css'));
    console.log('Direct destinations, permissions and default interface isolation passed.');
    for (const width of [320, 390, 768, 1024, 1440]) {
      // Isolate each viewport and settle real API loads rather than flooding the fixture.
      await context.close();
      context = await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
      page = await context.newPage(); observe(page);
      await open('search');
      for (const language of ['ar', 'en']) {
        await page.evaluate(language => { isArabic = language === 'ar'; applyLanguage(true); }, language);
        for (const destination of ['search', 'evaluator', 'bookmarks', 'tracker', 'salary', 'profile']) {
          await page.evaluate(destination => switchTab(destination, false), destination);
          await page.waitForLoadState('networkidle');
          assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${destination} overflow at ${width}/${language}`);
        }
      }
      console.log(`Responsive pages passed at ${width}px in both languages.`);
    }
    await page.setViewportSize({width: 1440, height: 1050});
    await open('search');
    await page.evaluate(() => { isArabic = true; applyLanguage(true); if(document.documentElement.classList.contains('dark'))toggleDarkMode(); window.scrollTo(0, 0); });
    await page.screenshot({path: path.join(process.env.BROWSER_ARTIFACT_ROOT || repo, 'docs/orbit-preview/pages-search-light.png')});
    await page.evaluate(() => toggleDarkMode());
    await page.screenshot({path: path.join(process.env.BROWSER_ARTIFACT_ROOT || repo, 'docs/orbit-preview/pages-search-dark.png')});
    await open('profile');
    await page.screenshot({path: path.join(process.env.BROWSER_ARTIFACT_ROOT || repo, 'docs/orbit-preview/pages-profile.png')});
    await page.setViewportSize({width: 390, height: 1000});
    await open('search');
    await page.screenshot({path: path.join(process.env.BROWSER_ARTIFACT_ROOT || repo, 'docs/orbit-preview/pages-mobile.png')});
    assert.equal(await page.locator('#orbitMotion').isDisabled(), true);
    await page.emulateMedia({reducedMotion: 'no-preference'});
    await page.waitForFunction(() => document.documentElement.dataset.orbitMotion === 'off');
    await page.waitForFunction(() => !document.getElementById('orbitMotion').disabled);
    await page.locator('#orbitMotion').click();
    assert.equal(await page.locator('#orbitMotion').getAttribute('aria-pressed'), 'true');
    await page.waitForFunction(() => window.AfaqScene?.state.motion && window.AfaqScene.state.elapsed > 0);
    await page.locator('#orbitMotion').click();
    assert.equal(await page.locator('#orbitMotion').getAttribute('aria-pressed'), 'false');
    assert.equal(await page.evaluate(() => window.AfaqScene.state.motion),false);
    await page.locator('.orbit-nav-toggle').click();
    assert.equal(await page.locator('.orbit-nav-toggle').getAttribute('aria-expanded'), 'true');
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert(await page.locator('#tab-profile').isVisible());
    await page.locator('.orbit-nav-toggle').click();
    // Both existing editors retain the shared language through native page links.
    const tokens = await page.evaluate(() => ['--afaq-bg','--afaq-ink','--afaq-radius'].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()));
    await page.setViewportSize({width:1440,height:1050});
    await page.goto(fixture.url + '/resume-studio/visual?design=orbit', {waitUntil:'networkidle'});
    await page.locator('#emptyState h1').waitFor();
    assert.equal(await page.locator('.afaq-page-navigation [aria-current="page"]').getAttribute('href'), '/resume-studio/visual?design=orbit');
    assert.deepEqual(await page.evaluate(() => ['--afaq-bg','--afaq-ink','--afaq-radius'].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim())), tokens);
    await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/orbit-preview/hybrid-visual-studio.png')});
    await page.locator('#newDocument').click();
    await finishNewResume(page);
    await page.locator('.document-element').first().waitFor();
    await page.waitForFunction(() => window.visualStudio?.pendingCount === 0 && document.getElementById('saveState').textContent.includes('محفوظ'));
    const documentBefore = await page.evaluate(() => JSON.stringify(window.visualStudio.document));
    assert.equal(await page.locator('.resume-page').first().evaluate(element => getComputedStyle(element).backgroundColor),'rgb(255, 255, 255)');
    await page.locator('.afaq-theme-toggle').click();
    assert.equal(await page.evaluate(() => JSON.stringify(window.visualStudio.document)),documentBefore);
    assert.equal(await page.locator('.resume-page').first().evaluate(element => getComputedStyle(element).backgroundColor),'rgb(255, 255, 255)');
    await page.locator('.afaq-theme-toggle').click();
    await page.setViewportSize({width:390,height:1000});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),'Visual studio mobile overflow');
    await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/orbit-preview/hybrid-visual-mobile.png')});
    await page.setViewportSize({width:1440,height:1050});
    await page.goto(fixture.url + '/resume-studio?design=orbit', {waitUntil:'networkidle'});
    await page.locator('#newResume').waitFor();
    assert.equal(await page.locator('.afaq-page-navigation [aria-current="page"]').getAttribute('href'), '/resume-studio?design=orbit');
    assert.deepEqual(await page.evaluate(() => ['--afaq-bg','--afaq-ink','--afaq-radius'].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim())),tokens);
    await page.screenshot({path:path.join(process.env.BROWSER_ARTIFACT_ROOT || repo,'docs/orbit-preview/hybrid-resume-studio.png')});
    await page.setViewportSize({width:390,height:1000});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),'Resume details mobile overflow');
    assert((await page.locator('.brand').getAttribute('href')).endsWith('/preview/search'));
    assert.deepEqual(paidRequests, []);
    assert.deepEqual(errors, []);
    console.log('Passed: independent page URLs, direct links/reload/back, original filters preserved, actual resume editor, admin fallback, 5 widths × 2 languages, themes and motion controls; no paid AI calls.');
  } finally {
    if (browser) await browser.close();
    server.kill('SIGTERM');
  }
})().catch(error => { console.error(error); process.exit(1); });

// Owner inbox, safe diagnostics and account isolation against mocked API fixtures.
const {chromium} = require('@playwright/test');
const assert = require('node:assert/strict');
const http = require('node:http');
const path = require('node:path');
const {spawnSync} = require('node:child_process');

(async () => {
  const repo = path.resolve(__dirname, '..');
  const extracted = spawnSync('python3', ['-c', "import ast,pathlib;t=ast.parse(pathlib.Path('web_app.py').read_text());print(next(ast.literal_eval(n.value) for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='HTML_TEMPLATE' for x in n.targets)))"], {cwd: repo, encoding: 'utf8'});
  assert.equal(extracted.status, 0, extracted.stderr);
  const server = http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout, repo));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, headless: true});
    for (const width of [1360, 390]) {
      const context = await browser.newContext({viewport: {width, height: 900}});
      const page = await context.newPage();
      const errors = [], requests = [];
      let failedDelivery = 1;
      page.on('pageerror', error => errors.push(error.message));
      const issue = {id: 'a'.repeat(32), source: '<img src=x onerror=alert(1)>', code: 'rate_limited', status: 429,
        severity: 'warning', state: 'open', occurrences: 3, last_seen: Date.now() / 1000,
        request_id: 'b'.repeat(32), action: 'احترام فترة الانتظار قبل إعادة المحاولة'};
      await context.route('**/*', async route => {
        const req = route.request(), url = new URL(req.url());
        if (url.hostname !== '127.0.0.1') return route.abort();
        if (!url.pathname.startsWith('/api/')) return route.continue();
        requests.push({path: url.pathname, method: req.method(), query: url.searchParams});
        const reply = data => route.fulfill({contentType: 'application/json', body: JSON.stringify(data)});
        if (url.pathname === '/api/admin/observability/incidents') {
          const state = url.searchParams.get('state');
          return reply({incidents: !state || issue.state === state ? [issue] : [], counts: {[issue.state]: 1},
            delivery: {pending: 1, failed: failedDelivery}, retention_days: 14, external_alerts_configured: true, external_alert_channel: 'telegram'});
        }
        if (url.pathname === '/api/admin/observability/health') return reply({stale: false, snapshot: {
          updated: Date.now() / 1000, resources: {disk_percent: 12, memory_percent: 45},
          checks: {'http:live': {healthy: true}, 'market:freshness': {healthy: false, impact: 'حداثة الفرص'}}}});
        if (url.pathname === '/api/admin/observability/delivery/retry') {
          failedDelivery = 0;
          return reply({ok: true, requeued: 1});
        }
        if (url.pathname.startsWith('/api/admin/observability/incidents/')) {
          issue.state = JSON.parse(req.postData()).state;
          return reply({ok: true, state: issue.state});
        }
        if (url.pathname === '/api/admin/observability/events') {
          return reply({events: [{id: 10, request_id: issue.request_id, kind: 'llm.error', data: {
            code: 'rate_limited', output: '<img src=x onerror=alert(1)>', password: '[redacted]'}}], next_before: 10});
        }
        const fixtures = {
          '/api/auth/me': {authenticated: true, user: {id: 'owner-test', name: 'Owner', email: 'owner@example.test', is_admin: true, is_owner: true}},
          '/api/profile': {name: 'Owner', title: 'Python Engineer', skills: ['python']},
          '/api/preferences': {suggested_queries: ['Python Engineer']}, '/api/bookmarks': {bookmarks: []},
          '/api/tracker': {applications: [], stats: {}}, '/api/cvs': {cvs: [], active_cv_id: null},
          '/api/cv': {has_cv: false}, '/api/cv/drafts': {drafts: []},
          '/api/ai/status': {enabled: false}, '/api/recommendations/choices': {items: []},
          '/api/admin/users': {users: []}, '/api/admin/ai/provider': {provider: 'openrouter', is_authorized_ai_admin: true,
            providers: {gemini: {configured: false}, openrouter: {configured: false}}}
        };
        return reply(fixtures[url.pathname] || {});
      });
      await page.goto(`http://127.0.0.1:${server.address().port}`, {waitUntil: 'networkidle'});
      await page.waitForFunction(() => document.getElementById('ownerMonitoringBadge')?.textContent.includes('1'));
      await page.locator('#tab-admin').click();
      assert(await page.locator('#ownerMonitoringPanel').isVisible());
      assert.equal(await page.locator('#ownerMonitoringIncidents article').count(), 1);
      assert.equal(await page.locator('#ownerMonitoringIncidents img').count(), 0);
      await page.waitForFunction(() => document.getElementById('ownerMonitoringHealth').textContent.includes('حداثة الفرص'));
      assert((await page.locator('#ownerMonitoringHealth').textContent()).includes('12%'));
      await page.locator('#ownerMonitoringRetry').click();
      await page.waitForFunction(() => document.getElementById('ownerMonitoringRetry').classList.contains('hidden'));
      assert(requests.some(req => req.path.endsWith('/delivery/retry') && req.method === 'POST'));
      await page.locator('#ownerMonitoringIncidents').getByRole('button', {name: 'تتبع الطلب'}).click();
      await page.waitForFunction(() => document.getElementById('ownerMonitoringEvents').textContent.includes('llm.error'));
      assert.equal(await page.locator('#ownerMonitoringEvents img').count(), 0);
      assert(requests.some(req => req.path.endsWith('/events') && req.query.get('request_id') === issue.request_id));
      await page.locator('#ownerMonitoringIncidents').getByRole('button', {name: 'تمت المعالجة', exact: true}).click();
      await page.waitForFunction(() => document.getElementById('ownerMonitoringSummary').textContent.includes('0 مشكلة مفتوحة'));
      await page.locator('#ownerMonitoringState').selectOption('open');
      await page.waitForFunction(() => document.querySelectorAll('#ownerMonitoringIncidents article').length === 0);
      await page.screenshot({path: `/tmp/owner-monitoring-${width}.png`, fullPage: false});
      await page.evaluate(() => { currentUser = {id: 'other', is_admin: true, is_owner: false}; OwnerMonitoring.start(currentUser); });
      assert(await page.locator('#ownerMonitoringPanel').isHidden());
      assert.equal(await page.locator('#ownerMonitoringEvents').textContent(), '');
      assert.equal(await page.locator('#ownerMonitoringTrace').inputValue(), '');
      assert.equal(await page.locator('#ownerMonitoringBadge').count(), 0);
      assert.equal(errors.length, 0, errors.join('\n'));
      await context.close();
    }
    console.log('PASS: owner incident inbox, trace display, XSS escaping, resolution, filters and account cleanup at desktop/mobile widths.');
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exit(1); });

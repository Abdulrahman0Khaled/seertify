/* Real Chromium E2E for the local Resume Studio Flask API and UI. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
let playwright;
try { playwright = require('playwright'); }
catch (_) { playwright = require(process.env.RESUME_PLAYWRIGHT_MODULE || '/tmp/ai-job-ui-browser/node_modules/playwright'); }
const { chromium } = playwright;

const root = path.resolve(__dirname, '..');
const python = process.env.RESUME_BROWSER_PYTHON || path.join(root, '.runtime/resume-venv/bin/python');
const port = Number(process.env.RESUME_BROWSER_PORT || 5129);
const base = `http://127.0.0.1:${port}`;
const screenshots = path.join(root, '.runtime/resume-verification');
const chromiumPath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || '/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome';
fs.mkdirSync(screenshots, { recursive: true });

const server = spawn(python, [path.join(__dirname, 'resume_browser_server.py'), String(port)], {
  cwd: root, env: { ...process.env, PYTHONUNBUFFERED: '1' }, stdio: ['ignore', 'pipe', 'pipe'],
});
let serverOutput = '';
server.stdout.on('data', chunk => { serverOutput += chunk.toString(); });
server.stderr.on('data', chunk => { serverOutput += chunk.toString(); });
server.on('exit', code => { if (code !== null && code !== 0) console.error(`fixture server exit ${code}:\n${serverOutput}`); });
let browser;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitServer() {
  const end = Date.now() + 30000;
  while (Date.now() < end) {
    if (server.exitCode !== null) throw new Error(`Flask fixture server exited:\n${serverOutput}`);
    try {
      const response = await fetch(`${base}/api/resumes/capabilities`);
      if (response.status === 200) return;
    } catch (_) {}
    await sleep(200);
  }
  throw new Error(`Flask fixture server did not start:\n${serverOutput}`);
}

async function main() {
  await waitServer();
  browser = await chromium.launch({ headless: true, executablePath: chromiumPath, args: ['--no-sandbox'] });
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  const errors = [];
  const apiResponses = [];
  const apiRequests = [];
  const applicationRequests = [];
  page.on('pageerror', error => errors.push(`pageerror: ${error.message}`));
  page.on('console', message => { if (message.type() === 'error') errors.push(`console: ${message.text()}`); });
  page.on('response', response => { if (response.url().includes('/api/resumes')) apiResponses.push(`${response.status()} ${response.url()}`); });
  page.on('request', request => { if (request.url().includes('/api/resumes')) apiRequests.push(`${request.method()} ${request.url()}`); });
  page.on('request', request => { if (request.url().startsWith(base)) applicationRequests.push(`${request.method()} ${request.url()}`); });
  page.setDefaultTimeout(12000);
  const response = await page.goto(`${base}/resume-studio`, { waitUntil: 'networkidle' });
  assert.equal(response.status(), 200);
  await page.getByRole('heading', { name: 'مكتبة سيرك' }).waitFor();
  await page.waitForFunction(() => document.querySelector('#status')?.textContent.includes('اختر سيرة'));
  console.log('STEP loaded Resume Studio and capabilities');
  assert.equal(await page.locator('#templateSelect option').count(), 6);
  await page.screenshot({ path: path.join(screenshots, 'resume-studio-initial.png'), fullPage: true });

  // A keyboard-triggered new resume tests the actual accessible action path.
  await page.locator('#newResume').focus();
  await page.keyboard.press('Enter');
  await page.locator('#builderDialog').waitFor();
  await page.locator('[data-builder-start="questions"]').click();
  await page.locator('[data-builder-step="1"]').click();
  await page.locator('[data-builder-path="document.basics.name"]').fill('اسم تجريبي');
  await page.locator('[data-builder-step="10"]').click();
  await page.locator('#builderFinish').click();
  await page.locator('#builderDialog').waitFor({state:'hidden'});
  const guidedId=await page.evaluate(()=>window.visualStudio.document.document_id);
  await page.goto(`${base}/resume-studio`,{waitUntil:'networkidle'});
  await page.locator('#resumeSelect').selectOption(guidedId);
  await page.locator('#workspace:not([hidden])').waitFor();
  await page.locator('#addSectionType').selectOption('work');
  await page.locator('#addEntry').click();
  await page.locator('#field-basics-name').fill('ليلى اختبار');
  await page.locator('#field-basics-email').fill('layla@example.test');
  await page.locator('#field-basics-phone').fill('+966 50 123 4567');
  await page.locator('#field-basics-location').fill('الرياض');
  await page.locator('#field-work-0-position').fill('مهندسة برمجيات');
  await page.locator('#field-work-0-name').fill('شركة مثال');
  await page.locator('#field-work-0-startDate').fill('2021-01');
  await page.locator('#field-work-0-endDate').fill('2024-06');
  await page.locator('#field-work-0-highlights').fill('طورت واجهات Python\nحسنت موثوقية الخدمات');
  await page.locator('#field-basics-summary').fill('خبرة في بناء خدمات موثوقة');
  await page.locator('#undoEdit').click();
  assert.equal(await page.locator('#field-basics-summary').inputValue(), '');
  await page.locator('#redoEdit').click();
  assert.equal(await page.locator('#field-basics-summary').inputValue(), 'خبرة في بناء خدمات موثوقة');

  const xss = '<img src=x onerror="window.__resumeXss=1">';
  await page.locator('#field-basics-summary').fill(xss);
  assert.equal(await page.locator('#livePreview img').count(), 0, 'preview must escape user HTML');
  assert.equal(await page.evaluate(() => window.__resumeXss || 0), 0);
  assert.ok((await page.locator('#livePreview').innerText()).includes(xss));
  await page.locator('#undoEdit').click();
  await page.locator('#saveResume').click();
  await page.getByText('حُفظت نسخة جديدة من تعديلاتك.').waitFor();
  assert.equal(await page.locator('#revisionBadge').innerText(), 'r2');
  await page.locator('#confirmFacts').check();
  await page.locator('#verifyFacts').click();
  await page.getByText('حُفظ تأكيدك على المعلومات.').waitFor();
  console.log('STEP blank resume create/edit/revision/verify');

  // Import a text source and ensure the immutable source remains downloadable.
  const resumeText = [
    'Maya Salem', 'Software Engineer', 'maya@example.test', '+1 555 0100', 'Dubai', '',
    'Summary', 'Builds dependable backend services.', '', 'Experience',
    'Backend Engineer | Example Labs | 2022 - 2025', 'Built Python services and maintained REST APIs.',
    '', 'Skills', 'Python, SQL, REST', '', 'Education', 'BSc Computer Science | Example University | 2021',
  ].join('\n');
  await page.locator('#importFile').setInputFiles({ name: 'Maya Salem.txt', mimeType: 'text/plain', buffer: Buffer.from(resumeText) });
  console.log('STEP TXT import submitted');
  try {
    await page.waitForFunction(() => {
      const status = document.querySelector('#status');
      return status?.textContent.includes('Import complete') || status?.textContent.includes('اكتمل الاستيراد') || status?.classList.contains('error');
    });
  } catch (error) {
    console.error('IMPORT STATE', await page.locator('#status').innerText(), 'requests=', apiRequests, 'responses=', apiResponses,
      'file=', await page.locator('#importFile').evaluate(node => ({ count: node.files.length, name: node.files[0]?.name })));
    await page.screenshot({ path: path.join(screenshots, 'resume-studio-import-failed.png'), fullPage: true });
    throw error;
  }
  assert.equal(await page.locator('#status').getAttribute('class').then(value => (value || '').includes('error')), false,
    `import failed: ${await page.locator('#status').innerText()}; API=${apiResponses.join('; ')}`);
  await page.locator('#importDetails:not([hidden])').waitFor();
  assert.ok((await page.locator('#importText').textContent()).includes('Backend Engineer'));
  assert.equal(await page.locator('#sourceLinks a').count(), 1);
  const sourceResponse = await page.request.get(new URL(await page.locator('#sourceLinks a').getAttribute('href'), base).toString());
  assert.equal(sourceResponse.status(), 200);
  assert.equal(await sourceResponse.text(), resumeText);
  const importedId=await page.locator('#resumeSelect').inputValue();
  await page.reload({waitUntil:'networkidle'});
  await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'));
  await page.locator('#resumeSelect').selectOption(importedId);
  await page.locator('#importDetails:not([hidden])').waitFor();
  assert.ok((await page.locator('#importText').textContent()).includes(resumeText));
  assert.ok((await page.locator('#importReview').textContent()).includes('حقول مطابقة للمصدر'));
  console.log('STEP TXT imported and original source downloaded');

  // Analyze and tailor against a synthetic record in the existing job archive.
  await page.locator('#jobSearch').fill('Backend Engineer');
  await page.locator('#findJobs').click();
  await page.waitForFunction(() => document.querySelectorAll('#jobSelect option').length > 1);
  const jobSelect = page.locator('#jobSelect');
  const jobId = await jobSelect.locator('option').nth(1).getAttribute('value');
  assert.equal(jobId, 'resume-studio-e2e-backend');
  await jobSelect.selectOption(jobId);
  await page.locator('#analyzeResume').click();
  await page.locator('#analysisResult .analysis-block').first().waitFor();
  assert.ok((await page.locator('#analysisResult').innerText()).includes('جودة المحتوى'));
  await page.locator('#localGuidance').click();
  await page.locator('#suggestionList').waitFor();
  assert.ok((await page.locator('#suggestionList').innerText()).length > 0);
  await page.locator('#tailorResume').click();
  await page.getByText(/الوظيفة المرتبطة: Backend Engineer/).waitFor();
  const tailoredId = await page.locator('#resumeSelect').inputValue();
  assert.ok(tailoredId);
  console.log('STEP archive analysis/tailoring/local guidance');

  // Save another revision, restore the earlier one, and export/download DOCX.
  const previousSummary = await page.locator('#field-basics-summary').inputValue();
  await page.locator('#field-basics-summary').fill('Additional verified detail for revision history.');
  await page.locator('#saveResume').click();
  await page.locator('#revisionBadge').getByText('r2').waitFor();
  await page.locator('#versionList button[data-restore="1"]').click();
  await page.waitForFunction(() => document.querySelector('#revisionBadge')?.textContent === 'r3');
  assert.equal(await page.locator('#revisionBadge').innerText(), 'r3');
  assert.equal(await page.locator('#field-basics-summary').inputValue(), previousSummary);
  await page.locator('#exportFormat').selectOption('docx');
  await page.locator('#exportResume').click();
  await page.locator('#exportResult[data-status="valid"],#exportResult[data-status="valid_with_warnings"]').waitFor();
  assert.ok((await page.locator('#extractedText').textContent()).includes('Maya Salem'));
  const [download] = await Promise.all([
    page.waitForEvent('download'), page.locator('#downloadExport').click(),
  ]);
  const downloadPath = path.join(screenshots, download.suggestedFilename());
  await download.saveAs(downloadPath);
  assert.ok(fs.statSync(downloadPath).size > 500, 'downloaded DOCX must have content');
  console.log('STEP revision restore and verified DOCX download');
  await page.screenshot({ path: path.join(screenshots, 'resume-studio-export.png'), fullPage: true });

  // Career context uses confirmed resume facts; recording an export creates only a tracker draft.
  await page.locator('#careerContext').click();
  await page.waitForFunction(() => document.querySelector('#careerResult')?.textContent.includes('Confirmed skills available')
    || document.querySelector('#careerResult')?.textContent.includes('المهارات المؤكدة'));
  assert.ok((await page.locator('#careerResult').innerText()).length > 20);
  await page.locator('#linkApplication').click();
  await page.waitForFunction(() => document.querySelector('#status')?.textContent.includes('Recorded this resume version')
    || document.querySelector('#status')?.textContent.includes('سُجّلت نسخة السيرة'));
  const trackerResponse = await page.request.get(`${base}/api/tracker`);
  assert.equal(trackerResponse.status(), 200);
  const tracker = await trackerResponse.json();
  const linked = tracker.applications.filter(row => row.cv_file?.startsWith('resume:'));
  assert.equal(linked.length, 1, 'the exported resume version should be recorded once');
  assert.equal(linked[0].status, 'drafted');
  assert.match(linked[0].cv_file, /^resume:.+:r\d+:.+$/);
  assert.match(linked[0].notes, /no application was submitted/i);
  assert.equal(applicationRequests.some(request => /\/(?:submit|apply)(?:\/|\?|$)/i.test(request)), false,
    'recording must never submit an application');
  console.log('STEP confirmed career context and tracker draft link (no submission)');

  // Language direction, labels, and narrow/wide viewport overflow checks.
  await page.locator('#toggleLocale').click();
  assert.equal(await page.locator('html').getAttribute('lang'), 'en');
  assert.equal(await page.locator('html').getAttribute('dir'), 'ltr');
  assert.equal(await page.locator('#livePreview').getAttribute('dir'), 'ltr');
  await page.getByLabel('Email', { exact: true }).waitFor();
  const unlabeled = await page.locator('input:visible, textarea:visible, select:visible').evaluateAll(nodes => nodes
    .filter(node => node.type !== 'hidden' && !node.labels?.length && !node.getAttribute('aria-label') && !node.getAttribute('aria-labelledby'))
    .map(node => node.id || node.outerHTML.slice(0, 80)));
  assert.deepEqual(unlabeled, [], `visible form controls need accessible labels: ${unlabeled.join(', ')}`);
  const widths = [];
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 1000 }]) {
    await page.setViewportSize(viewport);
    await page.waitForTimeout(100);
    const width = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth }));
    widths.push({ viewport: viewport.width, ...width });
    assert.ok(width.document <= width.viewport + 1 && width.body <= width.viewport + 1,
      `horizontal overflow at ${viewport.width}px: ${JSON.stringify(width)}`);
    await page.screenshot({ path: path.join(screenshots, `resume-studio-${viewport.width}.png`), fullPage: true });
    await page.screenshot({ path: path.join(screenshots, `resume-studio-viewport-${viewport.width}.png`), fullPage: false });
  }
  assert.deepEqual(errors, [], `browser console/page errors: ${errors.join('\n')}`);
  const assertionCount = fs.readFileSync(__filename, 'utf8').match(/assert\.(?:equal|ok|match|deepEqual)\(/g)?.length || 0;
  console.log(JSON.stringify({ status: 'passed', checks: assertionCount, resume: 'blank/edit/import/analyze/tailor/restore/export/career-context/tracker-draft',
    download: path.relative(root, downloadPath), viewportWidths: widths, screenshots }, null, 2));
  await context.close();
  await browser.close();
}

main().catch(error => {
  console.error(error.stack || error);
  console.error(`fixture output:\n${serverOutput}`);
  process.exitCode = 1;
}).finally(async () => {
  if (browser) await browser.close().catch(() => {});
  server.kill('SIGTERM');
});

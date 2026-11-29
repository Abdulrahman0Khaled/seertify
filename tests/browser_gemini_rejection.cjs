/* Real Flask/UI/SQLite; real SDK; synthetic HTTP rejection, zero provider calls. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {chromium} = require(process.env.RESUME_PLAYWRIGHT_MODULE || 'playwright');
const root = path.resolve(__dirname, '..'), base = 'http://127.0.0.1:5147';
const out = path.join(process.env.BROWSER_ARTIFACT_ROOT || root, '.runtime/gemini-400-investigation');
fs.mkdirSync(out, {recursive:true});
const server = spawn(process.env.RESUME_BROWSER_PYTHON || 'python3', ['tests/resume_browser_server.py', '5147'], {
  cwd:root, env:{...process.env, PYTHONUNBUFFERED:'1', RESUME_BROWSER_LIVE_AI:'false', RESUME_BROWSER_GEMINI_OFFLINE_REJECTION:'true'}, stdio:['ignore','pipe','pipe']});
let log = '', browser;
server.stdout.on('data', value => log += value);
server.stderr.on('data', value => log += value);
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const report = {status:'running', provider_transport:'synthetic HTTP 400; no external connection', checks:[]};
async function main() {
  for(let i=0;i<100;i++) {
    try { if((await fetch(base + '/api/studio/capabilities')).ok) break; } catch {}
    if(server.exitCode !== null) throw Error(log);
    await sleep(200);
  }
  browser = await chromium.launch({headless:true, executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || '/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome', args:['--no-sandbox']});
  const page = await browser.newPage({viewport:{width:1600,height:1000}});
  page.setDefaultTimeout(30000);
  await page.goto(base + '/resume-studio/visual?new=1', {waitUntil:'networkidle'});
  await page.locator('[data-builder-start="conversation"]').click();
  await page.locator('[data-builder-path="document.language"]').selectOption('en');
  await page.locator('#builderUseProvider').check();
  await page.locator('#builderChatInput').fill('Name: Mira Synthetic; Summary: Built Python services.');
  const pending = page.waitForResponse(response => response.url().endsWith('/api/studio/builder/extract'));
  await page.locator('#builderSend').click();
  const response = await pending, failure = await response.json();
  assert.equal(response.status(), 503);
  assert.equal(failure.code, 'BUILDER_AI_UNAVAILABLE');
  assert.equal(failure.provider_code, 'upstream_bad_request');
  assert.equal(failure.proposals, undefined);
  assert.ok(await page.locator('#builderApplyAnswers').isHidden());
  assert.equal(await page.locator('[data-builder-proposal]').count(), 0);
  report.checks.push('Provider rejection reaches browser as a failure, with no local extraction presented as AI output');
  await page.locator('[data-builder-step="1"]').click();
  assert.equal(await page.locator('[data-builder-path="document.basics.name"]').inputValue(), '');
  await page.locator('[data-builder-path="document.basics.name"]').fill('Manual Synthetic');
  await page.locator('[data-builder-step="10"]').click();
  await page.locator('#builderFinish').click();
  await page.locator('#builderDialog').waitFor({state:'hidden'});
  await page.waitForFunction(() => window.visualStudio.document?.content.basics.name === 'Manual Synthetic');
  await page.reload({waitUntil:'networkidle'});
  await page.waitForFunction(() => window.visualStudio.document?.content.basics.name === 'Manual Synthetic');
  assert.equal((log.match(/OFFLINE_GEMINI_REJECTION/g) || []).length, 1);
  report.checks.push('Manual creation, canonical persistence and reload work after the rejection; only one doubled SDK attempt');
  await page.screenshot({path:path.join(out, 'offline-rejection-manual-recovery.png')});
  report.status = 'passed';
}
main().catch(error => { report.status='failed'; report.error=error.message; console.error(error.stack); process.exitCode=1; })
  .finally(async () => { fs.writeFileSync(path.join(out, 'browser-offline-rejection.json'), JSON.stringify(report,null,2)); console.log(JSON.stringify(report,null,2)); if(browser) await browser.close(); server.kill('SIGTERM'); });

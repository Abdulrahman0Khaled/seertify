// رحلات إضافية E05–E09: تقييم، مرشحات، محفوظات، المسار، لوحة الأوامر.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/journeys';
const BASE = 'http://127.0.0.1:5000';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

async function rec(browser, name, fn) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'ar-SA',
    recordVideo: { dir: OUT, size: { width: 1280, height: 800 } } });
  const page = await ctx.newPage();
  const steps = [];
  const note = s => steps.push(s);
  try {
    await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);
    note('login');
    await fn(page, note);
  } catch (e) { note('ERROR:' + String(e).slice(0, 100)); }
  const v = page.video();
  await ctx.close();
  const p = await v.path();
  const final = `${OUT}/${name}.webm`;
  fs.renameSync(p, final);
  return { name, file: final, bytes: fs.statSync(final).size, steps };
}

(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const out = [];

  out.push(await rec(b, 'E05-evaluate-job', async (p, note) => {
    await p.goto(BASE + '/app/jobs', { waitUntil: 'networkidle' }); note('jobs');
    const e = p.locator('button:has-text("تقييم"):visible').first();
    if (await e.count()) { await e.click(); await p.waitForTimeout(3500); note('evaluated'); }
    await p.waitForTimeout(1200);
  }));

  out.push(await rec(b, 'E06-filters', async (p, note) => {
    await p.goto(BASE + '/app/jobs', { waitUntil: 'networkidle' }); note('jobs');
    await p.locator('select[name=remote]').selectOption('1').catch(() => {}); await p.waitForTimeout(2000); note('remote');
    await p.locator('select[name=seniority]').selectOption('senior').catch(() => {}); await p.waitForTimeout(2000); note('senior');
    await p.locator('select[name=limit]').selectOption('20').catch(() => {}); await p.waitForTimeout(2000); note('limit20');
  }));

  out.push(await rec(b, 'E07-saved-tab', async (p, note) => {
    await p.goto(BASE + '/app/jobs?tab=saved', { waitUntil: 'networkidle' }); note('saved');
    const bm = p.locator('button[aria-pressed="true"]:visible').first();
    if (await bm.count()) { await bm.click(); await p.waitForTimeout(1800); note('unsaved'); }
    await p.waitForTimeout(1000);
  }));

  out.push(await rec(b, 'E08-career-tabs', async (p, note) => {
    for (const t of ['overview', 'skills', 'roadmap', 'paths', 'market', 'salary']) {
      await p.goto(`${BASE}/app/career?tab=${t}`, { waitUntil: 'networkidle' });
      await p.waitForTimeout(900); note(t);
    }
  }));

  out.push(await rec(b, 'E09-command-palette', async (p, note) => {
    await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' }); note('home');
    await p.keyboard.press('Control+k'); await p.waitForTimeout(700); note('palette');
    await p.keyboard.type('سير'); await p.waitForTimeout(900); note('query');
    await p.keyboard.press('Enter'); await p.waitForTimeout(1800); note('navigated:' + p.url().replace(BASE, ''));
  }));

  fs.writeFileSync(`${OUT}/journeys2.json`, JSON.stringify(out, null, 1));
  out.forEach(j => console.log(`${j.name}: ${(j.bytes / 1048576).toFixed(2)}MB ${j.steps.join('>')}`));
  await b.close();
})();

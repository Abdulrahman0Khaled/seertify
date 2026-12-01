// تسجيل رحلات مستخدم حقيقية (فيديو WebM) على الخدمة الفعلية.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/journeys';
const BASE = 'http://127.0.0.1:5000';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

async function session(browser, name, fn) {
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 }, locale: 'ar-SA',
    recordVideo: { dir: OUT, size: { width: 1280, height: 800 } },
  });
  const page = await ctx.newPage();
  const steps = [];
  const note = s => { steps.push(s); };
  try {
    await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
    await page.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);
    note('login');
    await fn(page, note);
  } catch (e) {
    note('ERROR: ' + String(e).slice(0, 120));
  }
  const video = page.video();
  await ctx.close();
  const path = await video.path();
  const final = `${OUT}/${name}.webm`;
  fs.renameSync(path, final);
  return { name, file: final, bytes: fs.statSync(final).size, steps };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const out = [];

  // E1: بحث → حفظ → تفاصيل → إضافة إلى طلباتي
  out.push(await session(b, 'E01-search-save-track', async (p, note) => {
    await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' }); note('home');
    await p.locator('a:has-text("الوظائف"):visible').first().click(); await p.waitForTimeout(2500); note('jobs');
    await p.locator('button[aria-pressed="false"]:visible').first().click(); await p.waitForTimeout(1800); note('save');
    await p.locator('a:has-text("فتح التفاصيل"):visible').first().click(); await p.waitForTimeout(2500); note('detail');
    const add = p.locator('#jobs-detail button:has-text("إضافة إلى طلباتي")').first();
    try { await add.waitFor({ state: 'visible', timeout: 9000 }); await add.click(); await p.waitForTimeout(2200); note('added-to-tracker'); }
    catch { note('add-not-found'); }
    await p.waitForTimeout(1200);
  }));

  // E2: سيري → إنشاء → فحص ATS
  out.push(await session(b, 'E02-resume-create-ats', async (p, note) => {
    await p.goto(BASE + '/app/resumes', { waitUntil: 'networkidle' }); note('resumes');
    const create = p.locator('#resume-create'); if (await create.count()) { await create.click(); await p.waitForTimeout(3000); note('created'); }
    const ats = p.locator('button:has-text("فحص ATS")').first();
    if (await ats.count()) { await ats.click(); await p.waitForTimeout(2500); note('ats'); }
    await p.waitForTimeout(1000);
  }));

  // E3: طلباتي → تغيير حالة → مسار مهني
  out.push(await session(b, 'E03-applications-status', async (p, note) => {
    await p.goto(BASE + '/app/applications', { waitUntil: 'networkidle' }); note('applications');
    const sel = p.locator('select').first();
    if (await sel.count()) { await sel.selectOption({ index: 1 }).catch(() => {}); await p.waitForTimeout(1800); note('status-changed'); }
    await p.goto(BASE + '/app/career?tab=skills', { waitUntil: 'networkidle' }); note('career-skills');
    await p.waitForTimeout(1500);
  }));

  // E4: إعدادات → تغيير المظهر واللغة → الرئيسية
  out.push(await session(b, 'E04-settings-theme', async (p, note) => {
    await p.goto(BASE + '/app/settings', { waitUntil: 'networkidle' }); note('settings');
    const theme = p.locator('select[name*=theme], select[name*=dark], input[type=radio][value*=dark]').first();
    if (await theme.count()) { await theme.click().catch(() => {}); await p.waitForTimeout(1500); note('theme-changed'); }
    await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' }); note('home-again');
    await p.waitForTimeout(1200);
  }));

  fs.writeFileSync(`${OUT}/journeys.json`, JSON.stringify(out, null, 1));
  out.forEach(j => console.log(`${j.name}: ${(j.bytes / 1024 / 1024).toFixed(2)}MB steps=${j.steps.join('>')}`));
  await b.close();
})();

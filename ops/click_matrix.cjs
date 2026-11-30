// G4 — مصفوفة الضغطات الفعلية: من الرئيسية إلى كل هدف أساسي، على الكمبيوتر والجوال.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const BASE = process.env.BASE || 'http://127.0.0.1:5099';
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/click-matrix.json';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

const TARGETS = [
  { name: 'الرئيسية', label: 'الرئيسية', expect: '/app/home' },
  { name: 'الفرص', label: 'الوظائف', expect: '/app/jobs' },
  { name: 'السير الذاتية', label: 'السير الذاتية', expect: '/app/resumes' },
  { name: 'طلباتي', label: 'طلباتي', expect: '/app/applications' },
  { name: 'المسار المهني', label: 'المسار المهني', expect: '/app/career' },
  { name: 'الملف الشخصي', label: 'الملف الشخصي', expect: '/app/profile' },
  { name: 'الإعدادات', label: 'الإعدادات', expect: '/app/settings' },
];

(async () => {
  const out = [];
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  for (const [w, tag] of [[1440, 'desktop'], [390, 'mobile']]) {
    const ctx = await b.newContext({ viewport: { width: w, height: 900 }, locale: 'ar-SA', isMobile: w < 500, hasTouch: w < 500 });
    const p = await ctx.newPage();
    await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
    await p.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);

    for (const t of TARGETS) {
      await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' });
      let clicks = 0, ok = false;
      const link = p.locator(`a:has-text("${t.label}"):visible`).first();
      if (await link.count()) {
        await link.click(); clicks++;
        await p.waitForTimeout(900);
        ok = p.url().includes(t.expect);
      }
      if (!ok) {
        // مسار ثانٍ مسموح: قائمة الحساب
        const acct = p.locator('[data-account-menu], header button:visible').first();
        if (await acct.count()) {
          await acct.click(); await p.waitForTimeout(500); clicks++;
          const inMenu = p.locator(`a:has-text("${t.label}"):visible`).first();
          if (await inMenu.count()) { await inMenu.click(); clicks++; await p.waitForTimeout(900); ok = p.url().includes(t.expect); }
        }
      }
      out.push({ viewport: tag, target: t.name, clicks, landed: p.url().replace(BASE, ''), expected: t.expect, pass: ok });
    }

    // حفظ وظيفة بضغطة واحدة من قائمة الفرص — الحقيقة من /api/bookmarks
    await p.goto(BASE + '/app/jobs', { waitUntil: 'networkidle' });
    const bmCount = () => p.evaluate(async () => { const r = await fetch('/api/bookmarks'); const j = await r.json(); const v = j.bookmarks || j.items || j; return Array.isArray(v) ? v.length : -1; });
    const save = p.locator('button[aria-pressed="false"]:visible').first();
    if (await save.count()) {
      const before = await bmCount();
      await save.click(); await p.waitForTimeout(1800);
      const after = await bmCount();
      out.push({ viewport: tag, target: 'حفظ وظيفة', clicks: 1, bookmarks_before: before, bookmarks_after: after, pass: after === before + 1 });
    } else out.push({ viewport: tag, target: 'حفظ وظيفة', clicks: null, pass: false, note: 'لا زر حفظ غير محفوظ' });

    // المساعد من الرأس — يفتح لوحة حلوارية (ليس رابطًا)
    await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' });
    const assist = p.locator('button:has-text("المساعد"):visible, a:has-text("المساعد"):visible').first();
    let aClicks = 0, opened = false;
    if (await assist.count()) {
      await assist.click(); aClicks++; await p.waitForTimeout(1200);
      opened = await p.evaluate(() => { const d = document.querySelector('#assistant-drawer'); return !!d && (d.open === true || d.offsetParent !== null); });
      await p.keyboard.press('Escape').catch(() => {});
    }
    out.push({ viewport: tag, target: 'المساعد', clicks: aClicks, drawer_opened: opened, pass: aClicks <= 1 && opened });
    await ctx.close();
  }
  fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
  const bad = out.filter(r => !r.pass);
  console.log(`rows=${out.length} pass=${out.length - bad.length} fail=${bad.length}`);
  bad.slice(0, 6).forEach(r => console.log('FAIL', JSON.stringify(r)));
  await b.close();
})();

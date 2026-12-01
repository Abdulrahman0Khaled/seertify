// جرد كل العناصر التفاعلية الظاهرة في صفحات v2 (لأجل مصفوفة التغطية).
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const BASE = 'http://127.0.0.1:5000';
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/v2-inventory.json';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };
const PAGES = ['/app/home', '/app/jobs', '/app/jobs?tab=saved', '/app/resumes', '/app/applications',
  '/app/career?tab=overview', '/app/career?tab=skills', '/app/career?tab=roadmap',
  '/app/career?tab=paths', '/app/career?tab=market', '/app/career?tab=salary',
  '/app/profile', '/app/settings', '/app/admin',
  // صفحات قديمة محفوظة كما هي (تُحتسب تغطيتها إن كانت تُصيَّر فعليًا)
  '/preview/search', '/preview/bookmarks', '/preview/tracker', '/preview/evaluator',
  '/preview/salary', '/preview/career', '/preview/profile', '/preview/admin',
  '/resume-studio/visual?design=orbit',
  // الواجهة القديمة ما زالت قائمة (تُحتسب وظائفها محفوظة لا مفقودة)
  '/', '/?tab=profile', '/?tab=career', '/?tab=evaluator', '/?tab=tracker'];

(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'ar-SA' });
  const p = await ctx.newPage();
  await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await p.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);

  const result = {};
  for (const path of PAGES) {
    await p.goto(BASE + path, { waitUntil: 'networkidle' });
    await p.waitForTimeout(1200);
    result[path] = await p.evaluate(() => {
      const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
      const items = [];
      document.querySelectorAll('a,button,input,select,textarea,[role=button]').forEach(el => {
        if (!vis(el)) return;
        const label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').replace(/\s+/g, ' ').trim();
        if (!label) return;
        items.push({ tag: el.tagName.toLowerCase(), id: el.id || '', label: label.slice(0, 90), href: (el.getAttribute('href') || '').slice(0, 80) });
      });
      return items;
    });
  }
  // الواجهة القديمة: تبويبات تُصيَّر عبر JS
  for (const tab of ['search','bookmarks','tracker','evaluator','salary','career','profile','admin']) {
    try {
      await p.goto(BASE + '/', { waitUntil: 'networkidle' });
      await p.evaluate(t => window.switchTab?.(t), tab);
      await p.waitForTimeout(1800);
      result['legacy-tab:' + tab] = await p.evaluate(() => {
        const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
        const items = [];
        document.querySelectorAll('a,button,input,select,textarea,[role=button]').forEach(el => {
          if (!vis(el)) return;
          const label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').replace(/\s+/g, ' ').trim();
          if (!label && !el.id) return;
          items.push({ tag: el.tagName.toLowerCase(), id: el.id || '', label: (label || el.id).slice(0, 90), href: (el.getAttribute('href') || '').slice(0, 80) });
        });
        return items;
      });
    } catch (e) { result['legacy-tab:' + tab] = []; }
  }
  fs.writeFileSync(OUT, JSON.stringify(result, null, 1));
  const total = Object.values(result).reduce((s, v) => s + v.length, 0);
  console.log(`pages=${Object.keys(result).length} items=${total}`);
  await b.close();
})();

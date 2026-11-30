// تحقق بصري لصفحات v2 على ثلاثة عروض + فحص وظيفي للفرص.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const BASE = process.env.BASE || 'http://127.0.0.1:5099';
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/after';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const widths = [[1440, 'desktop'], [1024, 'tablet'], [390, 'mobile']];
  const results = [];

  for (const [w, tag] of widths) {
    const ctx = await b.newContext({ viewport: { width: w, height: 900 }, locale: 'ar-SA', isMobile: w < 500, hasTouch: w < 500 });
    const p = await ctx.newPage();
    await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
    await p.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);
    for (const path of ['/app/home', '/app/jobs', '/app/jobs?tab=saved']) {
      const r = await p.goto(BASE + path, { waitUntil: 'networkidle' });
      const m = await p.evaluate(() => ({
        hscroll: document.body.scrollWidth - window.innerWidth,
        cards: document.querySelectorAll('[data-job-card], article, .v2-job-card').length,
        h1: document.querySelector('h1')?.innerText.trim().slice(0, 30) || '',
        bottomNav: !!document.querySelector('[data-v2-bottomnav], nav[data-v2-nav="bottom"]'),
        navVisible: (() => { const n = document.querySelector('[data-v2-nav]'); if (!n) return false; const b = n.getBoundingClientRect(); return b.width > 0; })(),
      }));
      const name = `${tag}${path.replace(/[/?=&]/g, '_')}.png`;
      await p.screenshot({ path: `${OUT}/${name}`, fullPage: false });
      results.push({ width: w, path, status: r.status(), ...m, shot: name });
      console.log(`${w}px ${path} → ${r.status()} cards=${m.cards} hscroll=${m.hscroll} bottomNav=${m.bottomNav}`);
    }
    await ctx.close();
  }
  fs.writeFileSync(`${OUT}/responsive.json`, JSON.stringify(results, null, 1));
  await b.close();
})();

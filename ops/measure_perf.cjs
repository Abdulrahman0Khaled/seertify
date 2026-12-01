// قياس أداء مختبري حقيقي: زمن التحميل، حجم HTML/JS، زمن /api/search.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const BASE = process.env.BASE;
const LABEL = process.env.LABEL || 'app';
const OUT = process.env.OUT || '/tmp/metrics.json';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 } });
  const p = await ctx.newPage();
  let bytes = 0, reqs = 0;
  p.on('response', async r => { reqs++; try { const l = r.headers()['content-length']; if (l) bytes += Number(l); } catch {} });

  await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await p.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);

  const measure = async (path) => {
    bytes = 0; reqs = 0;
    const t0 = Date.now();
    await p.goto(BASE + path, { waitUntil: 'networkidle' });
    const dcl = Date.now() - t0;
    await p.waitForTimeout(800);
    const perf = await p.evaluate(() => {
      const n = performance.getEntriesByType('navigation')[0] || {};
      return {
        html: document.documentElement.outerHTML.length,
        dcl: Math.round(n.domContentLoadedEventEnd || 0),
        load: Math.round(n.loadEventEnd || 0),
        nodes: document.getElementsByTagName('*').length,
        js: [...document.scripts].reduce((s, x) => s + (x.src ? 1 : 0), 0),
        res_bytes: Math.round(performance.getEntriesByType('resource').reduce((a, r) => a + (r.transferSize || 0), 0) / 1024),
        res_count: performance.getEntriesByType('resource').length,
      };
    });
    return { path, wall_ms: dcl, ...perf, requests: reqs, header_kb: Math.round(bytes / 1024) };
  };

  const pages = process.env.PAGES ? process.env.PAGES.split(',') : ['/'];
  const rows = [];
  for (const path of pages) rows.push(await measure(path));

  // زمن /api/search ثلاث مرات
  const lat = [];
  for (let i = 0; i < 3; i++) {
    const r = await p.evaluate(async () => {
      const t = performance.now();
      const res = await fetch('/api/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ roles: ['AI Engineer'], locations: ['Riyadh'] }) });
      return { ms: Math.round(performance.now() - t), status: res.status, n: (await res.json().catch(() => ({})))?.jobs?.length ?? -1 };
    });
    lat.push(r);
  }
  const out = { label: LABEL, base: BASE, taken_at: new Date().toISOString(), pages: rows, search_api: lat };
  fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out, null, 1).slice(0, 1200));
  await b.close();
})();

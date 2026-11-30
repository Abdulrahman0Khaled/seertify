// تحقق حقيقي من مسارات /app/* بمتصفح + لقطات.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const BASE = process.env.BASE || 'http://127.0.0.1:5099';
const OUT = process.env.OUT || '/home/ubuntu/seertify/evidence/ux-v2/after';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'ar-SA' });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text().slice(0, 120)); });

  await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await p.evaluate(async u => {
    const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) });
    return r.status;
  }, USER);

  const routes = ['/app/home', '/app/jobs', '/app/resumes', '/app/applications', '/app/career', '/app/profile', '/app/settings', '/app/admin'];
  const res = [];
  for (const r of routes) {
    const resp = await p.goto(BASE + r, { waitUntil: 'networkidle' });
    const info = await p.evaluate(() => ({
      title: document.title,
      h1: document.querySelector('h1')?.innerText?.trim().slice(0, 60) || '',
      nav: document.querySelectorAll('[data-v2-nav] a, nav a').length,
      hasPalette: !!document.querySelector('[data-command-palette], #v2CommandPalette, dialog'),
      bodyW: document.body.scrollWidth,
      winW: window.innerWidth,
    }));
    const file = `${OUT}/v2-${r.replace(/[/]/g, '_').replace(/^_app_/, '')}.png`;
    await p.screenshot({ path: file, fullPage: true });
    res.push({ route: r, status: resp.status(), ...info, file });
    console.log(`${resp.status()} ${r} nav=${info.nav} h1="${info.h1}" hscroll=${info.bodyW > info.winW}`);
  }
  // command palette
  await p.goto(BASE + '/app/home', { waitUntil: 'networkidle' });
  await p.keyboard.press('Control+k');
  await p.waitForTimeout(600);
  const pal = await p.evaluate(() => {
    const d = document.querySelector('dialog[open], [role=dialog]:not([hidden])');
    if (!d) return { open: false };
    const input = d.querySelector('input');
    return { open: true, hasInput: !!input, focused: document.activeElement === input, rect: d.getBoundingClientRect().width };
  });
  await p.screenshot({ path: `${OUT}/v2-command-palette.png` });
  console.log('palette:', JSON.stringify(pal));
  fs.writeFileSync(`${OUT}/verify.json`, JSON.stringify({ res, pal, errs: errs.slice(0, 10) }, null, 1));
  await b.close();
})();

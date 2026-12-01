// G4 — فحص WCAG آلي (axe-core) على صفحات v2، مع حفظ النتائج الخام.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const path = require('path');
const BASE = process.env.BASE || 'http://127.0.0.1:5099';
const OUT = '/home/ubuntu/seertify/evidence/ux-v2/axe.json';
const AXE = fs.readFileSync('/home/ubuntu/seertify/tests/node_modules/axe-core/axe.min.js', 'utf8');
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };
const PAGES = ['/app/home', '/app/jobs', '/app/resumes', '/app/applications', '/app/career', '/app/profile', '/app/settings'];

(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'ar-SA' });
  const p = await ctx.newPage();
  await p.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await p.evaluate(async u => fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) }), USER);

  const all = [];
  for (const path of PAGES) {
    await p.goto(BASE + path, { waitUntil: 'networkidle' });
    await p.addScriptTag({ content: AXE });
    const res = await p.evaluate(async () => {
      const r = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] } });
      return {
        violations: r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, help: v.help.slice(0, 80), sample: v.nodes[0]?.target?.join(' ') || '' })),
        passes: r.passes.length,
        incomplete: r.incomplete.length,
      };
    });
    all.push({ path, ...res });
    console.log(`${path} → violations=${res.violations.length} (${res.violations.map(v => v.id).join(',') || 'none'})`);
  }
  fs.writeFileSync(OUT, JSON.stringify(all, null, 1));
  const total = all.reduce((s, r) => s + r.violations.length, 0);
  console.log(`TOTAL violations=${total} across ${all.length} pages`);
  await b.close();
})();

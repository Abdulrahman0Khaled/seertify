// يلتقط صور كل واجهة + جرد كل زر/رابط/حقل ظاهر في الصفحة.
const { chromium } = require('/home/ubuntu/seertify/tests/node_modules/@playwright/test');
const fs = require('fs');
const path = require('path');

const OUT = '/home/ubuntu/seertify/docs/ui-tour';
const BASE = 'http://127.0.0.1:5000';
const USER = { username: 'perf.cold@example.com', password: 'Cold.Perf-2026!x' };

const TABS = ['search', 'bookmarks', 'tracker', 'evaluator', 'salary', 'career', 'profile', 'admin'];

const PAGES = [
  { slug: 'home-search', url: '/', wait: '#searchPortal' },
  ...TABS.slice(1).map(t => ({ slug: 'tab-' + t, url: '/', tab: t, wait: '#content-' + t })),
  { slug: 'resume-studio', url: '/resume-studio/visual?design=orbit', wait: 'body' },
  { slug: 'preview-orbit-search', url: '/preview/search', wait: 'body' },
  { slug: 'preview-orbit-tracker', url: '/preview/tracker', wait: 'body' },
  { slug: 'admin-ai-costs', url: '/admin/ai-costs', wait: 'body' },
  { slug: 'privacy', url: '/privacy.html', wait: 'body' },
  { slug: 'terms', url: '/terms.html', wait: 'body' },
];

const INVENTORY = () => {
  const seen = new Set();
  const rows = [];
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.05;
  };
  const selector = 'button, a[href], input[type=submit], input[type=button], [role=button], input:not([type=hidden]), select, textarea';
  document.querySelectorAll(selector).forEach(el => {
    if (!visible(el)) return;
    const label = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 90);
    const key = el.tagName + '|' + (el.id || '') + '|' + label;
    if (seen.has(key)) return;
    seen.add(key);
    rows.push({
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      name: el.getAttribute('name') || '',
      type: el.getAttribute('type') || '',
      label,
      onclick: (el.getAttribute('onclick') || '').slice(0, 120),
      href: (el.getAttribute('href') || '').slice(0, 120),
      aria: el.getAttribute('aria-label') || '',
      role: el.getAttribute('role') || '',
    });
  });
  return rows;
};

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox', '--lang=ar'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1.5, locale: 'ar-SA' });
  const page = await ctx.newPage();

  // تسجيل دخول حقيقي
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.evaluate(async (u) => {
    await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(u) });
  }, USER);

  const report = [];
  for (const p of PAGES) {
    try {
      await page.goto(BASE + p.url, { waitUntil: 'networkidle', timeout: 45000 });
      if (p.tab) {
        await page.evaluate(t => window.switchTab?.(t), p.tab);
        await page.waitForTimeout(1200);
      }
      await page.waitForTimeout(1500);
      const file = path.join(OUT, p.slug + '.png');
      await page.screenshot({ path: file, fullPage: true });
      const items = await page.evaluate(INVENTORY);
      report.push({ ...p, file, title: await page.title(), items });
      console.log(`OK ${p.slug} → ${items.length} controls`);
    } catch (e) {
      console.log(`FAIL ${p.slug}: ${String(e).slice(0, 120)}`);
      report.push({ ...p, error: String(e).slice(0, 200), items: [] });
    }
  }
  fs.writeFileSync(path.join(OUT, 'inventory.json'), JSON.stringify(report, null, 1));
  await browser.close();
  console.log('pages:', report.length, 'pngs:', report.filter(r => r.file).length);
})();

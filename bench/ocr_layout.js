// Render two-column and table layouts (AR + EN) and OCR them with the
// production settings. Writes /tmp/ocr_layout.json
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const PAGES = [
  {
    cls: 'two_col_ar', rtl: true,
    html: `<h2>السيرة الذاتية</h2>
      <div style="display:flex;gap:40px">
        <div style="flex:1"><h3>الخبرة</h3><p>مهندس بيانات أول في شركة الاتصالات</p><p>مطور برمجيات في شركة التقنية</p></div>
        <div style="flex:1"><h3>التعليم</h3><p>بكالوريوس علوم الحاسب 2016</p><p>شهادة PMP 2021</p></div>
      </div>`
  },
  {
    cls: 'two_col_en', rtl: false,
    html: `<h2>Resume</h2>
      <div style="display:flex;gap:40px">
        <div style="flex:1"><h3>Experience</h3><p>Senior data engineer at Telecom</p><p>Software developer at Tech</p></div>
        <div style="flex:1"><h3>Education</h3><p>BSc Computer Science 2016</p><p>PMP certified 2021</p></div>
      </div>`
  },
  {
    cls: 'table_ar', rtl: true,
    html: `<h2>الجلسات التدريبية</h2>
      <table border="1" cellpadding="10" style="border-collapse:collapse;font-size:20px">
        <tr><th>الجلسة</th><th>المدة</th><th>الشهادة</th></tr>
        <tr><td>إدارة المشاريع</td><td>40 ساعة</td><td>PMP</td></tr>
        <tr><td>الأمن السيبراني</td><td>32 ساعة</td><td>CISSP</td></tr>
      </table>`
  },
  {
    cls: 'table_en', rtl: false,
    html: `<h2>Training sessions</h2>
      <table border="1" cellpadding="10" style="border-collapse:collapse;font-size:20px">
        <tr><th>Session</th><th>Hours</th><th>Certificate</th></tr>
        <tr><td>Project management</td><td>40</td><td>PMP</td></tr>
        <tr><td>Cyber security</td><td>32</td><td>CISSP</td></tr>
      </table>`
  }
];

const wrap = (p) => `<!doctype html><html lang="${p.rtl ? 'ar' : 'en'}" dir="${p.rtl ? 'rtl' : 'ltr'}">
  <body style="margin:40px;background:#fff;color:#000;font-family:'DejaVu Sans',sans-serif;font-size:22px;line-height:1.8">
  ${p.html}</body></html>`;

(async () => {
  const tmp = fs.mkdtempSync('/tmp/ocrlayout-');
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const page = await browser.newPage({ viewport: { width: 1240, height: 1000 }, deviceScaleFactor: 2 });
  const out = [];
  for (const [i, p] of PAGES.entries()) {
    await page.setContent(wrap(p), { waitUntil: 'load' });
    const img = path.join(tmp, `l${i}.png`);
    await page.screenshot({ path: img, fullPage: true });
    let hyp = '';
    try { hyp = execFileSync('tesseract', [img, 'stdout', '-l', 'ara+eng', '--psm', '3'], { encoding: 'utf8' }); } catch (e) {}
    out.push({ cls: p.cls, img, hyp });
  }
  await browser.close();
  fs.writeFileSync('/tmp/ocr_layout.json', JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ pages: out.length }));
})();

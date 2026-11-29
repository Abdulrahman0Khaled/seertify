// Generate text-layer PDFs (2-column AR/EN + table AR/EN) for layout testing.
// Writes /tmp/pdf_layout/*.pdf
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const PAGES = [
  { name: 'two_col_ar', rtl: true, html: `
      <h2 style="margin:0 0 20px">السيرة الذاتية</h2>
      <div style="display:flex;gap:40px">
        <div style="flex:1"><h3>الخبرة</h3><p>مهندس بيانات أول في شركة الاتصالات</p><p>مطور برمجيات في شركة التقنية</p></div>
        <div style="flex:1"><h3>التعليم</h3><p>بكالوريوس علوم الحاسب 2016</p><p>شهادة PMP 2021</p></div>
      </div>` },
  { name: 'two_col_en', rtl: false, html: `
      <h2 style="margin:0 0 20px">Resume</h2>
      <div style="display:flex;gap:40px">
        <div style="flex:1"><h3>Experience</h3><p>Senior data engineer at Telecom</p><p>Software developer at Tech</p></div>
        <div style="flex:1"><h3>Education</h3><p>BSc Computer Science 2016</p><p>PMP certified 2021</p></div>
      </div>` },
  { name: 'table_ar', rtl: true, html: `
      <h2>الجلسات التدريبية</h2>
      <table border="1" cellpadding="10" style="border-collapse:collapse;font-size:16px">
        <tr><th>الجلسة</th><th>المدة</th><th>الشهادة</th></tr>
        <tr><td>إدارة المشاريع</td><td>40 ساعة</td><td>PMP</td></tr>
        <tr><td>الأمن السيبراني</td><td>32 ساعة</td><td>CISSP</td></tr>
      </table>` },
  { name: 'table_en', rtl: false, html: `
      <h2>Training sessions</h2>
      <table border="1" cellpadding="10" style="border-collapse:collapse;font-size:16px">
        <tr><th>Session</th><th>Hours</th><th>Certificate</th></tr>
        <tr><td>Project management</td><td>40</td><td>PMP</td></tr>
        <tr><td>Cyber security</td><td>32</td><td>CISSP</td></tr>
      </table>` },
];

const wrap = (p) => `<!doctype html><html lang="${p.rtl ? 'ar' : 'en'}" dir="${p.rtl ? 'rtl' : 'ltr'}">
  <body style="margin:40px;font-family:'DejaVu Sans',sans-serif;font-size:16px;line-height:1.9">${p.html}</body></html>`;

(async () => {
  const dir = '/tmp/pdf_layout';
  fs.mkdirSync(dir, { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const page = await browser.newPage();
  const out = [];
  for (const p of PAGES) {
    await page.setContent(wrap(p), { waitUntil: 'load' });
    const file = path.join(dir, `${p.name}.pdf`);
    await page.pdf({ path: file, format: 'A4', printBackground: true });
    out.push({ name: p.name, file, rtl: p.rtl });
  }
  await browser.close();
  fs.writeFileSync(path.join(dir, 'index.json'), JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ pdfs: out.length }));
})();

// Eight table variants with ground truth (for cell-level accuracy).
// Writes /tmp/pdf_tables/*.pdf and truth.json
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const T = [
  { name: 'ar_courses', rtl: true, cols: ['الجلسة', 'المدة', 'الشهادة'],
    rows: [['إدارة المشاريع', '40 ساعة', 'PMP'], ['الأمن السيبراني', '32 ساعة', 'CISSP'], ['تحليل البيانات', '24 ساعة', 'Google']] },
  { name: 'ar_salary', rtl: true, cols: ['الوظيفة', 'الشركة', 'الراتب'],
    rows: [['مهندس بيانات', 'شركة الاتصالات', '18000 ريال'], ['محلل مالي', 'بنك الرياض', '14500 ريال']] },
  { name: 'ar_two_col', rtl: true, cols: ['المهارة', 'المستوى'],
    rows: [['Python', 'متقدم'], ['SQL', 'متقدم'], ['Tableau', 'متوسط']] },
  { name: 'ar_mixed', rtl: true, cols: ['الدورة', 'الساعات', 'الجهة'],
    rows: [['AWS Solutions Architect', '40', 'Amazon'], ['إدارة المشاريع', '35', 'PMI']] },
  { name: 'ar_empty_cell', rtl: true, cols: ['الشهادة', 'السنة', 'الجهة'],
    rows: [['PMP', '2021', ''], ['CISSP', '', 'ISC2']] },
  { name: 'en_courses', rtl: false, cols: ['Session', 'Hours', 'Certificate'],
    rows: [['Project management', '40', 'PMP'], ['Cyber security', '32', 'CISSP']] },
  { name: 'en_numeric', rtl: false, cols: ['Role', 'Company', 'Salary'],
    rows: [['Data engineer', 'Telecom', '18000 SAR'], ['Financial analyst', 'Riyadh Bank', '14500 SAR']] },
  { name: 'ar_experience', rtl: true, cols: ['الفترة', 'المنصب', 'الشركة'],
    rows: [['2019 - 2021', 'مهندس بيانات', 'STC'], ['2021 - الآن', 'قائد فريق', 'Aramco']] },
];

const wrap = (t) => `<!doctype html><html lang="${t.rtl ? 'ar' : 'en'}" dir="${t.rtl ? 'rtl' : 'ltr'}">
<body style="margin:40px;font-family:'DejaVu Sans',sans-serif;font-size:16px">
<h2>${t.rtl ? 'جدول' : 'Table'}</h2>
<table border="1" cellpadding="10" style="border-collapse:collapse">
<tr>${t.cols.map(c => `<th>${c}</th>`).join('')}</tr>
${t.rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}
</table></body></html>`;

(async () => {
  const dir = '/tmp/pdf_tables';
  fs.mkdirSync(dir, { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const page = await browser.newPage();
  const truth = [];
  for (const t of T) {
    await page.setContent(wrap(t), { waitUntil: 'load' });
    const file = path.join(dir, `${t.name}.pdf`);
    await page.pdf({ path: file, format: 'A4', printBackground: true });
    truth.push({ name: t.name, rtl: t.rtl, rows: [t.cols, ...t.rows] });
  }
  await browser.close();
  fs.writeFileSync(path.join(dir, 'truth.json'), JSON.stringify(truth, null, 1));
  console.log(JSON.stringify({ pdfs: truth.length }));
})();

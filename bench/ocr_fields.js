// Render field-rich mixed pages (email, phone, date, company, certificate)
// and OCR them with Tesseract. Writes /tmp/ocr_fields.json.
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const LINES = [
  "البريد الإلكتروني: abdulrahman@example.com والهاتف +966 55 123 4567",
  "تاريخ التخرج 12/06/2019 وحاصل على شهادة PMP من عام 2021",
  "عملت في شركة Saudi Aramco ثم في STC لمدة 4 سنوات",
  "رابط الملف linkedin.com/in/abdulrahman ومحفظة github.com/example",
  "خبرة في Kubernetes و Docker مع راتب 18000 ريال",
  "شهادة AWS Solutions Architect ودورة CISSP المعتمدة",
];

function html(text) {
  const rows = Array.from({ length: 6 }, (_, i) => `<p>${text} — ${i + 1}</p>`).join('');
  return `<!doctype html><html lang="ar" dir="rtl">
  <body style="margin:40px;background:#fff;color:#000;font-family:'DejaVu Sans',sans-serif">
  <style>p{margin:0 0 14px;font-size:22px;line-height:1.9}</style>${rows}</body></html>`;
}

(async () => {
  const tmp = fs.mkdtempSync('/tmp/ocrfields-');
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const page = await browser.newPage({ viewport: { width: 1240, height: 1754 }, deviceScaleFactor: 2 });
  const out = [];
  let i = 0;
  for (const text of LINES) {
    await page.setContent(html(text), { waitUntil: 'load' });
    const img = path.join(tmp, `f${i}.png`);
    await page.screenshot({ path: img, fullPage: true });
    let hyp = '';
    try {
      hyp = execFileSync('tesseract', [img, 'stdout', '-l', 'ara+eng', '--psm', '6'], { encoding: 'utf8' });
    } catch (e) { hyp = ''; }
    out.push({ cls: 'fields', ref: text, hyp });
    i++;
  }
  await browser.close();
  fs.writeFileSync('/tmp/ocr_fields.json', JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ pages: out.length }));
})();

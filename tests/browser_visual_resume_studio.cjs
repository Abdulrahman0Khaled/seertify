/* Real Chromium verification against the isolated authenticated Flask fixture.
   No production profile, credentials, document, provider calls, or network CDN. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {spawn,execFileSync}=require('node:child_process');
const playwright = require(process.env.RESUME_PLAYWRIGHT_MODULE || 'playwright');
const root=path.resolve(__dirname,'..'),python=process.env.RESUME_BROWSER_PYTHON||path.join(root,'.runtime/resume-venv/bin/python');
// The production template loads the bundle, so always verify the current source.
execFileSync(process.execPath,[path.join(root,'static/visual-studio/build.mjs')],{cwd:path.join(root,'static/visual-studio'),stdio:'pipe'});
const port=Number(process.env.STUDIO_BROWSER_PORT||5133),base=`http://127.0.0.1:${port}`;
const out=path.join(process.env.BROWSER_ARTIFACT_ROOT || root,'.runtime/visual-studio-verification');fs.mkdirSync(out,{recursive:true});
execFileSync(python,['-c',`from pathlib import Path
from tests.verify_visual_documents import fixture, make_png
from studio_model import from_resume
from studio_documents import render_studio_document
import os
p=Path(os.environ.get('BROWSER_ARTIFACT_ROOT', '.'))/'.runtime/visual-studio-verification'
doc=from_resume(fixture('en'),'f'*32)
for fmt in ['pdf','docx']: (p/('synthetic.'+fmt)).write_bytes(render_studio_document(doc,fmt)['blob'])
(p/'synthetic-ar.pdf').write_bytes(render_studio_document(from_resume(fixture('ar'),'e'*32),'pdf')['blob'])
(p/'synthetic.png').write_bytes(make_png())`],{cwd:root});
const server=spawn(python,['tests/resume_browser_server.py',String(port)],{cwd:root,env:{...process.env,PYTHONUNBUFFERED:'1'},stdio:['ignore','pipe','pipe']});let serverLog='';server.stdout.on('data',c=>serverLog+=c);server.stderr.on('data',c=>serverLog+=c);
let browser;const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function main(){
 for(let n=0;n<100;n++){try{if((await fetch(`${base}/api/studio/capabilities`)).ok)break;}catch{}if(server.exitCode!==null)throw new Error(serverLog);await sleep(200);}
 browser=await playwright.chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||'/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome',args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1536,height:1000},acceptDownloads:true});page.setDefaultTimeout(30000);const errors=[],responses=[],responseChecks=[],expectedRenderBackpressure=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&!(/\/renders/.test(m.location().url)&&/\b(409|429)\b/.test(m.text())))errors.push(m.text());});
 page.on('response',r=>{if(r.status()>=400)responseChecks.push((async()=>{const text=await r.text();let data={};try{data=JSON.parse(text);}catch{}
  const render=/\/renders$/.test(new URL(r.url()).pathname)&&r.request().method()==='POST';
  if(render&&((r.status()===409&&data.code==='VERSION_CONFLICT')||(r.status()===429&&data.code==='RENDER_QUEUE_FULL'&&r.headers()['retry-after']))){expectedRenderBackpressure.push({status:r.status(),code:data.code});return;}
  responses.push(`${r.status()} ${r.url()}`);console.log('HTTP ERROR',r.status(),text);
 })());});
 async function saved(){await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy')&&window.visualStudio?.pendingCount===0&&document.querySelector('#saveState').textContent.includes('محفوظ'));await sleep(150);}
 async function state(){return page.evaluate(()=>window.visualStudio.document);}
 async function newGuided(){await page.locator('#newDocument').click();await page.locator('[data-builder-start=questions]').click();await page.locator('[data-builder-step="1"]').click();await page.locator('[data-builder-path="document.basics.name"]').fill('اسم تجريبي');await page.locator('[data-builder-path="document.basics.label"]').fill('مهندسة برمجيات');await page.locator('[data-builder-step="10"]').click();await page.locator('#builderFinish').click();await page.locator('#builderDialog').waitFor({state:'hidden'});await saved();await page.evaluate(()=>document.querySelectorAll('[data-drawer]').forEach(el=>el.open=true));}
 await page.goto(`${base}/resume-studio/visual`,{waitUntil:'networkidle'});await page.locator('#emptyState h1').waitFor();assert.equal(await page.locator('.template-card').count(),20);
 await newGuided();
 let doc=await state(),id=doc.document_id;const heading=doc.elements.find(el=>el.type==='heading').id;
 await page.locator(`[data-element-id="${heading}"] .tiptap`).fill('ليلى اختبار');await saved();
 await page.locator('[data-insert="text"]').click();await saved();doc=await state();const paragraph=doc.elements.at(-1).id;
 const paragraphEditor=page.locator(`[data-element-id="${paragraph}"] .tiptap`);await paragraphEditor.fill('خبرة 🤖 في بناء واجهات Python آمنة Python');await saved();
 doc=await state();assert.equal(doc.elements.find(el=>el.id===heading).text,'ليلى اختبار');assert.equal(doc.elements.find(el=>el.id===paragraph).text,'خبرة 🤖 في بناء واجهات Python آمنة Python');
 // Repeated words and emoji use the selected ProseMirror range, not first-match replacement.
 await paragraphEditor.click();await paragraphEditor.evaluate(el=>{const node=el.querySelector('p').firstChild,index=node.textContent.lastIndexOf('Python'),range=document.createRange();range.setStart(node,index);range.setEnd(node,index+6);const selected=window.getSelection();selected.removeAllRanges();selected.addRange(range);document.dispatchEvent(new Event('selectionchange'));});await sleep(80);await paragraphEditor.dispatchEvent('mouseup');await page.locator('#selectionMenu').waitFor();const selectedRange=await page.evaluate(()=>window.visualStudio.selection);assert.equal(selectedRange.text,'Python');assert.equal(selectedRange.start,Array.from('خبرة 🤖 في بناء واجهات Python آمنة Python').length-6);await page.locator('#clearSelection').click();
 // A native editor selection applies inline rich text without altering other elements.
 await paragraphEditor.click();await page.keyboard.press('ControlOrMeta+a');await page.locator('[data-format="bold"]').click();await saved();doc=await state();assert.ok(JSON.stringify(doc.elements.find(el=>el.id===paragraph).rich_text).includes('bold'));await page.locator('#fontFamily').selectOption('IBM Plex Sans Arabic');await page.locator('#fontSize').selectOption('18');await saved();doc=await state();assert.ok(JSON.stringify(doc.elements.find(el=>el.id===paragraph).rich_text).includes('fontFamily'));assert.ok(JSON.stringify(doc.elements.find(el=>el.id===paragraph).rich_text).includes('18px'));
 await page.locator('#documentTitle').fill('نسخة اختبار آمنة');await page.locator('#documentTitle').press('Tab');await saved();
 console.log('STEP Arabic text, rich marks and title');await page.locator('#freeMode').click();await page.waitForFunction(()=>window.visualStudio.document.layout.mode==='free');
 await paragraphEditor.click();const handle=page.locator(`[data-element-id="${paragraph}"] .element-drag`);const before=(await state()).elements.find(el=>el.id===paragraph).layout;
 await handle.scrollIntoViewIfNeeded();const box=await handle.boundingBox();await page.mouse.move(box.x+10,box.y+8);await page.mouse.down();await page.mouse.move(box.x+50,box.y+40,{steps:12});await page.mouse.up();await saved();const moved=(await state()).elements.find(el=>el.id===paragraph).layout;assert.ok(moved.x!==before.x||moved.y!==before.y);
 await page.locator('#elementWidth').fill('400');await page.locator('#elementWidth').press('Tab');await saved();assert.equal((await state()).elements.find(el=>el.id===paragraph).layout.width,400);
 await page.locator('#columnCount').selectOption('2');await saved();assert.equal((await state()).layout.columns.length,2);
 await page.locator('#addPage').click();await saved();doc=await state();assert.equal(doc.pages.length,2);await page.locator(`[data-element-id="${paragraph}"] .tiptap`).click();await page.locator('#elementPage').selectOption(doc.pages[1].id);await saved();assert.equal((await state()).elements.find(el=>el.id===paragraph).page_id,doc.pages[1].id);
 await page.locator('[data-insert="line"]').click();await saved();doc=await state();const line=doc.elements.find(el=>el.type==='line').id;await page.locator(`[data-element-id="${line}"]`).click({force:true});await page.locator('#borderWidth').fill('0.5');await page.locator('#borderWidth').press('Tab');await saved();assert.equal((await state()).elements.find(el=>el.id===line).style.border_width,.5);
 console.log('STEP manual layout, page, separator');
 // Proposal rejection does not mutate the document; acceptance creates a version.
 await page.locator('#agentInput').fill('اجعل التصميم أكثر رسمية');await page.locator('#sendAgent').click();await page.locator('#rejectProposal').waitFor();const prior=await state();await page.locator('#rejectProposal').click();await page.locator('#proposalPanel').waitFor({state:'hidden'});assert.equal((await state()).version_id,prior.version_id);
 await page.locator('#agentInput').fill('اجعل التصميم أكثر رسمية');await page.locator('#sendAgent').click();await page.locator('#applyProposal').waitFor();await page.locator('#previewCanvas').click();await page.locator('#applyProposal').click();await page.waitForFunction(()=>window.visualStudio.document.template_id==='executive');await saved();
 await page.locator('#undoButton').click();await page.waitForFunction(()=>window.visualStudio.document.template_id!=='executive');await page.locator('#redoButton').click();await page.waitForFunction(()=>window.visualStudio.document.template_id==='executive');
 page.once('dialog',d=>d.accept('قالب اختبار خاص'));await page.locator('#saveTemplate').click();await page.waitForFunction(()=>document.querySelectorAll('.template-card').length===21);
 const templateId=(await page.locator('.template-card').last().getAttribute('data-template'));const priorText=(await state()).elements.filter(el=>el.text).map(el=>el.text);await page.locator(`[data-template="${templateId}"]`).click();await saved();assert.deepEqual((await state()).elements.filter(el=>el.text).map(el=>el.text),priorText);
 await page.locator('#historyButton').click();await page.locator('.version-row').first().waitFor();assert.ok(await page.locator('.version-row').count()>5);await page.locator('#historyDialog [data-close-dialog]').click();
 console.log('STEP proposals, undo redo, template history');
 // Export each format through its authenticated binary endpoint.
 await page.locator('#exportButton').click();
 // A response belonging to another revision must never trigger a download.
 let mismatchedDownloads=0;const recordMismatch=()=>mismatchedDownloads++;
 page.on('download',recordMismatch);
 const exportPattern='**/api/studio/resumes/*/export';
 await page.route(exportPattern,async route=>{const response=await route.fetch();await route.fulfill({response,headers:{...response.headers(),'x-studio-version':'0'}});});
 await page.locator('[data-export="json"]').click();
 await page.waitForFunction(()=>document.querySelector('#exportResult').textContent.includes('تغيّر المستند'));
 assert.equal(mismatchedDownloads,0);page.off('download',recordMismatch);await page.unroute(exportPattern);
 for(const fmt of ['json','html','docx','pdf','png']){console.log('EXPORT',fmt);const downloadPromise=page.waitForEvent('download');await page.locator(`[data-export="${fmt}"]`).click();const download=await downloadPromise;await download.saveAs(path.join(out,`browser-export.${fmt}`));assert.ok(fs.statSync(path.join(out,`browser-export.${fmt}`)).size>20);await page.waitForFunction(()=>document.querySelector('#exportResult').textContent.includes('جاهز'));}await page.locator('#exportDialog [data-close-dialog]').click();
 await page.locator('#toast').evaluate(el=>el.hidden=true);await page.screenshot({path:path.join(out,'editor-desktop.png'),fullPage:false});
 console.log('STEP five exports');
 // Real file imports: PDF.js text layer, editable DOCX, local OCR PNG.
 async function importFile(fmt){await page.locator('#importFile').setInputFiles(path.join(out,`synthetic.${fmt}`));await page.locator('#confirmImport').click();await page.locator('#importDialog').waitFor({state:'hidden'});await saved();return state();}
 doc=await importFile('pdf');assert.ok(doc.elements.some(el=>el.text.includes('Alex')));await page.locator('#reviewFacts').click();await page.locator('#factsConfirmed').check();await page.locator('#confirmFacts').click();await page.locator('#factsDialog').waitFor({state:'hidden'});assert.ok((await state()).content.evidence.some(fact=>fact.status==='verified'));await page.locator('#sourceTab').click();await page.locator('#openSource').click();await page.locator('.textLayer span[role="presentation"]').first().waitFor();assert.ok(await page.locator('.textLayer span[data-element-id]').count()>0);
 const pdfText=page.locator('.textLayer span[data-element-id]').first();await pdfText.evaluate(span=>{const range=document.createRange();range.selectNodeContents(span);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);span.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));});await page.locator('#selectionMenu').waitFor();assert.ok(await page.evaluate(()=>window.visualStudio.selection?.element_id));await page.screenshot({path:path.join(out,'pdf-selection.png')});await page.locator('#clearSelection').click();await page.locator('#backToEditor').click();
 console.log('STEP PDF.js selection');doc=await importFile('docx');assert.ok(doc.elements.some(el=>el.text.includes('Alex')));
 console.log('STEP DOCX import');const importedText=doc.elements.map(e=>[e.id,e.text]).sort();await page.locator('#designTab').click();await page.locator('[data-drawer="templates"]').evaluate(el=>el.open=true);await page.locator('[data-template="creative"]').click();await saved();assert.deepEqual((await state()).elements.map(e=>[e.id,e.text]).sort(),importedText);doc=await importFile('png');assert.ok(doc.elements.some(el=>el.text.includes('Morgan')));assert.ok(doc.source_references.some(ref=>ref.bbox));await page.locator('#sourceTab').click();await page.locator('#openSource').click();await page.locator('.ocr-text-layer span').first().waitFor();await page.locator('.ocr-text-layer span').first().evaluate(span=>{const range=document.createRange();range.selectNodeContents(span);const selected=window.getSelection();selected.removeAllRanges();selected.addRange(range);span.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));});await page.locator('#selectionMenu').waitFor();assert.ok(await page.evaluate(()=>window.visualStudio.selection?.element_id));await page.screenshot({path:path.join(out,'ocr-selection.png')});await page.locator('#clearSelection').click();await page.locator('#backToEditor').click();
 console.log('STEP PNG OCR mapped source');
 // Add a real bitmap element and keep its source embedded and editable.
 await page.locator('#designTab').click();await page.locator('#imageFile').setInputFiles(path.join(out,'synthetic.png'));await saved();assert.ok((await state()).elements.some(el=>el.type==='image'&&el.url.startsWith('data:image/png;base64,')));assert.ok(await page.locator('.document-element img').count());
 // Native Arabic source selection is also mapped to stable editable IDs.
 await page.locator('#importFile').setInputFiles(path.join(out,'synthetic-ar.pdf'));await page.locator('#confirmImport').click();await page.locator('#importDialog').waitFor({state:'hidden'});await saved();doc=await state();assert.ok(doc.elements.some(el=>/[\u0600-\u06ff]/.test(el.text)));await page.locator('#sourceTab').click();await page.locator('#openSource').click();await page.locator('.textLayer span[data-element-id]').first().waitFor();const arText=page.locator('.textLayer span[data-element-id]').filter({hasText:/[\u0600-\u06ff]/}).first();await arText.evaluate(span=>{const range=document.createRange();range.selectNodeContents(span);const selected=window.getSelection();selected.removeAllRanges();selected.addRange(range);span.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));});await page.locator('#selectionMenu').waitFor();assert.ok(/[\u0600-\u06ff]/.test((await page.evaluate(()=>window.visualStudio.selection)).text));await page.locator('#toast').evaluate(el=>el.hidden=true);await page.screenshot({path:path.join(out,'arabic-pdf-selection.png')});await page.locator('#clearSelection').click();await page.locator('#backToEditor').click();
 // Small screens remain usable without horizontal body overflow.
 for(const width of [900,390]){await page.setViewportSize({width,height:1000});await page.locator('#fitZoom').click();await page.locator('#toast').evaluate(el=>el.hidden=true);await page.screenshot({path:path.join(out,`editor-${width}.png`),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));}
 // An autosaved ATS edit that creates a new page keeps DOM and cursor in sync.
 await page.setViewportSize({width:1536,height:1000});await newGuided();
 // Measured shaping fits the older 28-repeat fixture on one page.
 const longText='خبرة في بناء خدمات برمجية آمنة مع فرق متعددة التخصصات. '.repeat(50);
 for(let index=0;index<2;index++){await page.locator('#designTab').click();await page.locator('[data-insert="text"]').click();await saved();const element=(await state()).elements.at(-1);await page.locator(`[data-element-id="${element.id}"] .tiptap`).fill(longText);await saved();}
 doc=await state();assert.ok(doc.pages.length>1);assert.equal(await page.locator('.resume-page').count(),doc.pages.length);const last=doc.elements.at(-1);await page.locator(`[data-element-id="${last.id}"] .tiptap`).press('ControlOrMeta+End');await page.keyboard.type(' تحقق');await saved();assert.ok((await state()).elements.find(el=>el.id===last.id).text.endsWith('تحقق'));
 await Promise.all(responseChecks);assert.deepEqual(errors,[]);assert.deepEqual(responses,[]);
 const report={status:'passed',checks:['Arabic inline editing','rich text marks','autosave','title','drag','resize','columns','move page','separator','agent reject/apply/preview','undo/redo','private template','history','PDF DOCX HTML JSON PNG exports','PDF.js source selection','DOCX import','local PNG OCR coordinates','900/390 responsive','emoji and repeated-word selection','inline font family/size','template reuse preserves text','explicit imported-fact verification','embedded image insertion','Arabic PDF.js source selection','ATS live pagination with cursor preservation'],screenshots:out};fs.writeFileSync(path.join(out,'browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}
main().catch(e=>{console.error(e.stack);console.error(serverLog.slice(-6000));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();server.kill('SIGTERM');});

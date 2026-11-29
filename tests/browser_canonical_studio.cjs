/* Real multi-engine acceptance of revision-pinned canonical pages.
 * Synthetic private fixture only; no production account or screen capture API.
 */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const crypto=require('node:crypto');
const {spawn,execFileSync}=require('node:child_process');
const playwright = require(process.env.RESUME_PLAYWRIGHT_MODULE || 'playwright');
const chromiumExecutable=process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||(fs.existsSync('/usr/local/bin/chromium')?'/usr/local/bin/chromium':playwright.chromium.executablePath());
const root=path.resolve(__dirname,'..');
const python=process.env.RESUME_BROWSER_PYTHON||path.join(root,'.runtime/resume-venv/bin/python');
const out=path.join(process.env.BROWSER_ARTIFACT_ROOT || root,'docs/resume-studio/canonical-acceptance');fs.mkdirSync(out,{recursive:true});
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'canonical-browser-'));
const port=Number(process.env.CANONICAL_BROWSER_PORT||5148),base=`http://127.0.0.1:${port}`;
const report={started_at:new Date().toISOString(),fixture:'synthetic only',browsers:[],checks:[],limitations:['Viewport emulation is not a physical iOS/Android device test.']};
let server,serverLog='',browsers=[];
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const sha=buf=>crypto.createHash('sha256').update(buf).digest('hex');
async function api(url,method='GET',body){const r=await fetch(base+url,{method,headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});let data;try{data=await r.json();}catch{data={};}if(!r.ok)throw new Error(`${r.status} ${url}: ${JSON.stringify(data)}`);return data;}
const unwrap=x=>x.job||x;
async function poll(id,job){job=unwrap(job);const deadline=Date.now()+120000;while(!['ready','failed','cancelled'].includes(job.status)&&Date.now()<deadline){await delay(250);job=unwrap(await api(`/api/studio/resumes/${id}/renders/${job.id}`));}assert.equal(job.status,'ready',JSON.stringify(job));return job;}
async function seed(language){const document=JSON.parse(execFileSync(python,['-c',`import json\nfrom tests.verify_visual_documents import fixture\nd=fixture('${language}')\nd['basics']['summary']='مُهَندِسَة Python — خبرة 2024/2026: آمنة، موثوقة (SQL). English API 99.9%.' if '${language}'=='ar' else 'Reliable Python APIs, SQL and bilingual collaboration in 2024–2026.'\nprint(json.dumps(d,ensure_ascii=False))`],{cwd:root,encoding:'utf8'}));const created=await api('/api/resumes','POST',{title:`Canonical ${language} synthetic`,document});const stored=await api(`/api/studio/resumes/${created.id}`);return stored.document||stored;}
async function ready(page){await page.locator('#canvasLabel').click();await page.waitForFunction(()=>{const status=document.querySelector('#canonicalStatus'),doc=window.visualStudio?.document;return status?.dataset.state==='ready'&&Number(status.dataset.version)===doc?.version_id&&window.visualStudio.pendingCount===0;},null,{timeout:120000});await page.waitForFunction(()=>[...document.querySelectorAll('.canonical-page-image')].every(i=>i.complete&&i.naturalWidth>0));}
async function verifyView(page,document,label,reference){
 await page.goto(`${base}/resume-studio/visual?resume=${document.document_id}`,{waitUntil:'domcontentloaded'});await ready(page);
 const view=await page.evaluate(()=>{const doc=window.visualStudio.document;return {id:doc.document_id,version:doc.version_id,pages:[...document.querySelectorAll('.resume-page')].map(p=>({id:p.dataset.pageId,width:parseFloat(p.style.width),height:parseFloat(p.style.height),approved:p.classList.contains('canonical-ready')})),images:[...document.querySelectorAll('.canonical-page-image')].map(i=>({src:i.src,width:i.naturalWidth,height:i.naturalHeight,artifact:i.dataset.artifactId})),overflow:document.documentElement.scrollWidth>innerWidth+2};});
 assert.equal(view.id,document.document_id);assert.equal(view.version,document.version_id);assert.equal(view.pages.length,document.pages.length);assert.ok(view.pages.every((p,i)=>p.width===document.pages[i].width&&p.height===document.pages[i].height&&p.approved));assert.equal(view.overflow,false);assert.equal(view.images.length,document.pages.length);
 const imageBytes=[];for(const im of view.images){const r=await page.request.get(im.src);assert.ok(r.ok());imageBytes.push(sha(await r.body()));}
 if(reference)assert.deepEqual(imageBytes,reference,`${label} changed canonical pages`);
 const decoded=await page.locator('.canonical-page-image').first().evaluate(img=>{const canvas=document.createElement('canvas');canvas.width=img.naturalWidth;canvas.height=img.naturalHeight;canvas.getContext('2d').drawImage(img,0,0);return canvas.toDataURL('image/png').split(',')[1];});
 fs.writeFileSync(path.join(out,`${label}-decoded-page.png`),Buffer.from(decoded,'base64'));
 await page.screenshot({path:path.join(out,`${label}.png`),fullPage:false});
 return {imageBytes,view};
}
async function main(){
 execFileSync(process.execPath,[path.join(root,'static/visual-studio/build.mjs')],{cwd:path.join(root,'static/visual-studio'),stdio:'pipe'});
 server=spawn(python,['tests/resume_browser_server.py',String(port)],{cwd:root,env:{...process.env,PYTHONUNBUFFERED:'1',STUDIO_CANONICAL_RENDERING:'true',STUDIO_RENDER_ROOT:path.join(temp,'queue')},stdio:['ignore','pipe','pipe']});server.stdout.on('data',b=>serverLog+=b);server.stderr.on('data',b=>serverLog+=b);
 for(let i=0;i<150;i++){try{if((await fetch(`${base}/api/studio/capabilities`)).ok)break;}catch{}if(server.exitCode!==null)throw new Error(serverLog);await delay(200);}
 const arabic=await seed('ar'),english=await seed('en');
 const scenarios=[['chromium','desktop',{width:1536,height:1000},1,false],['firefox','desktop',{width:1280,height:900},1,false],['webkit','desktop',{width:1440,height:1000},2,false],['chromium','mobile',{width:390,height:844},3,true],['webkit','tablet',{width:820,height:1180},2,true],['chromium','landscape',{width:844,height:390},2,true],['chromium','cpu-throttled',{width:1280,height:900},1,false]];
 let reference=null;
 for(const [engine,name,viewport,dpr,touch] of scenarios){
  let browser;try{browser=await playwright[engine].launch({headless:true,...engine==='chromium'?{executablePath:chromiumExecutable,args:['--no-sandbox']}:{executablePath:process.env['PLAYWRIGHT_'+engine.toUpperCase()+'_EXECUTABLE']}});}catch(error){report.browsers.push({engine,name,status:'blocked',error:error.message});continue;}browsers.push(browser);
  const context=await browser.newContext({viewport,deviceScaleFactor:dpr,hasTouch:touch,...engine!=='firefox'?{isMobile:touch}:{},acceptDownloads:true});const page=await context.newPage();page.setDefaultTimeout(45000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  if(name==='cpu-throttled'){const cdp=await context.newCDPSession(page);await cdp.send('Emulation.setCPUThrottlingRate',{rate:4});}
  const started=Date.now();const result=await verifyView(page,arabic,`${engine}-${name}`,reference);reference=reference||result.imageBytes;
  const en=await verifyView(page,english,`${engine}-${name}-english`,null);assert.equal(en.view.version,english.version_id);
  report.browsers.push({engine,name,version:browser.version(),status:'passed',viewport,device_pixel_ratio:dpr,touch,cpu_throttle_rate:name==='cpu-throttled'?4:1,canonical_page_hashes:result.imageBytes,duration_ms:Date.now()-started,errors});assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'browser-report.json'),JSON.stringify(report,null,2));console.log('PASS',engine,name);
  await context.close();await browser.close();browsers=browsers.filter(b=>b!==browser);
 }
 assert.equal(report.browsers.filter(b=>b.status==='passed').length,scenarios.length,'Every target engine/scenario must run');report.checks.push('Arabic/mixed and English canonical pages stable across engines, viewport, DPR and orientation');
 // API-level binary identity and searchable PDF, independent of DOM screenshots.
 const job=await poll(arabic.document_id,await api(`/api/studio/resumes/${arabic.document_id}/renders`,'POST',{version_id:arabic.version_id}));
 fs.writeFileSync(path.join(out,'manifest.json'),JSON.stringify(job.manifest,null,2));
 for(const fmt of ['pdf','png']){const response=await fetch(`${base}/api/studio/resumes/${arabic.document_id}/renders/${job.id}/download?format=${fmt}`);assert.equal(response.status,200);fs.writeFileSync(path.join(out,`approved.${fmt}`),Buffer.from(await response.arrayBuffer()));}
 for(let i=0;i<arabic.pages.length;i++){const response=await fetch(`${base}/api/studio/resumes/${arabic.document_id}/renders/${job.id}/pages/${i+1}`);assert.equal(response.status,200);fs.writeFileSync(path.join(out,`approved-page-${i+1}.png`),Buffer.from(await response.arrayBuffer()));}
 const pixels=JSON.parse(execFileSync(python,['-c',`import json,io\nfrom pathlib import Path\nfrom PIL import Image,ImageChops\nfrom pypdf import PdfReader\nimport pypdfium2\np=Path(${JSON.stringify(out)})\ndoc=pypdfium2.PdfDocument(p/'approved.pdf')\nchecks=[]\nfor i in range(len(doc)):\n page=doc[i];bitmap=page.render(scale=1.5);actual=bitmap.to_pil().convert('RGB');expected=Image.open(p/f'approved-page-{i+1}.png').convert('RGB');checks.append(actual.size==expected.size and ImageChops.difference(actual,expected).getbbox() is None);bitmap.close();page.close()\ntext=' '.join(x.extract_text() or '' for x in PdfReader(p/'approved.pdf').pages)\nprint(json.dumps({'pdf_pages_equal_approved_png':checks,'searchable':len(text)>30,'text_characters':len(text)}))`],{cwd:root,encoding:'utf8'}));assert.ok(pixels.pdf_pages_equal_approved_png.every(Boolean));assert.ok(pixels.searchable);report.pixel_validation=pixels;report.checks.push('Exact decoded pixel equality of approved page images and PDF raster; PDF text selectable');
 const decodedChecks=JSON.parse(execFileSync(python,['-c',`import json\nfrom pathlib import Path\nfrom PIL import Image,ImageChops\np=Path(${JSON.stringify(out)});m=json.loads((p/'manifest.json').read_text());joined=Image.open(p/'approved.png').convert('RGB');page=Image.open(p/'approved-page-1.png').convert('RGB');checks={}\nfor f in p.glob('*-decoded-page.png'):\n if 'english' not in f.name:\n  im=Image.open(f).convert('RGB');checks[f.name]=im.size==page.size and ImageChops.difference(im,page).getbbox() is None\njoined_checks=[]\nfor i,entry in enumerate(m['pages']):\n im=Image.open(p/f'approved-page-{i+1}.png').convert('RGB');crop=joined.crop((0,entry['offset_y'],entry['pixel_width'],entry['offset_y']+entry['pixel_height']));joined_checks.append(ImageChops.difference(crop,im).getbbox() is None)\nprint(json.dumps({'browser_decoded_equal_approved':checks,'joined_png_equal_pages':joined_checks}))`],{cwd:root,encoding:'utf8'}));assert.ok(Object.values(decodedChecks.browser_decoded_equal_approved).every(Boolean));assert.ok(decodedChecks.joined_png_equal_pages.every(Boolean));report.browser_pixel_validation=decodedChecks;
 // Actual typing invalidates ready immediately; rapid edits converge to latest save.
 const browser=await playwright.chromium.launch({headless:true,executablePath:chromiumExecutable,args:['--no-sandbox']});browsers.push(browser);const page=await browser.newPage({viewport:{width:1536,height:1000}});await page.goto(`${base}/resume-studio/visual?resume=${arabic.document_id}`);await ready(page);
 // Same revision/zoom/viewport: show the legacy DOM ink, then approved PDF ink.
 // This is a controlled same-document comparison, not a historical deploy image.
 await require('./canonical_visual_capture.cjs').captureComparison(page,base,out);
 report.visual_comparison={same_document_id:arabic.document_id,same_version_id:arabic.version_id,legacy:'legacy-DOM-same-document.png',approved:'approved-same-document.png',note:'Controlled underlying DOM versus approved page ink at identical viewport/zoom/revision; historical screenshot is context only.'};
 const heading=arabic.elements.find(e=>e.type==='heading');const field=page.locator(`[data-element-id="${heading.id}"] .tiptap`);await field.click();
 for(const text of ['اسم أول','اسم ثان','ليلى مُحَدَّثة Python 2026']){await field.fill(text);await delay(80);}assert.notEqual(await page.locator('#canonicalStatus').getAttribute('data-state'),'ready');await ready(page);
 const updated=await page.evaluate(()=>window.visualStudio.document);assert.ok(updated.version_id>arabic.version_id);assert.equal(updated.elements.find(e=>e.id===heading.id).text,'ليلى مُحَدَّثة Python 2026');
 const stale=await fetch(`${base}/api/studio/resumes/${arabic.document_id}/renders`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:arabic.version_id})});assert.equal(stale.status,409);report.checks.push('Rapid Arabic typing invalidates approval and converges to latest revision; stale render submission rejected');
 // Deliver an old render submission response only after a newer edit is approved.
 const renderPattern='**/api/studio/resumes/*/renders';let captured=false,releaseOld,notifyCaptured;
 const oldGate=new Promise(resolve=>releaseOld=resolve),captureGate=new Promise(resolve=>notifyCaptured=resolve);
 await page.route(renderPattern,async route=>{if(route.request().method()==='POST'&&!captured){captured=true;const response=await route.fetch();notifyCaptured();await oldGate;await route.fulfill({response});}else await route.continue();});
 await field.fill('اسم استجابة قديمة');await page.locator('#canvasLabel').click();
 let captureTimer;try{await Promise.race([captureGate,new Promise((_,reject)=>{captureTimer=setTimeout(()=>reject(new Error('Old render response was not intercepted')),45000);})]);}finally{clearTimeout(captureTimer);}
 await field.fill('النسخة الأحدث محفوظة Python 2026');await ready(page);
 const newest=await page.evaluate(()=>({version:window.visualStudio.document.version_id,src:document.querySelector('.canonical-page-image').src}));
 releaseOld();await delay(1000);await page.unroute(renderPattern);
 assert.equal(Number(await page.locator('#canonicalStatus').getAttribute('data-version')),newest.version);
 assert.equal(await page.locator('.canonical-page-image').first().getAttribute('src'),new URL(newest.src).pathname);
 assert.equal(await page.locator('#canonicalStatus').getAttribute('data-state'),'ready');
 report.checks.push('Delayed older render response cannot replace the newer approved revision');
 await page.screenshot({path:path.join(out,'after-editor.png')});await browser.close();browsers=[];
 report.status='passed';report.finished_at=new Date().toISOString();fs.writeFileSync(path.join(out,'browser-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}
main().catch(error=>{report.status='failed';report.error=error.stack;fs.writeFileSync(path.join(out,'browser-report.json'),JSON.stringify(report,null,2));console.error(error.stack);console.error(serverLog.slice(-5000));process.exitCode=1;}).finally(async()=>{for(const browser of browsers)await browser.close().catch(()=>{});if(server)server.kill('SIGTERM');fs.rmSync(temp,{recursive:true,force:true});});

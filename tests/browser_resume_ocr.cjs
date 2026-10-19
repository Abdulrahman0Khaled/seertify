/* Full UI -> Flask -> isolated PDF -> offline provider -> SQLite OCR journey. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process');
let playwright;try{playwright=require('playwright');}catch(_){playwright=require(process.env.RESUME_PLAYWRIGHT_MODULE||'/tmp/ai-job-ui-browser/node_modules/playwright');}
const root=path.resolve(__dirname,'..'),port=Number(process.env.RESUME_OCR_BROWSER_PORT||5130),base=`http://127.0.0.1:${port}`;
const server=spawn(process.env.RESUME_BROWSER_PYTHON||path.join(root,'.runtime/resume-venv/bin/python'),[path.join(__dirname,'resume_browser_server.py'),String(port)],{
 cwd:root,env:{...process.env,RESUME_BROWSER_MOCK_OCR:'true',PYTHONUNBUFFERED:'1'},stdio:['ignore','pipe','pipe']});
let output='',browser;server.stdout.on('data',c=>output+=c);server.stderr.on('data',c=>output+=c);
async function main(){
 const deadline=Date.now()+30000;let ready=false;
 while(Date.now()<deadline){try{if((await fetch(base+'/api/resumes/capabilities')).ok){ready=true;break;}}catch(_){}await new Promise(r=>setTimeout(r,200));}
 assert.ok(ready,'fixture must start: '+output);
 browser=await playwright.chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||'/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome',args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:390,height:844}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/resume-studio',{waitUntil:'networkidle'});
 await page.locator('#externalProcessing summary').click();
 await page.waitForFunction(()=>!document.querySelector('#externalOcr').disabled);
 assert.equal(await page.locator('#externalOcr').isChecked(),false);
 assert.equal(await page.locator('#ocrMode').isDisabled(),true);
 await page.locator('#externalOcr').check();
 assert.equal(await page.locator('#ocrMode').isDisabled(),false);
 assert.equal(await page.locator('#ocrMode').inputValue(),'auto');
 const scan=path.join(root,'.runtime/resume-verification/synthetic-scan.pdf');
 const completion=page.waitForResponse(r=>r.url().endsWith('/api/resumes/import')&&r.request().method()==='POST');
 await page.locator('#importFile').setInputFiles(scan);
 const response=await completion,result=await response.json();
 assert.equal(response.status(),201,JSON.stringify(result));
 assert.equal(result.extraction.ocr_used,true);
 assert.deepEqual(result.extraction.ocr_pages,[1,2]);
 assert.equal(result.usage.charged,true);
 assert.equal(result.usage.cost_known,false);
 await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('اكتمل الاستيراد'));
 assert.equal(await page.locator('#externalOcr').isChecked(),false);
 assert.equal(await page.locator('#ocrMode').isDisabled(),true);
 assert.ok((await page.locator('#status').textContent()).includes('حجز الميزانية'));
 assert.ok((await page.locator('#importText').textContent()).includes('Maya Salem'));
 assert.equal(await page.locator('#field-basics-name').inputValue(),'Maya Salem');
 assert.ok(result.document.evidence.every(e=>e.status==='extracted_unconfirmed'));
 const source=await page.request.get(base+await page.locator('#sourceLinks a').getAttribute('href'));
 assert.equal(Buffer.compare(await source.body(),fs.readFileSync(scan)),0);
 const saved=await page.request.get(`${base}/api/resumes/${result.id}`),reopened=await saved.json();
 assert.equal(reopened.sources[0].extraction.text,result.extraction.text);
 assert.equal(reopened.sources[0].extraction.text_sha256,result.extraction.text_sha256);
 assert.equal(reopened.fact_review.factual_truth_verified,false);
 assert.ok((await page.locator('#importReview').textContent()).includes('اجتازت مؤشرات قابلية القراءة'));
 assert.equal(result.processing_mode,'auto');
 // A later ordinary import must not silently reuse the previous external choice.
 const localDone=page.waitForResponse(r=>r.url().endsWith('/api/resumes/import')&&r.request().method()==='POST');
 await page.locator('#importFile').setInputFiles({name:'local.txt',mimeType:'text/plain',buffer:Buffer.from('Local Person\nEngineer\nlocal@example.test')});
 const local=await (await localDone).json();
 assert.equal(local.usage.charged,false);
 assert.equal(local.processing_mode,'local');
 await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'));
 await page.locator('#toggleLocale').click();
 assert.ok((await page.locator('#ocrPrivacy').textContent()).includes('contact details'));
 const sizes=await page.evaluate(()=>({viewport:innerWidth,scroll:document.documentElement.scrollWidth}));
 assert.ok(sizes.scroll<=sizes.viewport+1);
 assert.deepEqual(errors,[]);
 await page.screenshot({path:path.join(root,'.runtime/resume-verification/resume-external-ocr.png'),fullPage:true});
 const checks=fs.readFileSync(__filename,'utf8').match(/assert\.(?:equal|ok|deepEqual)\(/g).length;
 console.log(JSON.stringify({status:'passed',checks,mode:'offline provider through real UI/API/PDF/SQLite',viewport:sizes}));
}
main().catch(e=>{console.error(e.stack,output);process.exitCode=1;}).finally(async()=>{if(browser)await browser.close().catch(()=>{});server.kill('SIGTERM');});

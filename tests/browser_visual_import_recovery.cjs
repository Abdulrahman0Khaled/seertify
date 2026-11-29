/* Uploads through the visual editor and exercises a missing warnings container. */
const assert=require('node:assert/strict'),path=require('node:path'),{spawn}=require('node:child_process');
const playwright = require(process.env.RESUME_PLAYWRIGHT_MODULE || 'playwright');
const root=path.resolve(__dirname,'..'),port=Number(process.env.STUDIO_IMPORT_BROWSER_PORT||5192),base=`http://127.0.0.1:${port}`;
const server=spawn(process.env.RESUME_BROWSER_PYTHON||path.join(root,'.runtime/resume-venv/bin/python'),['tests/resume_browser_server.py',String(port)],{cwd:root,env:{...process.env,PYTHONUNBUFFERED:'1'},stdio:['ignore','ignore','pipe']});let browser, serverLog='';
server.stderr.on('data', chunk => {serverLog+=chunk;});
(async()=>{for(let i=0;i<100;i++){if(server.exitCode!==null)throw Error(serverLog);try{if((await fetch(base+'/api/studio/capabilities')).ok)break}catch{}if(server.exitCode!==null)throw Error(serverLog);await new Promise(r=>setTimeout(r,200))}
 browser=await playwright.chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||'/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome',args:['--no-sandbox']});
 const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/resume-studio/visual',{waitUntil:'networkidle'});await page.locator('#portfolioCV').evaluate(el=>el.remove());await page.locator('#chooseImportFile').evaluate(el=>el.remove());await page.locator('#emptyImport').click();await page.locator('#portfolioCV').waitFor();await page.locator('#chooseImportFile').waitFor();
 await page.locator('#importFile').setInputFiles({name:'synthetic.txt',mimeType:'text/plain',buffer:Buffer.from('Jane Doe\nSummary\nSoftware Engineer\nSkills\nPython')});
 await page.locator('#importWarningsList').evaluate(el=>el.remove());
 const response=page.waitForResponse(r=>r.url().endsWith('/api/studio/import')&&r.request().method()==='POST');await page.locator('#confirmImport').click();assert.equal((await response).status(),201);
 await page.locator('#importDialog').waitFor({state:'hidden'});await page.waitForFunction(()=>window.visualStudio?.document?.content?.basics?.name==='Jane Doe');
 assert.ok(await page.locator('#importWarningsList p').count());assert.ok(!(await page.locator('#toast').textContent()).includes('Cannot set properties'));assert.deepEqual(errors,[]);
 console.log('Visual resume import and missing warning container: passed');
})().catch(e=>{console.error(e.stack);process.exitCode=1}).finally(async()=>{if(browser)await browser.close();server.kill('SIGTERM')});

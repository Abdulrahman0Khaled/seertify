/* Run with node tests/verify_afq_ui.cjs [--browser]. Browser checks use local
   rendered Flask fixtures and intercepted requests; no live user or provider. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname,'..');
const temp = process.env.AFQ_FIXTURES || fs.mkdtempSync(path.join(os.tmpdir(),'afq-ui-'));
function dependency(name) {
  for (const base of [process.env.AFQ_NODE_MODULES, '/home/ubuntu/.npm-global/lib/node_modules/n8n/node_modules','/home/ubuntu/.xpost/node_modules'].filter(Boolean)) {
    try {return require(path.join(base,name));} catch (_) {}
  }
  return require(name);
}
if (!process.env.AFQ_FIXTURES) execFileSync(process.env.AFQ_PYTHON || path.join(root,'.runtime/resume-venv/bin/python'), ['-c', `import sys
import tests, web_app
from pathlib import Path
client=web_app.app.test_client()
for route,name in [('/', 'index'),('/preview/search','preview')]:
 response=client.get(route)
 assert response.status_code==200
 Path(sys.argv[1],name+'.html').write_bytes(response.data)
`,temp], {cwd:root});
const html = fs.readFileSync(path.join(temp,'index.html'),'utf8');
const code = fs.readFileSync(path.join(root,'static/afq/enhance.js'),'utf8');
const horizon = fs.readFileSync(path.join(root,'static/ui/horizon-platform.js'),'utf8');
const tick = () => new Promise(resolve=>setImmediate(resolve));
async function domChecks(reduced, withObserver) {
  const {JSDOM} = dependency('jsdom');
  const dom = new JSDOM(html,{url:'https://afq.test/',runScripts:'outside-only',pretendToBeVisual:true});
  const w = dom.window, d = w.document;
  await new Promise(resolve => w.addEventListener('load',resolve,{once:true}));
  let change, queued=[], observers=[];
  const media = {matches:reduced,addEventListener:(_,fn)=>{change=fn;}};
  w.matchMedia=()=>media;
  w.requestAnimationFrame=fn=>{queued.push(fn);return queued.length;};
  w.cancelAnimationFrame=()=>{};
  if (withObserver) w.IntersectionObserver=class {
    constructor(fn){this.callback=fn;this.targets=new Set();observers.push(this);}
    observe(el){this.targets.add(el);} unobserve(el){this.targets.delete(el);}
    show(){this.callback([...this.targets].map(target=>({target,isIntersecting:true})));}
  };
  let submitted=0, selected=0, tab='search';
  w.switchTab=value=>tab=value;
  w.addCustomSearchRoles=()=>{selected++;};
  w.closeRolesDropdown=()=>{};
  w.performSearch=()=>{submitted++;};
  d.querySelector('#content-profile').scrollIntoView=()=>{};
  w.eval(horizon); w.eval(code);
  d.dispatchEvent(new w.Event('DOMContentLoaded'));
  if (withObserver) observers.forEach(o=>o.show());
  assert.equal(d.querySelectorAll('.afq-nav-group').length,3);
  assert.equal(d.querySelectorAll('.afq-card').length,5);
  assert.equal(d.querySelectorAll('#mainTabs .tab-btn').length,9);
  for (const button of d.querySelectorAll('#mainTabs .tab-btn')) assert.ok(button.title);
  for (const modifier of ['ctrlKey','metaKey']) {
    d.querySelector('#afqCommandSearch').blur();
    d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'k',[modifier]:true,cancelable:true}));
    assert.equal(d.activeElement.id,'afqCommandSearch');
  }
  const command=d.querySelector('#afqCommandSearch');
  command.value='Software Engineer';
  command.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  assert.equal(selected,1);assert.equal(submitted,1);assert.equal(tab,'search');
  d.querySelector('[data-afq-profile]').click(); assert.equal(tab,'profile');
  assert.equal(d.querySelectorAll('#workspaceTitle .afq-gradient-word').length,1);
  d.querySelector('#workspaceTitle').textContent='خبراتك تصنع الفرق';await tick();
  assert.equal(d.querySelectorAll('#workspaceTitle .afq-gradient-word').length,1);
  d.querySelector('#bookmarksBadge').textContent='42';await tick();await tick();
  const counter=d.querySelector('#horizonSavedCount');
  assert.equal(counter.textContent,'42');
  if (reduced) assert.equal(queued.length,0);
  else {const batch=queued;queued=[];batch.forEach(fn=>fn(w.performance.now()+1500));}
  assert.equal(counter.dataset.afqDisplay,new Intl.NumberFormat('ar').format(42));
  assert.ok(d.querySelector('[data-afq-activity-copy]').textContent.includes(new Intl.NumberFormat('ar').format(42)));
  const card=d.createElement('div');card.className='job-card';d.querySelector('#content-search').append(card);await tick();
  assert.ok(card.hasAttribute('data-afq-reveal'));
  media.matches=true;change();
  assert.equal(d.querySelectorAll('.afq-pending').length,0);
  d.documentElement.lang='en';await tick();
  assert.equal(command.placeholder,'Search for your next step…');
  assert.equal(counter.dataset.afqDisplay,'42');
  d.querySelector('#bookmarksBadge').textContent='0';await tick();await tick();
  assert.ok(d.querySelector('[data-afq-activity-title]').textContent.includes('Start with'));
  assert.ok(d.querySelector('[data-afq-saved-hint]').textContent.includes('Save a role'));
  assert.equal(d.querySelectorAll('.afq-pending').length,0);
  dom.window.close();
}
async function browserChecks() {
  const {chromium} = dependency('playwright');
  const browser=await chromium.launch({headless:true,executablePath:process.env.AFQ_CHROMIUM || '/usr/local/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    for (const preview of [false,true]) for (const width of [1440,1024,390]) for (const theme of ['light','dark']) for (const reduced of [false,true]) {
      const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:reduced?'reduce':'no-preference'});
      await context.addInitScript(theme=>localStorage.setItem('ai_job_search_theme',theme),theme);
      await context.route('**/*',async route=>{
        const url=new URL(route.request().url());
        if (url.origin!=='https://afq.test') return route.abort();
        if (url.pathname.startsWith('/static/')) {
          const file=path.join(root,url.pathname);
          return route.fulfill({path:file});
        }
        if (url.pathname.startsWith('/api/')) return route.fulfill({json:{user:null}});
        return route.fulfill({body:fs.readFileSync(path.join(temp,preview?'preview.html':'index.html')),contentType:'text/html'});
      });
      const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
      await page.goto(`https://afq.test/${preview?'preview/search':''}`);
      await page.evaluate(()=>{document.querySelector('#loginOverlay').classList.add('hidden');document.querySelector('#workspaceLoading').classList.add('hidden');document.querySelectorAll('[inert]').forEach(e=>e.inert=false);});
      await page.waitForTimeout(600);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`overflow ${width} ${theme}`);
      const rail=page.locator('#sectionNav');assert.equal(Math.round((await rail.boundingBox()).width),76);
      await page.locator('#tab-search').hover();await page.waitForTimeout(300);assert.equal(Math.round((await rail.boundingBox()).width),248);
      await page.mouse.move(width/2,0);await page.waitForTimeout(300);
      await page.keyboard.press('Control+k');await page.locator('#afqCommandSearch').evaluate(el=>{if(document.activeElement!==el)throw Error('shortcut did not focus search');});
      const spans=await page.locator('.afq-bento .afq-card').evaluateAll(nodes=>nodes.map(n=>getComputedStyle(n).gridColumnEnd));
      assert.deepEqual(spans,width===1440?['span 6','span 3','span 3','span 8','span 4']:width===1024?['span 12','span 6','span 6','span 7','span 5']:Array(5).fill('span 12'));
      if (reduced) assert.equal(await page.locator('.afq-aurora').evaluate(e=>getComputedStyle(e).animationName),'none');
      assert.deepEqual(errors,[]);
      await page.screenshot({path:path.join(temp,`${preview?'preview':'index'}-${width}-${theme}-${reduced?'reduced':'motion'}.png`),fullPage:true});
      await context.close();
    }
  } finally {await browser.close();}
}
(async()=>{
  for (const reduced of [false,true]) for (const observer of [false,true]) await domChecks(reduced,observer);
  console.log('PASS: DOM, live counters, both shortcuts, command submission, dynamic cards, title updates, Arabic/English, reduced motion and observer fallback (4 modes).');
  if (process.argv.includes('--browser')) await browserChecks();
  console.log('Artifacts:',temp);
})().catch(e=>{console.error(e);process.exitCode=1;});

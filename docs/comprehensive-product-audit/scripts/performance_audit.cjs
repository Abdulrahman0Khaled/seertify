const {chromium}=require('/tmp/ai-job-ui-browser/node_modules/playwright'),fs=require('fs'),path=require('path');const out=path.resolve(__dirname,'../evidence'),base=process.argv[2];let b;let rows=[];
(async()=>{b=await chromium.launch({headless:true,executablePath:'/usr/local/bin/chromium',args:['--no-sandbox']});
for(const scenario of ['desktop-cold','desktop-warm','mobile-simulated']){
 const ctx=await b.newContext({viewport:scenario==='mobile-simulated'?{width:390,height:844}:{width:1440,height:1000},extraHTTPHeaders:{'X-Audit-User':'perf'}});
 await ctx.addInitScript(()=>{window.audit={lcp:0,cls:0,shifts:[],longTasks:[],events:[]};for(const type of ['largest-contentful-paint','layout-shift','longtask','event'])try{new PerformanceObserver(l=>{for(const e of l.getEntries()){if(type==='largest-contentful-paint')audit.lcp=e.startTime;if(type==='layout-shift'&&!e.hadRecentInput){audit.cls+=e.value;audit.shifts.push({value:e.value,time:e.startTime,sources:e.sources.map(s=>({tag:s.node?.tagName,id:s.node?.id,cls:s.node?.className,previous:s.previousRect.toJSON(),current:s.currentRect.toJSON()}))})}if(type==='longtask')audit.longTasks.push({start:e.startTime,duration:e.duration});if(type==='event'&&e.interactionId)audit.events.push({name:e.name,duration:e.duration,interactionId:e.interactionId})}}).observe({type,buffered:true,durationThreshold:16});}catch{}});
 const page=await ctx.newPage(),cdp=await ctx.newCDPSession(page);await cdp.send('Performance.enable');await cdp.send('Network.enable');await cdp.send('Network.setBlockedURLs',{urls:['https://*']});
 if(scenario==='mobile-simulated'){await cdp.send('Emulation.setCPUThrottlingRate',{rate:4});await cdp.send('Network.enable');await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:100,downloadThroughput:200000,uploadThroughput:100000});}
 if(scenario==='desktop-warm')await page.goto(base,{waitUntil:'networkidle'});
 for(let i=0;i<3;i++){
  if(scenario!=='desktop-warm'){await cdp.send('Network.enable');await cdp.send('Network.clearBrowserCache');}
  let start=Date.now();await page.goto(base,{waitUntil:'networkidle'});await page.waitForFunction(()=>document.getElementById('headerUserName')?.textContent.includes('Audit'));let ready=Date.now()-start;await page.waitForTimeout(500);
  let m=await page.evaluate(()=>{const n=performance.getEntriesByType('navigation')[0];return{ttfb_ms:n.responseStart-n.requestStart,dcl_ms:n.domContentLoadedEventEnd,load_ms:n.loadEventEnd,fcp_ms:performance.getEntriesByName('first-contentful-paint')[0]?.startTime,perf:window.audit,resources:performance.getEntriesByType('resource').map(e=>({url:new URL(e.name).pathname,ms:e.duration,transfer:e.transferSize,decoded:e.decodedBodySize})),navigation:n.toJSON()}});
  await page.locator('#tab-tracker').click();await page.waitForTimeout(100);m.interactionEvents=await page.evaluate(()=>audit.events);m.cdp=(await cdp.send('Performance.getMetrics')).metrics;
  rows.push({scenario,iteration:i+1,ready_ms:ready,...m});fs.writeFileSync(path.join(out,'performance-quiet.json'),JSON.stringify(rows,null,2));
 }
 await page.screenshot({path:path.join(out,'perf-'+scenario+'.png')});await ctx.close();
}
console.log(JSON.stringify(rows.map(x=>({scenario:x.scenario,iteration:x.iteration,ttfb:x.ttfb_ms,fcp:x.fcp_ms,lcp:x.perf.lcp,cls:x.perf.cls,ready:x.ready_ms})),null,2));})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{if(b)await b.close()});

// Use the same title picker as a user rather than writing to its backing field.
async function chooseCustomRoles(page, text) {
  if (await page.locator('#clearRolesBtn').isVisible()) await page.locator('#clearRolesBtn').click();
  if (await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded') !== 'true') await page.locator('#rolesDropdownTrigger').click();
  await page.locator('#roleSearchInput').fill(text.replace(/\n/g, ', '));
  await page.locator('#addCustomRoleBtn').click();
  await page.locator('#rolesDoneBtn').click();
}
module.exports = {chooseCustomRoles};

// Extracted-template fixtures must serve the same local assets as Flask.
function applicationHandler(html, repo) {
 const fs=require('node:fs'),path=require('node:path');
 // The production template now contains Jinja feature branches. Serving its
 // raw source activates preview-only navigation and resets the test page when
 // a user returns to Search. Render those branches just as Flask does, with
 // test telemetry/storage isolated before importing the application.
 if(html.includes('{%') || html.includes('{{')) {
  const rendered=require('node:child_process').spawnSync('/usr/bin/python3',['-c',
   'import sys, tests, web_app\nfrom flask import render_template_string\nwith web_app.app.test_request_context("/"):\n print(render_template_string(sys.stdin.read(), orbit_preview_page=""))'],
   {cwd:repo,input:html,encoding:'utf8'});
  if(rendered.status!==0)throw new Error(rendered.stderr || 'Could not render browser fixture');
  html=rendered.stdout;
 }
 return (req,res)=>{
  const pathname=new URL(req.url,'http://127.0.0.1').pathname;
  if(pathname.startsWith('/static/')){
   const target=path.resolve(repo,'.'+decodeURIComponent(pathname)),root=path.resolve(repo,'static')+path.sep;
   if(!target.startsWith(root)||!fs.existsSync(target)){res.writeHead(404);res.end();return;}
   const mime={'.css':'text/css','.js':'text/javascript','.woff2':'font/woff2','.ttf':'font/ttf','.png':'image/png'}[path.extname(target)]||'application/octet-stream';
   res.writeHead(200,{'Content-Type':mime});res.end(fs.readFileSync(target));return;
  }
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(html);
 };
}
module.exports.applicationHandler=applicationHandler;

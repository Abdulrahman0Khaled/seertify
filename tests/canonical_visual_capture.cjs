// Capture a whole fixed-geometry page without editor viewport clipping or toast overlays.
async function captureComparison(page,base,out){
 const path=require('node:path');
 const source=await page.locator('.resume-page').first().evaluate(node=>{
  const clone=node.cloneNode(true);clone.classList.remove('guides','selected-page');
  clone.querySelectorAll('.selected').forEach(el=>el.classList.remove('selected'));
  clone.querySelectorAll('.element-drag,.paragraph-actions').forEach(el=>el.remove());
  clone.style.transform='none';clone.style.boxShadow='none';clone.style.outline='none';
  return {html:clone.outerHTML,width:parseFloat(node.style.width),height:parseFloat(node.style.height)};
 });
 const context=await page.context().browser().newContext({storageState:await page.context().storageState()});
 const comparison=await context.newPage();
 try{
  await comparison.setViewportSize({width:Math.ceil(source.width),height:Math.ceil(source.height)});
  await comparison.route('**/canonical-comparison-fixture',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><body></body></html>'}));
  await comparison.goto(base+'/canonical-comparison-fixture');
  await comparison.setContent(`<!doctype html><html><head><link rel="stylesheet" href="${base}/static/visual-studio/studio.css"><link rel="stylesheet" href="${base}/static/visual-studio/studio-next.css"></head><body>${source.html}</body></html>`);
  await comparison.evaluate(()=>document.fonts.ready);
  await comparison.locator('.canonical-page-image').evaluate(image=>image.decode());
  const article=comparison.locator('.resume-page');
  await article.evaluate(el=>el.classList.remove('canonical-ready'));
  await article.screenshot({path:path.join(out,'legacy-DOM-same-document.png')});
  await article.evaluate(el=>el.classList.add('canonical-ready'));
  await article.screenshot({path:path.join(out,'approved-same-document.png')});
 }finally{await context.close();}
}
module.exports={captureComparison};

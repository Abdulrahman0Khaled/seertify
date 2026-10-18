/* Horizon shared presentation. Existing app actions retain their API contracts. */
(() => {
 'use strict';
 const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let epoch=0, active=0, queue=[];
 const cache=new Map(), waiting=new Map();
 const keyOf=job=>JSON.stringify([String(job.title||'').slice(0,240),String(job.description||'').slice(0,16000)]);
 const ar=()=>document.documentElement.lang!=='en';
 function fallback(job){
  const stop=new Set('the and for with from this that are you your will have work role team job skills experience required years a an of to in on or is be as at it في من على مع إلى عن ان أن هذا هذه عمل وظيفة العمل الوظيفي خبرة سنوات الشركة فريق'.split(' '));
  const text=String(job.description||'').replace(/<[^>]*>/g,' ').replace(/https?:\/\/\S+/g,' ').normalize('NFKC').toLowerCase();
  const counts=new Map();
  for(const word of text.match(/[\p{L}][\p{L}\p{N}+#]{2,}/gu)||[]){if(!stop.has(word))counts.set(word,(counts.get(word)||0)+1);}
  return [...counts].sort((a,b)=>b[1]-a[1]).slice(0,3).map(([word])=>word);
 }
 function emblem(job,index){
  if(!String(job.description||'').trim())return '';
  const terms=fallback(job);if(!terms.length)return '';
  return `<button type="button" class="h-cloud" data-cloud-index="${index}" data-state="pending" aria-pressed="false" aria-label="${esc((ar()?'بصمة الفرصة، انقر لإيقاف الحركة: ':'Opportunity word mark, click to pause: ')+(job.title||'')+' · '+terms.join(' '))}" title="${esc(terms.join(' · '))}"><span class="h-cloud-fallback">${terms.map(word=>`<span>${esc(word)}</span>`).join(' ')}</span></button>`;
 }
 function fill(element,data){
  if(!element.isConnected || !data?.available)return;
  if(!['light','dark'].every(theme=>/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(data[theme]||'')&&data[theme].length<200000))return;
  const stage=document.createElement('span');stage.className='h-cloud-stage';
  const index=Number(element.dataset.cloudIndex)||0;stage.style.setProperty('--cloud-phase',`-${index*1.7}s`);stage.style.setProperty('--cloud-duration',`${14+index%5*2}s`);
  for(const theme of ['light','dark']){const img=document.createElement('img');img.className='h-cloud-'+theme;img.alt='';img.setAttribute('aria-hidden','true');img.width=920;img.height=600;img.decoding='async';img.src=data[theme];stage.append(img);}
  element.replaceChildren(stage);element.dataset.state='ready';
  element.title=(data.keywords||[]).join(' · ');
  element.setAttribute('aria-description',(data.keywords||[]).join('، '));
 }
 async function drain(){
  if(active>=2||!queue.length)return;
  const item=queue.shift();active++;const started=epoch;
  try{
   const response=await window.apiFetch('/api/jobs/cloud',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({job:{title:String(item.job.title||'').slice(0,240),description:String(item.job.description||'').slice(0,16000)}})});
   const data=await response.json();if(started!==epoch)return;
   if(data.available){cache.set(item.key,data);if(cache.size>100)cache.delete(cache.keys().next().value);}
   for(const element of waiting.get(item.key)||[])fill(element,data);
  }catch(_){/* The readable, grounded text mark remains if rendering is unavailable. */}
  finally{if(started===epoch)waiting.delete(item.key);active--;drain();}
 }
 function request(element,job){
  const key=keyOf(job);if(cache.has(key)){fill(element,cache.get(key));return;}
  if(waiting.has(key)){waiting.get(key).add(element);return;}
  waiting.set(key,new Set([element]));queue.push({key,job});drain();
 }
 let observer;
 function mount(root,jobs){
  if(!root)return;
  for(const element of root.querySelectorAll('[data-cloud-index]')){
   const job=jobs[Number(element.dataset.cloudIndex)];if(!job)continue;
   element.addEventListener('click',()=>{const paused=element.getAttribute('aria-pressed')!=='true';element.setAttribute('aria-pressed',String(paused));element.setAttribute('aria-label',(ar()?(paused?'تشغيل':'إيقاف')+' حركة غيمة ':'Word mark: '+(paused?'resume ':'pause '))+(job.title||'')+' · '+element.title);});
   if('IntersectionObserver' in window){
    observer ||= new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting){observer.unobserve(entry.target);const pending=entry.target._horizonJob;delete entry.target._horizonJob;if(pending)request(entry.target,pending);}}},{rootMargin:'80px'});
    element._horizonJob=job;observer.observe(element);
   }else request(element,job);
  }
 }
 function reset(){epoch++;queue=[];waiting.clear();cache.clear();observer?.disconnect();}
 function stats(){for(const [from,to] of [['bookmarksBadge','horizonSavedCount'],['trackerBadge','horizonTrackedCount']]){const source=document.getElementById(from),target=document.getElementById(to);if(source&&target)target.textContent=source.textContent||'0';}}
 window.HorizonUI={emblem,mount,reset,stats};
 document.addEventListener('DOMContentLoaded',()=>{stats();for(const id of ['bookmarksBadge','trackerBadge']){const element=document.getElementById(id);if(element)new MutationObserver(stats).observe(element,{childList:true,subtree:true,characterData:true});}});
})();

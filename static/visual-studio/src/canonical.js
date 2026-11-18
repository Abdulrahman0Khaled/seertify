// Final page ink comes from the exact searchable PDF artifact, never viewport layout.
export function mountCanonical({api,getDoc,getId,isDirty,isPreview}){
 const status=document.getElementById('canonicalStatus');
 let enabled=false,timer,epoch=0,approved=null,inflight=null;
 const focused=()=>!!document.activeElement?.closest('.tiptap,.flow-full-editor');
 const same=(job,snapshot)=>getId()===job.document_id&&getDoc()?.version_id===job.version_id&&!isDirty()&&!isPreview()&&JSON.stringify(getDoc())===snapshot;
 function state(value,message,version=''){status.dataset.state=value;status.dataset.version=String(version);status.textContent=message;}
 function draft(message='المعاينة قيد التحديث'){
  document.querySelectorAll('.resume-page').forEach(page=>page.classList.remove('canonical-ready'));
  state('pending',message);
 }
 function invalidate(message){if(!enabled)return;epoch++;clearTimeout(timer);draft(message);}
 async function attach(job,snapshot,token){
  if(!same(job,snapshot)||token!==epoch)return;
  const pages=[...document.querySelectorAll('.resume-page')];
  if(!job.manifest||pages.length!==job.manifest.pages.length)throw new Error('تعذر مطابقة الصفحات المعتمدة مع المستند.');
  const images=await Promise.all(pages.map(async(page,index)=>{
   const image=new Image();image.className='canonical-page-image';image.alt='';image.setAttribute('aria-hidden','true');image.draggable=false;
   image.dataset.artifactId=job.artifact_id;image.dataset.page=String(index+1);
   image.src=`/api/studio/resumes/${encodeURIComponent(job.document_id)}/renders/${encodeURIComponent(job.id)}/pages/${index+1}`;
   await image.decode();return image;
  }));
  if(!same(job,snapshot)||token!==epoch)return;
  approved={job,snapshot};
  const fontNotes=(job.manifest.font_resolutions||[]).filter(font=>font.substituted).map(font=>`${font.requested} → ${font.resolved}`);
  status.title=fontNotes.length?'الخطوط المستخدمة في المعاينة والتصدير: '+[...new Set(fontNotes)].join('، '):'';
  pages.forEach((page,index)=>{page.querySelector('.canonical-page-image')?.remove();page.prepend(images[index]);});
  if(focused())state('editing','تحرير مؤقت · غادر النص لاعتماد المعاينة',job.version_id);
  else{pages.forEach(page=>page.classList.add('canonical-ready'));state('ready',`معاينة معتمدة · الإصدار ${job.version_id}`,job.version_id);}
 }
 async function refresh(){
  if(!enabled||!getDoc()||isDirty()||isPreview())return null;
  if(focused()){state('editing','تحرير مؤقت · غادر النص لاعتماد المعاينة',getDoc().version_id);return null;}
  const snapshot=JSON.stringify(getDoc()),id=getId(),version=getDoc().version_id,token=epoch;
  if(approved&&same(approved.job,approved.snapshot)&&approved.snapshot===snapshot){await attach(approved.job,snapshot,token);return approved.job;}
  if(inflight?.snapshot===snapshot&&inflight.token===token)return inflight.promise;
  state('pending','جارٍ اعتماد الصفحات…',version);
  const promise=(async()=>{
   let job=await api(`/api/studio/resumes/${encodeURIComponent(id)}/renders`,'POST',{version_id:version});
   const deadline=Date.now()+120000;
   while(['queued','running'].includes(job.status)){
    if(token!==epoch||getId()!==id||isDirty())return null;
    if(Date.now()>deadline)throw new Error('استغرق اعتماد الصفحات وقتًا أطول من المتوقع. أعد المحاولة.');
    state('pending',job.status==='queued'?'المعاينة في طابور المعالجة…':'جارٍ اعتماد الصفحات…',version);
    await new Promise(resolve=>setTimeout(resolve,450));
    if(token!==epoch)return null;
    job=await api(`/api/studio/resumes/${encodeURIComponent(id)}/renders/${encodeURIComponent(job.id)}`);
   }
   if(token!==epoch)return null;
   if(job.status!=='ready'){
    const error=new Error(job.error_code==='LAYOUT_OVERFLOW'?'يوجد نص يتجاوز المساحة. عدّل حجم العنصر أو تقسيم الفقرة قبل التصدير.':'تعذر اعتماد الصفحات. يمكنك متابعة التحرير ثم إعادة المحاولة.');error.code=job.error_code;throw error;
   }
   if(!same(job,snapshot))return null;
   await attach(job,snapshot,token);return same(job,snapshot)?job:null;
  })();
  inflight={snapshot,token,promise};
  try{return await promise;}catch(error){if(token===epoch){draft();state('error',error.message,version);if(error.code==='RENDER_QUEUE_FULL')schedule(2000);}throw error;}
  finally{if(inflight?.promise===promise)inflight=null;}
 }
 function schedule(delay=600){if(!enabled)return;clearTimeout(timer);timer=setTimeout(()=>refresh().catch(()=>{}),delay);}
 document.addEventListener('focusin',event=>{if(enabled&&event.target.closest('.tiptap,.flow-full-editor')){draft();state('editing','تحرير مؤقت · غادر النص لاعتماد المعاينة',getDoc()?.version_id||'');}});
 document.addEventListener('focusout',event=>{if(event.target.closest('.tiptap,.flow-full-editor'))schedule();});
 return {
  configure(value){enabled=!!value;if(enabled){draft();schedule();}else state('disabled','العرض التقليدي');},
  get enabled(){return enabled;},invalidate,schedule,
  onRender(){if(enabled){invalidate();schedule();}},
  async ensure(){
   if(!enabled)return null;
   if(isDirty()||isPreview())throw new Error('انتظر اكتمال الحفظ قبل اعتماد التصدير.');
   if(focused())document.activeElement.blur();
   // Revalidate the durable job: a long-lived tab can outlive artifact retention.
   // submit is idempotent for an existing artifact and rebuilds an evicted one.
   approved=null;
   clearTimeout(timer);
   let job;const deadline=Date.now()+120000;
   while(true){
    try{job=await refresh();break;}
    catch(error){
     if(error.code!=='RENDER_QUEUE_FULL'||Date.now()>deadline||isDirty()||isPreview())throw error;
     state('pending','التصدير ينتظر توفر عامل معالجة…',getDoc()?.version_id||'');
     await new Promise(resolve=>setTimeout(resolve,2000));
    }
   }
   if(!job||status.dataset.state!=='ready')throw new Error('تغيّر المستند أثناء اعتماد المعاينة. أعد التصدير بعد اكتمال الحفظ.');
   return job;
  },
  get approved(){return approved?.job||null;}
 };
}

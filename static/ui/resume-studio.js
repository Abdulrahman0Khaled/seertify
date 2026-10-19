/* Local editing and previews never call an AI provider. Nothing is auto-submitted. */
(() => {
 'use strict';
 const $ = id => document.getElementById(id);
 const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const clone = value => JSON.parse(JSON.stringify(value));
 let locale='ar', current=null, draft=null, dirty=false, busy=false, undo=[], redo=[], caps=null;
 const expandedSections=new Set(['work']);
 const text = (ar,en) => locale==='ar'?ar:en;
 const displayTime = value => value ? new Date(value).toLocaleString(locale==='ar'?'ar-SA':'en-GB',{timeZone:'Etc/GMT-3',dateStyle:'medium',timeStyle:'short'}) : '';
 const names = {
  basics:['الهوية والملخص','Identity and summary'], summary:['الملخص المهني','Professional summary'],
  work:['الخبرات','Experience'], education:['التعليم','Education'], certificates:['الشهادات','Certifications'],
  skills:['المهارات','Skills'], projects:['المشاريع','Projects'], languages:['اللغات','Languages'], sections:['أقسام إضافية','Additional sections'],
  name:['الاسم / الجهة','Name / organization'],label:['المسمى المهني','Professional title'], email:['البريد الإلكتروني','Email'],
  phone:['الهاتف','Phone'],location:['المدينة والدولة','City and country'],url:['الرابط','URL'],profiles:['روابط مهنية','Professional links'],
  position:['المسمى الوظيفي','Position'],startDate:['تاريخ البداية','Start date'],endDate:['تاريخ النهاية أو مستمر','End date or Present'],
  highlights:['المسؤوليات والإنجازات — عبارة لكل سطر','Responsibilities and achievements — one per line'],
  technologies:['التقنيات — واحدة لكل سطر','Technologies — one per line'],results:['النتائج المثبتة — واحدة لكل سطر','Supported results — one per line'],
  employment_type:['نوع العلاقة المهنية','Employment type'],institution:['الجهة التعليمية','Institution'],area:['التخصص','Field of study'],
  studyType:['الدرجة','Degree'],details:['تفاصيل — واحدة لكل سطر','Details — one per line'],issuer:['الجهة المانحة','Issuer'],
  date:['تاريخ الإصدار','Issue date'],expiryDate:['تاريخ الانتهاء','Expiry date'],identifier:['معرف الشهادة','Credential ID'],
  keywords:['المهارات والأدوات — واحدة لكل سطر','Skills and tools — one per line'],level:['المستوى الموثق','Stated proficiency'],
  category:['التصنيف','Category'],description:['الوصف','Description'],role:['دورك في المشروع','Your role'],
  language:['اللغة','Language'],fluency:['المستوى','Fluency'],title:['عنوان القسم','Section heading'],items:['المحتوى — عبارة لكل سطر','Content — one per line'],network:['الشبكة','Network']
 };
 const fields = {
  basics:['name','label','email','phone','location','summary','url'],
  work:['name','position','employment_type','startDate','endDate','summary','highlights','technologies','results'],
  education:['institution','studyType','area','startDate','endDate','details'],
  certificates:['name','issuer','date','expiryDate','identifier','url'],
  skills:['name','category','level','keywords'],projects:['name','role','description','startDate','endDate','highlights','keywords','url'],
  languages:['language','fluency'],sections:['title','items']
 };
 const arrays = new Set(['highlights','technologies','results','details','keywords','items']);
 const long = new Set(['summary','description',...arrays]);
 const order = ['summary','work','education','skills','projects','certificates','languages','sections'];
 const label = key => text(...(names[key]||[key,key]));

 function status(message,error=false){$('status').textContent=message;$('status').classList.toggle('error',error);}
 function processingControls(){
  const remote=caps?.ingest?.external_ocr,enabled=remote?.enabled===true;
  $('externalOcr').disabled=busy||!enabled;$('ocrMode').disabled=busy||!enabled||!$('externalOcr').checked;
  if(!enabled)$('externalOcr').checked=false;
  $('ocrAvailability').textContent=enabled?text('مُعدّ عبر ','Configured through ')+remote.provider+' · '+remote.model+text('؛ الحد الأقصى للصفحات: ','; maximum pages: ')+remote.limits.max_pages:text('المعالجة الخارجية غير مجهزة. يلزم نموذج يدعم PDF في إعدادات مزود المنصة.','External processing is not configured. Set a PDF-capable model for the platform provider.');
 }
 function usageNote(usage){
  if(!usage?.charged)return '';
  return usage.cost_known?text(' احتُسب الطلب ضمن ميزانيتك.',' This request counted toward your budget.'):text(' التكلفة الفعلية غير متاحة؛ بقي حجز الميزانية احتياطيًا.',' Actual cost is unavailable; the budget reservation was retained.');
 }
 async function api(path,method='GET',data,refresh=true,idempotencyKey=crypto.randomUUID()){
  const controller=new AbortController(),timeout=data instanceof FormData&&data.get('run_ocr')==='true'?120000:45000,timer=setTimeout(()=>controller.abort(),timeout);
  let response;
  try{response=await fetch(path,{method,credentials:'same-origin',signal:controller.signal,
    ...(data===undefined?{}:data instanceof FormData?{headers:{'Idempotency-Key':idempotencyKey},body:data}:{headers:{'Content-Type':'application/json','Idempotency-Key':idempotencyKey},body:JSON.stringify(data)})});}
  finally{clearTimeout(timer);}
  if(response.status===401&&refresh){
   const renewed=await fetch('/api/auth/refresh',{method:'POST',credentials:'same-origin'});
   if(renewed.ok)return api(path,method,data,false,idempotencyKey);
   $('authMessage').hidden=false;throw new Error(text('انتهت الجلسة. سجّل الدخول ثم أعد المحاولة.','Your session ended. Sign in and retry.'));
  }
  let result={};try{result=await response.json();}catch(_){/* A failed response is never treated as success. */}
  if(!response.ok){
   const messages={OCR_UNAVAILABLE:text('الملف يتضمن صفحات ممسوحة، ومعالجة OCR غير مجهزة حاليًا. استخدم نسخة نصية أو Word.','Scanned pages were detected. OCR is not configured; use a text PDF or Word file.'),REVISION_CONFLICT:text('تغيّرت السيرة في نافذة أخرى. افتحها مجددًا قبل الحفظ.','This resume changed in another window. Reopen it before saving.'),UNSUPPORTED_REWRITE:text('رُفض الاقتراح لأنه قد يغيّر الحقائق. راجع العبارة أو أضف دليلًا مؤكدًا.','The proposal may change facts and was rejected. Review the passage or add confirmed evidence.'),EVIDENCE_REQUIRED:text('راجع هذه العبارة وأكد صحتها أولًا.','Review and confirm this passage first.'),not_configured:text('خدمة AI غير مجهزة. يمكنك متابعة التحرير والتحليل المحلي.','AI is not configured. Local editing and analysis are available.'),PDF_CONVERTER_UNAVAILABLE:text('محوّل PDF غير مجهز حاليًا. يمكنك تنزيل Word.','PDF conversion is not configured. Download Word instead.')};
   Object.assign(messages,{
    OCR_UNAVAILABLE:data instanceof FormData&&data.get('run_ocr')==='true'?text('تعذرت المعالجة الخارجية مؤقتًا. تحقق من المزود ثم أعد المحاولة.','External processing is temporarily unavailable. Check the provider before retrying.'):text('يحتاج الملف إلى OCR. اختر المعالجة الخارجية إذا كانت مجهزة، أو ارفع نسخة نصية.','This PDF needs OCR. Select configured external processing or upload a text version.'),
    OCR_NOT_CONFIGURED:text('اضبط مزود AI ونموذجًا يدعم PDF أولًا.','Configure AI and a PDF-capable model first.'),
    OCR_MODEL_REQUIRED:text('المزود الحالي يحتاج نموذجًا يدعم PDF في إعداد OCR.','Set a PDF-capable OCR model for the current provider.'),
    OCR_DISABLED:text('المعالجة الخارجية معطلة في إعدادات المنصة.','External processing is disabled in platform settings.'),
    OCR_INVALID_RESPONSE:text('أعاد النموذج نصًا ناقصًا أو غير صالح. لم تُحفظ سيرة من هذه النتيجة.','The model returned incomplete or invalid text. No resume was saved from this result.'),
    OCR_LOW_QUALITY:text('لم يجتز النص الناتج فحص قابلية القراءة. ارفع مسحًا أوضح أو نسخة نصية.','The transcription failed readability checks. Upload a clearer scan or text version.'),
    FACT_REVIEW_REQUIRED:text('صحّح التواريخ غير الصالحة أو الحقائق المتعارضة قبل تأكيدها.','Correct invalid dates or conflicting facts before confirming them.'),
    OCR_PAGE_LIMIT:text('عدد الصفحات المطلوب معالجتها يتجاوز الحد المضبوط. قسّم الملف.','The requested pages exceed the configured OCR limit. Split the file.'),
    OCR_PAGE_MISMATCH:text('لم يغطّ الاستخراج كل الصفحات المطلوبة. لم تُحفظ نتيجة ناقصة.','Extraction did not cover every requested page. No partial result was saved.'),
    budget:text('لا تكفي ميزانيتك اليومية المتبقية لهذا الطلب. يمكنك متابعة التحرير المحلي.','Your remaining daily budget cannot cover this request. Local editing is available.'),
    busy:text('يوجد طلب مماثل قيد المعالجة. انتظر اكتماله قبل المحاولة.','An identical request is processing. Wait for it to finish before retrying.'),
    circuit_open:text('المزود متوقف مؤقتًا بعد أخطاء متكررة. أعد المحاولة لاحقًا.','The provider is temporarily paused after repeated failures. Try later.'),
    rate_limited:text('وصل المزود إلى حد الطلبات. أعد المحاولة لاحقًا.','The provider reached its request limit. Try later.')
   });
   const error=new Error((messages[result.code]||result.error||text('تعذر تنفيذ العملية.','The operation failed.'))+usageNote(result.usage));error.code=result.code;error.status=response.status;throw error;
  }
  return result;
 }
 async function run(action){
  if(busy)return;busy=true;document.body.setAttribute('aria-busy','true');
  document.querySelectorAll('button,input,select,textarea').forEach(x=>x.disabled=true);
  $('resumeSelect').disabled=true;$('importFile').disabled=true;
  try{await action();}catch(error){status(error.name==='AbortError'?text('انتهت مهلة الطلب. حدّث المكتبة للتحقق من آخر حالة قبل المحاولة.','Request timed out. Refresh the library to check the last state before retrying.'):error.message,true);}
  finally{busy=false;document.body.removeAttribute('aria-busy');document.querySelectorAll('button,input,select,textarea').forEach(x=>x.disabled=false);$('resumeSelect').disabled=false;$('importFile').disabled=false;updateDirty();processingControls();}
 }
 function updateDirty(){
  $('dirtyLabel').textContent=dirty?text('تعديلات غير محفوظة','Unsaved changes'):text('محفوظة','Saved');
  $('undoEdit').disabled=!undo.length||busy;$('redoEdit').disabled=!redo.length||busy;
  $('downloadExport').hidden=dirty||!$('downloadExport').getAttribute('href');
 }
 function beforeEdit(){undo.push(clone(draft));if(undo.length>40)undo.shift();redo=[];dirty=true;}
 function changed(){dirty=true;updateDirty();renderPreview();}
 function allowDiscard(){return !dirty||window.confirm(text('لديك تعديلات غير محفوظة. هل تريد تركها؟','Discard your unsaved changes?'));}
 function lookup(path){let value=draft;for(const key of path.split('.'))value=value[key];return value;}
 function assign(path,value){const keys=path.split('.'),last=keys.pop();let target=draft;for(const key of keys)target=target[key];target[last]=value;}
 function field(path,key,value){
  const id='field-'+path.replaceAll('.','-'),wide=long.has(key),content=Array.isArray(value)?value.join('\n'):value||'';
  const nameLabels={basics:text('الاسم الكامل','Full name'),work:text('جهة العمل','Employer'),projects:text('اسم المشروع','Project name'),certificates:text('اسم الشهادة','Certification name'),skills:text('المهارة','Skill')};
  const caption=key==='name'?(nameLabels[path.split('.')[0]]||label(key)):label(key);
  return `<div${wide?' class="wide"':''}><label for="${esc(id)}">${esc(caption)}</label>${wide?`<textarea id="${esc(id)}" rows="${arrays.has(key)?3:4}" data-field="${esc(path)}" data-array="${arrays.has(key)}" dir="auto" maxlength="6000">${esc(content)}</textarea>`:`<input id="${esc(id)}" data-field="${esc(path)}" value="${esc(content)}" dir="auto" maxlength="${['url','email'].includes(key)?500:240}">`}</div>`;
 }
 function renderFields(){
  if(!draft)return;
  const basics=fields.basics.map(key=>field('basics.'+key,key,draft.basics[key])).join('');
  const profiles=(draft.basics.profiles||[]).map((p,i)=>`<fieldset><legend>${esc(label('profiles'))} ${i+1}</legend><div class="field-grid">${field(`basics.profiles.${i}.network`,'network',p.network)}${field(`basics.profiles.${i}.url`,'url',p.url)}</div><button type="button" data-remove-profile="${i}">${esc(text('حذف الرابط','Remove link'))}</button></fieldset>`).join('');
  let html=`<fieldset><legend>${esc(label('basics'))}</legend><div class="field-grid">${basics}</div>${profiles}<button type="button" data-add-profile="true">${esc(text('إضافة رابط مهني','Add professional link'))}</button></fieldset>`;
  const sections=[...(draft.section_order||[]),...order].filter((x,i,a)=>x!=='summary'&&order.includes(x)&&a.indexOf(x)===i);
  for(const section of sections){
   html+=`<details class="editor-section" data-section-panel="${section}"${expandedSections.has(section)?' open':''}><summary>${esc(label(section))} <span class="badge">${(draft[section]||[]).length}</span></summary><div class="section-title"><h3>${esc(label(section))}</h3><div><button type="button" data-section="${section}" data-move="-1" aria-label="${esc(text('رفع القسم','Move section up'))}">↑</button><button type="button" data-section="${section}" data-move="1" aria-label="${esc(text('خفض القسم','Move section down'))}">↓</button></div></div>`;
   const entries=draft[section]||[];
   if(!entries.length)html+=`<p class="small">${esc(text('لا توجد بيانات بعد. استخدم زر الإضافة أسفل المحرر.','No entries yet. Add one below the editor.'))}</p>`;
   entries.forEach((entry,i)=>{
    html+=`<fieldset><legend>${esc(entry.name||entry.institution||entry.title||entry.language||text('إدخال جديد','New entry'))}</legend><div class="entry-toolbar"><button type="button" data-entry-section="${section}" data-entry-index="${i}" data-entry-move="-1" aria-label="${esc(text('رفع العنصر','Move entry up'))}">↑</button><button type="button" data-entry-section="${section}" data-entry-index="${i}" data-entry-move="1" aria-label="${esc(text('خفض العنصر','Move entry down'))}">↓</button><button type="button" data-remove="${section}.${i}">${esc(text('حذف','Remove'))}</button></div><div class="field-grid">${fields[section].map(key=>field(`${section}.${i}.${key}`,key,entry[key])).join('')}</div></fieldset>`;
   });
   html+='</details>';
  }
  $('fieldEditor').innerHTML=html;if(busy)$('fieldEditor').querySelectorAll('button,input,select,textarea').forEach(x=>x.disabled=true);renderFragments();
 }
 function renderFragments(){
  const prior=$('fragmentSelect').value,options=[];
  if(draft.basics.summary)options.push(['basics.summary',label('summary')]);
  for(const section of ['work','projects'])(draft[section]||[]).forEach((entry,i)=>(entry.highlights||[]).forEach((item,j)=>options.push([`${section}.${i}.highlights.${j}`,`${label(section)} ${i+1} · ${item.slice(0,65)}`])));
  $('fragmentSelect').innerHTML=options.map(([value,name])=>`<option value="${esc(value)}">${esc(name)}</option>`).join('');if(options.some(x=>x[0]===prior))$('fragmentSelect').value=prior;
 }
 function renderPreview(){
  if(!draft)return;
  const documentLabel=key=>(names[key]||[key,key])[draft.language==='ar'?0:1];
  const b=draft.basics,p=$('livePreview');p.lang=draft.language;p.dir=draft.language==='ar'?'rtl':'ltr';p.dataset.template=$('templateSelect').value;
  let html=`<h2>${esc(b.name)}</h2><p class="subtitle">${esc(b.label)}</p><p class="contact"><bdi>${esc([b.email,b.phone,b.location,b.url].filter(Boolean).join(' · '))}</bdi></p>`;
  for(const link of b.profiles||[])html+=`<p class="contact"><bdi>${esc([link.network,link.url].filter(Boolean).join(': '))}</bdi></p>`;
  const sequence=[...(draft.section_order||[]),...order].filter((x,i,a)=>order.includes(x)&&a.indexOf(x)===i);
  for(const section of sequence){
   if(section==='summary'){if(b.summary)html+=`<h3>${esc(documentLabel('summary'))}</h3><p>${esc(b.summary)}</p>`;continue;}
   if(!draft[section]?.length)continue;
   html+=`<h3>${esc(documentLabel(section))}</h3>`;
   for(const entry of draft[section]){
    if(section==='sections'){html+=`<p class="role">${esc(entry.title)}</p>`;}else{
     const title=section==='work'?[entry.position,entry.name]:section==='education'?[entry.studyType,entry.area,entry.institution]:section==='languages'?[entry.language,entry.fluency]:[entry.name,entry.issuer,entry.role];
     html+=`<p class="role">${esc(title.filter(Boolean).join(' · '))}</p>`;
    }
    const date=[entry.startDate||entry.date,entry.endDate||entry.expiryDate].filter(Boolean).join(' — ');
    if(date)html+=`<p class="dates"><bdi>${esc(date)}</bdi></p>`;
    for(const key of ['summary','description','employment_type','identifier','url','category','level'])if(entry[key])html+=`<p>${esc(entry[key])}</p>`;
    for(const key of ['highlights','results','details','items'])if(entry[key]?.length)html+=`<ul>${entry[key].map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`;
    for(const key of ['technologies','keywords'])if(entry[key]?.length)html+=`<p>${esc(entry[key].join(' · '))}</p>`;
   }
  }
  p.innerHTML=html;
 }
 function renderEvidence(){
  $('evidenceList').innerHTML=(current.document.evidence||[]).map(x=>`<div class="evidence-item"><b><bdi>${esc(x.field_path)}</bdi></b> <span class="badge">${esc(x.status)}</span><p dir="auto">${esc(x.original_text)}</p><p class="small">${esc(x.source_type)} · ${esc(x.source_id)} ${esc(x.location)}</p></div>`).join('');
  $('sourceLinks').innerHTML=(current.sources||[]).map(x=>`<a class="source-link" href="/api/resumes/${current.id}/sources/${encodeURIComponent(x.id||x.source_id)}">${esc(text('تنزيل المصدر الأصلي: ','Download original source: '))}${esc(x.filename||x.name)}</a>`).join('');
  $('confirmFacts').checked=false;
  renderImportReview();
 }
 function renderImportReview(){
  const sources=current.sources||[],notes=[];
  for(const source of sources){
   const extraction=source.extraction||{};
   if(!extraction.text)continue;
   notes.push((source.filename||'')+'\n'+(extraction.warnings||[]).join('\n')+'\n\n'+extraction.text);
  }
  $('importDetails').hidden=!notes.length;$('importText').textContent=notes.join('\n\n────\n\n');
  const report=current.fact_review||sources.find(x=>x.extraction?.fact_review)?.extraction.fact_review;
  const summaries=sources.map(x=>x.extraction?.quality_assessment).filter(Boolean);
  let html='';
  if(summaries.length)html+=`<p>${esc(text('فحص الاستخراج: ','Extraction checks: '))}${esc(summaries.some(x=>x.status!=='usable')?text('توجد صفحات تحتاج مراجعة','Some pages need review'):text('اجتازت مؤشرات قابلية القراءة','Readability indicators passed'))}</p>`;
  if(report){
   const aligned=report.fields.filter(x=>x.source_aligned).length,confirmed=report.fields.filter(x=>x.status==='user_confirmed').length;
   html+=`<p>${esc(text('حقول مطابقة للمصدر: ','Source-aligned fields: '))}${aligned}/${report.fields.length} · ${esc(text('أكّدها المستخدم: ','User-confirmed: '))}${confirmed}</p>`;
   const issueLabels={malformed_date:text('صيغة تاريخ غير صالحة','Invalid date format'),end_before_start:text('النهاية أسبق من البداية','End precedes start'),conflicting_evidence:text('أدلة متعارضة','Conflicting evidence'),missing_evidence:text('يحتاج مصدرًا أو تأكيدًا','Needs a source or confirmation'),stale_evidence:text('تغيّر الحقل عن دليله','Field differs from its evidence'),not_found_in_sources:text('غير مطابق حرفيًا للمصدر؛ راجعه','No literal source match; review it')};
   html+=`<ul>${report.issues.slice(0,20).map(x=>`<li><bdi>${esc(x.field_path)}</bdi>: ${esc(issueLabels[x.code]||text('تحتاج المعلومة مراجعة','Review this fact'))}</li>`).join('')}</ul>`;
   if(report.truncation?.fields||report.truncation?.issues)html+=`<p>${esc(text('التقرير المعروض مختصر؛ راجع جميع الحقول.','This report is abbreviated; review all fields.'))}</p>`;
  }
  $('importReview').innerHTML=html;
 }
 async function refreshLibrary(selected){
  const result=await api('/api/resumes');$('resumeSelect').innerHTML=`<option value="">${esc(text('اختر سيرة أو أنشئ واحدة','Choose or create a resume'))}</option>`+result.resumes.map(x=>`<option value="${esc(x.id)}">${esc(x.title)} · r${x.revision}${x.parent_id?' ↳':''}</option>`).join('');
  if(selected)$('resumeSelect').value=selected;
 }
 async function history(){
  const id=current.id,result=await api(`/api/resumes/${id}/versions`);if(current?.id!==id)return;
  $('versionList').innerHTML=result.versions.map(x=>`<div class="version-item"><span>r${x.revision} · ${esc(displayTime(x.created_at))}<br>${esc(x.title)}</span><button type="button" data-restore="${x.revision}">${esc(text('استعادة كنسخة جديدة','Restore as new revision'))}</button></div>`).join('');
 }
 async function open(item){
  current=item;draft=clone(item.document);dirty=false;undo=[];redo=[];
  $('workspace').hidden=false;$('resumeTitle').value=item.title;$('documentLanguage').value=draft.language;$('careerLevel').value=draft.career_level;
  $('revisionBadge').textContent='r'+item.revision;$('downloadExport').removeAttribute('href');$('downloadExport').hidden=true;
  $('analysisResult').replaceChildren();$('suggestionList').replaceChildren();$('exportResult').replaceChildren();$('extractedText').textContent='';$('importDetails').hidden=true;
  $('targetInfo').textContent=item.job_target?.title?text('الوظيفة المرتبطة: ','Linked target: ')+(item.job_target.title||'')+' · '+displayTime(item.job_target.snapshot_at):'';
  $('careerResult').replaceChildren();
  renderFields();renderPreview();renderEvidence();updateDirty();await refreshLibrary(item.id);await history();
 }
 async function save(){if(!dirty)return;const item=await api(`/api/resumes/${current.id}`,'PATCH',{document:draft,title:$('resumeTitle').value,revision:current.revision});await open(item);status(text('حُفظت نسخة جديدة من تعديلاتك.','Saved your changes as a new revision.'));}
 function target(){return $('jobSelect').value?{job_id:$('jobSelect').value}:$('jobDescription').value.trim()?{description:$('jobDescription').value.trim()}:{};}
 function displayAnalysis(result){
  const quality=result.content_quality||{},match=result.job_match;
  let html=`<div class="analysis-block"><h3>${esc(text('جودة المحتوى','Content quality'))}</h3><ul>${(quality.checks||[]).map(x=>`<li>${x.passed?'✓':'○'} ${esc(({contact_or_name:text('الاسم أو وسيلة تواصل','Name or contact'),summary:label('summary'),experience_or_projects:text('خبرات أو مشاريع','Experience or projects'),evidence_registry:text('وجود مصادر للحقول','Field provenance')})[x.id]||x.id)}</li>`).join('')}</ul></div>`;
  html+=`<div class="analysis-block"><h3>${esc(text('قابلية القراءة الآلية','Automated readability'))}</h3><p class="small">${esc(text('تُفحص على الملف بعد التصدير؛ المعاينة وحدها لا تكفي.','Checked on the exported file; preview alone is insufficient.'))}</p></div>`;
  if(result.fact_review){const r=result.fact_review;html+=`<div class="analysis-block"><h3>${esc(text('مراجعة الحقائق المهنية','Professional fact review'))}</h3><p>${esc(text('ملاحظات تحتاج مراجعة: ','Issues to review: '))}${r.issue_count??r.issues.length}</p><p class="small">${esc(text('مطابقة المصدر لا تثبت صحة المعلومة في الواقع. التأكيد مسؤولية المستخدم.','Source alignment does not establish real-world truth. Confirmation belongs to the user.'))}</p></div>`;}
  if(match)html+=`<div class="analysis-block"><h3>${esc(text('التوافق مع الوظيفة','Job relevance'))}</h3><p>${esc(text('المتطلبات المدعومة: ','Supported requirements: '))}${esc([...(match.supported?.skills||[]),...(match.supported?.certificates||[])].join('، ')||'—')}</p><p class="warning">${esc(text('غير مثبتة: ','Not evidenced: '))}${esc([...(match.gaps?.skills||[]),...(match.gaps?.certificates||[])].join('، ')||'—')}</p><p class="small">${esc(match.guarantee||'')}</p></div>`;
  $('analysisResult').innerHTML=html;
 }
 function guidance(result){
  const data=result.guidance||result;$('suggestionList').innerHTML=`<ul>${(data.questions||[]).map(x=>`<li>${esc(typeof x==='string'?x:x.question)}</li>`).join('')}</ul>`;
  if(!data.questions?.length)$('suggestionList').textContent=text('لا توجد أسئلة استكمال آلية لهذه البيانات. يمكنك إضافة تفاصيل موثقة في المحرر.','No automatic follow-up questions for these fields. Add supported details in the editor.');
 }
 function proposal(item){
  $('suggestionList').innerHTML=`<article class="suggestion-item"><p>${esc(item.reason)}</p><div class="proposal-compare"><div><b>${esc(text('الأصل','Original'))}</b><p dir="auto">${esc(item.original_text)}</p></div><div><label for="proposalText">${esc(text('المقترح — قابل للتعديل','Proposal — editable'))}</label><textarea id="proposalText" rows="5" dir="auto">${esc(item.proposed_text)}</textarea></div></div><p class="small">${esc(text('الفحص آلي ومحافظ، ولا يغني عن مراجعة صحة المعنى.','The conservative automated screen does not replace factual review.'))}</p><div class="actions"><button type="button" class="primary" data-decide="accept" data-suggestion="${esc(item.id)}">${esc(text('قبول التعديل','Accept change'))}</button><button type="button" data-decide="reject" data-suggestion="${esc(item.id)}">${esc(text('رفض','Reject'))}</button></div></article>`;
 }

 $('fieldEditor').addEventListener('input',event=>{const el=event.target;if(!el.dataset.field)return;beforeEdit();assign(el.dataset.field,el.dataset.array==='true'?el.value.split('\n').map(x=>x.trim()).filter(Boolean):el.value);changed();});
 $('fieldEditor').addEventListener('change',()=>renderFragments());
 $('fieldEditor').addEventListener('toggle',event=>{const section=event.target.dataset.sectionPanel;if(section){if(event.target.open)expandedSections.add(section);else expandedSections.delete(section);}},true);
 $('fieldEditor').addEventListener('click',event=>{
  const button=event.target.closest('button');if(!button||busy)return;
  if(button.dataset.field)return;
  if(button.dataset.remove){const [section,index]=button.dataset.remove.split('.');beforeEdit();draft[section].splice(Number(index),1);}
  else if(button.dataset.section){beforeEdit();const seq=[...(draft.section_order||[]),...order].filter((x,i,a)=>a.indexOf(x)===i),i=seq.indexOf(button.dataset.section),j=i+Number(button.dataset.move);if(j>=0&&j<seq.length)[seq[i],seq[j]]=[seq[j],seq[i]];draft.section_order=seq;}
  else if(button.dataset.entrySection){beforeEdit();const rows=draft[button.dataset.entrySection],i=Number(button.dataset.entryIndex),j=i+Number(button.dataset.entryMove);if(j>=0&&j<rows.length)[rows[i],rows[j]]=[rows[j],rows[i]];}
  else if(button.dataset.addProfile){beforeEdit();draft.basics.profiles.push({network:'',url:''});}
  else if(button.dataset.removeProfile!==undefined){beforeEdit();draft.basics.profiles.splice(Number(button.dataset.removeProfile),1);}
  else return;
  renderFields();changed();
 });
 $('newResume').addEventListener('click',()=>run(async()=>{if(!allowDiscard())return;await open(await api('/api/resumes','POST',{title:text('السيرة الأساسية','Master Resume'),document:{language:locale,section_order:order}}));status(text('ابدأ بمعلوماتك الفعلية وأضف أقسامًا تناسب مسارك.','Start with your actual facts and add sections that fit your career.'));}));
 $('fromProfile').addEventListener('click',()=>run(async()=>{if(!allowDiscard())return;await open(await api('/api/resumes','POST',{from_profile:true,title:text('سيرة من ملفي الشخصي','Resume from my profile')}));status(text('نُسخت البيانات للمراجعة. لم يتغير ملفك الشخصي.','Profile facts copied for review.'));}));
 $('resumeSelect').addEventListener('change',()=>run(async()=>{const id=$('resumeSelect').value;if(!id)return;if(!allowDiscard()){$('resumeSelect').value=current?.id||'';return;}await open(await api('/api/resumes/'+id));status('');}));
 $('externalOcr').addEventListener('change',processingControls);
 $('importFile').addEventListener('change',()=>run(async()=>{
  const file=$('importFile').files[0];if(!file)return;if(!allowDiscard())return;
  if(file.size>5*1024*1024)throw new Error(text('الحد الأقصى 5 ميغابايت.','Maximum file size is 5 MB.'));
  const external=$('externalOcr').checked&&/\.pdf$/i.test(file.name);
  status(external?text('جارٍ فحص PDF ومعالجة الصفحات المختارة عبر المزود…','Inspecting PDF and processing selected pages through the provider…'):text('جارٍ استخراج الملف ضمن حدود المعالجة…','Extracting the document within processing limits…'));
  const form=new FormData();form.append('file',file);form.append('mode','rebuild');
  if(external){form.append('run_ocr','true');form.append('processing_mode',$('ocrMode').value);form.append('language_hint','auto');}
  const result=await api('/api/resumes/import','POST',form);await open(result);
  $('importDetails').hidden=false;$('importText').textContent=(result.extraction.warnings||[]).join('\n')+'\n\n'+result.extraction.text;
  status(text('اكتمل الاستيراد. راجع الحقول المستخرجة قبل تأكيدها.','Import complete. Review extracted fields before confirming.')+usageNote(result.usage));
  $('importFile').value='';$('externalOcr').checked=false;
 }));
 $('resumeTitle').addEventListener('input',()=>{dirty=true;updateDirty();});
 $('documentLanguage').addEventListener('change',()=>{beforeEdit();draft.language=$('documentLanguage').value;changed();});
 $('careerLevel').addEventListener('change',()=>{beforeEdit();draft.career_level=$('careerLevel').value;changed();});
 $('saveResume').addEventListener('click',()=>run(save));
 $('undoEdit').addEventListener('click',()=>{if(!undo.length)return;redo.push(clone(draft));draft=undo.pop();$('documentLanguage').value=draft.language;$('careerLevel').value=draft.career_level;renderFields();changed();});
 $('redoEdit').addEventListener('click',()=>{if(!redo.length)return;undo.push(clone(draft));draft=redo.pop();$('documentLanguage').value=draft.language;$('careerLevel').value=draft.career_level;renderFields();changed();});
 $('addEntry').addEventListener('click',()=>{const section=$('addSectionType').value;expandedSections.add(section);beforeEdit();const entry={};for(const key of fields[section])entry[key]=arrays.has(key)?[]:'';if(section==='sections')entry.id='section-'+crypto.randomUUID();(draft[section]||=[]).push(entry);renderFields();changed();});
 $('templateSelect').addEventListener('change',renderPreview);
 $('verifyFacts').addEventListener('click',()=>run(async()=>{if(!$('confirmFacts').checked)throw new Error(text('أكّد أنك راجعت جميع الحقول أولًا.','Confirm that you reviewed every displayed field.'));await save();await open(await api(`/api/resumes/${current.id}/verify`,'POST',{confirmed:true,revision:current.revision}));status(text('حُفظ تأكيدك على المعلومات.','Your factual confirmation was recorded.'));}));
 $('findJobs').addEventListener('click',()=>run(async()=>{const result=await api('/api/resumes/jobs?q='+encodeURIComponent($('jobSearch').value));$('jobSelect').innerHTML=`<option value="">${esc(text('اختر وظيفة أو الصق الوصف','Choose a job or paste a description'))}</option>`+result.jobs.map(x=>`<option value="${esc(x.job_id)}">${esc(x.title)} · ${esc(x.company)}</option>`).join('');status(text(`عُرضت ${result.jobs.length} وظيفة من الأرشيف.`,`${result.jobs.length} archived jobs shown.`));}));
 $('analyzeResume').addEventListener('click',()=>run(async()=>{await save();displayAnalysis(await api(`/api/resumes/${current.id}/analyze`,'POST',target()));status(text('اكتمل الفحص المحلي دون طلب AI.','Local analysis complete.'));}));
 $('tailorResume').addEventListener('click',()=>run(async()=>{await save();const result=await api(`/api/resumes/${current.id}/tailor`,'POST',{...target(),revision:current.revision});await open(result);status(text('أُنشئت نسخة مستقلة مرتبطة بوصف الوظيفة. راجع ترتيب محتواها.','Created a separate version linked to the job snapshot. Review its ordering.'));}));
 $('localGuidance').addEventListener('click',()=>run(async()=>{await save();guidance(await api(`/api/resumes/${current.id}/suggest`));}));
 $('aiSuggest').addEventListener('click',()=>run(async()=>{const path=$('fragmentSelect').value;await save();status(text('جارٍ طلب اقتراح للعبارة المحددة…','Requesting a proposal for the selected passage…'));const result=await api(`/api/resumes/${current.id}/suggest`,'POST',{revision:current.revision,use_ai:true,field_path:path});proposal(result.suggestion);status(text('الاقتراح معروض للمراجعة؛ لم يُطبّق بعد.','Proposal ready for review.'));}));
 $('suggestionList').addEventListener('click',event=>{const btn=event.target.closest('[data-decide]');if(!btn)return;run(async()=>{if(dirty)throw new Error(text('احفظ التعديلات ثم اطلب اقتراحًا جديدًا.','Save your edits and request a fresh proposal.'));const result=await api(`/api/resumes/${current.id}/suggestions/${btn.dataset.suggestion}`,'POST',{decision:btn.dataset.decide,revision:current.revision,proposed_text:$('proposalText')?.value});await open(result);status(btn.dataset.decide==='accept'?text('طُبّق تعديل العبارة فقط وحُفظ إصدار جديد.','Applied the selected passage change in a new revision.'):text('رُفض الاقتراح.','Proposal rejected.'));});});
 $('versionList').addEventListener('click',event=>{const btn=event.target.closest('[data-restore]');if(!btn)return;run(async()=>{if(!allowDiscard())return;await open(await api(`/api/resumes/${current.id}/restore`,'POST',{revision:current.revision,restore_revision:Number(btn.dataset.restore)}));status(text('استُعيدت البيانات في إصدار جديد مع الاحتفاظ بالسجل.','Restored the content as a new revision.'));});});
 $('exportResume').addEventListener('click',()=>run(async()=>{
  await save();status(text('جارٍ إعداد الملف وفحص محتواه…','Preparing and verifying the document…'));
  const result=await api(`/api/resumes/${current.id}/render`,'POST',{revision:current.revision,format:$('exportFormat').value,template_id:$('templateSelect').value});
  $('downloadExport').href=result.download_url;$('downloadExport').hidden=false;
  $('extractedText').textContent=result.validation.extracted_text||'';
  const notes=[...(result.validation.issues||[]),...(result.validation.warnings||[])];
  const statusText=result.validation.status==='valid'?text('الملف اجتاز فحص النص','Text validation passed'):text('الملف اجتاز الفحص مع ملاحظات','Text validation passed with warnings');
  $('exportResult').dataset.status=result.validation.status;
  $('exportResult').innerHTML=`<p class="${result.validation.status==='valid'?'pass':'warning'}">${esc(statusText)}</p><ul class="small">${notes.map(x=>`<li>${esc(typeof x==='string'?x:JSON.stringify(x))}</li>`).join('')}</ul>`;
  status(text('اكتمل إعداد الملف وفحص النص. راجع التحذيرات والتخطيط قبل استخدامه.','File prepared and text checked. Review warnings and layout before using it.'));
 }));
 $('deleteResume').addEventListener('click',()=>run(async()=>{if(!window.confirm(text('حذف هذه السيرة ومصادرها وإصداراتها وتصديراتها نهائيًا؟','Permanently delete this resume, its sources, versions and exports?')))return;await api(`/api/resumes/${current.id}`,'DELETE');current=null;draft=null;dirty=false;$('workspace').hidden=true;await refreshLibrary();status(text('حُذفت السيرة وملفاتها من الاستوديو.','Resume and its Studio files deleted.'));}));
 $('careerContext').addEventListener('click',()=>run(async()=>{await save();const result=await api(`/api/resumes/${current.id}/career-context`);$('careerResult').textContent=text('المهارات المؤكدة المتاحة للتحليل المهني: ','Confirmed skills available to career analysis: ')+(result.profile.skills||[]).join(' · ');status(text('اكتمل تحليل حقائق السيرة بمحرك التطوير المهني. لا تُحوّل التوصيات إلى مؤهلات مكتسبة.','Confirmed facts analyzed with the existing career engine. Learning recommendations remain separate.'));}));
 $('linkApplication').addEventListener('click',()=>run(async()=>{const href=$('downloadExport').getAttribute('href');if(dirty||!href)throw new Error(text('احفظ السيرة وصدّر ملفًا أولًا.','Save and export the resume first.'));const exportId=new URL(href,location.origin).searchParams.get('export_id');await api(`/api/resumes/${current.id}/link-application`,'POST',{revision:current.revision,export_id:exportId});status(text('سُجّلت نسخة السيرة في طلباتك كمسودة. لم يُرسل أي طلب.','Recorded this resume version as a draft application.'));}));
 $('toggleLocale').addEventListener('click',()=>{locale=locale==='ar'?'en':'ar';document.documentElement.lang=locale;document.documentElement.dir=locale==='ar'?'rtl':'ltr';$('toggleLocale').textContent=locale==='ar'?'English':'العربية';document.querySelectorAll('[data-ar][data-en]').forEach(x=>x.textContent=x.dataset[locale]);processingControls();if(draft){renderFields();renderPreview();renderEvidence();updateDirty();}});
 window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
 run(async()=>{const result=await api('/api/resumes/capabilities');caps=result.capabilities;$('templateSelect').innerHTML=result.templates.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('');for(const option of $('exportFormat').options)if(option.value==='pdf'&&!caps.render.pdf){option.disabled=true;option.textContent='PDF · '+text('المحوّل غير مجهّز','converter not configured');}await refreshLibrary();status(text('اختر سيرة محفوظة، أو ابدأ من بياناتك.','Choose a saved resume or start with your facts.'));});
})();

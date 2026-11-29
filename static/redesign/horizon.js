'use strict';
// Deliberately isolated demonstration: no account, API, or candidate data is used.
const jobs = window.HORIZON_JOBS;
// Extract grounded work phrases, not arbitrary initials or generated claims.
const workPhrases = ['منصات بيانات','معالجة البيانات','فرق التحليل','لوحات معلومات','مؤشرات','قرارات الأعمال','بيانات العمليات','تقارير دورية','تحسين الأداء','تعلم آلي','فرق المنتج','حلول عملية'];
function keywords(job){return workPhrases.filter(phrase=>job.description.includes(phrase)).slice(0,5);}
function wordCloud(job){
 const cloud=job.cloud;
 if(!cloud)return '';
 return `<figure class="word-cloud shaped-cloud cloud-emblem" aria-labelledby="cloud-caption-${job.id}"><figcaption id="cloud-caption-${job.id}" class="cloud-caption sr-only"><span>بصمة ${escape(job.title)} <small>${escape(cloud.shape)}</small></span></figcaption><button class="cloud-motion" data-cloud-motion="${job.id}" aria-pressed="false" aria-label="إيقاف حركة غيمة ${escape(job.title)}" title="بصمة الفرصة · ${escape(cloud.shape)} · انقر لإيقاف الحركة"><span class="sr-only" aria-hidden="true">Ⅱ</span><span class="cloud-stage" style="--cloud-phase:-${job.id*1.7}s;--cloud-duration:${12+job.id*2}s"><img class="cloud-art cloud-light" src="${escape(cloud.light)}?v=5" alt="" aria-hidden="true" width="920" height="600" loading="lazy" decoding="async"><img class="cloud-art cloud-dark" src="${escape(cloud.dark)}?v=5" alt="" aria-hidden="true" width="920" height="600" loading="lazy" decoding="async"></span></button><p class="cloud-accessible sr-only">${escape(cloud.terms.join('، '))}. توزيع بصري بحسب الصلة بالوصف، وليس مقياساً للتوافق أو إحصاءً لتكرار الكلمات.</p></figure>`;
}
function safeUrl(value){try{const url=new URL(value);return url.protocol==='https:'?url.href:'';}catch{return '';}}
function companyLogo(job){const url=safeUrl(job.logoUrl);return url?`<img class="company-logo" src="${escape(url)}" alt="شعار ${escape(job.company)}" loading="lazy" referrerpolicy="no-referrer">`:'';}
function actions(job){const url=safeUrl(job.applyUrl);return `<div class="card-actions">${url?`<a class="apply-button" href="${escape(url)}" target="_blank" rel="noopener noreferrer">التقديم الخارجي <span aria-hidden="true">↗</span></a>`:'<button class="apply-button" disabled aria-label="التقديم الخارجي، غير متاح للوظيفة التوضيحية" title="لا يوجد إعلان فعلي لهذه الوظيفة التوضيحية">التقديم الخارجي <span aria-hidden="true">↗</span></button>'}<button class="tailor-button" data-tailor="${job.id}">تخصيص السيرة <span aria-hidden="true">↖</span></button></div>${url?'':'<p class="action-note">مثال توضيحي · رابط التقديم غير متاح.</p>'}`;}
const $ = id => document.getElementById(id);
const icons = {
 bookmark:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M6 4h12v17l-6-4-6 4z"/></svg>',
 pin:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2"/></svg>',
 case:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V3h8v4M3 12h18M10 12v3h4v-3"/></svg>'
};
let activePortal = '', savedOnly = false;
let saved = new Set();
try { const stored = JSON.parse(localStorage.getItem('horizon-demo-saved') || '[]'); if(Array.isArray(stored)) saved = new Set(stored.filter(id=>jobs.some(job=>job.id===id))); } catch {}
function persist(key,value){try{localStorage.setItem(key,value);}catch{}}
const escape = value => String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
function tags(job){return job.skills.map(skill=>`<span class="skill" lang="en">${escape(skill)}</span>`).concat(job.missing.map(skill=>`<span class="skill missing" lang="en" aria-label="مهارة تحتاج إلى تطوير: ${escape(skill)}">${escape(skill)}</span>`)).join('');}
function render(){
 const query = $('query').value.trim().toLocaleLowerCase();
 const company = $('company').value.trim().toLocaleLowerCase();
 const filtered = jobs.filter(job=>(!savedOnly||saved.has(job.id))&&(!activePortal||job.portal===activePortal)&&(!$('city').value||job.city===$('city').value)&&(!$('level').value||job.level===$('level').value)&&job.score>=Number($('min-score').value)&&job.company.toLocaleLowerCase().includes(company)&&(!query||[job.title,job.company,job.description,...job.skills,...job.missing].join(' ').toLocaleLowerCase().includes(query))).sort((a,b)=>$('sort').value==='recent'?a.age-b.age:b.score-a.score);
 $('result-count').textContent=String(filtered.length).padStart(2,'0');
 $('saved-count').textContent=saved.size;
 $('results-title').firstChild.textContent=savedOnly?'فرصك المحفوظة ':'فرص تستحق الاكتشاف ';
 $('result-summary').textContent=`${filtered.length} فرص توضيحية${activePortal?' · '+activePortal:''} · ${savedOnly?'محفوظة في هذا المتصفح فقط':'ليست نتائج بحث مباشرة'}`;
 const count=[$('company').value,$('level').value,Number($('min-score').value)].filter(Boolean).length;
 $('filter-count').textContent=count?`(${count})`:'';
 $('job-list').innerHTML=filtered.length?filtered.map(job=>`<article class="job-card" aria-labelledby="job-${job.id}"><div class="job-top"><div class="job-source"><span class="portal-tag">${escape(job.portal)}</span><span>·</span><span>${job.age===0?'اليوم':job.age===1?'أمس':job.age===2?'منذ يومين':'منذ '+job.age+' أيام'}</span></div><button class="save-button" data-save="${job.id}" aria-label="${saved.has(job.id)?'إلغاء حفظ':'حفظ'} ${escape(job.title)}" aria-pressed="${saved.has(job.id)}">${icons.bookmark}</button></div><div class="job-heading">${wordCloud(job)}${companyLogo(job)}<div class="job-title-block"><h3 id="job-${job.id}">${escape(job.title)}</h3><p>${escape(job.company)}</p></div><div class="job-score ${job.score<80?'moderate':''}" aria-label="توافق ${job.score} بالمئة"><div class="small-ring" style="--score:${job.score}"><b>${job.score}%</b></div><span>${job.score>=80?'توافق قوي':'توافق متوسط'}</span></div></div><div class="job-meta"><span>${icons.pin}${escape(job.city)}</span><span>${icons.case}${job.mode}</span><span>${job.experience}</span><span>${job.level}</span></div>${job.history?`<span class="history-tag">↻ ${job.history}</span>`:''}<div class="tags">${tags(job)}</div>${actions(job)}<div class="job-bottom"><details><summary>لماذا هذه الدرجة؟</summary><div class="reasons"><p class="good">↗ ${job.strength}</p><p class="gap">+ ${job.gap}</p><p>درجة توضيحية لا تستند إلى سيرتك الذاتية.</p></div></details><button class="details-button" data-details="${job.id}">تفاصيل الفرصة <span aria-hidden="true">↖</span></button></div></article>`).join(''):'<div class="empty-state"><h3>مساحة لفرص جديدة</h3><p>'+(savedOnly?'لم تحفظ فرصة تطابق هذه الفلاتر بعد.':'لا توجد أمثلة تطابق بحثك. جرّب مدينة أخرى أو قلّل الفلاتر.')+'</p><button class="text-button" id="empty-reset">إعادة ضبط البحث</button></div>';
}
$('search-form').addEventListener('submit',event=>{event.preventDefault();render();$('results').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});});
for(const id of ['query','company']) $(id).addEventListener('input',render);
for(const id of ['city','level','min-score','sort']) $(id).addEventListener('change',render);
document.querySelectorAll('[data-portal]').forEach(button=>button.addEventListener('click',()=>{activePortal=button.dataset.portal;updatePortals();render();}));
function updatePortals(){document.querySelectorAll('[data-portal]').forEach(button=>{const selected=button.dataset.portal===activePortal;button.classList.toggle('active',selected);button.setAttribute('aria-pressed',String(selected));});}
$('filter-toggle').addEventListener('click',()=>{const open=$('filter-toggle').getAttribute('aria-expanded')!=='true';$('filter-toggle').setAttribute('aria-expanded',String(open));$('advanced-filters').hidden=!open;});
function reset(){for(const id of ['query','company','city','level']) $(id).value='';$('min-score').value='0';activePortal='';updatePortals();render();}
$('reset').addEventListener('click',reset);
function setView(savedView){savedOnly=savedView;for(const [id,active] of [['nav-search',!savedView],['nav-saved',savedView]]){$(id).classList.toggle('active',active);$(id).setAttribute('aria-pressed',String(active));}document.querySelector('.breadcrumb strong').textContent=savedView?'الوظائف المحفوظة':'اكتشف الفرص';render();$('results').scrollIntoView({behavior:'smooth'});}
$('nav-search').addEventListener('click',()=>setView(false));$('nav-saved').addEventListener('click',()=>setView(true));
let toastTimer;
function toast(text){clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,2600);}
$('job-list').addEventListener('error',event=>{if(event.target.matches('img.company-logo'))event.target.remove();},true);
$('job-list').addEventListener('click',event=>{
 const motionButton=event.target.closest('[data-cloud-motion]');
 if(motionButton){const paused=motionButton.getAttribute('aria-pressed')!=='true';motionButton.setAttribute('aria-pressed',String(paused));motionButton.closest('.shaped-cloud').classList.toggle('motion-paused',paused);motionButton.setAttribute('aria-label',`${paused?'تشغيل':'إيقاف'} حركة غيمة ${jobs.find(job=>job.id===Number(motionButton.dataset.cloudMotion)).title}`);motionButton.firstElementChild.textContent=paused?'▷':'Ⅱ';return;}
 const saveButton=event.target.closest('[data-save]');
 if(saveButton){const id=Number(saveButton.dataset.save),job=jobs.find(job=>job.id===id),wasSaved=saved.has(id);if(wasSaved)saved.delete(id);else saved.add(id);persist('horizon-demo-saved',JSON.stringify([...saved]));$('saved-count').textContent=saved.size;toast(wasSaved?'أُزيلت من محفوظات التجربة':'حُفظت الفرصة في هذا المتصفح');if(savedOnly){render();($('job-list').querySelector('[data-save]')||$('nav-saved')).focus();}else{saveButton.setAttribute('aria-pressed',String(!wasSaved));saveButton.setAttribute('aria-label',`${wasSaved?'حفظ':'إلغاء حفظ'} ${job.title}`);}return;}
 const tailorButton=event.target.closest('[data-tailor]');
 const detailsButton=event.target.closest('[data-details]');
 if(detailsButton||tailorButton){const job=jobs.find(job=>job.id===Number((tailorButton||detailsButton).dataset[tailorButton?'tailor':'details']));$('dialog-title').textContent=(tailorButton?'تخصيص السيرة: ':'')+job.title;$('dialog-meta').textContent=`${job.company} · ${job.city} · ${job.portal}`;$('dialog-description').textContent=tailorButton?'معاينة لمسار تخصيص السيرة لهذه الفرصة. استخدم معلوماتك المثبتة فقط عند إعداد النسخة المستهدفة.':job.description;$('tailor-preview').hidden=!tailorButton;$('tailor-preview').innerHTML=tailorButton?`<h3>ما الذي تبرزه في سيرتك؟</h3><ol>${keywords(job).map(word=>`<li>أضف مثالاً موثقاً على ${escape(word)} إذا كان ضمن خبرتك.</li>`).join('')}</ol><label for="tailor-notes">ملاحظاتك لهذه الفرصة (للتجربة فقط)</label><textarea id="tailor-notes" placeholder="دوّن مشروعاً أو إنجازاً حقيقياً يدعم توافقك…"></textarea><p>هذه معاينة محلية؛ لم تُستخدم سيرتك ولم تُنشأ مسودة في حسابك.</p>`:'';$('dialog-skills').innerHTML=tags(job);$('job-dialog').showModal();return;}
 if(event.target.closest('#empty-reset'))reset();
});
$('close-dialog').addEventListener('click',()=>$('job-dialog').close());$('dialog-done').addEventListener('click',()=>$('job-dialog').close());
$('job-dialog').addEventListener('click',event=>{if(event.target===$('job-dialog')){const bounds=$('job-dialog').getBoundingClientRect();if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)$('job-dialog').close();}});
function setTheme(dark){document.documentElement.dataset.theme=dark?'dark':'light';$('theme-toggle').setAttribute('aria-pressed',String(dark));$('theme-toggle').setAttribute('aria-label',dark?'تفعيل الوضع الفاتح':'تفعيل الوضع الداكن');}
let theme='light';try{theme=localStorage.getItem('horizon-demo-theme')||'light';}catch{}setTheme(theme==='dark');
$('theme-toggle').addEventListener('click',()=>{const dark=document.documentElement.dataset.theme!=='dark';setTheme(dark);persist('horizon-demo-theme',dark?'dark':'light');});
render();

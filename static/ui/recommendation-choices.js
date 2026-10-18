/* Persistent user choices. Accepting a suggestion never confirms a qualification. */
(() => {
  'use strict';
  let items = [], loadedOwner = null, loading = null, busy = false, epoch = 0, revision = 0;
  const words = (ar,en) => isArabic ? ar : en;
  const norm = value => String(value || '').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
  const owner = () => currentUser?.id || currentUser?.sub || currentUser?.email || '';
  const cvKey = () => selectedCVId || '';
  const matching = descriptor => items.find(item => item.source_cv_id === (descriptor.cv_id || '') && item.kind === descriptor.kind && norm(item.name) === norm(descriptor.name));
  const accepted = () => items.filter(item => item.status === 'accepted');
  window.acceptedRecommendationChoicesForCurrentCV = () => accepted().filter(item => (item.source_cv_id || '') === cvKey());
  window.recommendationDecisionControls = function(kind, name, label, source, sample, targetSkill = null) {
    if (!name) return '';
    const descriptor = {kind, name, label:label || name, source, target_skill:targetSkill, cv_id:selectedCVId || null,
      positions: sample?.positions || (careerHubData?.target_role ? [careerHubData.target_role] : []),
      locations:sample?.locations || [], days:sample?.days || 90, _scope:aiWorkflowScope()};
    const item = matching(descriptor);
    return `<div class="recommendation-decisions flex flex-wrap gap-2 mt-3" data-recommendation-choice="${escapeHtml(JSON.stringify(descriptor))}"><button type="button" class="rec-accept px-3 py-2 rounded-lg border border-brand-300 text-xs font-bold" data-help-topic="acceptRecommendation" aria-pressed="${item?.status==='accepted'}" ${busy || item?.status==='accepted' ? 'disabled' : ''} onclick="decideRecommendation(this,'accepted')">${words(item?.status==='accepted'?'مضافة ✓':'إضافة',item?.status==='accepted'?'Added ✓':'Add')}</button><button type="button" class="rec-reject px-3 py-2 rounded-lg border border-slate-300 text-xs" data-help-topic="rejectRecommendation" aria-pressed="${item?.status==='rejected'}" ${busy || item?.status==='rejected' ? 'disabled' : ''} onclick="decideRecommendation(this,'rejected')">${words(item?.status==='rejected'?'مرفوضة':'رفض',item?.status==='rejected'?'Rejected':'Reject')}</button></div>`;
  };
  function update() {
    const toolbar = document.getElementById('acceptedRecommendationsBtn');
    if (toolbar) toolbar.textContent = words(`التوصيات المقبولة (${accepted().length})`,`Accepted recommendations (${accepted().length})`);
    for (const row of document.querySelectorAll('[data-recommendation-choice]')) {
      const descriptor = JSON.parse(row.dataset.recommendationChoice), item = matching(descriptor);
      for (const [selector,status,ar,en] of [['.rec-accept','accepted','إضافة','Add'],['.rec-reject','rejected','رفض','Reject']]) {
        const button = row.querySelector(selector); if (!button) continue;
        const selected = item?.status === status;
        button.setAttribute('aria-pressed',String(selected));
        button.disabled = busy || selected;
        button.textContent = selected ? words(status==='accepted'?'مضافة ✓':'مرفوضة',status==='accepted'?'Added ✓':'Rejected') : words(ar,en);
      }
    }
    if (!document.getElementById('acceptedRecommendationsModal')?.classList.contains('hidden')) renderCollection();
    window.syncRecommendationActions?.();
  }
  window.loadRecommendationChoices = async function(force = false) {
    if (!owner()) return;
    if (!force && loadedOwner === owner()) { update(); return; }
    if (loading) return loading;
    const who=owner(), started=epoch, serial=revision;
    const request = (async()=>{
      try {
        const data=await (await apiFetch('/api/recommendations/choices')).json();
        if (who!==owner() || started!==epoch || serial!==revision) return;
        items=Array.isArray(data.items)?data.items:[]; loadedOwner=who; update();
      } catch(error) { if (who===owner() && started===epoch && force) showToast(error.message,'error'); }
    })();
    loading=request;
    try { await request; } finally { if (loading===request) loading=null; }
  };
  window.resetRecommendationChoices = function() {
    epoch++;revision++;items=[];loadedOwner=null;loading=null;busy=false;
    const modal=document.getElementById('acceptedRecommendationsModal');
    if (modal && activeDialog===modal) hideDialog(modal.id,false);
    document.getElementById('acceptedRecommendationsList')?.replaceChildren();
    document.getElementById('rejectedRecommendationsList')?.replaceChildren();
    update();
  };
  window.refreshRecommendationChoicesUI = update;
  window.decideRecommendation = async function(button,status) {
    if (busy) return;
    const row=button.closest('[data-recommendation-choice]'), descriptor=JSON.parse(row.dataset.recommendationChoice);
    if (descriptor._scope!==aiWorkflowScope() || (descriptor.cv_id||'')!==cvKey()) { showToast(words('حدّث التحليل قبل حفظ اختيارك.','Refresh the analysis before saving this choice.'),'info'); return; }
    const who=owner(), started=epoch;busy=true;revision++;update();
    try {
      const {_scope,...payload}=descriptor;
      const result=await (await apiFetch('/api/recommendations/choices',{method:'POST',headers:getAuthHeaders(),body:JSON.stringify({...payload,status})})).json();
      if (who!==owner() || started!==epoch) return;
      items=Array.isArray(result.items)?result.items:items;loadedOwner=who;
      showToast(words(status==='accepted'?'أضيفت إلى التوصيات المقبولة.':'حُفظ الرفض؛ يمكنك التراجع من نافذة التوصيات.',status==='accepted'?'Added to accepted recommendations.':'Rejection saved. You can undo it in the collection.'),'success');
    } catch(error) { if (who===owner() && started===epoch) showToast(error.message,'error'); }
    finally { if (who===owner() && started===epoch) {busy=false;update();} }
  };
  window.removeRecommendationChoice = async function(identity) {
    if (busy) return;
    const who=owner(),started=epoch;busy=true;revision++;update();
    try {
      const data=await (await apiFetch('/api/recommendations/choices/'+encodeURIComponent(identity),{method:'DELETE',headers:getAuthHeaders()})).json();
      if (who!==owner() || started!==epoch) return;
      items=Array.isArray(data.items)?data.items:items;
    } catch(error) { if (who===owner() && started===epoch) showToast(error.message,'error'); }
    finally { if (who===owner() && started===epoch) {busy=false;update();} }
  };
  window.openAcceptedRecommendations = async function() {
    renderCollection();showDialog('acceptedRecommendationsModal','closeAcceptedRecommendations');
    await loadRecommendationChoices(true);
  };
  window.generateFromAcceptedRecommendations = function() {
    if (!acceptedRecommendationChoicesForCurrentCV().length || busy) return;
    hideDialog('acceptedRecommendationsModal');
    return generateRecommendationDraft('accepted');
  };
  function renderCollection() {
    const modal=document.getElementById('acceptedRecommendationsModal');if(!modal)return;
    const focusedChoice=document.activeElement?.closest('[data-choice-id]')?.dataset.choiceId;
    document.getElementById('acceptedRecommendationsTitle').textContent=words('التوصيات المقبولة','Accepted recommendations');
    document.getElementById('acceptedRecommendationsHelp').textContent=words('تُحفظ اختياراتك في حسابك. تظهر هنا جميع السير؛ تطوير السيرة والتوليد يستخدمان اختيارات السيرة الحالية فقط. القبول أولوية للتطوير وليس إثبات امتلاك مهارة أو إكمال مشروع.','Choices are saved to your account. All CVs appear here; review and generation use choices for the current CV only. Acceptance is a development preference, not proof of a skill or completed project.');
    document.getElementById('closeAcceptedRecommendations').textContent=words('إغلاق','Close');
    const render=(records,rejected)=>records.length?records.map(item=>`<article class="p-4 rounded-xl border border-slate-200 dark:border-slate-700 space-y-2"><h3 class="font-bold text-sm">${escapeHtml(item.label||item.name)}</h3><p class="text-xs">${escapeHtml(({skill:words('مهارة','Skill'),certification:words('شهادة','Certification'),project:words('مشروع مقترح','Suggested project'),advice:words('توصية','Advice')})[item.kind]||item.kind)} · ${escapeHtml(item.source_cv_name||words('ملف الحساب','Account profile'))}${(item.source_cv_id||'')===cvKey()?` · ${words('السيرة الحالية','Current CV')}`:''}</p><p class="text-xs">${escapeHtml((item.scope?.positions||[]).join(' · '))}</p>${renderRecommendationSupport(item.support)}<button type="button" class="px-3 py-2 rounded-lg border border-slate-300 text-xs" ${busy?'disabled':''} data-choice-id="${item.id}" onclick="removeRecommendationChoice('${item.id}')">${words(rejected?'تراجع عن الرفض':'إزالة من المقبولة',rejected?'Undo rejection':'Remove from accepted')}</button></article>`).join(''):`<p class="p-4 text-sm text-slate-500">${words(rejected?'لا توجد توصيات مرفوضة.':'لم تضف توصيات بعد. اضغط «إضافة» بجوار ما تريد الاحتفاظ به.',rejected?'No rejected recommendations.':'No accepted recommendations yet. Choose Add beside a recommendation to keep it.')}</p>`;
    document.getElementById('acceptedRecommendationsList').innerHTML=render(accepted(),false);
    const rejected=items.filter(item=>item.status==='rejected');
    document.getElementById('rejectedRecommendationsSummary').textContent=words(`المرفوضة والتراجع (${rejected.length})`,`Rejected and undo (${rejected.length})`);
    document.getElementById('rejectedRecommendationsList').innerHTML=render(rejected,true);
    document.getElementById('generateAcceptedCVBtn').textContent=words(`أنشئ سيرة بالمقبولة للسيرة الحالية (${acceptedRecommendationChoicesForCurrentCV().length})`,`Generate CV from current CV's accepted items (${acceptedRecommendationChoicesForCurrentCV().length})`);
    if (focusedChoice) (modal.querySelector(`[data-choice-id="${focusedChoice}"]`) || document.getElementById('closeAcceptedRecommendations')).focus();
  }
  document.addEventListener('DOMContentLoaded',()=>{
    const toolbar=document.createElement('div');toolbar.className='recommendation-collection-tools';
    toolbar.innerHTML='<button id="acceptedRecommendationsBtn" type="button" class="px-4 py-2 rounded-xl border border-brand-300 text-xs font-bold" onclick="openAcceptedRecommendations()" data-help-topic="acceptedRecommendations"></button>';
    document.querySelector('.horizon-heading-copy').append(toolbar);
    const modal=document.createElement('div');modal.id='acceptedRecommendationsModal';modal.className='hidden fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4';modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-labelledby','acceptedRecommendationsTitle');modal.tabIndex=-1;
    modal.innerHTML='<div class="bg-white dark:bg-slate-800 rounded-2xl p-5 w-full max-w-4xl max-h-[90vh] overflow-y-auto"><div class="flex justify-between items-center gap-3"><h2 id="acceptedRecommendationsTitle" class="font-bold text-lg"></h2><button type="button" id="closeAcceptedRecommendations" onclick="hideDialog(\'acceptedRecommendationsModal\')" class="px-3 py-2 rounded-lg border border-slate-300 text-xs"></button></div><p id="acceptedRecommendationsHelp" class="text-xs text-slate-500 my-3"></p><div id="acceptedRecommendationsList" class="space-y-3"></div><details class="mt-4"><summary id="rejectedRecommendationsSummary" class="cursor-pointer text-xs font-bold"></summary><div id="rejectedRecommendationsList" class="space-y-3 mt-3"></div></details><div class="mt-5"><button type="button" id="generateAcceptedCVBtn" class="recommendation-draft-action px-4 py-2 bg-brand-600 text-white rounded-xl text-xs font-bold disabled:opacity-50" data-accepted-only data-help-topic="recommendationDraft" onclick="generateFromAcceptedRecommendations()"></button></div></div>';
    document.body.append(modal);renderCollection();update();
    new MutationObserver(()=>{update();renderCollection();}).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  });
})();

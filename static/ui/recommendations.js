/* Evidence for recommendations and market-grounded CV generation. */
(() => {
  'use strict';
  const words = (ar, en) => isArabic ? ar : en;
  const number = value => Number.isFinite(Number(value)) ? Number(value) : 0;
  window.renderRecommendationSupport = function(support) {
    const s = support || {}, observed = s.source === 'observed_postings';
    const level = observed ? (s.level || 'limited') : 'unobserved';
    const label = ({strong: words('دعم قوي داخل العينة','Strong sample support'), moderate: words('دعم متوسط داخل العينة','Moderate sample support'), limited: words('إشارة محدودة','Limited signal'), unobserved: words('مرجع تخصص، دون دليل إعلانات','Role reference; no posting evidence')})[level];
    const counts = observed ? `${number(s.supporting_jobs)} / ${number(s.sample_jobs)} ${words('إعلاناً','postings')} (${number(s.percent)}%) · ${number(s.company_count)} ${words('جهات','employers')} · ${number(s.title_count)} ${words('مسميات','titles')}` : words('لا تُحتسب القيم المرجعية كإعلانات مرصودة.','Reference values are not observed postings.');
    let explanation = !observed ? words('اقتراح من مرجع التخصص؛ لا يثبت طلباً متكرراً في الإعلانات. اجمع عينة مطابقة لهدفك قبل الاعتماد عليه لتخصيص السيرة.','A role-reference suggestion does not establish recurring posting demand. Collect a matching sample before using it to target a CV.') : words('ظهرت هذه المهارة أو الشهادة في النصوص أو المهارات المسجلة للإعلانات التالية. كل إعلان بعد إزالة التكرار يُحتسب مرة واحدة، والإشارات المنفية لا تدعم التوصية.','This skill or certification appears in posting text or source-listed skills. Each deduplicated posting counts once; negated mentions do not support the recommendation.');
    if (observed && !s.eligible_for_cv_targeting) explanation += ' ' + words('لم تتجاوز حد الاستناد: 3 إعلانات داعمة ضمن عينة من 5 إعلانات على الأقل ومن جهتين مسمّاتين على الأقل.','Below the targeting threshold: 3 supporting postings within at least 5 postings and 2 named employers.');
    const examples = (s.examples || []).slice(0,5).map(ex => {
      const url = safeExternalUrl(ex.url), name = `${ex.title || ''} — ${ex.company || ''}`;
      const link = url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(name)}</a>` : escapeHtml(name);
      return `<li class="p-2 rounded-lg border border-slate-200 dark:border-slate-700">${link}<p class="text-xs">${escapeHtml((ex.portals || []).join(' · '))} · ${escapeHtml((ex.posted_at || '').slice(0,10) || words('تاريخ النشر غير معلوم','Publication date unknown'))}</p><blockquote class="text-xs whitespace-pre-line">${escapeHtml(ex.snippet || '')}</blockquote></li>`;
    }).join('');
    return `<div class="recommendation-support text-xs space-y-2" data-help-topic="recommendationSupport"><p class="font-semibold">${escapeHtml(label || '')}</p><p>${escapeHtml(counts)}</p><details><summary class="cursor-pointer font-bold">${words('لماذا ظهرت؟ وعلى أي إعلانات تستند؟','Why this recommendation? Which postings support it?')}</summary><p class="mt-2">${escapeHtml(explanation)}</p>${observed ? `<p>${number(s.required_jobs)} ${words('مطلوب','required')} · ${number(s.preferred_jobs)} ${words('مفضل','preferred')} · ${number(s.unspecified_jobs)} ${words('درجة الإلزام غير واضحة','unspecified')} · ${number(s.negated_jobs)} ${words('إشارات منفية مستبعدة','negated mentions excluded')}</p><p>${words('المسميات الداعمة:','Supporting titles:')} ${escapeHtml((s.titles || []).map(item=>`${item.title} (${item.jobs})`).join(' · ') || '—')}</p><p>${words('المصادر:','Sources:')} ${escapeHtml((s.portals || []).map(item=>`${item.portal} (${item.jobs})`).join(' · ') || '—')}</p><p>${words('آخر رصد:','Last observed:')} ${escapeHtml((s.last_observed || '').slice(0,10) || '—')} · ${words('إعلانات بتاريخ نشر معلوم:','Known publication dates:')} ${number(s.known_publication_dates)} / ${number(s.supporting_jobs)}</p><p>${words('نصوص داعمة كاملة:','Complete supporting descriptions:')} ${number(s.complete_descriptions)} / ${number(s.supporting_jobs)}</p><p>${words('أمثلة مقتبسة من الإعلانات الداعمة، حتى خمسة:','Quoted examples from supporting postings, up to five:')}</p><ul class="space-y-2 mt-2">${examples}</ul>` : ''}<p>${words('الدعم القوي يحتاج 10 إعلانات داعمة ضمن عينة من 20، و4 جهات ومسميين، ونصوصاً كاملة في 80% من الدعم وتواريخ نشر معلومة في 50%. استيفاء حد التكرار الأدنى يعطي دعماً متوسطاً.', 'Strong support requires 10 supporting postings in a sample of 20, 4 employers, 2 titles, complete descriptions for 80% of support and known publication dates for 50%. Meeting the minimum repetition threshold gives moderate support.')}</p><p class="mt-2">${words('الموثوقية هنا قوة استناد داخل العينة، وليست تمثيلاً للسوق كله أو احتمال قبول. تصنيف المطلوب والمفضل آلي؛ راجع الاقتباس.','Support strength describes this sample, not market representativeness or acceptance probability. Requirement classification is automatic; check the quoted text.')}</p></details></div>`;
  };
  window.recommendationDraftAction = function(source, sample = null) {
    const stats = sample ? `<p class="text-xs font-semibold">${number(sample.denominator ?? sample.jobs)} ${words('إعلاناً في العينة','sample postings')} · ${number(sample.company_count)} ${words('جهات مسجلة','named employers')} · ${number(sample.title_count)} ${words('مسميات فعلية','actual titles')} · ${escapeHtml((sample.generated_at || '').slice(0,10))}</p>` : '';
    return `<div class="my-3 p-4 rounded-xl border border-brand-200 dark:border-brand-700 space-y-2"><h4 class="font-bold">${words('حوّل التوصيات المدعومة إلى سيرة جديدة','Turn supported recommendations into a new CV')}</h4>${stats}<p class="text-xs">${words('احفظ معلوماتك أولاً. تُعاد صياغة خبراتك المثبتة وترتيبها بحسب المتطلبات المتكررة. المتطلبات غير المثبتة تظهر كخطوات توثيق أو تطوير خارج السيرة.','Reframe and order confirmed experience around recurring requirements. Unconfirmed requirements remain evidence or development steps outside the CV.')}</p><button type="button" class="recommendation-draft-action px-4 py-2 rounded-xl bg-brand-600 text-white text-xs font-bold disabled:opacity-50" data-ai-request data-help-topic="recommendationDraft" onclick="generateRecommendationDraft('${source}')">${words('أنشئ سيرة من توصيات السوق','Generate CV from market recommendations')}</button><p class="text-xs" role="status">${words('يلزم 5 إعلانات في العينة، وتكرار المتطلب في 3 إعلانات ومن جهتين على الأقل. توليد السيرة طلب ذكي يُحسب من الميزانية.','Requires at least 5 postings, with each priority supported by 3 postings and 2 employers. CV generation is an AI request and may consume budget.')}</p></div>`;
  };
  window.syncRecommendationActions = function() {
    const ready = !!currentUser && !!(aiStatus.configured ?? aiStatus.enabled);
    document.querySelectorAll('.recommendation-draft-action').forEach(button => {
      button.disabled = !ready || cvAIInFlight || cvDraftSaving || cvContextChanging || (button.hasAttribute('data-accepted-only') && !(window.acceptedRecommendationChoicesForCurrentCV?.().length));
      button.setAttribute('aria-busy', String(cvAIInFlight));
    });
  };
  window.generateRecommendationDraft = async function(source = 'market') {
    if (cvAIInFlight || cvDraftSaving || cvContextChanging || !confirmDiscardCVDraft()) return;
    if (source === 'career' && careerHubDataScope !== aiWorkflowScope()) { showToast(words('حدّث تحليل المسار المهني أولاً.','Refresh the career analysis first.'),'info'); return; }
    const acceptedItems = source === 'accepted' ? acceptedRecommendationChoicesForCurrentCV() : [];
    const acceptedSample = source === 'accepted' ? {positions:[...new Set(acceptedItems.flatMap(item=>item.scope?.positions || []))].slice(0,4), locations:[...new Set(acceptedItems.flatMap(item=>item.scope?.locations || []))].slice(0,4), days:90} : null;
    const sample = source === 'accepted' ? acceptedSample : source === 'draft' ? currentCVDraft?.recommendation_basis?.sample : source === 'career' ? careerHubData?.recommendations?.observed_sample : currentMarketReport?.sample;
    const positions = sample?.positions || (source === 'career' && careerHubData?.target_role ? [careerHubData.target_role] : []);
    if (!positions.length) { showToast(words('حلّل إعلانات المسميات المستهدفة أولاً.','Analyze postings for your target roles first.'),'info'); return; }
    const scope = aiWorkflowScope(); cvAIInFlight = true; syncAIActionButtons();
    try {
      const payload = {positions, days: sample?.days || 90};
      if (source === 'accepted') payload.use_accepted_only = true;
      if (sample) payload.locations = sample.locations || [];
      if (selectedCVId) payload.cv_id = selectedCVId;
      const result = await requestAIWorkflow('/api/cv/drafts/from-recommendations',payload);
      if (scope !== aiWorkflowScope()) return;
      if (!result.draft?.id) throw new Error(words('لم تُنشأ مسودة. راجع توفر النموذج وحجم العينة.','No draft created. Check model availability and sample size.'));
      switchTab('profile'); showCVDraft(result.draft,result.ai); await loadCVDrafts();
      document.getElementById('cvDraftBox').scrollIntoView({behavior:'smooth',block:'start'});
    } catch(error) { if (scope === aiWorkflowScope()) showToast(error.message,'error'); }
    finally { if (scope === aiWorkflowScope()) { cvAIInFlight = false; syncAIActionButtons(); } }
  };
  window.renderRecommendationBasis = function(draft) {
    const box = document.getElementById('cvRecommendationBasis'), basis = draft?.recommendation_basis;
    if (!basis) { box.textContent=''; box.classList.add('hidden'); return; }
    const coverage = basis.coverage || {};
    box.classList.remove('hidden');
    box.innerHTML = `<h4 class="font-bold">${words('كيف استُخدمت التوصيات في هذه السيرة؟','How recommendations informed this CV')}</h4><p class="text-xs">${number(basis.sample?.denominator)} ${words('إعلاناً بعد إزالة التكرار','deduplicated postings')} · ${escapeHtml((basis.sample?.positions || []).join(' · '))} · ${escapeHtml((basis.sample?.generated_at || '').slice(0,10))}</p><p class="text-xs">${words('عند الإنشاء: متطلبات مدعومة','At creation: supported priorities')} ${number(coverage.supported_priorities)} · ${words('مسجلة في معلوماتك قبل الإنشاء','recorded before creation')} ${number(coverage.recorded_before)} · ${words('مذكورة في المسودة','mentioned in draft')} ${number(coverage.mentioned_in_draft)}</p><p class="text-xs">${words('هذه مقارنة للكلمات والحقائق المسجلة عند الإنشاء، وليست درجة ATS أو إثبات إتقان أو ضمان تحسن. تعديلاتك اللاحقة تحتاج مراجعة جديدة.','This snapshot compares recorded facts and keyword mentions at creation. It is not an ATS score, proof of proficiency or guaranteed improvement. Later edits need a new review.')}</p><div class="space-y-3 mt-3">${(basis.priorities || []).map((item,index)=>`<div class="p-3 rounded-xl border border-slate-200 dark:border-slate-700"><p class="font-bold">${escapeHtml(item.name)} · ${item.included_in_draft ? words('مذكورة ومدعومة بمعلوماتك','Recorded and mentioned') : item.candidate_recorded ? words('مسجلة؛ راجع إبرازها في السيرة','Recorded; review emphasis') : words('تحتاج دليلاً أو تطويراً؛ لا تُضاف كمهارة مكتسبة','Needs evidence or development; not claimed')}</p>${renderRecommendationSupport(item.support)}${recommendationDecisionControls(item.kind,item.name,item.name,'draft',basis.sample)}${(item.candidate_evidence_ids || []).length ? `<p class="text-xs">${words('مقاطع مرتبطة من معلوماتك:','Related source passages:')} ${escapeHtml(item.candidate_evidence_ids.join(', '))}</p>` : ''}${!item.candidate_recorded && item.kind==='skill' ? `<button type="button" onclick="documentRecommendationEvidence(${index})" class="mt-2 px-3 py-2 rounded-lg border border-brand-300 text-xs" data-help-topic="recommendationEvidence">${words('لدي خبرة فعلية بها: أضف دليلاً','I have real experience: add evidence')}</button>` : ''}</div>`).join('')}</div><button type="button" class="recommendation-draft-action mt-3 px-3 py-2 bg-brand-600 text-white rounded-xl text-xs" onclick="generateRecommendationDraft('draft')" data-help-topic="recommendationDraft">${words('أعد إنشاء السيرة من المعلومات المحدّثة','Regenerate from updated information')}</button>`;
  };
  window.documentRecommendationEvidence = function(index) {
    const item = currentCVDraft?.recommendation_basis?.priorities?.[index];
    if (item && item.kind === 'skill' && !item.candidate_recorded) openElicitationModal(item.name,currentCVDraft.target_role,'recommendation');
  };
})();

/* Contextual explanations shared by static and dynamically rendered workspace controls. */
(() => {
  'use strict';
  const entries = [];
  const idEntries = [];
  const complexEntries = [];
  const add = (key, selectors, ar, en) => {
    const entry = {key, selectors, text: [ar, en]};
    entries.push(entry);
    const parts = selectors.split(',').map(s => s.trim());
    if (parts.every(p => p.startsWith('#') && !/[ >+~[:.]/.test(p))) {
      idEntries.push(entry);
    } else {
      complexEntries.push(entry);
    }
  };
  add('minScore', '#searchMinScore', 'يخفي النتائج التي يقل توافقها الأولي عن الحد المحدد. التوافق تقدير من المعلومات المتاحة وليس احتمال قبول.', 'Hide results below this preliminary match threshold. Matching is based on available information, not acceptance probability.');
  add('cvContext', '.cv-context-select,#cvFilename', 'السيرة المختارة تُستخدم في البحث والتقييم والمسودات. تبديلها لا يحذف بقية السير، لكنه يغيّر سياق التحليل.', 'This CV is used for search, assessment and drafts. Switching keeps your other CVs and changes the analysis context.');
  add('tailored', '#searchTailoredBtn,[name="searchModeOption"][value="tailored"]', 'ابحث ورتّب النتائج بحسب توافق أولي مع السيرة المختارة أو الملف المحفوظ. لا يرسل طلبات توظيف.', 'Search and rank results by preliminary match to your selected CV or saved profile. No applications are submitted.');
  add('matchLocation', '#matchLocationPref', 'عند التخصيص، استفد من تفضيلات موقع العمل المحفوظة في ملفك مع المرشحات المختارة.', 'Use your saved location preferences alongside selected filters when personalizing results.');
  add('refine', '#refineSearchBtn', 'اطلب اقتراح مسميات من النموذج بناءً على ملفك وما كتبته. راجع الاقتراحات قبل استخدامها؛ قد يُحتسب طلب ذكاء اصطناعي.', 'Ask the model for better role titles based on your profile and intent. Review before using them; this may consume an AI request.');
  add('marketPanel', '#marketInsightsPanel > summary', 'حلّل المهارات والشهادات المذكورة في الإعلانات المحفوظة. النتائج تصف عينة المنصة لا سوق العمل بأكمله.', 'Analyze skills and certifications in stored postings. Results describe the platform sample, not the whole job market.');
  add('marketPeriod', '#marketDays', 'الفترة التي رصدت خلالها المنصة الإعلانات؛ لا تعني أن جميع الإعلانات ما زالت مفتوحة.', 'How recently the platform observed postings. This does not guarantee that all postings are still open.');
  add('marketAI', '#marketAIInsightsBtn', 'اطلب من النموذج خطة تطوير مستندة إلى العينة الحالية. هذا طلب ذكي وقد يستهلك من الميزانية.', 'Ask the model for a development plan based on the current sample. This may consume AI budget.');
  add('fit', '.h-fit,#evalScoreNumber,#careerReadinessScore', 'التوافق أو الجاهزية تقدير من المعلومات المسجلة والمتطلبات المتاحة. لا يمثل احتمال القبول ولا يغني عن مراجعة الإعلان.', 'Match or readiness is an estimate based on recorded information and available requirements, not acceptance probability. Review the posting.');
  add('compare', '#compareJobsBtn', 'اطلب مقارنة الوظائف المختارة مع سيرتك وأولوياتك. يلزم اختيار وظيفتين على الأقل؛ قد يستهلك طلباً ذكياً.', 'Compare selected jobs with your CV and priorities. Select at least two; this may consume an AI request.');
  add('semantic', '#semanticAnalysis', 'عند التفعيل، اطلب قراءة سياقية من النموذج إن كان متاحاً. عند التعطيل، استخدم التقدير المحلي. الطلب الذكي قد يستهلك الميزانية.', 'Enable contextual model analysis when available, or disable for a local estimate. AI requests may consume budget.');
  add('method', '#evaluationMethod,#cvReviewMethod,#cvDraftMethod,#marketInsightsMethod,#careerInsightsMethod', 'يوضح إن كانت النتيجة من نموذج ذكي أو حساب محلي، وأي قيود أو بديل استخدم عند تعذر التحليل.', 'Shows whether the result came from AI or local calculation, and any limitations or fallback used.');
  add('salaryIndex', '#salaryResultBox', 'المؤشر 100 هو المتوسط المرجعي؛ 120 أعلى منه بـ20% و80 أقل بـ20%. لا يمكن تحويله وحده إلى مبلغ راتب.', '100 is the reference average; 120 is 20% above and 80 is 20% below. An index alone cannot determine a salary amount.');
  add('readinessRefresh', '[onclick="refreshCareerHub()"]', 'أعد الحساب باستخدام معلوماتك المحفوظة. احفظ تعديلات ملفك أولاً؛ التحديث لا يجمع إعلانات جديدة.', 'Recalculate using saved information. Save profile edits first; refreshing does not collect new postings.');
  add('simRole', '#simRoleInput,[onclick="runRoleSimulation()"],[data-simulate-role],[data-advisor-action="simulate_role"]', 'اكتب وظيفة ثم Enter أو محاكاة لرؤية جاهزيتك وخطواتك التالية. لا يتغير هدفك المهني المحفوظ.', 'Enter a role and press Enter or Simulate to see readiness and next steps, without changing your saved target.');
  add('reframe', '#reframeBtn', 'اعرض صياغة تربط خبرتك الحالية بالوظيفة المستهدفة. قارنها بالأصل؛ الصياغة لا تضيف خبرة جديدة.', 'See wording that connects existing experience to the target job. Compare with the original; reframing does not add experience.');
  add('personalize', '#personalizationEnabled', 'استخدم نشاط مشاهدة الوظائف وحفظها والتقديم لتحسين التفضيلات. النشاط لا يُعدّ دليلاً على مهاراتك.', 'Use job views, saves and application activity to improve preferences. Activity is not evidence of skills.');
  add('generateCV', '#generateCVBtn', 'أنشئ مسودة قابلة للتحرير من حقائق السيرة المختارة، للوظيفة المحددة إن فُعّل التخصيص. راجعها قبل استخدامها.', 'Generate an editable draft from selected CV facts, tailored to the selected job when enabled. Review before use.');
  add('assessCV', '#assessCVBtn', 'افحص اكتمال المعلومات ووضوح النص محلياً دون نموذج. ليس ضمان قبول أو محاكاة كاملة لأنظمة الفرز.', 'Check information completeness and text clarity locally, without AI. This does not predict acceptance or fully simulate ATS systems.');

  add('draftDiff', '[onclick^="viewDraftDiff("]', 'اعرض الفرق بين المسودة والمصدر ونتيجة فحص الادعاءات. راجع أي تعديل غير مدعوم قبل الاعتماد.', 'Review draft changes and claim checks. Check any unsupported changes before using the draft.');
  add('careerSource', '#careerProfileSummary', 'يوضح مصدر متطلبات الوظيفة: إعلانات محفوظة أو مرجع للتخصص. المرجع التصنيفي لا يثبت توافر شواغر حالية.', 'Shows whether requirements came from stored postings or a role reference. A taxonomy reference does not establish live vacancies.');
  add('recommendationSupport', '[data-help-topic="recommendationSupport"]', 'قوة الاستناد داخل العينة فقط: عدد الإعلانات بعد إزالة التكرار والجهات والمسميات والاقتباسات. إعلان واحد لا يكفي لاعتبار التوصية طلباً متكرراً.', 'Support within this sample only: deduplicated postings, employers, titles and quotations. One posting does not establish recurring demand.');
  add('recommendationDraft', '[data-help-topic="recommendationDraft"]', 'أنشئ مسودة جديدة من خبرتك المثبتة وفق المتطلبات المتكررة. تُعاد قراءة العينة على الخادم، ولا تتحول متطلبات السوق إلى مهارات تمتلكها. هذا طلب ذكاء اصطناعي.', 'Create a new draft from confirmed experience around recurring requirements. The server recomputes sample support; market requirements never become candidate skills. This is an AI request.');
  const byKey = new Map(entries.map(entry => [entry.key, entry]));
  const desktop = matchMedia('(min-width: 768px) and (hover: hover) and (pointer: fine)');
  const annotations = new Map();
  let tooltip, descriptions, current = null, pendingTarget = null, showTimer, hideTimer;
  let interaction = 'keyboard';
  const arabic = () => document.documentElement.lang !== 'en';
  const text = entry => entry.text[arabic() ? 0 : 1];
  const helpTarget = node => node instanceof Element ? node.closest('[data-help-key]') : null;
  function annotateTarget(target, key) {
    if (!desktop.matches || target.dataset.helpKey) return;
    const addedFocus = !target.matches('button,input,select,textarea,a,summary') && !target.querySelector('button,input,select,textarea,a,summary');
    annotations.set(target, {key, title:target.getAttribute('title'), tabindex:target.getAttribute('tabindex'), addedFocus});
    target.dataset.helpKey = key;
    target.removeAttribute('title');
    const ids = new Set((target.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
    ids.add(`workspace-help-${key}`);
    target.setAttribute('aria-describedby', [...ids].join(' '));
    if (addedFocus) target.tabIndex = 0;
  }
  function removeAnnotation(target, state) {
    delete target.dataset.helpKey;
    const ids = (target.getAttribute('aria-describedby') || '').split(/\s+/).filter(id => id && id !== `workspace-help-${state.key}`);
    if (ids.length) target.setAttribute('aria-describedby', ids.join(' ')); else target.removeAttribute('aria-describedby');
    if (state.title !== null && !target.hasAttribute('title')) target.setAttribute('title', state.title);
    if (state.addedFocus) {
      if (state.tabindex === null) target.removeAttribute('tabindex'); else target.setAttribute('tabindex', state.tabindex);
    }
    annotations.delete(target);
  }
  function annotate(root = document) {
    if (root === document) {
      for (let i = 0; i < idEntries.length; i++) {
        const entry = idEntries[i];
        const parts = entry.selectors.split(',');
        for (let j = 0; j < parts.length; j++) {
          const id = parts[j].trim().slice(1);
          const el = document.getElementById(id);
          if (el) annotateTarget(el, entry.key);
        }
      }
      for (let i = 0; i < complexEntries.length; i++) {
        const entry = complexEntries[i];
        const targets = document.querySelectorAll(entry.selectors);
        for (let j = 0; j < targets.length; j++) annotateTarget(targets[j], entry.key);
      }
    } else if (root instanceof Element) {
      for (let i = 0; i < idEntries.length; i++) {
        const entry = idEntries[i];
        for (const selector of entry.selectors.split(',')) {
          const target = root.id === selector.trim().slice(1) ? root : root.querySelector(selector);
          if (target) annotateTarget(target, entry.key);
        }
      }
      for (let i = 0; i < complexEntries.length; i++) {
        const entry = complexEntries[i];
        if (root.matches(entry.selectors)) annotateTarget(root, entry.key);
        const targets = root.querySelectorAll(entry.selectors);
        for (let j = 0; j < targets.length; j++) annotateTarget(targets[j], entry.key);
      }
    }
  }
  function place() {
    if (!desktop.matches || !current?.isConnected || current.closest('[inert]') || !current.getClientRects().length) { hide(); return; }
    const rect = current.getBoundingClientRect(), gap = 10;
    if (rect.bottom < 0 || rect.top > innerHeight || rect.right < 0 || rect.left > innerWidth) { hide(); return; }
    tooltip.style.maxWidth = `${Math.min(300, innerWidth - 24)}px`;
    const size = tooltip.getBoundingClientRect();
    const left = Math.max(12, Math.min(rect.left + (rect.width - size.width) / 2, innerWidth - size.width - 12));
    const below = rect.bottom + gap;
    const above = rect.top - size.height - gap;
    const preferAbove = current.matches('input,select,textarea');
    const top = preferAbove && above >= 12 ? above : below + size.height <= innerHeight - 12 ? below : above >= 12 ? above : Math.max(12, Math.min(below, innerHeight - size.height - 12));
    tooltip.style.left = `${left}px`; tooltip.style.top = `${top}px`;
  }
  function show(target) {
    clearTimeout(showTimer); clearTimeout(hideTimer); pendingTarget = null;
    const entry = byKey.get(target?.dataset.helpKey);
    if (!desktop.matches || !entry || !target.isConnected || target.closest('[inert]')) return;
    current = target;
    (target.closest('[role="dialog"]') || document.body).append(tooltip);
    tooltip.inert = false;
    tooltip.textContent = text(entry); tooltip.dir = arabic() ? 'rtl' : 'ltr';
    tooltip.hidden = false; place();
  }
  function hide() {
    clearTimeout(showTimer); clearTimeout(hideTimer);
    if (tooltip) tooltip.hidden = true;
    current = pendingTarget = null;
  }
  function schedule(target) {
    if (!desktop.matches || !target || target === current || target === pendingTarget) return;
    hide(); pendingTarget = target;
    showTimer = setTimeout(() => show(target), 1100);
  }
  function updateLanguage() {
    if (!descriptions) return;
    for (const entry of entries) descriptions.querySelector(`#workspace-help-${entry.key}`).textContent = text(entry);
    if (current) show(current);
  }
  function refresh(root = document) {
    if (!desktop.matches || !tooltip) return;
    annotate(root);
  }
  function configure() {
    hide();
    if (!desktop.matches) {
      for (const [target, state] of annotations) removeAnnotation(target, state);
      tooltip?.remove(); descriptions?.remove(); tooltip = descriptions = null;
      return;
    }
    if (!tooltip) {
      descriptions = document.createElement('div'); descriptions.hidden = true; descriptions.dataset.workspaceHelp = '';
      for (const entry of entries) { const span = document.createElement('span'); span.id = `workspace-help-${entry.key}`; descriptions.append(span); }
      tooltip = document.createElement('div'); tooltip.id = 'workspaceTooltip'; tooltip.className = 'workspace-tooltip';
      tooltip.setAttribute('role', 'tooltip'); tooltip.dataset.workspaceHelp = ''; tooltip.hidden = true;
      tooltip.addEventListener('pointerenter', () => clearTimeout(hideTimer));
      tooltip.addEventListener('pointerleave', hide);
      document.body.append(descriptions, tooltip);
    }
    refresh(); updateLanguage();
  }
  document.addEventListener('DOMContentLoaded', () => {
    configure();
    desktop.addEventListener('change', configure);
    new MutationObserver(updateLanguage).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
    const pending = new Set(); let idleTimer;
    const processPending = () => {
      idleTimer = null;
      const nodes = [...pending].filter(node => node.isConnected); pending.clear();
      if (!desktop.matches) return;
      for (const [target, state] of annotations) if (!target.isConnected) removeAnnotation(target, state);
      for (const node of nodes) refresh(node);
      if (current && !current.isConnected) hide();
    };
    new MutationObserver(records => {
      if (!desktop.matches) return;
      for (const record of records) for (const node of record.addedNodes) {
        if (node instanceof Element && !node.closest('[data-workspace-help],.workspace-tooltip')) pending.add(node);
      }
      if (pending.size && !idleTimer) {
        idleTimer = 'requestIdleCallback' in window ? requestIdleCallback(processPending, {timeout:300}) : setTimeout(processPending,50);
      }
    }).observe(document.body, {childList:true, subtree:true});
    document.addEventListener('pointerover', event => {
      if (!desktop.matches || event.pointerType !== 'mouse' || tooltip?.contains(event.target)) return;
      schedule(helpTarget(event.target));
    });
    document.addEventListener('pointerout', event => {
      const target = helpTarget(event.target);
      if (!target || target.contains(event.relatedTarget) || tooltip?.contains(event.relatedTarget)) return;
      if (interaction === 'keyboard' && current?.contains(document.activeElement)) return;
      clearTimeout(showTimer); pendingTarget = null;
      hideTimer = setTimeout(hide,160);
    });
    document.addEventListener('focusin', event => {
      if (interaction === 'keyboard') schedule(helpTarget(event.target)); else hide();
    });
    document.addEventListener('focusout', event => { if (!tooltip?.contains(event.relatedTarget)) hide(); });
    document.addEventListener('pointerdown', event => {
      interaction = event.pointerType;
      if (!tooltip?.contains(event.target)) hide();
    }, {capture:true, passive:true});
    document.addEventListener('click', event => { if (!tooltip?.contains(event.target)) hide(); }, true);
    document.addEventListener('input', hide);
    document.addEventListener('keydown', event => {
      interaction = 'keyboard';
      if (['Escape','Enter',' '].includes(event.key)) hide();
    }, true);
    window.addEventListener('resize', hide);
    document.addEventListener('scroll', event => { if (!tooltip?.contains(event.target)) hide(); }, true);
    window.WorkspaceHelp = {refresh, close:hide};
  });
})();

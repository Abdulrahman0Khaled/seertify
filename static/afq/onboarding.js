/* سيرتيفاي — تهيئة أول استخدام ونتيجة السيرة في الصفحة الرئيسية. */
(() => {
  'use strict';

  const API = '/api/onboarding';
  const PREVIEW = new URLSearchParams(location.search).get('onboarding') === 'preview';
  const STAGES = [
    { id: 'student', title: 'طالب أو متدرّب', note: 'أبحث عن تدريب أو تأسيس مهني',
      goals: [['training', 'تدريب صيفي'], ['tamheer', 'تمهير'], ['growth', 'تأسيس مهني']] },
    { id: 'graduate', title: 'خريج جديد', note: 'أبحث عن أول فرصة بلا خبرة',
      goals: [['first_job', 'أول وظيفة'], ['tamheer', 'تمهير'], ['training', 'برنامج تطوير']] },
    { id: 'experienced', title: 'ذو خبرة', note: 'أبحث عن فرصة أفضل أو تطور أكبر',
      goals: [['better_job', 'وظيفة أفضل'], ['growth', 'تطور مهني أكبر']] },
  ];
  const MODES = [
    ['full_time', 'دوام كامل'], ['part_time', 'دوام جزئي'], ['remote', 'عن بُعد'], ['hybrid', 'هجين'],
  ];
  const locations = new Map([...document.querySelectorAll('.location-checkbox')]
    .map(({value, dataset}) => [value, dataset.label || value]));
  const get = id => document.getElementById(id);
  const ar = () => document.documentElement.lang !== 'en';
  const request = async (path, options) => (await window.apiFetch(path, options)).json();
  const post = body => ({
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  const titleFrom = cv => [cv?.parsed?.title, ...(cv?.parsed?.titles || [])]
    .find(title => typeof title === 'string' && title.trim())?.trim().slice(0, 120) || '';

  let accountId = null;
  let saved = {};
  let profile = null;
  let activeCV = null;
  let assessment = null;
  let ignoredSteps = null;
  const pendingSteps = new Set();
  let state;

  function chip(attr, id, label, selected) {
    return `<button type="button" class="chip" data-${attr}="${id}" aria-pressed="${selected}">${label}</button>`;
  }

  function goalsMarkup() {
    const stage = STAGES.find(item => item.id === state.stage);
    if (!stage) return '';
    return `
      <fieldset class="field">
        <legend>ما أهدافك؟ اختر كل ما يناسبك</legend>
        <div class="chips">
          ${stage.goals.map(([id, label]) => chip('goal', id, label, state.goals.has(id))).join('')}
          ${chip('goal', 'other', 'أخرى', state.otherSelected)}
        </div>
      </fieldset>
      <label class="field" id="sftOnbOtherField" ${state.otherSelected ? '' : 'hidden'}>
        <span>اكتب هدفك الآخر</span>
        <input type="text" id="sftOnbOther" maxlength="240" dir="auto" placeholder="مثال: الانتقال إلى مجال جديد">
      </label>`;
  }

  function stepMarkup() {
    if (state.step === 0) {
      return `
        <h3 id="sftOnbHeading" tabindex="-1">أين أنت الآن؟</h3>
        <p class="hint">اختر مرحلتك حتى نعرف كيف نساعدك.</p>
        <div class="cards">${STAGES.map(({id, title, note}) => `
          <button type="button" class="opt" data-stage="${id}" aria-pressed="${state.stage === id}">
            <b>${title}</b><small>${note}</small>
          </button>`).join('')}</div>
        <div id="sftOnbGoals">${goalsMarkup()}</div>`;
    }
    if (state.step === 1) {
      return `
        <h3 id="sftOnbHeading" tabindex="-1">بياناتك المهنية</h3>
        <p class="hint">ارفع سيرتك لتقييمها وملء المسمى الوظيفي، أو اضغط «التالي» للإدخال يدوياً.</p>
        <label class="drop" for="sftOnbFile" ${state.busy ? 'hidden' : ''}>
          <b>${state.cv ? 'اختر ملف سيرة آخر' : 'اسحب ملف السيرة هنا أو اضغط للاختيار'}</b>
          <small>PDF أو DOCX أو ملف نصي · حتى ٥ ميجابايت</small>
          <input id="sftOnbFile" type="file" accept=".pdf,.docx,.txt,.md,.tex">
        </label>
        <div id="sftOnbResult" role="status" aria-live="polite"></div>`;
    }
    return `
      <h3 id="sftOnbHeading" tabindex="-1">تفضيلات البحث</h3>
      <label class="field"><span>المسمّى الوظيفي</span>
        <input type="text" id="sftOnbTitle" maxlength="120" dir="auto" placeholder="مثال: مهندس DevOps" aria-describedby="sftOnbTitleHint">
      </label>
      <p class="hint" id="sftOnbTitleHint"></p>
      <fieldset class="field">
        <legend>الموقع (اختياري)</legend>
        <p class="hint">اختر أي عدد من المدن أو الدول حتى ٢٠ موقعاً، أو اتركه فارغاً.</p>
        <select id="sftOnbLocation" aria-label="اختر مدينة أو دولة">
          <option value="">اختر مدينة أو دولة كاملة</option>
        </select>
        <div class="location-entry">
          <input type="text" id="sftOnbCustomLocation" maxlength="120" dir="auto" aria-label="موقع آخر" placeholder="اكتب موقعاً آخر">
          <button type="button" class="chip" data-add-location>أضف</button>
        </div>
        <div class="chips" id="sftOnbLocations" aria-label="المواقع المختارة"></div>
      </fieldset>
      <fieldset class="field">
        <legend>نمط العمل</legend>
        <div class="chips">${MODES.map(([id, label]) => chip('mode', id, label, state.workModes.has(id))).join('')}</div>
        <p class="hint">كل الأنماط محددة في البداية. أزل اختيار أي نمط لا يناسبك.</p>
      </fieldset>`;
  }

  function shell() {
    return get('sftOnb');
  }

  function hasGoals() {
    return state.stage && (state.goals.size || (state.otherSelected && state.otherGoal.trim()));
  }

  function syncControls() {
    const box = shell();
    box.querySelector('[data-act="next"]').disabled = state.busy || state.saving || (state.step === 0 && !hasGoals());
    box.querySelector('[data-act="back"]').disabled = state.busy || state.saving;
    box.querySelector('[data-act="skip"]').disabled = state.busy || state.saving;
  }

  function renderResult() {
    const result = get('sftOnbResult');
    if (!result) return;
    if (state.busy) {
      result.innerHTML = `
        <div class="analysis-status">
          <span class="analysis-spinner" aria-hidden="true"></span>
          <div><strong>جارٍ تحليل سيرتك الذاتية</strong><p>نقرأ محتوى الملف ونحسب درجة اكتمال السيرة.</p></div>
        </div>`;
      return;
    }
    if (state.result) {
      result.innerHTML = `
        <div class="analysis-status">
          <strong class="analysis-score" dir="ltr"></strong>
          <div><strong>درجة اكتمال السيرة</strong><p>يمكنك المتابعة لإكمال الاستبيان.</p></div>
        </div>`;
      result.querySelector('.analysis-score').textContent = `${state.result.score} / ${state.result.maximum}`;
    } else if (state.cv) {
      result.textContent = 'تم رفع السيرة. تعذّر حساب الدرجة الآن ويمكنك المتابعة.';
    }
  }

  function renderLocationChips() {
    get('sftOnbLocations').replaceChildren(...state.locations.map(location => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'chip';
      button.dataset.removeLocation = location;
      const label = locations.get(location) || location;
      button.setAttribute('aria-label', `إزالة ${label}`);
      button.textContent = `${label} ×`;
      return button;
    }));
  }

  function render({focus = false} = {}) {
    const box = shell();
    box.querySelector('.steps').innerHTML = [0, 1, 2]
      .map(i => `<i class="${i <= state.step ? 'on' : ''}"></i>`).join('');
    box.querySelector('.body').innerHTML = stepMarkup();
    box.querySelector('[data-act="next"]').textContent = state.step === 2 ? 'ابدأ الاستخدام' : 'التالي';
    box.querySelector('[data-act="back"]').style.visibility = state.step === 0 ? 'hidden' : 'visible';
    get('sftOnbErr').textContent = '';
    if (state.step === 0 && get('sftOnbOther')) get('sftOnbOther').value = state.otherGoal;
    if (state.step === 1) renderResult();
    if (state.step === 2) {
      get('sftOnbTitle').value = state.title;
      get('sftOnbTitleHint').textContent = state.titleFromCV
        ? 'ملأنا المسمى من سيرتك. يمكنك تعديله أو تركه فارغاً.' : 'اكتب المسمى الذي تبحث عنه أو اتركه فارغاً.';
      get('sftOnbCustomLocation').value = state.customLocation;
      for (const [value, label] of locations) get('sftOnbLocation').add(new Option(label, value));
      renderLocationChips();
    }
    syncControls();
    if (focus) get('sftOnbHeading').focus();
  }

  function addLocation(value) {
    const location = value.trim();
    if (!location) return true;
    if (location.length > 120 || (state.locations.length >= 20 &&
        !state.locations.some(item => item.toLowerCase() === location.toLowerCase()))) {
      get('sftOnbErr').textContent = 'اختر حتى ٢٠ موقعاً، بحد أقصى ١٢٠ حرفاً لكل موقع.';
      return false;
    }
    if (!state.locations.some(item => item.toLowerCase() === location.toLowerCase())) {
      state.locations.push(location);
      renderLocationChips();
    }
    get('sftOnbErr').textContent = '';
    return true;
  }

  function addCustomLocation() {
    if (!addLocation(state.customLocation)) return false;
    state.customLocation = '';
    get('sftOnbCustomLocation').value = '';
    return true;
  }

  async function upload(file, box) {
    if (!file || state.busy || state.saving) return;
    state.busy = true;
    get('sftOnbErr').textContent = '';
    box.querySelector('.drop').hidden = true;
    syncControls();
    renderResult();
    get('sftOnbResult').tabIndex = -1;
    get('sftOnbResult').focus();
    const form = new FormData();
    form.append('cv', file);
    let error = '';
    let uploaded = false;
    try {
      const payload = await request('/api/cv', {method: 'POST', body: form});
      if (!box.isConnected) return;
      state.cv = payload.cv;
      uploaded = true;
      state.result = null;
      if (!state.titleEdited) {
        state.title = titleFrom(state.cv);
        state.titleFromCV = Boolean(state.title);
      }
      const {data} = await request('/api/cv/assess', post({cv_id: state.cv.id, onboarding: true}));
      if (!box.isConnected) return;
      if (Number.isFinite(data?.score)) state.result = data;
    } catch (_) {
      if (!uploaded) {
        error = 'تعذّرت قراءة الملف. اختر ملفاً مدعوماً يحتوي على نص قابل للقراءة وحجمه حتى ٥ ميجابايت.';
      }
    } finally {
      if (box.isConnected) {
        state.busy = false;
        render({focus: true});
        get('sftOnbErr').textContent = error;
      }
    }
  }

  async function finish(box) {
    if (state.saving || state.busy || !hasGoals()) return;
    const editing = state.editing;
    const inPreferences = state.step === 2;
    if (inPreferences && !addCustomLocation()) return;
    const options = {
      stage: state.stage, goals: [...state.goals],
      other_goal: state.otherSelected ? state.otherGoal : '',
    };
    if (inPreferences) Object.assign(options, {
      target_titles: state.title.trim() ? [state.title.trim()] : [],
      target_locations: state.locations, work_modes: [...state.workModes],
    });
    state.saving = true;
    const fields = box.querySelectorAll('.body :is(input,button,select)');
    fields.forEach(field => { field.disabled = true; });
    syncControls();
    try {
      const updated = await request(API, post(options));
      if (!box.isConnected) return;
      saved = updated;
      assessment = updated.assessment || null;
      ignoredSteps = new Set(updated.ignored_next_steps);
      renderNextStep();
      close();
      window.switchTab?.('search');
      await window.loadProfile?.();
      if (!editing && !assessment) window.__sftStartTour?.();
      const improve = get('sftNextImprove');
      (assessment && !improve.hidden ? improve : get('tab-search'))?.focus();
    } catch (error) {
      if (!box.isConnected) return;
      get('sftOnbErr').textContent = error.message || 'تعذّر الحفظ. تحقق من الاتصال.';
      state.saving = false;
      fields.forEach(field => { field.disabled = false; });
      syncControls();
    }
  }

  function handleClick(event, box) {
    const button = event.target.closest('button');
    if (!button || state.busy || state.saving) return;
    const {stage, goal, mode, act, removeLocation} = button.dataset;
    if (stage && stage !== state.stage) {
      state.stage = stage;
      const allowed = STAGES.find(item => item.id === stage).goals.map(([id]) => id);
      state.goals = new Set([...state.goals].filter(id => allowed.includes(id)));
      box.querySelectorAll('[data-stage]').forEach(item => item.setAttribute('aria-pressed', item === button));
      get('sftOnbGoals').innerHTML = goalsMarkup();
      get('sftOnbOther').value = state.otherGoal;
      syncControls();
    } else if (goal === 'other') {
      state.otherSelected = !state.otherSelected;
      button.setAttribute('aria-pressed', state.otherSelected);
      get('sftOnbOtherField').hidden = !state.otherSelected;
      if (state.otherSelected) get('sftOnbOther').focus();
      syncControls();
    } else if (goal || mode) {
      const values = goal ? state.goals : state.workModes;
      const value = goal || mode;
      if (!values.delete(value)) values.add(value);
      button.setAttribute('aria-pressed', values.has(value));
      syncControls();
    } else if (removeLocation) {
      state.locations = state.locations.filter(value => value !== removeLocation);
      renderLocationChips();
      (get('sftOnbLocations').querySelector('button') || get('sftOnbLocation')).focus();
    } else if (button.hasAttribute('data-add-location')) {
      if (addCustomLocation()) get('sftOnbCustomLocation').focus();
    } else if (act === 'skip') {
      if (!state.editing && hasGoals()) finish(box);
      else close();
    } else if (act === 'back') {
      state.step -= 1;
      render({focus: true});
    } else if (act === 'next') {
      if (state.step === 2) finish(box);
      else {
        state.step += 1;
        render({focus: true});
      }
    }
  }

  function close() {
    const box = shell();
    box?.close();
    box?.remove();
  }

  function open(initial = {}, editing = false, activeCV = null) {
    if (shell()) return;
    const suggestedTitle = !editing && !initial.target_titles?.length ? titleFrom(activeCV) : '';
    state = {
      step: 0, stage: initial.stage, goals: new Set(initial.goals || []), otherGoal: initial.other_goal || '',
      otherSelected: Boolean(initial.other_goal), title: initial.target_titles?.[0] || suggestedTitle,
      titleEdited: Boolean(initial.target_titles?.length), titleFromCV: Boolean(suggestedTitle),
      locations: [...(initial.target_locations || [])],
      customLocation: '', workModes: new Set(initial.work_modes || MODES.map(([id]) => id)),
      cv: null, busy: false, saving: false, result: null, editing,
    };
    const box = document.createElement('dialog');
    box.id = 'sftOnb';
    box.dir = 'rtl';
    box.setAttribute('aria-labelledby', 'sftOnbHeading');
    box.innerHTML = `
      <div class="shell">
        <div class="top"><div class="mark" aria-hidden="true">س</div>
          <button type="button" class="linkbtn" data-act="skip">${editing ? 'إلغاء' : 'تخطّي الآن'}</button></div>
        <div class="steps" aria-hidden="true"></div>
        <div class="body"></div>
        <p class="err" id="sftOnbErr" role="alert"></p>
        <div class="foot">
          <button type="button" class="linkbtn" data-act="back">السابق</button>
          <button type="button" class="btn" data-act="next">التالي</button>
        </div>
      </div>`;
    box.addEventListener('click', event => handleClick(event, box));
    box.addEventListener('input', ({target}) => {
      if (target.id === 'sftOnbOther') { state.otherGoal = target.value; syncControls(); }
      if (target.id === 'sftOnbTitle') { state.title = target.value; state.titleEdited = true; }
      if (target.id === 'sftOnbCustomLocation') state.customLocation = target.value;
    });
    box.addEventListener('change', ({target}) => {
      if (target.id === 'sftOnbFile') upload(target.files[0], box);
      if (target.id === 'sftOnbLocation' && target.value) {
        addLocation(target.value);
        target.value = '';
      }
    });
    box.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing && event.target.id === 'sftOnbCustomLocation') {
        event.preventDefault();
        addCustomLocation();
      }
    });
    box.addEventListener('dragover', event => {
      if (event.target.closest('.drop')) event.preventDefault();
    });
    box.addEventListener('drop', event => {
      if (!event.target.closest('.drop')) return;
      event.preventDefault();
      upload(event.dataTransfer.files[0], box);
    });
    box.addEventListener('cancel', event => {
      event.preventDefault();
      if (!state.busy && !state.saving) close();
    });
    document.body.appendChild(box);
    render();
    box.showModal();
    get('sftOnbHeading').focus();
  }

  function renderNextStep() {
    const progress = get('sftNextProgress');
    if (!progress) return;
    const locale = ar() ? 'ar' : 'en';
    const number = new Intl.NumberFormat(locale);
    const hasExperience = Boolean(
      profile?.experience?.trim() || profile?.projects?.trim() ||
      profile?.experience_entries?.length || profile?.structured_projects?.length ||
      profile?.experience_years > 0 ||
      (profile?.experience_years === 0 && profile?.user_edited_fields?.includes('experience_years'))
    );
    const steps = {
      cv: {done: Boolean(assessment),
        action: assessment ? ['طوّر سيرتك', 'Improve CV'] :
          activeCV ? ['قيّم سيرتك', 'Assess CV'] : ['ارفع سيرتك', 'Upload CV']},
      profile: {done: Boolean(profile?.skills?.length && hasExperience),
        action: ['أضف بياناتك', 'Add details'], edit: ['حدّث بياناتك', 'Update details']},
      target: {done: Boolean(profile?.target_roles?.length),
        action: ['حدّد هدفك', 'Set target'], edit: ['عدّل هدفك', 'Edit target']},
    };
    const entries = Object.entries(steps);
    const included = entries.filter(([id]) => !ignoredSteps?.has(id));
    const total = included.length;
    const completed = included.filter(([, step]) => step.done).length;
    const next = included.find(([, step]) => !step.done)?.[0] || included[0]?.[0];
    const lang = ar() ? 0 : 1;
    for (const [id, step] of entries) {
      const row = document.querySelector(`[data-next-step="${id}"]`);
      const ignored = Boolean(ignoredSteps?.has(id));
      row.dataset.done = step.done && !ignored;
      row.dataset.next = id === next;
      row.querySelector('.afq-step-status').textContent = ignored ? ['تم التجاهل', 'Ignored'][lang]
        : step.done ? ['مكتملة', 'Complete'][lang] : ['غير مكتملة', 'Incomplete'][lang];
      const action = row.querySelector('.afq-step-action');
      action.hidden = ignored;
      action.textContent = (step.done && step.edit ? step.edit : step.action)[lang];
      const toggle = row.querySelector('.afq-step-ignore');
      const label = ignored ? ['تراجع عن التجاهل', 'Undo ignore'][lang] : ['تجاهل', 'Ignore'][lang];
      const heading = row.querySelector('h3');
      toggle.textContent = label;
      toggle.setAttribute('aria-label', `${label} — ${ar() ? heading.dataset.afqAr : heading.dataset.afqEn}`);
      toggle.disabled = !ignoredSteps;
      toggle.setAttribute('aria-disabled', pendingSteps.has(id));
    }
    progress.hidden = total === 0;
    progress.max = total || 1;
    progress.value = completed;
    const percent = get('sftNextPercent');
    percent.hidden = total === 0;
    if (total) percent.textContent = new Intl.NumberFormat(locale, {style:'percent'}).format(completed / total);
    const count = total === 0 ? ['تم تجاهل كل الخطوات', 'All steps ignored'][lang] : ar()
      ? `${number.format(completed)} من ${number.format(total)} خطوات مكتملة`
      : `${completed} of ${total} steps complete`;
    if (get('sftNextCount').textContent !== count) get('sftNextCount').textContent = count;

    get('sftNextAssessment').hidden = !assessment || Boolean(ignoredSteps?.has('cv'));
    if (assessment) {
      get('sftNextScore').textContent = `${number.format(assessment.score)} / ${number.format(assessment.maximum)}`;
      get('sftNextHint').textContent = assessment.has_issues
        ? (ar() ? 'توجد نقاط يمكنك تطويرها.' : 'There are areas you can improve.')
        : (ar() ? 'يمكنك تخصيص سيرتك لهدفك القادم.' : 'Tailor your CV to your next goal.');
    }
  }

  async function start(id) {
    if (PREVIEW) { open(); return; }
    if (accountId === id) return;
    accountId = id;
    try {
      const response = await fetch(API);
      if (!response.ok) throw new Error('Could not load onboarding');
      const data = await response.json();
      if (accountId !== id) return;
      saved = data;
      assessment = data.assessment || assessment;
      ignoredSteps = new Set(data.ignored_next_steps);
      renderNextStep();
      // لا تُفتح نافذة التهيئة تلقائيًا أكثر من مرة في الجلسة، ولا إطلاقًا في وضع الأتمتة
      const autoOff = new URLSearchParams(location.search).get('no_onboard') === '1' || navigator.webdriver === true;
      let seen = false;
      try { seen = sessionStorage.getItem('afq_onb_auto') === '1'; } catch (_) {}
      if (!data.done && !autoOff && !seen) {
        try { sessionStorage.setItem('afq_onb_auto', '1'); } catch (_) {}
        open(data, false, activeCV);
      } else if (!data.done) {
        renderNextStep();
      }
    } catch (_) {
      if (accountId === id) accountId = null;
    }
  }

  function reset() {
    accountId = null;
    saved = {};
    profile = null;
    activeCV = null;
    assessment = null;
    ignoredSteps = null;
    pendingSteps.clear();
    close();
    get('sftImproveDialog')?.close();
    renderNextStep();
  }

  get('sftNextImprove')?.addEventListener('click', () => {
    if (!assessment) {
      window.openNextCVStep?.();
      return;
    }
    get('sftImproveStudio').href = `/resume-studio/visual?cv_id=${encodeURIComponent(assessment.cv_id)}`;
    get('sftImproveDialog').showModal();
  });
  document.querySelectorAll('.afq-step-ignore').forEach(button => {
    const id = button.closest('[data-next-step]').dataset.nextStep;
    button.addEventListener('click', async () => {
      if (!ignoredSteps || pendingSteps.has(id)) return;
      const account = accountId;
      pendingSteps.add(id);
      renderNextStep();
      try {
        const options = post({ignored: !ignoredSteps.has(id)});
        const result = await request(`/api/next-steps/${id}`, {...options, method:'PUT'});
        if (accountId !== account || !ignoredSteps) return;
        if (result.ignored) ignoredSteps.add(id);
        else ignoredSteps.delete(id);
      } catch (_) {
        if (accountId === account) window.showToast?.(
          ar() ? 'تعذّر حفظ اختيارك. حاول مرة أخرى.' : 'Could not save your choice. Try again.', 'error');
      } finally {
        if (accountId === account) {
          pendingSteps.delete(id);
          renderNextStep();
        }
      }
    });
  });
  get('sftImproveQuick')?.addEventListener('click', () => {
    if (!assessment) return;
    get('sftImproveDialog').close();
    window.openOnboardingCVReview?.(assessment.cv_id);
  });
  new MutationObserver(renderNextStep).observe(document.documentElement, {attributes: true, attributeFilter: ['lang']});

  window.SeertifyOnboarding = {
    start, reset() { if (!PREVIEW) reset(); },
    updateProfile(data) {
      profile = data;
      renderNextStep();
    },
    updateCV(cv, summary) {
      activeCV = cv;
      const current = summary || assessment;
      assessment = cv && current?.cv_id === cv.id && current.revision === cv.revision ? current : null;
      renderNextStep();
    },
  };
  window.__sftReopenOnboarding = () => open(saved, Boolean(saved.done));
  if (PREVIEW) open();
})();

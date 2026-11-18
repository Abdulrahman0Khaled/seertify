/* سيرتيفاي — تهيئة أول استخدام (٣ خطوات).
   المرحلة ← البيانات (رفع سيرة أو إدخال يدوي) ← الهدف الوظيفي. */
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

  const state = { step: 0, stage: null, goal: null, titles: [], location: '' };

  const node = (html) => {
    const box = document.createElement('div');
    box.innerHTML = html.trim();
    return box.firstElementChild;
  };

  function stageMarkup() {
    return STAGES.map((s) => `
      <button type="button" class="opt ${state.stage === s.id ? 'on' : ''}" data-stage="${s.id}">
        <b>${s.title}</b><small>${s.note}</small>
      </button>`).join('');
  }

  function goalMarkup() {
    const stage = STAGES.find((s) => s.id === state.stage);
    if (!stage) return '<p class="hint">اختر مرحلتك أولاً.</p>';
    return stage.goals.map(([id, label]) =>
      `<button type="button" class="chip ${state.goal === id ? 'on' : ''}" data-goal="${id}">${label}</button>`).join('');
  }

  function stepMarkup() {
    if (state.step === 0) {
      return `
        <h3>أين أنت الآن؟</h3>
        <p class="hint">نختار لك الفرص واللغة المناسبة لمرحلتك — لا نطلب أكثر مما يلزم.</p>
        <div class="cards">${stageMarkup()}</div>
        <div class="chips">${goalMarkup()}</div>`;
    }
    if (state.step === 1) {
      return `
        <h3>بياناتك المهنية</h3>
        <p class="hint">ارفع سيرتك الحالية لنقرأها، أو ابدأ بإدخال بياناتك يدوياً.</p>
        <label class="drop" for="sftOnbFile">
          <b>اسحب ملف السيرة هنا أو اضغط للاختيار</b>
          <small>PDF أو Word · حتى ١٠ ميجابايت</small>
          <input id="sftOnbFile" type="file" accept=".pdf,.doc,.docx" style="display:none">
        </label>
        <div class="err" id="sftOnbErr"></div>`;
    }
    return `
      <h3>هدفك الوظيفي</h3>
      <p class="hint">سطران يكفيان لنرشّح بدقة بدل مئات الإعلانات.</p>
      <label class="field"><span>المسمّى الوظيفي</span>
        <input type="text" id="sftOnbTitle" placeholder="مثال: مهندس DevOps" value="${state.titles[0] || ''}" style="background:#fff!important;color:#13100E!important;border:2px solid #13100E!important"></label>
      <label class="field"><span>المدينة</span>
        <input type="text" id="sftOnbCity" placeholder="مثال: الرياض" value="${state.location || ''}" style="background:#fff!important;color:#13100E!important;border:2px solid #13100E!important"></label>
      <div class="err" id="sftOnbErr"></div>`;
  }

  function render() {
    const shell = document.querySelector('#sftOnb .shell');
    if (!shell) return;
    shell.querySelector('.steps').innerHTML = [0, 1, 2]
      .map((i) => `<i class="${i <= state.step ? 'on' : ''}"></i>`).join('');
    shell.querySelector('.body').innerHTML = stepMarkup();
    const next = shell.querySelector('[data-act="next"]');
    next.textContent = state.step === 2 ? 'ابدأ الاستخدام' : 'التالي';
    next.disabled = state.step === 0 ? !(state.stage && state.goal) : false;
    shell.querySelector('[data-act="back"]').style.visibility = state.step === 0 ? 'hidden' : 'visible';
    bindBody();
  }

  function bindBody() {
    const shell = document.querySelector('#sftOnb .shell');
    shell.querySelectorAll('[data-stage]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.stage = btn.dataset.stage;
        state.goal = null;
        render();
      });
    });
    shell.querySelectorAll('[data-goal]').forEach((btn) => {
      btn.addEventListener('click', () => { state.goal = btn.dataset.goal; render(); });
    });
    const file = shell.querySelector('#sftOnbFile');
    if (file) {
      file.addEventListener('change', async () => {
        const picked = file.files && file.files[0];
        if (!picked) return;
        const form = new FormData();
        form.append('cv', picked);
        const err = shell.querySelector('#sftOnbErr');
        err.textContent = 'جارٍ قراءة السيرة…';
        try {
          const response = await fetch('/api/cv', { method: 'POST', body: form });
          if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            err.textContent = data.error || 'تعذّرت قراءة الملف. جرّب PDF أو Word.';
            return;
          }
          err.textContent = '';
          state.step = 2;
          render();
        } catch (e) {
          err.textContent = 'تعذّر الاتصال. حاول مرة أخرى.';
        }
      });
    }
  }

  async function finish(shell) {
    const title = shell.querySelector('#sftOnbTitle');
    const city = shell.querySelector('#sftOnbCity');
    const err = shell.querySelector('#sftOnbErr');
    state.titles = title && title.value.trim() ? [title.value.trim()] : state.titles;
    state.location = city ? city.value.trim() : state.location;
    const next = shell.querySelector('[data-act="next"]');
    next.disabled = true;
    try {
      const response = await fetch(API, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stage: state.stage, goal: state.goal,
          target_titles: state.titles, target_location: state.location }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        if (err) err.textContent = data.error || 'تعذّر الحفظ.';
        next.disabled = false;
        return;
      }
      close();
      if (typeof window.switchTab === 'function') window.switchTab('search');
    } catch (e) {
      if (err) err.textContent = 'تعذّر الحفظ. تحقق من الاتصال.';
      next.disabled = false;
    }
  }

  function open() {
    const box = node(`
      <div id="sftOnb" role="dialog" aria-modal="true" aria-label="تهيئة الحساب">
        <div class="shell">
          <div class="top">
            <div class="mark">س</div>
            <button type="button" class="linkbtn" data-act="skip">تخطّي الآن</button>
          </div>
          <div class="steps"></div>
          <div class="body"></div>
          <div class="foot">
            <button type="button" class="linkbtn" data-act="back">السابق</button>
            <button type="button" class="btn" data-act="next">التالي</button>
          </div>
        </div>
      </div>`);
    document.body.appendChild(box);
    box.classList.add('on');
    document.body.style.overflow = 'hidden';

    box.querySelector('[data-act="skip"]').addEventListener('click', () => {
      if (state.stage && state.goal) { finish(box.querySelector('.shell')); return; }
      close();
    });
    box.querySelector('[data-act="back"]').addEventListener('click', () => {
      state.step = Math.max(0, state.step - 1); render();
    });
    box.querySelector('[data-act="next"]').addEventListener('click', () => {
      if (state.step === 0 && !(state.stage && state.goal)) return;
      if (state.step === 2) { finish(box.querySelector('.shell')); return; }
      state.step += 1; render();
    });
    render();
  }

  function close() {
    const box = document.getElementById('sftOnb');
    if (box) box.remove();
    document.body.style.overflow = '';
  }

  async function boot() {
    if (PREVIEW) { open(); return; }
    if (document.getElementById('sftOnb')) return;
    try {
      const response = await fetch(API);
      if (!response.ok) return;              // غير مسجّل: لا تهيئة
      const data = await response.json();
      if (data.done) return;
      if (data.stage) state.stage = data.stage;
      if (data.goal) state.goal = data.goal;
      open();
    } catch (e) { /* تجاهل */ }
  }

  setTimeout(boot, 900);
})();

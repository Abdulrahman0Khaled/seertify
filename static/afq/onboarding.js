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

  const state = { step: 0, stage: null, goal: null, titles: [], location: '', workMode: '' };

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
      <div class="field"><span>نمط العمل</span>
        <div class="chips" id="sftOnbModes">
          ${[['full_time','دوام كامل'],['part_time','دوام جزئي'],['remote','عن بُعد'],['hybrid','هجين']]
            .map(([id,label]) => `<button type="button" class="chip ${state.workMode===id?'on':''}" data-mode="${id}">${label}</button>`).join('')}
        </div>
        <small class="hint" style="display:block;margin-top:8px">اختياري — يمكنك تغييره لاحقاً من ملفك.</small>
      </div>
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
    const shellBody = shell.querySelector('.body');
    if (shellBody) shellBody.dataset.step = String(state.step);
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
    shell.querySelectorAll('[data-mode]').forEach((btn) => {
      btn.addEventListener('click', () => { state.workMode = btn.dataset.mode; render(); });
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
          await showAssessment(picked.name);
        } catch (e) {
          err.textContent = 'تعذّر الاتصال. حاول مرة أخرى.';
        }
      });
    }
  }


  async function showAssessment(fileName) {
    const shell = document.querySelector('#sftOnb .shell');
    const body = shell.querySelector('.body');
    body.innerHTML = `
      <h3>سيرتك — تقييم فوري</h3>
      <p class="hint">قرأنا «${fileName}». هذا تقييم محلي لمحتوى النص، وليس احتمال قبول.</p>
      <div id="sftOnbAssess"><p class="hint">جارٍ التقييم…</p></div>
      <div id="sftOnbAssessActions" style="display:none;gap:10px;flex-wrap:wrap;margin-top:14px">
        <button type="button" class="btn" data-quick>تحسين سريع</button>
        <button type="button" class="linkbtn" data-detail>تحسين تفصيلي في الاستوديو</button>
      </div>
      <div class="err" id="sftOnbErr"></div>`;

    let data = null;
    try {
      const res = await fetch('/api/cv/assess', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      if (res.ok) data = (await res.json()).data;
    } catch (e) { /* تجاهل */ }

    const box = document.getElementById('sftOnbAssess');
    if (!data) {
      box.innerHTML = '<p class="hint">تعذّر التقييم الآن. يمكنك المتابعة، والتقييم متاح في صفحة سيرتي.</p>';
    } else {
      const score = typeof data.score === 'number' ? data.score : 0;
      const dims = (data.dimensions || []).slice(0, 3);
      const issues = (data.issues || []).slice(0, 3);
      box.innerHTML = `
        <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px">
          <span style="font-size:34px;font-weight:800;line-height:1">${score}<span style="font-size:14px;opacity:.55">/100</span></span>
          <span style="font-size:12.5px;color:#4A4238">درجة جودة المحتوى (محلية، بلا نموذج)</span>
        </div>
        ${dims.map((d) => `<div style="border-top:1.5px dashed #CFC7B4;padding:8px 0;font-size:12.5px;color:#3A332A">
            <b style="color:#13100E">${d.label}: ${d.score}/${d.maximum}</b><br>${d.finding}</div>`).join('')}
        ${issues.length ? `<div style="margin-top:12px"><b style="font-size:13px">نقاط التحسين</b>
          <ul style="margin:8px 0 0;padding-inline-start:18px;font-size:12.5px;color:#3A332A">
            ${issues.map((i) => `<li>${typeof i === 'string' ? i : (i.issue || '')}</li>`).join('')}</ul></div>` : ''}`;
      document.getElementById('sftOnbAssessActions').style.display = 'flex';

      body.querySelector('[data-detail]').addEventListener('click', () => {
        window.open('/resume-studio/visual', '_blank');
      });
      body.querySelector('[data-quick]').addEventListener('click', async (event) => {
        const btn = event.currentTarget;
        btn.disabled = true;
        btn.textContent = 'جارٍ التحسين…';
        try {
          const res = await fetch('/api/cv/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
          const payload = res.ok ? await res.json() : null;
          const suggestions = (payload && (payload.data ? payload.data.issues : payload.issues)) || [];
          if (!suggestions.length) {
            document.getElementById('sftOnbErr').textContent = 'لا توجد تحسينات مقترحة الآن.';
            btn.disabled = false;
            btn.textContent = 'تحسين سريع';
            return;
          }
          const list = suggestions.slice(0, 3).map((item) => `<li style="margin-bottom:8px"><b>${item.issue || ''}</b><br>${item.suggestion || ''}</li>`).join('');
          document.getElementById('sftOnbAssess').insertAdjacentHTML('beforeend',
            `<div style="margin-top:14px;border:2px solid #13100E;border-radius:12px;background:#fff;padding:12px">
               <b style="font-size:13px">مقترحات التحسين (لن نغيّر أي شيء تلقائياً)</b>
               <ul style="margin:8px 0 10px;padding-inline-start:18px;font-size:12.5px;color:#3A332A">${list}</ul>
               <button type="button" class="linkbtn" data-detail2>افتح الاستوديو لتطبيقها</button>
             </div>`);
          document.querySelector('[data-detail2]').addEventListener('click', () => window.open('/resume-studio/visual', '_blank'));
        } catch (e) {
          document.getElementById('sftOnbErr').textContent = 'تعذّر التوصية الآن. جرّب من صفحة سيرتي.';
        }
        btn.disabled = false;
        btn.textContent = 'تحسين سريع';
      });
    }

    const next = shell.querySelector('[data-act="next"]');
    next.textContent = 'التالي';
    next.disabled = false;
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
        body: JSON.stringify({ stage: state.stage, goal: state.goal, work_mode: state.workMode,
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
      setTimeout(() => { if (typeof window.__sftStartTour === 'function') window.__sftStartTour(); }, 700);
    } catch (e) {
      if (err) err.textContent = 'تعذّر الحفظ. تحقق من الاتصال.';
      next.disabled = false;
    }
  }

  let tourGuard = null;

  function open() {
    const tour = document.getElementById('sftTour');
    if (tour) tour.remove();
    // أثناء التهيئة: أي جولة تُضاف تُزال فوراً (تسبق الجولة دائماً).
    tourGuard = new MutationObserver((records) => {
      records.forEach((record) => record.addedNodes.forEach((node) => {
        if (node.nodeType === 1 && node.id === 'sftTour') node.remove();
      }));
    });
    tourGuard.observe(document.body, { childList: true });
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
    if (tourGuard) { tourGuard.disconnect(); tourGuard = null; }
  }

  async function boot(attempt = 0) {
    if (PREVIEW) { open(); return; }
    if (document.getElementById('sftOnb')) return;
    try {
      const response = await fetch(API);
      if (response.status === 401 || response.status === 403) {
        // قد يكون المستخدم في نافذة الدخول الآن؛ نعيد المحاولة بعد الدخول.
        if (attempt < 15) setTimeout(() => boot(attempt + 1), 2000);
        return;
      }
      if (!response.ok) return;
      const data = await response.json();
      if (data.done) { if (typeof window.__sftStartTour === 'function') window.__sftStartTour(); return; }
      if (data.stage) state.stage = data.stage;
      if (data.goal) state.goal = data.goal;
      open();
    } catch (e) { /* تجاهل */ }
  }

  // حرية التغيير: يمكن للمستخدم إعادة فتح التهيئة لتعديل مرحلته أو هدفه.
  window.__sftReopenOnboarding = () => {
    const existing = document.getElementById('sftOnb');
    if (existing) existing.remove();
    open();
  };

  setTimeout(() => boot(0), 900);
})();

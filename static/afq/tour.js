/* سيرتيفاي — جولة تعريفية خطوة بخطوة (٦ خطوات، مرة واحدة، وقابلة للإعادة). */
(() => {
  'use strict';

  const KEY = 'sft.tour.v1';
  const STEPS = [
    {
      target: null,
      title: 'أهلاً بك في سيرتيفاي',
      body: 'ستأخذك هذه الجولة في ست خطوات قصيرة: من سيرتك إلى أول وظيفة تناسبك. تستغرق أقل من دقيقة.',
    },
    {
      target: '#sectionNav',
      title: 'أقسام المنصة',
      body: 'خمسة أقسام فقط: اليوم، سيرتي، فرصي، تطوّري، وملفي. كل قسم يجيب على سؤال واحد.',
    },
    {
      target: '#mainTabs',
      title: 'العمل داخل القسم',
      body: 'هذه تبويبات القسم الحالي. تنتقل بينها بلا مغادرة الصفحة، وكل تبويب أداة واحدة.',
    },
    {
      target: '#tab-search',
      title: 'ابحث عن فرصك',
      body: 'حدّد المسمّى والمدينة، ثم راجع النتائج. كل نتيجة تحمل درجة ملاءمة وسبباً واضحاً.',
    },
    {
      target: '#resumeStudioLink',
      title: 'استوديو السيرة',
      body: 'من هنا تبني سيرتك أو تحسّنها، ثم تخصّصها لكل وظيفة. المسودات لا تُرسل تلقائياً — أنت تراجع وتعتمد.',
    },
    {
      target: '#tab-tracker',
      title: 'تابع تقديماتك',
      body: 'سجّل ما قدّمت، وستصلك تذكيرات المتابعة. هذا ما يمنع الطلبات من أن تُنسى.',
    },
    {
      target: null,
      title: 'انتهت الجولة',
      body: 'يمكنك إعادة الجولة في أي وقت من زر «؟» أسفل الشاشة. نبدأ بسيرتك — البقية تأتي بالاستخدام.',
    },
  ];

  const html = `
    <div id="sftTour" role="dialog" aria-modal="true" aria-label="جولة تعريفية">
      <div class="sft-veil"></div>
      <div class="sft-ring"></div>
      <button class="sft-skip" type="button">تخطّي الجولة</button>
      <div class="sft-card">
        <h4></h4>
        <p></p>
        <div class="sft-row">
          <div class="sft-dots"></div>
          <div>
            <button class="sft-btn sft-ghost" type="button" data-act="prev">السابق</button>
            <button class="sft-btn" type="button" data-act="next">التالي</button>
          </div>
        </div>
      </div>
    </div>
    <button id="sftHelp" type="button" aria-label="إعادة الجولة التعريفية" title="جولة تعريفية">؟</button>`;

  let root, ring, card, stepIndex = 0, active = false;

  function el(selector) {
    if (!selector) return null;
    const node = document.querySelector(selector);
    if (!node) return null;
    const rect = node.getBoundingClientRect();
    if (rect.width < 8 || rect.height < 8) return null;
    return node;
  }

  function place(step) {
    const target = el(step.target);
    const dots = card.querySelector('.sft-dots');
    dots.innerHTML = STEPS.map((_, i) => `<i class="${i === stepIndex ? 'on' : ''}"></i>`).join('');
    card.querySelector('h4').textContent = step.title;
    card.querySelector('p').textContent = step.body;
    card.querySelector('[data-act="prev"]').style.visibility = stepIndex === 0 ? 'hidden' : 'visible';

    const vw = window.innerWidth, vh = window.innerHeight;

    if (!target) {
      ring.style.display = 'none';
      card.style.width = '';
      card.style.left = Math.max(12, (vw - 380) / 2) + 'px';
      card.style.right = 'auto';
      card.style.top = Math.max(12, vh / 2 - 110) + 'px';
      card.style.bottom = 'auto';
      return;
    }

    const r = target.getBoundingClientRect();
    ring.style.display = 'block';
    ring.style.top = Math.max(4, r.top - 6) + 'px';
    ring.style.left = Math.max(4, r.left - 6) + 'px';
    ring.style.width = Math.min(vw - 8, r.width + 12) + 'px';
    ring.style.height = Math.min(vh - 8, r.height + 12) + 'px';

    const cardH = 200;
    const below = r.bottom + 14;
    const above = r.top - 14;
    let top = below + cardH < vh ? below : Math.max(12, above - cardH);
    // الشريط الجانبي على اليمين: نضع البطاقة يسار العنصر إن كان قريباً من الحافة اليمنى.
    let left;
    if (r.left > vw * 0.55) {
      left = Math.max(12, r.left - 372);
    } else {
      left = Math.min(vw - 372, Math.max(12, r.right + 14));
    }
    if (r.height > vh * 0.5) {
      top = Math.max(12, Math.min(vh - cardH - 12, r.top + 40));
    }
    card.style.width = '360px';
    card.style.left = left + 'px';
    card.style.right = 'auto';
    card.style.top = top + 'px';
    card.style.bottom = 'auto';
  }

  function show(index) {
    stepIndex = Math.max(0, Math.min(STEPS.length - 1, index));
    active = true;
    root.classList.add('on');
    if (root.parentElement && root.parentElement.inert) root.parentElement.inert = false;
    document.body.style.overflow = 'hidden';
    requestAnimationFrame(() => setTimeout(() => place(STEPS[stepIndex]), 60));
  }

  function finish() {
    active = false;
    root.classList.remove('on');
    document.body.style.overflow = '';
    try { localStorage.setItem(KEY, 'done'); } catch (e) { /* تخزين محجوب */ }
  }

  function step(delta) {
    const next = stepIndex + delta;
    if (next < 0) return;
    if (next >= STEPS.length) { finish(); return; }
    show(next);
  }

  async function start(force) {
    // التهيئة الأولى تسبق الجولة: نتحقق منها قبل الظهور.
    if (document.getElementById('sftOnb')) return;
    if (!force) {
      try {
        if (localStorage.getItem(KEY) === 'done') return;
        const res = await fetch('/api/onboarding', { headers: { Accept: 'application/json' } });
        if (res.status === 401 || res.status === 403) return;   // غير مسجّل: لا جولة
        if (res.ok) {
          const data = await res.json();
          if (data && data.done === false) return;              // التهيئة أولاً
        }
      } catch (e) { /* بلا شبكة: نكمل */ }
    }
    start_();
  }

  function start_( ) {
    if (document.getElementById('sftOnb')) return;
    const overlay = document.getElementById('loginOverlay');
    if (overlay && getComputedStyle(overlay).display !== 'none') return;
    show(0);
  }

  function startLegacy(force) {
    if (!force && localStorage.getItem('tour') === 'done') return;
    start_();
  }

  function init() {
    if (document.getElementById('sftTour')) return;
    const holder = document.createElement('div');
    holder.innerHTML = html;
    document.body.appendChild(holder);
    // التطبيق يجعل أبناء body خاملين (inert) عند فتح نافذة الدخول؛ نستعيد تفاعل الجولة.
    const unlock = () => { if (holder.inert) holder.inert = false; if (holder.hasAttribute('inert')) holder.removeAttribute('inert'); };
    unlock();
    new MutationObserver(unlock).observe(holder, { attributes: true, attributeFilter: ['inert'] });
    root = document.getElementById('sftTour');
    ring = root.querySelector('.sft-ring');
    card = root.querySelector('.sft-card');
    document.getElementById('sftHelp').classList.add('on');

    card.addEventListener('click', (event) => {
      const action = event.target.closest('[data-act]');
      if (!action) return;
      step(action.dataset.act === 'next' ? 1 : -1);
    });
    root.querySelector('.sft-skip').addEventListener('click', finish);
    document.getElementById('sftHelp').addEventListener('click', () => start(true));
    document.addEventListener('keydown', (event) => {
      if (!active) return;
      if (event.key === 'Escape') finish();
      if (event.key === 'ArrowLeft') step(1);
      if (event.key === 'ArrowRight') step(-1);
    });
    window.addEventListener('resize', () => { if (active) place(STEPS[stepIndex]); });

    // أول دخول فقط: ننتظر تحميل الواجهة ثم نبدأ.
    const ready = document.getElementById('workspaceLoading');
    if (ready) {
      const observer = new MutationObserver(() => {
        if (ready.classList.contains('hidden') || ready.style.display === 'none') {
          observer.disconnect();
          setTimeout(() => start(false), 900);
        }
      });
      observer.observe(ready, { attributes: true, attributeFilter: ['class', 'style'] });
    } else {
      setTimeout(() => start(false), 1200);
    }
  }

  window.__sftStartTour = () => start(false);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();

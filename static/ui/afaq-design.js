/* Shared identity, appearance and motion. Feature logic remains in its existing app. */
(() => {
  'use strict';
  const root = document.documentElement;
  if (!root.classList.contains('afaq-design')) return;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const compact = matchMedia('(max-width: 650px), (pointer: coarse)');
  let motion = !reduced.matches;
  try { motion = motion && sessionStorage.getItem('afaq_motion_preference') !== 'paused'; } catch (_) { /* Motion remains optional. */ }
  const arabic = () => root.lang !== 'en';
  const emblem = '<svg viewBox="0 0 40 40" aria-hidden="true"><path d="m8 29 8-18m-1 18 8-18m-1 18 8-18"/></svg>';
  let preference;
  try { preference = localStorage.getItem('ai_job_search_theme'); } catch (_) { /* Appearance is optional. */ }
  root.classList.toggle('dark', (preference || 'dark') === 'dark');

  function cleanDecorations(container = document) {
    const selector = '[data-i18n],.suggestion-chips button';
    const targets = [...container.querySelectorAll(selector)];
    if (container instanceof Element && container.matches(selector)) targets.push(container);
    for (const element of targets) {
      if (element.closest('.resume-page,.resume-paper,[contenteditable]')) continue;
      for (const node of element.childNodes) {
        if (node.nodeType !== Node.TEXT_NODE) continue;
        let text = node.nodeValue.replace(/[✨🤖🧠🚀✧✦✳]/gu, '');
        if (element.matches('.suggestion-chips button')) text = text.replace(/^[\s↗▧＋+]+/u, '');
        if (text !== node.nodeValue) node.nodeValue = text;
      }
    }
  }

  function labels() {
    cleanDecorations();
    for (const navigation of document.querySelectorAll('.afaq-page-navigation')) navigation.setAttribute('aria-label', arabic() ? 'صفحات المنصة' : 'Platform pages');
    for (const element of document.querySelectorAll('[data-afaq-ar]')) {
      element.textContent = arabic() ? element.dataset.afaqAr : element.dataset.afaqEn;
    }
    for (const button of document.querySelectorAll('[data-afaq-motion-toggle]')) {
      button.disabled = reduced.matches;
      button.setAttribute('aria-pressed', String(motion));
      button.textContent = reduced.matches ? (arabic() ? 'الحركة مخفّضة' : 'Reduced motion') : (arabic() ? (motion ? 'إيقاف الحركة' : 'تشغيل الحركة') : (motion ? 'Pause motion' : 'Play motion'));
    }
    for (const button of document.querySelectorAll('[data-afaq-replay]')) button.disabled = reduced.matches;
    for (const button of document.querySelectorAll('.afaq-theme-toggle')) {
      const label = arabic() ? (root.classList.contains('dark') ? 'تفعيل المظهر الفاتح' : 'تفعيل المظهر الداكن') : (root.classList.contains('dark') ? 'Use light appearance' : 'Use dark appearance');
      button.setAttribute('aria-label', label);
      button.title = label;
    }
  }
  function setMotion(enabled, remember = true) {
    motion = Boolean(enabled) && !reduced.matches;
    if (remember) {
      try { sessionStorage.setItem('afaq_motion_preference', motion ? 'playing' : 'paused'); } catch (_) { /* Current motion still works. */ }
    }
    root.dataset.orbitMotion = motion ? 'on' : 'off';
    root.dataset.afaqMotion = motion ? 'playing' : 'paused';
    labels();
    dispatchEvent(new CustomEvent('afaq:motion', {detail: {enabled: motion}}));
  }
  function themeChanged() {
    root.dataset.theme = root.classList.contains('dark') ? 'dark' : 'light';
    labels();
    dispatchEvent(new Event('afaq:theme'));
  }
  function addThemeToggle(parent) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'afaq-theme-toggle';
    button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>';
    button.addEventListener('click', () => {
      const dark = root.classList.toggle('dark');
      try { localStorage.setItem('ai_job_search_theme', dark ? 'dark' : 'light'); } catch (_) { /* Current appearance still works. */ }
    });
    parent.append(button);
  }
  function makeMotionToggle() {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'afaq-background-motion';
    button.dataset.afaqMotionToggle = '';
    return button;
  }
  function mountStarfield() {
    const canvas = document.createElement('canvas');
    canvas.className = 'afaq-starfield';
    canvas.setAttribute('aria-hidden', 'true');
    document.body.prepend(canvas);
    const ctx = canvas.getContext('2d');
    if (!ctx) { canvas.remove(); return; }
    let width = 1, height = 1, scale = 1, stars = [], elapsed = 0, raf = 0, lastPaint = 0;
    let light = root.dataset.theme === 'light';
    const unit = seed => { const value = Math.sin(seed * 127.1 + 311.7) * 43758.5453; return value - Math.floor(value); };
    function paint() {
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const colors = light ? ['#315c9f','#5073ad','#385780'] : ['#a3c5fa','#c6e0ff','#85aee9'];
      for (let i = 0; i < stars.length; i++) {
        const star = stars[i];
        const x = star.x * width + Math.sin(elapsed * .00015 + star.phase) * 4 * star.depth;
        const y = ((star.y * height - elapsed * .002 * star.depth) % height + height) % height;
        const alpha = (light ? .35 : .48) + .17 * Math.sin(elapsed * .0007 + star.phase);
        ctx.fillStyle = colors[i % colors.length];
        if (i % 11 === 0) {
          ctx.globalAlpha = alpha * .12;
          ctx.beginPath(); ctx.arc(x, y, star.radius * 3.5, 0, Math.PI * 2); ctx.fill();
        }
        ctx.globalAlpha = alpha;
        ctx.beginPath(); ctx.arc(x, y, star.radius, 0, Math.PI * 2); ctx.fill();
        if (i % 23 === 0) {
          ctx.globalAlpha = alpha * .4; ctx.strokeStyle = colors[i % colors.length]; ctx.lineWidth = .6;
          ctx.beginPath(); ctx.moveTo(x - 3, y); ctx.lineTo(x + 3, y); ctx.moveTo(x, y - 3); ctx.lineTo(x, y + 3); ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
    }
    function resize() {
      width = innerWidth; height = innerHeight; scale = Math.min(devicePixelRatio || 1, compact.matches ? 1 : 1.25);
      canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
      const count = Math.min(compact.matches ? 70 : 220, Math.max(35, Math.round(width * height / 7500)));
      stars = Array.from({length: count}, (_, i) => ({x:unit(i + 1),y:unit(i + 81),radius:.45 + unit(i + 161) * .85,phase:unit(i + 241) * Math.PI * 2,depth:.4 + unit(i + 321) * .6}));
      paint();
    }
    function frame(now) {
      raf = 0;
      if (!motion || document.hidden) return;
      if (!lastPaint || now - lastPaint >= (compact.matches ? 66 : 42)) {
        elapsed += lastPaint ? Math.min(now - lastPaint, 100) : 42;
        lastPaint = now; paint();
      }
      raf = requestAnimationFrame(frame);
    }
    function sync() {
      cancelAnimationFrame(raf); raf = 0; lastPaint = 0;
      if (motion && !document.hidden) raf = requestAnimationFrame(frame);
      else paint();
    }
    let timer;
    addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(resize, 100); });
    addEventListener('afaq:theme', () => { light = root.dataset.theme === 'light'; paint(); });
    addEventListener('afaq:motion', sync);
    document.addEventListener('visibilitychange', sync);
    addEventListener('pagehide', () => { cancelAnimationFrame(raf); raf = 0; });
    addEventListener('pageshow', sync);
    resize(); sync();
  }
  window.AfaqDesign = {get motion() {return motion;}, setMotion, labels, makeMotionToggle};
  reduced.addEventListener('change', () => {
    if (reduced.matches) setMotion(false, false);
    else labels();
  });
  new MutationObserver(themeChanged).observe(root, {attributes: true, attributeFilter: ['class']});
  new MutationObserver(labels).observe(root, {attributes: true, attributeFilter: ['lang']});
  document.addEventListener('visibilitychange', () => { root.dataset.afaqVisible = document.hidden ? 'hidden' : 'visible'; });
  themeChanged();
  setMotion(motion, false);
  document.addEventListener('DOMContentLoaded', () => {
    mountStarfield();
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node instanceof Element) cleanDecorations(node);
      }
    }).observe(document.body, {childList:true,subtree:true});
    for (const mark of document.querySelectorAll('.horizon-brand-icon,.horizon-arrow,.brand-icon,.brand-mark')) {
      mark.classList.add('afaq-emblem');
      mark.innerHTML = emblem;
    }
    document.addEventListener('click', event => {
      if (event.target.closest('[data-afaq-motion-toggle]')) setMotion(!motion);
    });
    const view = document.querySelector('meta[name="afaq-view"]')?.content;
    if (view === 'visual-studio' || view === 'resume-studio') {
      document.body.dataset.afaqView = view;
      const header = document.querySelector('.studio-header,.topbar');
      addThemeToggle(header.querySelector('.header-actions,nav'));
      const nav = document.createElement('nav');
      nav.className = 'afaq-page-navigation';
      nav.setAttribute('aria-label', arabic() ? 'صفحات المنصة' : 'Platform pages');
      nav.append(makeMotionToggle());
      const destinations = [
        ['/preview/search','البحث عن الوظائف','Find jobs'],
        ['/resume-studio/visual?design=orbit','بناء السيرة','Resume builder'],
        ['/resume-studio?design=orbit','محرر بيانات السيرة','Resume details'],
        ['/preview/profile','سيري وملفي','My resumes & profile'],
        ['/preview/evaluator','تقييم الوظيفة','Evaluate a role'],
        ['/preview/tracker','متابعة الطلبات','Applications']
      ];
      for (const [href, ar, en] of destinations) {
        const link = document.createElement('a');
        link.href = href; link.dataset.afaqAr = ar; link.dataset.afaqEn = en;
        if (new URL(href, location.origin).pathname === location.pathname) link.setAttribute('aria-current', 'page');
        nav.append(link);
      }
      header.after(nav);
      for (const link of document.querySelectorAll('a[href]')) {
        const url = new URL(link.href, location.origin);
        if (url.origin !== location.origin) continue;
        if (url.pathname === '/') link.href = '/preview/search';
        else if (['/resume-studio','/resume-studio/visual'].includes(url.pathname)) {
          url.searchParams.set('design', 'orbit');
          link.href = url.pathname + url.search + url.hash;
        }
      }
    }
    labels();
  });
})();

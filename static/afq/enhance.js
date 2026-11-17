/* Small, dependency-free enhancements. All app actions stay with their original handlers. */
(() => {
  document.documentElement.classList.add('afq-paper');
  // إخفاء شارة المساعد التشغيلية من الشريط العلوي (ضجيج لا يخص المستخدم)
  try {
    document.querySelectorAll('#appNav span, #appNav div').forEach(function (el) {
      if (el.children.length === 0 && /المساعد الذكي/.test(el.textContent || '')) {
        var p = el; for (var i = 0; i < 2 && p.parentElement; i++) p = p.parentElement;
        p.style.display = 'none';
      }
    });
  } catch (e) {}
  'use strict';
  const ready = () => {
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    const arabic = () => document.documentElement.lang !== 'en';
    const frames = new Map();
    const visibleCounters = new WeakSet();
    const counters = [...document.querySelectorAll('[data-afq-counter]')];
    const count = element => Number((element?.textContent || '0').replace(/[^\d]/g, '')) || 0;
    const format = number => new Intl.NumberFormat(arabic() ? 'ar' : 'en').format(number);
    function animateCounter(element) {
      cancelAnimationFrame(frames.get(element));
      const target = count(element);
      if (motion.matches || !visibleCounters.has(element) || !target) {
        element.dataset.afqDisplay = format(target);
        return;
      }
      const start = performance.now();
      const step = now => {
        const fraction = Math.min((now - start) / 850, 1);
        element.dataset.afqDisplay = format(Math.round(target * (1 - Math.pow(1 - fraction, 3))));
        if (fraction < 1) frames.set(element, requestAnimationFrame(step));
        else frames.delete(element);
      };
      frames.set(element, requestAnimationFrame(step));
    }
    let observer;
    if ('IntersectionObserver' in window) {
      observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.remove('afq-pending');
          if (entry.target.matches('[data-afq-counter]')) {
            visibleCounters.add(entry.target);
            animateCounter(entry.target);
          }
          observer.unobserve(entry.target);
        }
      }, {threshold: 0.12});
    }
    function reveal(root) {
      const cards = [...root.querySelectorAll('.afq-card, .job-card')];
      for (const card of cards) {
        if (card.hasAttribute('data-afq-reveal')) continue;
        card.dataset.afqReveal = '';
        if (observer && !motion.matches) {
          card.classList.add('afq-pending');
          observer.observe(card);
        }
      }
    }
    reveal(document);
    for (const element of counters) {
      element.textContent = format(count(element));
      if (observer) observer.observe(element);
      else visibleCounters.add(element);
      new MutationObserver(() => { animateCounter(element); syncSummary(); }).observe(element, {childList:true, characterData:true, subtree:true});
    }
    // Observe inserted cards, without polling or hiding content when JS is unavailable.
    const main = document.getElementById('mainContent');
    if (main) new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node.nodeType !== 1) continue;
        if (node.matches('.job-card')) reveal(node.parentElement);
        else reveal(node);
      }
    }).observe(main, {childList:true, subtree:true});

    function focusSearch() {
      const command = document.getElementById('afqCommandSearch');
      if (document.querySelector('[aria-modal="true"]:not(.hidden)')) return;
      command?.focus();
      command?.select();
    }
    document.addEventListener('keydown', event => {
      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        focusSearch();
      }
    });
    const command = document.getElementById('afqCommandSearch');
    command?.addEventListener('keydown', event => {
      if (event.key !== 'Enter' || event.isComposing || !command.value.trim()) return;
      event.preventDefault();
      window.switchTab?.('search');
      const input = document.getElementById('roleSearchInput');
      if (input) input.value = command.value.trim();
      window.addCustomSearchRoles?.();
      window.closeRolesDropdown?.(true);
      window.performSearch?.();
    });
    document.querySelectorAll('[data-afq-search]').forEach(button => button.addEventListener('click', focusSearch));
    document.querySelector('[data-afq-profile]')?.addEventListener('click', event => {
      event.preventDefault();
      window.switchTab?.('profile');
      document.getElementById('content-profile')?.scrollIntoView({block:'start', behavior:motion.matches ? 'instant' : 'smooth'});
    });
    function gradientTitle() {
      const title = document.getElementById('workspaceTitle');
      if (!title || title.querySelector('.afq-gradient-word')) return;
      const text = title.textContent;
      const match = text.match(/\S+/);
      if (!match) return;
      const word = document.createElement('span');
      word.className = 'afq-gradient-word'; word.textContent = match[0];
      title.replaceChildren(document.createTextNode(text.slice(0,match.index)), word, document.createTextNode(text.slice(match.index + match[0].length)));
    }
    const title = document.getElementById('workspaceTitle');
    if (title) new MutationObserver(gradientTitle).observe(title, {childList:true});
    gradientTitle();
    function syncSummary() {
      const ar = arabic();
      const saved = count(document.getElementById('horizonSavedCount'));
      const tracked = count(document.getElementById('horizonTrackedCount'));
      const set = (selector, text) => { const node = document.querySelector(selector); if (node && node.textContent !== text) node.textContent = text; };
      document.querySelectorAll('[data-afq-ar][data-afq-en]').forEach(node => {
        const value = ar ? node.dataset.afqAr : node.dataset.afqEn;
        if (node.textContent !== value) node.textContent = value;
      });
      set('[data-afq-command-saved]', ar ? `${format(saved)} محفوظة` : `${format(saved)} saved`);
      set('[data-afq-command-tracked]', ar ? `${format(tracked)} طلبات` : `${format(tracked)} tracked`);
      set('[data-afq-saved-hint]', saved ? (ar ? 'راجع قائمتك واختر الفرصة الأقرب إلى أهدافك.' : 'Review your shortlist and choose the opportunity closest to your goals.') : (ar ? 'احفظ فرصة من نتائج البحث لتعود إليها وتقارنها لاحقاً.' : 'Save a role from search results to revisit and compare later.'));
      set('[data-afq-tracked-hint]', tracked ? (ar ? 'راجع حالة كل طلب وحدّد موعد المتابعة.' : 'Review each application status and plan your follow-up.') : (ar ? 'أضف أول طلب إلى المتابعة لتعرف موعد خطوتك القادمة.' : 'Track your first application to plan your next step.'));
      set('[data-afq-activity-title]', saved || tracked ? (ar ? 'حصيلة مساحتك حتى الآن' : 'Your workspace so far') : (ar ? 'ابدأ بفرصة تستحق اهتمامك' : 'Start with an opportunity worth exploring'));
      set('[data-afq-activity-copy]', saved || tracked ? (ar ? `لديك ${format(saved)} من الفرص المحفوظة و${format(tracked)} من الطلبات في المتابعة. افتح قائمتك من الشريط الجانبي لمراجعة التفاصيل.` : `${format(saved)} saved opportunities and ${format(tracked)} tracked applications. Open your lists from the sidebar to review the details.`) : (ar ? 'ابحث عن مسمى يناسب خبرتك، ثم احفظ الفرص الواعدة. ستجد حصيلة الحفظ والمتابعة هنا.' : 'Search for a role that suits your experience, then save promising opportunities. Your saved and tracked totals will appear here.'));
      set('[data-afq-task-copy]', ar ? 'ابدأ بملف واضح ليصبح اختيار الفرصة أسهل.' : 'Keep your profile clear to make choosing your next role easier.');
      if (command) {
        command.placeholder = ar ? 'ابحث عن خطوتك القادمة…' : 'Search for your next step…';
        command.setAttribute('aria-label', ar ? 'ابحث عن مسمى وظيفي' : 'Search for a job title');
      }
      document.querySelectorAll('#mainTabs .tab-btn').forEach(button => {
        const label = button.querySelector('span')?.textContent?.trim();
        if (label) { button.title = label; button.setAttribute('aria-label', label); }
      });
    }
    syncSummary();
    new MutationObserver(() => {syncSummary(); counters.forEach(animateCounter);}).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
    motion.addEventListener('change', () => {
      counters.forEach(animateCounter);
      if (motion.matches) document.querySelectorAll('.afq-pending').forEach(card => card.classList.remove('afq-pending'));
    });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready, {once:true});
  else ready();
})();

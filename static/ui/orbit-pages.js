/* Route existing workspace tools as pages and compose their shared presentation. */
(() => {
  'use strict';
  const marker = document.querySelector('meta[name="orbit-preview-page"]');
  if (!marker) return;
  const pages = new Set(['search','evaluator','bookmarks','tracker','salary','career','profile','admin']);
  const pathFor = page => `/preview/${pages.has(page) ? page : 'search'}`;
  const pageFromURL = () => pages.has(location.pathname.split('/')[2]) ? location.pathname.split('/')[2] : 'search';
  const arabic = () => document.documentElement.lang !== 'en';
  let ready = false, activePage = marker.content;
  document.documentElement.classList.add('orbit-preview');

  function labels() {
    const title = document.getElementById('workspaceTitle');
    const primary = document.getElementById('orbitPrimaryAction');
    const secondary = document.getElementById('orbitSecondaryAction');
    if (primary && secondary) {
      const profile = activePage === 'profile';
      primary.href = profile ? '/resume-studio/visual?design=orbit' : '#searchBasics';
      primary.dataset.orbitAr = profile ? 'ابنِ سيرتك الذاتية' : 'ابحث عن وظيفة';
      primary.dataset.orbitEn = profile ? 'Build your resume' : 'Find a job';
      secondary.href = profile ? '/preview/search' : '/resume-studio/visual?design=orbit';
      secondary.dataset.orbitAr = profile ? 'البحث عن وظيفة' : 'بناء السيرة الذاتية';
      secondary.dataset.orbitEn = profile ? 'Find jobs' : 'Build your resume';
    }
    if (activePage === 'search' && title) {
      const copy = arabic() ? 'خبرتك تستحق\nفرصة تناسبها.' : 'Your experience.\nNew possibilities.';
      if (title.textContent !== copy) title.textContent = copy;
      const description = document.getElementById('workspaceDescription');
      const text = arabic() ? 'ابحث بكل مرشحاتك، قارن ما يناسبك، وابنِ سيرة تعبّر عنك. خطوتك التالية تبدأ من هنا.' : 'Search with every filter, compare your options, and build a resume that reflects your experience.';
      if (description.textContent !== text) description.textContent = text;
    }
    document.querySelectorAll('[data-orbit-ar]').forEach(element => {
      element.textContent = arabic() ? element.dataset.orbitAr : element.dataset.orbitEn;
    });
    if (title) document.title = `${title.textContent.replace(/\s+/g,' ')} · سيرتيفاي`;
    const replay = document.getElementById('replay');
    if (replay) replay.setAttribute('aria-label', arabic() ? 'إعادة مشهد الحروف' : 'Replay the letter scene');
    window.AfaqDesign?.labels();
  }

  function sync(page, navigate) {
    activePage = page;
    for (const link of document.querySelectorAll('#mainTabs [id^="tab-"]')) {
      const current = link.id === `tab-${page}`;
      link.classList.toggle('active', current);
      link.removeAttribute('role'); link.removeAttribute('aria-selected');
      if (current) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
      link.tabIndex = 0;
    }
    for (const section of document.querySelectorAll('.tab-content')) section.setAttribute('role','region');
    if (ready && navigate && location.pathname !== pathFor(page)) {
      history.pushState({orbitPage:page},'',pathFor(page));
      window.scrollTo(0,0); document.getElementById('workspaceTitle')?.focus({preventScroll:true});
    }
    document.getElementById('comparisonPanel')?.classList.toggle('orbit-away',page !== 'search' && page !== 'bookmarks');
    labels();
  }

  function restore() {
    ready = true;
    const target = pageFromURL();
    window.switchTab(target,false);
    if (activePage !== target) history.replaceState({orbitPage:activePage},'',pathFor(activePage));
    let previous;
    try { previous = JSON.parse(sessionStorage.getItem(searchStateKey()) || 'null'); } catch (_) { /* Optional view state. */ }
    requestAnimationFrame(() => {
      if (previous?.tab !== activePage) window.scrollTo(0,0);
      if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
    });
  }
  window.OrbitPages = {restore,sync};

  document.addEventListener('DOMContentLoaded', () => {
    const navigation = document.getElementById('mainTabs');
    navigation.setAttribute('role','navigation');
    for (const button of navigation.querySelectorAll('button[id^="tab-"]')) {
      const link = document.createElement('a');
      for (const attribute of button.attributes) {
        if (!['onclick','role','aria-selected','type','tabindex'].includes(attribute.name)) link.setAttribute(attribute.name,attribute.value);
      }
      link.href = pathFor(button.id.slice(4)); link.append(...button.childNodes); button.replaceWith(link);
    }
    const studio = document.getElementById('resumeStudioLink');
    document.getElementById('tab-search').after(studio);
    studio.href = '/resume-studio/visual?design=orbit';
    const studioLabel = studio.querySelector('span');
    studioLabel.dataset.orbitAr = 'بناء السيرة الذاتية'; studioLabel.dataset.orbitEn = 'Resume builder';

    document.getElementById('workspaceTitle').tabIndex = -1;
    document.getElementById('orbitPrimaryAction').addEventListener('click', event => {
      if (activePage !== 'search' || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      document.getElementById('searchBasics').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',block:'start'});
      document.getElementById('rolesDropdownTrigger').focus({preventScroll:true});
    });

    // Reuse the aurora and Arabic particle renderer from the original Orbit study.
    const card = document.getElementById('hero');
    card.querySelector('.orbit-scene-footer').prepend(document.querySelector('.horizon-compass'));
    const scene = document.createElement('script'); scene.src = '/static/orbit/scene.js?v=7'; document.head.append(scene);

    // Keep recommendation and motion actions outside the letter scene.
    const utilities = document.getElementById('orbitUtilityBar');
    for (const element of document.querySelectorAll('.recommendation-collection-tools')) utilities.append(element);
    utilities.append(window.AfaqDesign.makeMotionToggle());

    const mobileHeading = document.createElement('div'); mobileHeading.className = 'orbit-mobile-navigation-heading';
    mobileHeading.innerHTML = '<span data-afaq-ar="مساحتك المهنية" data-afaq-en="Your workspace"></span><button type="button" class="orbit-nav-toggle" aria-expanded="false" aria-controls="mainTabs" data-afaq-ar="كل الصفحات +" data-afaq-en="All pages +"></button>';
    navigation.before(mobileHeading);
    const toggle = mobileHeading.querySelector('button');
    toggle.addEventListener('click', () => {
      const expanded = document.getElementById('sectionNav').classList.toggle('orbit-nav-expanded');
      toggle.setAttribute('aria-expanded',String(expanded));
      toggle.dataset.afaqAr = expanded ? 'إغلاق القائمة −' : 'كل الصفحات +';
      toggle.dataset.afaqEn = expanded ? 'Collapse menu −' : 'All pages +';
      window.AfaqDesign.labels();
    });

    new MutationObserver(labels).observe(document.getElementById('workspaceTitle'),{childList:true,subtree:true,characterData:true});
    new MutationObserver(labels).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
    sync(activePage,false); labels();
  });
  window.addEventListener('popstate', () => {
    if (!ready) return;
    window.switchTab(pageFromURL(),false); window.persistSearchState(); window.scrollTo(0,0);
    document.getElementById('workspaceTitle')?.focus({preventScroll:true});
  });
})();

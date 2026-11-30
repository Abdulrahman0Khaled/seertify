(() => {
  const root = document.querySelector('.v2-root');
  const collapse = document.querySelector('.v2-collapse');
  const drawer = document.querySelector('.v2-drawer-toggle');
  const setCollapsed = value => { root.classList.toggle('v2-collapsed', value); collapse.setAttribute('aria-expanded', String(!value)); collapse.setAttribute('aria-label', value ? 'توسيع القائمة' : 'طي القائمة'); };
  try { setCollapsed(localStorage.getItem('seertify-v2-collapsed') === 'true'); } catch (_) { setCollapsed(false); }
  collapse.addEventListener('click', () => { const value = !root.classList.contains('v2-collapsed'); setCollapsed(value); try { localStorage.setItem('seertify-v2-collapsed', String(value)); } catch (_) {} });
  drawer.addEventListener('click', () => { const open = root.classList.toggle('v2-drawer-open'); drawer.setAttribute('aria-expanded', String(open)); });
  const commands = [
    ['الرئيسية Home', '/app/home', 'home dashboard'], ['الوظائف الموصى بها Recommended jobs', '/app/jobs?tab=recommended', 'jobs وظائف'],
    ['كل الوظائف All jobs', '/app/jobs?tab=all', 'search بحث'], ['الوظائف المحفوظة Saved jobs', '/app/jobs?tab=saved', 'bookmarks'],
    ['السير الذاتية Resumes', '/app/resumes', 'cv سيرة سيره ats'], ['طلباتي Applications', '/app/applications', 'tracker طلبات'],
    ['المسار المهني Career', '/app/career', 'career'], ['المهارات Skills', '/app/career?sub=skills', 'skills'],
    ['خطة الطريق Roadmap', '/app/career?sub=roadmap', 'roadmap'], ['المسارات Paths', '/app/career?sub=paths', 'paths'],
    ['السوق Market', '/app/career?sub=market', 'market'], ['الرواتب Salary', '/app/career?sub=salary', 'راتب salary salaries'],
    ['الملف الشخصي Profile', '/app/profile', 'profile'], ['الإعدادات Settings', '/app/settings', 'settings']
  ];
  const dialog = document.querySelector('#v2-palette'), input = document.querySelector('#v2-command-search'), list = document.querySelector('#v2-command-results'), empty = document.querySelector('#v2-no-results');
  let selected = 0, previous;
  const render = () => {
    const query = input.value.trim().toLocaleLowerCase();
    const matches = commands.filter(c => `${c[0]} ${c[2]}`.toLocaleLowerCase().includes(query));
    selected = Math.min(selected, Math.max(0, matches.length - 1)); list.replaceChildren();
    matches.forEach((c, i) => { const li = document.createElement('li'), a = document.createElement('a'); a.href = c[1]; a.textContent = c[0]; a.id = `v2-command-${i}`; a.setAttribute('role', 'option'); a.setAttribute('aria-selected', String(i === selected)); li.append(a); list.append(li); });
    empty.hidden = matches.length > 0;
    if (matches.length) input.setAttribute('aria-activedescendant', `v2-command-${selected}`); else input.removeAttribute('aria-activedescendant');
  };
  const open = () => { if (dialog.open) return; previous = document.activeElement; input.value = ''; selected = 0; render(); dialog.showModal(); input.focus(); };
  document.querySelectorAll('[data-v2-palette]').forEach(button => button.addEventListener('click', open));
  document.querySelector('[data-v2-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => previous?.focus());
  input.addEventListener('input', () => { selected = 0; render(); });
  input.addEventListener('keydown', event => { const count = list.children.length; if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); if (count) { selected = (selected + (event.key === 'ArrowDown' ? 1 : -1) + count) % count; render(); list.children[selected].scrollIntoView({block: 'nearest'}); } } else if (event.key === 'Enter' && count) { event.preventDefault(); list.children[selected].querySelector('a').click(); } });
  document.addEventListener('keydown', event => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); open(); } });
  document.querySelector('[data-v2-logout]')?.addEventListener('click', async () => { const r = await fetch('/api/auth/logout', {method:'POST'}); if (r.ok) location.href = '/'; });
  const jobsNode = document.querySelector('#v2-jobs');
  if (jobsNode) {
    const el = (tag, text, cls) => { const node = document.createElement(tag); node.textContent = text; if (cls) node.className = cls; return node; };
    const loadJobs = async () => {
      jobsNode.replaceChildren(el('p', 'جارٍ تحميل الفرص...', 'v2-skeleton'));
      try {
        const response = await fetch('/api/search', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({limit:6, use_ai:false})});
        if (!response.ok) throw new Error('search failed');
        const data = await response.json(); const jobs = (data.results || []).slice(0, 6); jobsNode.replaceChildren();
        if (!jobs.length) { jobsNode.append(el('p', 'لا توجد فرص مقترحة حالياً.'), Object.assign(el('a', 'ابحث عن فرص ←'), {href:'/app/jobs'})); return; }
        const grid = el('div', '', 'v2-job-grid'); jobsNode.append(grid);
        jobs.forEach(job => { const card = el('article', '', 'v2-job'); card.append(el('h3', job.title || 'وظيفة'), el('p', job.company || 'شركة غير محددة'), el('p', [...new Map(String(job.location || '').split(',').map(x => x.trim()).filter(Boolean).map(x => [x.toLocaleLowerCase(), x])).values()].join(', ') || 'الموقع غير محدد'));
          const actions = el('div', '', 'v2-job-actions'), save = el('button', job.bookmarked ? 'محفوظة' : 'حفظ'); save.type='button'; save.setAttribute('aria-label', 'حفظ ' + (job.title || 'الوظيفة')); save.title='حفظ الوظيفة'; save.setAttribute('aria-pressed', String(!!job.bookmarked));
          save.addEventListener('click', async () => { try { const saved = save.getAttribute('aria-pressed') === 'true'; const response = await fetch(saved ? '/api/bookmarks/' + encodeURIComponent(job.bookmark_id) : '/api/bookmarks', {method:saved ? 'DELETE':'POST', headers:{'Content-Type':'application/json'}, ...(saved ? {} : {body:JSON.stringify(job)})}); if (!response.ok) throw new Error(); const result = await response.json(); if (!saved) job.bookmark_id = result.bookmark.id; save.setAttribute('aria-pressed', String(!saved)); save.textContent = saved ? 'حفظ' : 'محفوظة'; const kpi=document.querySelector('[data-kpi="saved"]'); kpi.textContent=Number(kpi.textContent)+(saved ? -1 : 1); } catch (_) { save.textContent='تعذر الحفظ، أعد المحاولة'; } });
          const tailor = el('a', 'خصص سيرتي'); tailor.href='/app/resumes'; actions.append(save, tailor); card.append(actions); grid.append(card); });
      } catch (_) { jobsNode.replaceChildren(el('p', 'تعذر تحميل الفرص.')); const retry=el('button', 'إعادة المحاولة'); retry.type='button'; retry.addEventListener('click', loadJobs); jobsNode.append(retry); }
    }; loadJobs();
  }
})();

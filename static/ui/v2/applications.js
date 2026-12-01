(() => {
  const states = {drafted:'مسودة', submitted:'مُقدَّم', interview:'مقابلة', offer:'عرض', rejected:'مرفوض'};
  const normalize = s => ({applied:'submitted',active:'submitted',hired:'offer',no_response:'rejected','no response':'rejected',withdrawn:'rejected',offer_declined:'rejected','offer declined':'rejected'}[s] || s);
  const esc = s => String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const content = document.querySelector('#app-content'), status = document.querySelector('#app-status'), dialog = document.querySelector('#app-dialog'), form = document.querySelector('#app-form');
  const detailMatch = location.pathname.match(/\/app\/applications\/(\d+)\/?$/), detailId = detailMatch ? Number(detailMatch[1]) : null;
  let rows = [], revision = '', editing = null, view = localStorage.getItem('v2-applications-view') === 'table' ? 'table' : 'kanban';
  const filter = document.querySelector('#app-filter');
  Object.entries(states).forEach(([v,l]) => filter.add(new Option(l,v)));
  const safeLink = url => { try { const u = new URL(url); return ['http:', 'https:'].includes(u.protocol) ? u.href : ''; } catch (_) { return ''; } };
  const options = row => Object.entries(states).map(([v,l]) => `<option value="${v}" ${normalize(row.status) === v ? 'selected' : ''}>${l}</option>`).join('');
  const controls = row => `<label>الحالة <select data-status="${row._id}" aria-label="حالة ${esc(row.role)}">${states[normalize(row.status)] ? '' : `<option selected value="${esc(row.status)}">${esc(row.status || 'غير محددة')}</option>`}${options(row)}</select></label>`;
  async function load() {
    const response = await fetch('/api/tracker', {cache:'no-store'}); if (!response.ok) throw Error('تعذر تحميل الطلبات.');
    const data = await response.json(); rows = data.applications; revision = data.revision; render();
  }
  function render() {
    document.querySelectorAll('[data-view]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === view)));
    document.querySelector('#app-list-controls').hidden = detailId !== null;
    if (detailId !== null) {
      const row = rows.find(r => r._id === detailId);
      if (!row) { content.innerHTML = '<p>الطلب غير موجود. <a href="/app/applications">العودة للطلبات</a></p>'; return; }
      const url = safeLink(row.source);
      content.innerHTML = `<a href="/app/applications">← كل الطلبات</a><article class="v2-card app-detail"><h2>${esc(row.role)}</h2><p>${esc(row.company)}</p><p>المصدر: ${esc(row.channel) || '—'}</p><p>تاريخ التقديم: ${esc(row.submitted_at || row.date) || '—'}</p><p>رابط الوظيفة: ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(row.source)}</a>` : '—'}</p><h3>ملاحظات</h3><p class="app-notes">${esc(row.notes) || 'لا توجد ملاحظات'}</p><h3>تاريخ تغييرات الحالة</h3><p>لا يحتفظ سجل الطلبات الحالي بتاريخ تغييرات الحالة.</p>${controls(row)}<div class="app-actions"><button data-edit="${row._id}">تعديل</button><button data-delete="${row._id}">حذف</button>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">فتح الوظيفة</a>` : ''}</div></article>`; return;
    }
    if (!rows.length) { content.innerHTML = '<section class="v2-card"><h2>لم تضف أي طلب بعد</h2><p>تابع طلباتك من مكان واحد، أو استكشف الوظائف المتاحة.</p><button class="v2-button" data-first>أضف أول طلب</button> <a href="/app/jobs">استكشف الوظائف</a></section>'; return; }
    const q = document.querySelector('#app-search').value.trim().toLocaleLowerCase(), state = filter.value, direction = document.querySelector('#app-sort').value === 'asc' ? 1 : -1;
    const shown = rows.filter(r => (!state || normalize(r.status) === state) && [r.company,r.role,r.notes,r.channel].some(x => (x || '').toLocaleLowerCase().includes(q))).sort((a,b) => direction * (a.submitted_at || a.date || '').localeCompare(b.submitted_at || b.date || ''));
    if (!shown.length) { content.innerHTML = '<p>لا توجد طلبات تطابق الفلاتر.</p>'; return; }
    const actions = r => `<a href="/app/applications/${r._id}">التفاصيل</a> <button data-edit="${r._id}">تعديل</button> <button data-delete="${r._id}">حذف</button>`;
    if (view === 'table') content.innerHTML = `<div class="app-table-wrap"><table><thead><tr><th>الشركة</th><th>المسمى</th><th>التاريخ</th><th>الحالة</th><th>إجراءات</th></tr></thead><tbody>${shown.map(r => `<tr><td>${esc(r.company)}</td><td>${esc(r.role)}</td><td>${esc(r.submitted_at || r.date)}</td><td>${controls(r)}</td><td>${actions(r)}</td></tr>`).join('')}</tbody></table></div>`;
    else { const groups = [...Object.keys(states), ...new Set(shown.map(r => normalize(r.status)).filter(s => !states[s]))]; content.innerHTML = `<div class="app-board">${groups.map(s => `<section class="app-column"><h2>${esc(states[s] || s || 'غير محددة')}</h2>${shown.filter(r => normalize(r.status) === s).map(r => `<article class="v2-card app-card"><h3>${esc(r.role)}</h3><p>${esc(r.company)}</p><p>${esc(r.submitted_at || r.date)}</p>${controls(r)}<div class="app-actions">${actions(r)}</div></article>`).join('')}</section>`).join('')}</div>`; }
  }
  function edit(row) { editing = row || null; form.reset(); document.querySelector('#app-form-title').textContent = row ? 'تعديل الطلب' : 'إضافة طلب'; if (row) for (const field of ['company','role','source','channel','date','notes']) form.elements[field].value = row[field] || ''; dialog.showModal(); }
  async function mutate(method, id, data) {
    const res = await fetch('/api/tracker' + (id === null ? '' : '/' + id), {method, headers:{'Content-Type':'application/json', ...(id === null ? {} : {'If-Match':revision})}, ...(data ? {body:JSON.stringify(data)} : {})});
    const body = await res.json(); if (!res.ok) throw Error(body.error || 'تعذر حفظ الطلب.'); return body;
  }
  document.querySelector('#app-add').onclick = () => edit(null); document.querySelector('#app-cancel').onclick = () => dialog.close();
  document.querySelectorAll('[data-view]').forEach(b => b.onclick = () => { view = b.dataset.view; localStorage.setItem('v2-applications-view', view); render(); });
  ['#app-search','#app-filter','#app-sort'].forEach(s => document.querySelector(s).addEventListener('input', render));
  form.onsubmit = async e => { e.preventDefault(); const data = Object.fromEntries(new FormData(form)); if (editing) Object.keys(data).forEach(k => { if (data[k] === (editing[k] || '')) delete data[k]; }); try { await mutate(editing ? 'PUT' : 'POST', editing ? editing._id : null, data); dialog.close(); await load(); status.textContent = 'تم حفظ الطلب.'; } catch(err) { status.textContent = err.message; } };
  content.addEventListener('click', async e => { const b = e.target.closest('button'); if (!b) return; if (b.hasAttribute('data-first')) return edit(null); const id = Number(b.dataset.edit ?? b.dataset.delete); const row = rows.find(r => r._id === id); if (!row) return; if (b.hasAttribute('data-edit')) return edit(row); if (b.hasAttribute('data-delete') && confirm('هل تريد حذف هذا الطلب؟')) { try { await mutate('DELETE', id); if (detailId !== null) location.href = '/app/applications'; else { await load(); status.textContent = 'تم حذف الطلب.'; } } catch(err) { status.textContent = err.message; await load().catch(() => {}); } } });
  content.addEventListener('change', async e => { if (!e.target.matches('[data-status]')) return; const row = rows.find(r => r._id === Number(e.target.dataset.status)); if (!row) return; const old = row.status; row.status = e.target.value; render(); try { await mutate('PUT', row._id, {status:row.status}); await load(); status.textContent = 'تم تغيير الحالة.'; } catch(err) { row.status = old; render(); status.textContent = err.message; } });
  load().catch(e => { content.textContent = e.message; });
})();

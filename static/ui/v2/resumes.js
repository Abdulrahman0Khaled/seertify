(() => {
  const $ = id => document.getElementById(id), status = $('resume-status');
  const say = message => { status.textContent = message; };
  async function api(url, options = {}) {
    const response = await fetch(url, options), data = await response.json();
    if (!response.ok || data.ok === false) throw new Error(data.error || data.message || 'تعذر إكمال العملية.');
    return data;
  }
  const json = (method, data) => ({method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
  async function run(button, fn) { button.disabled = true; say('جارٍ التحميل...'); try { await fn(); } catch (error) { say('خطأ: ' + error.message); } finally { button.disabled = false; } }
  const jobId = new URL(location.href).searchParams.get('job_id');
  if (jobId) api('/app/jobs/' + encodeURIComponent(jobId) + '?format=json').then(({job}) => { $('resume-job').textContent = `الوظيفة المحددة: ${job.title} · ${job.company}`; }).catch(error => say('خطأ: ' + error.message));
  $('resume-create').onclick = e => run(e.currentTarget, async () => {
    const result = await api('/api/cv/drafts', json('POST', {source:'profile', ...(jobId ? {job_id:jobId} : {})}));
    if (!result.draft) throw new Error(result.error || 'تعذر إنشاء المسودة من بيانات الملف.');
    sessionStorage.setItem('resume-toast', 'تم إنشاء المسودة.'); location.reload();
  });
  $('resume-file').onchange = e => { const file = e.target.files[0]; if (!file) return; run(e.target, async () => {
    $('resume-preview').hidden = true; const form = new FormData(); form.append('file', file);
    const result = await api('/api/v2/resumes/preview', {method:'POST', body:form});
    $('resume-name').value = file.name.replace(/\.(pdf|docx)$/i, ''); $('resume-text').value = result.extraction.text || '';
    $('resume-preview').hidden = false; say('راجع النص قبل الحفظ.');
  }); };
  $('resume-save').onclick = e => run(e.currentTarget, async () => {
    const name = $('resume-name').value.trim(), text = $('resume-text').value.trim();
    if (!name) throw new Error('أدخل اسم السيرة.'); if (!text) throw new Error('النص المستخرج فارغ.');
    await api('/api/cv/drafts', json('POST', {source:'uploaded', name, text}));
    sessionStorage.setItem('resume-toast', 'تم حفظ المسودة.'); location.reload();
  });
  $('resume-list').onclick = e => { const button = e.target.closest('button[data-action]'); if (!button) return; const card = button.closest('[data-draft]'), url = '/api/cv/drafts/' + encodeURIComponent(card.dataset.draft);
    if (button.dataset.action === 'delete' && !confirm('هل تريد حذف هذه المسودة؟')) return;
    run(button, async () => {
      if (button.dataset.action === 'rename') { const name = prompt('اسم السيرة', card.querySelector('[data-name]').textContent); if (name === null) { say(''); return; } if (!name.trim()) throw new Error('أدخل اسم السيرة.'); const result = await api(url, json('PATCH', {name:name.trim()})); card.querySelector('[data-name]').textContent = result.draft.name; card.querySelector('[data-date]').textContent = result.draft.updated_at; say('تم تغيير الاسم.'); }
      if (button.dataset.action === 'delete') { await api(url, {method:'DELETE'}); card.remove(); if (!$('resume-list').querySelector('[data-draft]')) location.reload(); else say('تم حذف المسودة.'); }
      if (button.dataset.action === 'ats') { const result = await api(url + '/ats', {method:'POST'}); const box = card.querySelector('[data-result]'); box.replaceChildren(); const heading = document.createElement('p'); heading.textContent = `تقييم جودة النص: ${result.score}/100. هذا التقييم المحلي لا يتنبأ بقبول أنظمة ATS.`; box.append(heading); const list = document.createElement('ul'); result.issues.forEach(issue => { const li = document.createElement('li'); li.textContent = issue.issue + ' ' + issue.suggestion; list.append(li); }); box.append(list); say('اكتمل التقييم.'); }
    });
  };
  const toast = sessionStorage.getItem('resume-toast'); if (toast) { say(toast); sessionStorage.removeItem('resume-toast'); }
})();

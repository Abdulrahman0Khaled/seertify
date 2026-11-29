/* Owner-only operational inbox. All diagnostic content uses textContent. */
window.OwnerMonitoring = (() => {
  let timer = null, generation = 0, cursor = null, trace = '', active = false;
  let refreshVersion = 0, eventsVersion = 0;
  const el = id => document.getElementById(id);
  const stateLabels = {open: 'مفتوحة', acknowledged: 'قيد المتابعة', resolved: 'تمت المعالجة'};
  function node(tag, text, classes = '') {
    const element = document.createElement(tag);
    element.textContent = text;
    element.className = classes;
    return element;
  }
  function reset() {
    clearInterval(timer); timer = null; active = false; generation += 1;
    cursor = null; trace = '';
    el('ownerMonitoringPanel')?.classList.add('hidden');
    el('ownerMonitoringBadge')?.remove();
    if (el('ownerMonitoringTrace')) el('ownerMonitoringTrace').value = '';
    if (el('ownerMonitoringState')) el('ownerMonitoringState').value = '';
    el('ownerMonitoringMoreEvents')?.classList.add('hidden');
    el('ownerMonitoringRetry')?.classList.add('hidden');
    for (const id of ['ownerMonitoringIncidents', 'ownerMonitoringEvents', 'ownerMonitoringSummary', 'ownerMonitoringDelivery', 'ownerMonitoringHealth']) {
      el(id)?.replaceChildren();
    }
  }
  async function refresh() {
    if (!active || !currentUser?.is_owner) { reset(); return; }
    const sequence = generation;
    const version = ++refreshVersion;
    try {
      const state = el('ownerMonitoringState').value;
      const response = await apiFetch('/api/admin/observability/incidents?state=' + encodeURIComponent(state));
      const data = await response.json();
      if (sequence !== generation || version !== refreshVersion) return;
      const count = data.counts.open || 0;
      el('ownerMonitoringSummary').textContent = `${count} مشكلة مفتوحة · ${data.counts.acknowledged || 0} قيد المتابعة · ${data.counts.resolved || 0} تمت معالجتها`;
      let badge = el('ownerMonitoringBadge');
      if (!badge) {
        badge = node('span', '', 'rounded-full bg-red-100 text-red-800 px-2 text-xs');
        badge.id = 'ownerMonitoringBadge'; badge.setAttribute('aria-live', 'polite');
        el('tab-admin')?.append(badge);
      }
      badge.textContent = count ? `${count} مشكلة` : '';
      badge.classList.toggle('hidden', !count);
      const deliveryLabel = data.external_alert_channel === 'telegram' ? 'تنبيهات تيليجرام' : 'التنبيهات الخارجية';
      el('ownerMonitoringDelivery').textContent = (data.external_alerts_configured
        ? `${deliveryLabel}: ${data.delivery.sent || 0} أُرسلت · ${data.delivery.pending || 0} بانتظار الإرسال · ${data.delivery.failed || 0} تعذّر إرسالها.`
        : 'تنبيهات المالك محفوظة هنا. التنبيهات الخارجية تنتظر إعداد قناة الإرسال.') + ` مدة الاحتفاظ: ${data.retention_days} يوماً.`;
      el('ownerMonitoringRetry')?.classList.toggle('hidden', !data.external_alerts_configured || !data.delivery.failed);
      loadHealth(sequence);
      const list = el('ownerMonitoringIncidents'); list.replaceChildren();
      if (!data.incidents.length) list.append(node('p', 'لا توجد مشكلات ضمن هذا العرض.', 'text-sm text-slate-500'));
      for (const issue of data.incidents) {
        const card = node('article', '', 'rounded-xl border border-slate-200 dark:border-slate-700 p-4');
        card.append(node('p', `${issue.source} · ${issue.code}${issue.status ? ' · ' + issue.status : ''}`, 'font-bold text-sm'));
        card.append(node('p', `${stateLabels[issue.state]} · تكررت ${issue.occurrences} مرة · ${new Date(issue.last_seen * 1000).toLocaleString()}`, 'text-xs text-slate-500 mt-1'));
        card.append(node('p', issue.action, 'text-sm mt-2'));
        card.append(node('p', `الطلب: ${issue.request_id}`, 'text-xs mt-2 break-all'));
        const actions = node('div', '', 'flex flex-wrap gap-2 mt-3');
        const inspect = node('button', 'تتبع الطلب', 'border rounded-lg px-3 py-1 text-xs');
        inspect.type = 'button';
        inspect.addEventListener('click', () => {
          el('ownerMonitoringTrace').value = issue.request_id;
          el('ownerMonitoringEvents').closest('details').open = true;
          loadEvents(false);
        });
        actions.append(inspect);
        for (const state of ['acknowledged', 'resolved', 'open'].filter(value => value !== issue.state)) {
          const button = node('button', stateLabels[state], 'border rounded-lg px-3 py-1 text-xs');
          button.type = 'button';
          button.addEventListener('click', async () => {
            button.disabled = true;
            try {
              await apiFetch('/api/admin/observability/incidents/' + encodeURIComponent(issue.id), {
                method: 'PATCH', headers: getAuthHeaders(), body: JSON.stringify({state})});
              await refresh();
            } catch (error) { el('ownerMonitoringSummary').textContent = error.message; }
            finally { button.disabled = false; }
          });
          actions.append(button);
        }
        card.append(actions); list.append(card);
      }
    } catch (error) {
      if (sequence === generation && version === refreshVersion) el('ownerMonitoringSummary').textContent = error.message;
    }
  }
  async function loadHealth(sequence) {
    try {
      const data = await (await apiFetch('/api/admin/observability/health')).json();
      if (sequence !== generation) return;
      const box = el('ownerMonitoringHealth');
      if (!box) return;
      box.replaceChildren();
      const snapshot = data.snapshot || {}, checks = snapshot.checks || {};
      const failed = Object.entries(checks).filter(([, value]) => value.healthy === false);
      box.append(node('p', data.stale !== false ? 'بانتظار قراءة حديثة من مراقب صحة النظام.' :
        `${Object.keys(checks).length} فحصاً دورياً · ${failed.length} مكوّنات تحتاج متابعة`, 'font-bold text-sm'));
      if (snapshot.updated) box.append(node('p', 'آخر فحص: ' + new Date(snapshot.updated * 1000).toLocaleString(), 'text-xs text-slate-500 mt-1'));
      const resources = snapshot.resources;
      if (resources) box.append(node('p', `التخزين: ${resources.disk_percent}% · الذاكرة: ${resources.memory_percent}%`, 'text-xs mt-2'));
      for (const [key, value] of failed) box.append(node('p', `${key}: ${value.impact}`, 'text-xs text-red-700 mt-2'));
    } catch (_) { /* The owner inbox remains usable if the health snapshot is unavailable. */ }
  }
  async function loadEvents(more) {
    if (!active || !currentUser?.is_owner) { reset(); return; }
    const sequence = generation;
    const version = ++eventsVersion;
    if (!more) { cursor = null; trace = el('ownerMonitoringTrace').value.trim(); }
    const params = new URLSearchParams({request_id: trace});
    if (more && cursor) params.set('before', cursor);
    try {
      const data = await (await apiFetch('/api/admin/observability/events?' + params)).json();
      if (sequence !== generation || version !== eventsVersion) return;
      const content = data.events.map(row => JSON.stringify(row, null, 2)).join('\n\n');
      el('ownerMonitoringEvents').textContent = (more ? el('ownerMonitoringEvents').textContent + '\n\n' : '') + (content || 'لا توجد سجلات إضافية.');
      cursor = data.next_before;
      el('ownerMonitoringMoreEvents').classList.toggle('hidden', !cursor || data.events.length < 100);
    } catch (error) {
      if (sequence === generation && version === eventsVersion) el('ownerMonitoringEvents').textContent = error.message;
    }
  }
  function start(user) {
    reset();
    if (!user?.is_owner) return;
    active = true; el('ownerMonitoringPanel').classList.remove('hidden');
    el('ownerMonitoringRefresh').onclick = refresh;
    el('ownerMonitoringRetry').onclick = async () => {
      const button = el('ownerMonitoringRetry');
      button.disabled = true;
      try {
        await apiFetch('/api/admin/observability/delivery/retry', {method: 'POST', headers: getAuthHeaders()});
        await refresh();
      } catch (error) { el('ownerMonitoringDelivery').textContent = error.message; }
      finally { button.disabled = false; }
    };
    el('ownerMonitoringState').onchange = refresh;
    el('ownerMonitoringLoadEvents').onclick = () => loadEvents(false);
    el('ownerMonitoringMoreEvents').onclick = () => loadEvents(true);
    refresh();
    timer = setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  }
  return {start, reset};
})();

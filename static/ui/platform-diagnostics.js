/* Operational signals only: never send page contents, form values or stacks. */
window.PlatformDiagnostics = (() => {
  const transport = window.fetch.bind(window), sent = new Map();
  let total = 0;
  function report(code, detail = {}) {
    try { if (!currentUser?.id) return; } catch (_) { return; }
    const now = Date.now();
    if (total >= 20 || now - (sent.get(code) || 0) < 60000) return;
    sent.set(code, now); total += 1;
    transport('/api/client-error', {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, keepalive: true,
      body: JSON.stringify({code, type: String(detail.type || '').slice(0, 60),
        asset: String(detail.asset || '').slice(0, 200), line: detail.line || ''})}).catch(() => {});
  }
  window.addEventListener('error', event => {
    let asset = '';
    try { asset = new URL(event.filename || event.target?.src || '', location.href).pathname; } catch (_) {}
    report('CLIENT_SCRIPT_ERROR', {type: event.error?.name || 'ResourceError', asset, line: event.lineno});
  }, true);
  window.addEventListener('unhandledrejection', event => {
    report('CLIENT_PROMISE_ERROR', {type: event.reason?.name || 'PromiseError'});
  });
  return {report};
})();

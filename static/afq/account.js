/* سيرتيفاي — بطاقة حذف الحساب مع مهلة استعادة ٣٠ يوماً. */
(() => {
  'use strict';

  const API = '/api/account/deletion';
  const CARD_ID = 'sftDangerZone';

  function el(html) {
    const box = document.createElement('div');
    box.innerHTML = html.trim();
    return box.firstElementChild;
  }

  function render(status) {
    const old = document.getElementById(CARD_ID);
    if (old) old.remove();

    const pending = status && status.pending;
    const card = el(`
      <div id="${CARD_ID}" style="margin-top:26px;border:2px solid #13100E;border-radius:16px;background:#fff;padding:20px;box-shadow:5px 5px 0 #13100E">
        <h3 style="margin:0 0 6px;font-size:16px;font-weight:800;color:#13100E">حسابي</h3>
        <p style="margin:0 0 12px;font-size:13px;color:#4A4238">يمكنك تغيير مرحلتك (طالب/خريج/خبير) وهدفك ونمط العمل في أي وقت.</p>
        <button id="sftGoalBtn" type="button"
          style="margin-bottom:16px;border:2px solid #13100E;border-radius:10px;padding:9px 18px;font-weight:800;font-size:13px;cursor:pointer;font-family:inherit;background:#fff;color:#13100E;box-shadow:3px 3px 0 #13100E">تعديل هدفي ومرحلتي</button>
        <h3 style="margin:0 0 6px;font-size:16px;font-weight:800;color:#13100E">حذف الحساب</h3>
        <p id="sftDelText" style="margin:0 0 14px;font-size:13px;line-height:1.9;color:#4A4238"></p>
        <div style="display:flex;gap:10px;flex-wrap:wrap">
          <button id="sftDelAction" type="button"
            style="border:2px solid #13100E;border-radius:10px;padding:9px 18px;font-weight:800;font-size:13px;cursor:pointer;font-family:inherit"></button>
        </div>
      </div>`);

    const text = card.querySelector('#sftDelText');
    const action = card.querySelector('#sftDelAction');

    card.querySelector('#sftGoalBtn').addEventListener('click', () => {
      if (typeof window.__sftReopenOnboarding === 'function') window.__sftReopenOnboarding();
    });

    if (pending) {
      text.textContent = `طُلب حذف حسابك. البيانات محفوظة ويمكن استعادتها حتى ${new Date(status.purge_at * 1000).toLocaleDateString('ar-SA')} (${status.days_left} يوماً). بعد ذلك يُحذف الحساب نهائياً.`;
      action.textContent = 'استعادة الحساب';
      action.style.background = '#C9FF4E';
      action.style.color = '#13100E';
      action.addEventListener('click', async () => {
        action.disabled = true;
        const res = await fetch(API, { method: 'DELETE' });
        if (res.ok) render({ pending: false });
        else action.disabled = false;
      });
    } else {
      text.textContent = 'يمكنك حذف حسابك في أي وقت. يبقى الحساب معطّلاً ٣٠ يوماً يمكنك الاستعادة خلالها، ثم تُحذف بياناتك نهائياً.';
      action.textContent = 'حذف حسابي';
      action.style.background = '#FF5A4E';
      action.style.color = '#fff';
      action.addEventListener('click', async () => {
        if (!window.confirm('سيُعطَّل حسابك ويبقى قابلاً للاستعادة ٣٠ يوماً، ثم يُحذف نهائياً. متابعة؟')) return;
        action.disabled = true;
        const res = await fetch(API, { method: 'POST' });
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          window.alert(data.error || 'تعذّر تنفيذ الطلب');
          action.disabled = false;
          return;
        }
        const data = await res.json();
        render(data);
        window.setTimeout(() => { window.location.href = '/'; }, 2500);
      });
    }
    return card;
  }

  async function mount() {
    const profile = document.getElementById('content-profile');
    if (!profile || document.getElementById(CARD_ID)) return;
    let status = { pending: false };
    try {
      const res = await fetch(API);
      if (res.ok) status = await res.json();
    } catch (e) { /* تجاهل */ }
    profile.appendChild(render(status));
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();

  // أعد التركيب عند تبديل التبويبات (الصفحة تُبنى مرة واحدة).
  document.addEventListener('click', (event) => {
    const tab = event.target.closest('[onclick*="switchTab"]');
    if (tab) setTimeout(mount, 600);
  }, true);
})();

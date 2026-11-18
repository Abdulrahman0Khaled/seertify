/* Seertify auth gateway — behaviour layer.
   Enhances the existing handleLogin/handleSignup handlers; never replaces them. */
(function () {
  "use strict";

  var TYPOS = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gmail.co": "gmail.com",
    "gmaill.com": "gmail.com", "gnail.com": "gmail.com", "hotmial.com": "hotmail.com",
    "hotmai.com": "hotmail.com", "outlok.com": "outlook.com", "outlook.co": "outlook.com",
    "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "iclould.com": "icloud.com",
    "protonmai.com": "protonmail.com"
  };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function fieldOf(input) { return input && input.closest(".sft-field"); }

  function setState(input, state, hint) {
    var field = fieldOf(input);
    if (!field) return;
    field.dataset.state = state || "";
    var hintEl = $(".sft-field__hint", field);
    if (hintEl) hintEl.textContent = hint || "";
  }

  function validateEmail(input) {
    var v = (input.value || "").trim();
    if (!v) { setState(input, "", ""); return true; }
    if (!/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i.test(v)) {
      setState(input, "error", "أدخل بريداً صحيحاً مثل name@example.com");
      return false;
    }
    var domain = v.split("@")[1].toLowerCase();
    if (TYPOS[domain]) {
      setState(input, "error", "هل تقصد @" + TYPOS[domain] + "؟");
      input.dataset.suggestion = v.split("@")[0] + "@" + TYPOS[domain];
      return false;
    }
    setState(input, "ok", "");
    return true;
  }

  function scorePassword(pw) {
    var s = 0;
    if (pw.length >= 8) s++;
    if (pw.length >= 12) s++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
    if (/[0-9]/.test(pw)) s++;
    if (/[^A-Za-z0-9]/.test(pw)) s++;
    return Math.min(4, Math.max(0, s - 1));
  }

  function enhancePassword(input) {
    var field = fieldOf(input);
    if (!field || $(".sft-strength", field)) return;
    var bar = document.createElement("div");
    bar.className = "sft-strength";
    bar.dataset.score = "0";
    bar.setAttribute("aria-hidden", "true");
    for (var i = 0; i < 4; i++) bar.appendChild(document.createElement("i"));
    field.appendChild(bar);
    input.addEventListener("input", function () {
      bar.dataset.score = String(scorePassword(input.value));
    });
  }

  function addToggle(input) {
    var box = input.parentElement;
    if (!box || $(".sft-field__toggle", box)) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sft-field__toggle";
    btn.setAttribute("aria-label", "إظهار كلمة المرور");
    btn.innerHTML = '<i class="fa-regular fa-eye"></i>';
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.innerHTML = '<i class="fa-regular ' + (show ? "fa-eye-slash" : "fa-eye") + '"></i>';
      btn.setAttribute("aria-label", show ? "إخفاء كلمة المرور" : "إظهار كلمة المرور");
      input.focus();
    });
    box.appendChild(btn);
  }

  function focusFirstEmpty() {
    var form = $(".sft-auth__main form:not(.hidden)");
    if (!form) return;
    var target = $$("input", form).filter(function (i) { return !i.value; })[0];
    if (target) setTimeout(function () { target.focus({ preventScroll: true }); }, 120);
  }

  function wireTabs() {
    var tabs = $$(".sft-auth__tab");
    if (!tabs.length) return;
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        var mode = tab.dataset.mode;
        var signupForm = $("#signupForm");
        var isSignup = signupForm && !signupForm.classList.contains("hidden");
        if ((mode === "signup") !== isSignup) {
          // reuse the app's own toggle so state stays in one place
          if (typeof window.toggleSignup === "function") window.toggleSignup();
        }
      });
    });
  }

  function syncTabs() {
    var signupForm = $("#signupForm");
    var isSignup = signupForm && !signupForm.classList.contains("hidden");
    $$(".sft-auth__tab").forEach(function (t) {
      t.setAttribute("aria-selected", String((t.dataset.mode === "signup") === isSignup));
    });
    var title = $("#loginTitle");
    var sub = $("#sftAuthSub");
    if (title) title.textContent = isSignup ? "أنشئ حسابك" : "تسجيل الدخول";
    if (sub) sub.textContent = isSignup
      ? "ثلاث خطوات قصيرة، وأول وظيفة مناسبة تصلك."
      : "أكمل من حيث توقفت — ملفك في انتظارك.";
    focusFirstEmpty();
  }

  function setLoading(form, on) {
    var btn = $(".sft-submit", form);
    if (!btn) return;
    btn.classList.toggle("is-loading", !!on);
    btn.disabled = !!on;
  }

  function init() {
    var overlay = document.getElementById("loginOverlay");
    if (!overlay || overlay.dataset.sftAuth === "1") return;
    overlay.dataset.sftAuth = "1";

    var email = $("#loginEmail"), pass = $("#loginPassword");
    var sEmail = $("#signupEmail"), sPass = $("#signupPassword");

    [email, sEmail].forEach(function (input) {
      if (!input) return;
      input.addEventListener("blur", function () { validateEmail(input); });
      input.addEventListener("input", function () {
        if (fieldOf(input) && fieldOf(input).dataset.state === "error") validateEmail(input);
      });
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && input.dataset.suggestion && input.value !== input.dataset.suggestion) {
          e.preventDefault();
          input.value = input.dataset.suggestion;
          setState(input, "ok", "تم التصحيح");
        }
      });
    });

    [pass, sPass].forEach(function (input) {
      if (!input) return;
      addToggle(input);
      if (input === sPass) enhancePassword(input);  // strength meter only where it matters
      input.addEventListener("keyup", function (e) {
        var hint = fieldOf(input) && $(".sft-field__hint", fieldOf(input));
        if (!hint) return;
        if (e.getModifierState && e.getModifierState("CapsLock")) hint.textContent = "Caps Lock مفتوح";
        else if (input === sPass) hint.textContent = "٨ أحرف على الأقل، ويفضّل رمز أو رقم.";
        else hint.textContent = "";
      });
    });

    ["loginForm", "signupForm"].forEach(function (id) {
      var form = document.getElementById(id);
      if (!form) return;
      form.addEventListener("submit", function () {
        // keep the app's handler, just show progress and validate locally first
        if (id === "loginForm" && email && !validateEmail(email)) return;
        setLoading(form, true);
        setTimeout(function () { setLoading(form, false); }, 12000);
      });
      form.addEventListener("keydown", function (e) {
        if (e.key !== "Enter") return;
        var inputs = $$("input", form).filter(function (i) { return i.type !== "hidden"; });
        var idx = inputs.indexOf(document.activeElement);
        if (idx > -1 && idx < inputs.length - 1) {
          e.preventDefault();
          inputs[idx + 1].focus();
        }
      });
    });

    wireTabs();

    var signupForm = $("#signupForm");
    if (signupForm) {
      new MutationObserver(syncTabs).observe(signupForm, { attributes: true, attributeFilter: ["class"] });
    }
    new MutationObserver(function () {
      if (!overlay.classList.contains("hidden")) { syncTabs(); }
    }).observe(overlay, { attributes: true, attributeFilter: ["class"] });

    if (!overlay.classList.contains("hidden")) syncTabs();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();

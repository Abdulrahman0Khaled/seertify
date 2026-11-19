/* فلاتر Flixy — تُحقن في صفحة الاستكشاف.
   تعمل على كتالوج TMDB عبر واجهة Seerr: نوع، تصنيف، سنة، تقييم، بلد، وفرز.
   الفلاتر تُجمع معاً، وتُلغى بزر واحد. */
(function () {
  if (window.__flixyFilters) return;
  window.__flixyFilters = true;

  var GENRES = {
    movie: [["حركة",28],["مغامرة",12],["أنيميشن",16],["كوميدي",35],["جريمة",80],["وثائقي",99],["دراما",18],["عائلي",10751],["فانتازيا",14],["تاريخي",36],["رعب",27],["موسيقى",10402],["غموض",9648],["رومانسي",10749],["خيال علمي",878],["إثارة",53],["حرب",10752],["غربي",37]],
    tv: [["أكشن ومغامرة",10759],["أنيميشن",16],["كوميدي",35],["جريمة",80],["وثائقي",99],["دراما",18],["عائلي",10751],["غموض",9648],["واقعي",10764],["خيال علمي وفانتازيا",10765],["حرب وسياسة",10768],["غربي",37]]
  };
  var COUNTRIES = [["سعودي","SA"],["إماراتي","AE"],["مصري","EG"],["أمريكي","US"],["بريطاني","GB"],["هندي","IN"],["كوري","KR"],["ياباني","JP"],["تركي","TR"],["فرنسي","FR"],["إيطالي","IT"],["ألماني","DE"],["صيني","CN"],["روسي","RU"],["إسباني","ES"]];
  var SORTS = [["الأكثر شعبية","popularity.desc"],["الأعلى تقييماً","vote_average.desc"],["الأحدث","primary_release_date.desc"],["الأقدم","primary_release_date.asc"],["أعلى إيرادات","revenue.desc"]];

  var state = { kind: "movie", genres: [], from: "", to: "", rating: "", country: "", sort: "popularity.desc", page: 1 };

  function css() {
    var s = document.createElement("style");
    s.textContent = `
    .fxbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:14px;margin:16px 0;border-radius:16px;
      background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.10)}
    .fxbar label{font-size:12px;opacity:.65;display:block;margin-bottom:6px}
    .fxbar > div{display:flex;flex-direction:column}
    .fxbar select,.fxbar input{background:#141210;color:#F5F0E4;border:1px solid rgba(255,255,255,.18);
      border-radius:10px;padding:7px 10px;font-size:13px;min-width:120px}
    .fxpill{display:inline-flex;gap:6px;flex-wrap:wrap;max-width:100%}
    .fxchip{border:1px solid rgba(255,255,255,.18);border-radius:999px;padding:7px 14px;font-size:13px;
      line-height:1.1;cursor:pointer;opacity:.8;user-select:none;white-space:nowrap}
    .fxpill{gap:8px;margin-top:2px}
    .fxchip[data-on="1"]{background:#C9FF4E;color:#13100E;border-color:#C9FF4E;opacity:1;font-weight:700}
    .fxbtn{border:0;border-radius:10px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer}
    .fxbtn.go{background:#C9FF4E;color:#13100E}
    .fxbtn.clear{background:rgba(255,255,255,.06);color:#F5F0E4;border:1px solid rgba(255,255,255,.3)}
    .fxgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:14px;margin:18px 0}
    .fxcard{position:relative;border-radius:14px;overflow:hidden;background:#1a1714;cursor:pointer}
    .fxcard img{width:100%;height:100%;display:block;aspect-ratio:2/3;object-fit:cover}
    .fxcard .t{position:absolute;inset-inline:0;bottom:0;padding:22px 8px 8px;font-size:12px;
      background:linear-gradient(transparent,rgba(0,0,0,.85));color:#fff}
    .fxmeta{font-size:11px;opacity:.75;margin:10px 0 0}
    `;
    document.head.appendChild(s);
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function buildBar() {
    var bar = el("div", "fxbar");
    bar.id = "fxbar";

    var kind = el("div");
    kind.innerHTML = '<label>النوع</label>';
    var ks = el("select");
    ks.innerHTML = '<option value="movie">أفلام</option><option value="tv">مسلسلات</option>';
    ks.onchange = function () { state.kind = ks.value; renderGenres(); run(); };
    kind.append(ks);

    var gen = el("div");
    gen.id = "fxgenres";
    gen.innerHTML = '<label>التصنيف</label>';
    gen.appendChild(el("div", "fxpill"));
    gen.firstChild.id = "fxpill";

    var years = el("div");
    years.innerHTML = '<label>السنة</label><div style="display:flex;gap:6px">' +
      '<input id="fxfrom" placeholder="من" size="6" inputmode="numeric">' +
      '<input id="fxto" placeholder="إلى" size="6" inputmode="numeric"></div>';

    var rating = el("div");
    rating.innerHTML = '<label>أقل تقييم</label><select id="fxrating"><option value="">الكل</option>' +
      ['9','8','7.5','7','6','5'].map(function (v) { return '<option value="' + v + '">' + v + ' ★</option>'; }).join('') +
      '</select>';

    var country = el("div");
    country.innerHTML = '<label>الإنتاج</label><select id="fxcountry"><option value="">الكل</option>' +
      COUNTRIES.map(function (c) { return '<option value="' + c[1] + '">' + c[0] + '</option>'; }).join('') + '</select>';

    var sort = el("div");
    sort.innerHTML = '<label>الفرز</label><select id="fxsort">' +
      SORTS.map(function (s) { return '<option value="' + s[1] + '">' + s[0] + '</option>'; }).join('') + '</select>';

    var actions = el("div");
    actions.style.cssText = "margin-inline-start:auto;display:flex;gap:8px;align-items:flex-end";
    var go = el("button", "fxbtn go", "عرض النتائج");
    var clear = el("button", "fxbtn clear", "تنظيف");
    go.onclick = function () { state.page = 1; run(); };
    clear.onclick = clearAll;
    actions.append(go, clear);

    bar.append(kind, gen, years, rating, country, sort, actions);
    return bar;
  }

  function renderGenres() {
    var pill = document.getElementById("fxpill");
    if (!pill) return;
    pill.innerHTML = "";
    GENRES[state.kind].forEach(function (g) {
      var c = el("span", "fxchip", g[0]);
      c.dataset.id = g[1];
      c.dataset.on = state.genres.indexOf(g[1]) > -1 ? "1" : "0";
      c.onclick = function () {
        var id = +c.dataset.id;
        var i = state.genres.indexOf(id);
        if (i > -1) state.genres.splice(i, 1); else state.genres.push(id);
        c.dataset.on = state.genres.indexOf(id) > -1 ? "1" : "0";
        run();
      };
      pill.append(c);
    });
  }

  function targetHost() {
    var main = document.querySelector("main") || document.body;
    return main;
  }

  function run() {
    state.from = (document.getElementById("fxfrom") || {}).value || "";
    state.to = (document.getElementById("fxto") || {}).value || "";
    state.rating = (document.getElementById("fxrating") || {}).value || "";
    state.country = (document.getElementById("fxcountry") || {}).value || "";
    state.sort = (document.getElementById("fxsort") || {}).value || "popularity.desc";

    var q = ["page=" + state.page, "sortBy=" + encodeURIComponent(state.sort)];
    if (state.genres.length) q.push("genre=" + state.genres.join(","));
    if (state.rating) q.push("voteAverageGte=" + state.rating);
    if (state.from) q.push("primaryReleaseDateGte=" + state.from + "-01-01");
    if (state.to) q.push("primaryReleaseDateLte=" + state.to + "-12-31");
    var path = state.kind === "movie" ? "/api/v1/discover/movies" : "/api/v1/discover/tv";
    var grid = ensureGrid();

    fetch(path + "?" + q.join("&"), { credentials: "include" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) { grid.innerHTML = '<div class="fxmeta">تعذّر جلب النتائج.</div>'; return; }
        var items = d.results || [];
        if (state.country) {
          filterByCountry(items, state.country, grid);
          return;
        }
        paint(items, grid);
      });
  }

  function ensureGrid() {
    var host = targetHost();
    var g = document.getElementById("fxgrid");
    if (!g) {
      g = el("div", "fxgrid");
      g.id = "fxgrid";
      var bar = document.getElementById("fxbar");
      bar.insertAdjacentElement("afterend", g);
      // إخفاء الشبكة الأصلية أثناء استخدام الفلاتر
      Array.prototype.forEach.call(host.children, function (child) {
        if (child !== g && child !== bar && child.id !== "fxmeta" && child.tagName !== "HEADER") {
          child.dataset.fxHidden = child.style.display || "1";
          child.style.display = "none";
        }
      });
    }
    return g;
  }

  function paint(items, grid) {
    grid.innerHTML = "";
    items.forEach(function (it) {
      var kind = it.mediaType || state.kind;
      var card = el("div", "fxcard");
      card.onclick = function () { location.href = "/" + kind + "/" + it.id; };
      var poster = it.posterPath ? "https://image.tmdb.org/t/p/w300" + it.posterPath : "";
      card.innerHTML = (poster ? '<img loading="lazy" src="' + poster + '" alt="">' : "") +
        '<div class="t">' + (it.title || it.name || "") + '</div>';
      grid.append(card);
    });
    if (!items.length) grid.innerHTML = '<div class="fxmeta">لا نتائج بهذه الفلاتر.</div>';
    var meta = document.getElementById("fxmeta") || el("div", "fxmeta");
    meta.id = "fxmeta";
    meta.textContent = "عدد النتائج على هذه الصفحة: " + items.length;
    grid.insertAdjacentElement("afterend", meta);
  }

  function filterByCountry(items, code, grid) {
    var out = [];
    var i = 0;
    function step() {
      if (i >= items.length) { paint(out, grid); return; }
      var batch = items.slice(i, i + 5);
      i += 5;
      Promise.all(batch.map(function (it) {
        var kind = it.mediaType || state.kind;
        return fetch("/api/v1/" + kind + "/" + it.id, { credentials: "include" })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (d) {
            var codes = ((d && d.productionCountries) || []).map(function (c) { return c.iso_3166_1; });
            if (codes.indexOf(code) > -1) out.push(it);
          }).catch(function () {});
      })).then(step);
    }
    step();
  }

  function clearAll() {
    state.genres = []; state.from = ""; state.to = ""; state.rating = ""; state.country = ""; state.sort = "popularity.desc"; state.page = 1;
    ["fxfrom", "fxto"].forEach(function (id) { var e = document.getElementById(id); if (e) e.value = ""; });
    ["fxrating", "fxcountry", "fxsort"].forEach(function (id) { var e = document.getElementById(id); if (e && e.options.length) e.selectedIndex = 0; });
    renderGenres();
    var g = document.getElementById("fxgrid"); if (g) g.remove();
    var m = document.getElementById("fxmeta"); if (m) m.remove();
    var host = targetHost();
    Array.prototype.forEach.call(host.children, function (child) {
      if (child.dataset && child.dataset.fxHidden !== undefined) {
        child.style.display = child.dataset.fxHidden === "1" ? "" : child.dataset.fxHidden;
        delete child.dataset.fxHidden;
      }
    });
  }

  function boot() {
    if (document.getElementById("fxbar")) return;
    css();
    var host = targetHost();
    host.insertBefore(buildBar(), host.firstElementChild);
    renderGenres();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
  setTimeout(boot, 2500);
  setTimeout(boot, 6000);
})();

#!/usr/bin/env python3
"""Flixy edge proxy for Seerr (127.0.0.1:5057 -> 5056).

Why it exists
-------------
1. **Smart search.** Seerr/TMDB search is literal: "Intersteller" or "الرساله"
   returns nothing. This proxy runs the query, and when the result is thin it
   retries normalised/tri­mmed variants, then merges everything with exact
   matches first, prefix matches second, the rest after.
2. **Label.** The "Request" action is shown as "تجهيز" (prepare) to match the
   product language. Implemented as a DOM replacement injected into the page —
   no patched image, survives container updates, disappears if the proxy is
   removed.

Everything else is a transparent pass-through (headers, cookies, bodies).
"""
import http.server
import json
import re
import socketserver
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flixy_endpoints as fx

UPSTREAM = "http://127.0.0.1:5056"
LISTEN = ("127.0.0.1", 5057)

HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "host", "content-length"}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def variants(query: str) -> list[str]:
    out = []
    base = norm(query)
    if base != query.lower():
        out.append(base)
    squeezed = re.sub(r"\s+", "", query)
    if squeezed != query and len(squeezed) > 2:
        out.append(squeezed)
    # تقصير تدريجي لالتقاط الأخطاء في آخر الكلمة: Intersteller -> Interstell
    for cut in (1, 2, 3):
        if len(query) - cut >= 4:
            out.append(query[:-cut])
    seen, unique = set(), []
    for v in out:
        if v and v.lower() not in seen:
            seen.add(v.lower())
            unique.append(v)
    return unique[:4]


def call_upstream(path: str, headers: dict | None = None) -> dict | None:
    req = urllib.request.Request(UPSTREAM + path)
    for key, value in (headers or {}).items():
        if key.lower() in ("authorization", "x-api-key", "cookie"):
            req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode())
    except Exception:  # noqa: BLE001
        return None


def rank_key(item: dict, query: str, alias: str = ""):
    titles = [item.get("title") or item.get("name") or "", item.get("originalTitle") or item.get("originalName") or ""]
    q = norm(query)
    if alias:
        for title in titles:
            if norm(title) == norm(alias):
                return 1
    for title in titles:
        if norm(title) == q:
            return 0
    for title in titles:
        if norm(title).startswith(q):
            return 1
    for title in titles:
        if q in norm(title):
            return 2
    return 3



# مرادفات عربية شائعة للعناوين (كما يكتبها المستخدم) -> الاسم الرسمي
ALIASES = {
    "بليشت": "Peaky Blinders", "بيكي بلايندرز": "Peaky Blinders", "بيكي بلايندر": "Peaky Blinders",
    "بليتش": "Bleach", "المنتقمون": "Avengers", "بين النجوم": "Interstellar",
    "حرب النجوم": "Star Wars", "العراب": "The Godfather", "لعبة الحبار": "Squid Game",
    "بيت التنين": "House of the Dragon", "صراع العروش": "Game of Thrones",
    "بريكينغ باد": "Breaking Bad", "بريكنغ باد": "Breaking Bad", "الطبيب المعجزة": "The Good Doctor",
    "الموتى السائرون": "The Walking Dead", "غريب": "Stranger Things", "شيرنوبل": "Chernobyl",
    "الفيلم": "The Movie", "سبايدرمان": "Spider-Man", "باتمان": "Batman", "سوبرمان": "Superman",
    "فينوم": "Venom", "جوكر": "Joker", "افاتار": "Avatar", "أفاتار": "Avatar",
}

AR2LAT = {"ا": "a", "أ": "a", "إ": "a", "آ": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "j",
          "ح": "h", "خ": "kh", "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "sh",
          "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "", "غ": "gh", "ف": "f", "ق": "q",
          "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w", "ي": "y", "ى": "a",
          "ة": "a", "ء": "", "ئ": "e", "ؤ": "o"}


def translit(text: str) -> str:
    out = []
    for ch in text:
        if ch in AR2LAT:
            out.append(AR2LAT[ch])
        elif ch.isalnum() or ch in " -'":
            out.append(ch)
        else:
            out.append("")
    return " ".join("".join(out).split())



def _today_iso() -> str:
    import datetime as _dt
    return _dt.date.today().isoformat()


def filter_future(payload) -> None:
    """يحذف الأعمال التي لم تصدر بعد من نتائج الاكتشاف والبحث."""
    if not isinstance(payload, dict):
        return
    results = payload.get("results")
    if not isinstance(results, list):
        return
    today = _today_iso()
    kept = []
    for item in results:
        if not isinstance(item, dict):
            kept.append(item)
            continue
        date = item.get("releaseDate") or item.get("firstAirDate") or ""
        if date and date[:10] > today:
            item["_comingSoon"] = True
        title = (item.get("title") or item.get("name") or "").strip().lower()
        if title.startswith("untitled") or title.startswith("tba"):
            continue
        kept.append(item)
    payload["results"] = kept


def smart_search(path: str, query: str, headers: dict | None = None) -> dict:
    first = call_upstream(path, headers)
    if not first:
        return {"page": 1, "totalPages": 0, "totalResults": 0, "results": []}
    results = list(first.get("results") or [])
    seen = {(r.get("mediaType"), r.get("id")) for r in results}

    key = query.strip()
    extra = []
    if key in ALIASES:
        extra.append(ALIASES[key])
    if len(results) < 5:
        latin = translit(key)
        if latin and latin.lower() != key.lower():
            extra.append(latin)
        extra = extra + variants(query)
    if extra:
        for variant in extra:
            data = call_upstream(
                f"/api/v1/search?query={urllib.parse.quote(variant, safe='')}&page=1", headers
            )
            for item in (data or {}).get("results", []):
                key = (item.get("mediaType"), item.get("id"))
                if key in seen:
                    continue
                seen.add(key)
                item["_via"] = variant
                item["_alias"] = 1
                results.append(item)

    filter_future(first)
    alias_text = ALIASES.get(query.strip(), "")
    results.sort(key=lambda item: (
        rank_key(item, query, alias_text),
        0 if (alias_text and item.get("mediaType") == "tv") else 1,
        0 if item.get("_alias") else 1,
    ))
    final = {**first, "results": results[:40], "totalResults": max(first.get("totalResults") or 0, len(results))}
    filter_future(final)
    return final


LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 160" role="img" aria-label="Flixy">
  <text x="10" y="118" font-family="Georgia, 'Times New Roman', serif" font-size="120" font-weight="600" fill="#FFFFFF" letter-spacing="1">Flixy</text>
  <circle cx="352" cy="104" r="16" fill="#C9FF4E"/>
</svg>"""
JF_SCRIPT = """
<script>
(function(){
  var EXACT={"Jellyfin":"Flixy","jellyfin":"Flixy","Please sign in":"مرحباً بك في Flixy"};
  function fix(n){
    if(n.nodeType===3){
      var t=n.nodeValue,o=t,k=t.trim();
      if(EXACT[k]) o=t.replace(k,EXACT[k]);
      else if(t.indexOf("Jellyfin")>-1) o=t.split("Jellyfin").join("Flixy");
      if(o!==t) n.nodeValue=o;
    } else if(n.nodeType===1 && !/^(SCRIPT|STYLE)$/.test(n.tagName)){
      for(var i=0;i<n.childNodes.length;i++) fix(n.childNodes[i]);
    }
  }

  // ── أزرار التشغيل والتحميل داخل بطاقات المكتبة ───────────────
  function libButtons(){
    if(location.pathname.indexOf("/requests")!==0) return;
    // اجعل فلتر الحالة "الكل" افتراضياً
    var sels=[].slice.call(document.querySelectorAll("select"));
    var st=sels.filter(function(s){ return [].some.call(s.options,function(o){return o.value==="pending";}); })[0];
    if(st && st.value==="pending"){
      var setter=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set;
      setter.call(st,"all");
      st.dispatchEvent(new Event("change",{bubbles:true}));
    }
    var imgs=[].slice.call(document.querySelectorAll('img[src*="image.tmdb.org"]'));
    imgs.forEach(function(img){
      var row=img;
      for(var i=0;i<6 && row;i++){
        if(row.querySelector && row.offsetHeight>90 && row.offsetHeight<260) break;
        row=row.parentElement;
      }
      if(!row || row.querySelector(".flixy-row-actions")) return;
      var title="";
      var strongs=[].slice.call(row.querySelectorAll("strong,b,h3,h4,a,span"));
      for(var j=0;j<strongs.length;j++){
        var t=(strongs[j].textContent||"").trim();
        if(t && t.length>1 && t.length<60 && !/admin|متوفر|تم طلبه|TRaSH|Radarr|طلب|حذف/i.test(t)){ title=t; break; }
      }
      if(!title) return;
      var box=document.createElement("div");
      box.className="flixy-row-actions";
      box.style.cssText="display:flex;gap:8px;align-items:center;margin-inline-end:10px";
      var play=document.createElement("a");
      play.href="/flixy/play?q="+encodeURIComponent(title);
      play.style.cssText="display:flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:50%;background:#C9FF4E;text-decoration:none";
      play.innerHTML='<i style="width:0;height:0;border-left:13px solid #13100E;border-top:8px solid transparent;border-bottom:8px solid transparent;display:block;margin-left:4px;direction:ltr"></i>';
      var dl=document.createElement("a");
      dl.href="/flixy/dlq?q="+encodeURIComponent(title);
      dl.textContent="تحميل";
      dl.style.cssText="font-size:12px;padding:9px 14px;border-radius:10px;border:1px solid rgba(255,255,255,.28);color:#F5F0E4;text-decoration:none";
      box.append(play,dl);
      var delBtn=[].slice.call(row.querySelectorAll("button")).filter(function(b){
        return (b.textContent||"").indexOf("حذف")>-1;
      })[0];
      // طبقة تشغيل فوق البوستر
      var cover=img.parentElement;
      if(cover){
        cover.style.position="relative";
        var scrim=document.createElement("div");
        scrim.style.cssText="position:absolute;inset:0;background:linear-gradient(rgba(0,0,0,.35),rgba(0,0,0,.65));display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;z-index:5;border-radius:10px";
        play.style.cssText="display:flex;align-items:center;justify-content:center;width:52px;height:52px;border-radius:50%;background:#C9FF4E;text-decoration:none;box-shadow:0 6px 18px rgba(0,0,0,.5)";
        dl.textContent="تحميل";
        dl.style.cssText="font-size:11px;padding:4px 10px;border-radius:8px;background:rgba(19,16,14,.8);border:1px solid rgba(201,255,78,.5);color:#C9FF4E;text-decoration:none";
        scrim.append(play,dl);
        cover.appendChild(scrim);
      } else { row.appendChild(box); }
      row.style.cursor="pointer";
      row.addEventListener("click", function(e){
        if(e.target.closest(".flixy-row-actions")) return;
        location.href="/flixy/play?q="+encodeURIComponent(title);
      });
    });
  }
  function boot(){
    fix(document.body);
    new MutationObserver(function(ms){ms.forEach(function(m){m.addedNodes.forEach(fix);});}).observe(document.body,{childList:true,subtree:true});
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",boot); else boot();
})();
</script>
""".encode("utf-8")
LABEL_SCRIPT = """
<script>
(function(){
  var EXACT={"حذف الطلب":"إزالة الطلب فقط","إزالة من Radarr":"حذف الفيلم وملفه","طلب":"تجهيز","طلبات":"المكتبة","الطلبات":"المكتبة","طلب المزيد":"تجهيز المزيد","الطلب":"التجهيز","طلباتي":"مكتبتي","التجهيزات":"المكتبة"};
  var HIDE=["الملف الشخصي","TRaSH","WEB-DL 1080p"];
  var SUBS=[["نسخة مستقرة من ",""],["نسخة مستقرة",""],["النسخة المستقرة",""],["الإصدار المستقر",""],["Overseerr",""],["أوفرسيرر",""],["Jellyseerr","Flixy"],["Jellyfin","Flixy"],["jellyseerr","Flixy"],["jellyfin","Flixy"],["Seerr","Flixy"],["seerr","Flixy"]];
  function fix(node){
    if(node.nodeType===3){
      var t=node.nodeValue, out=t, k=t.trim();
      if(k==='""' || k==="''"){ node.nodeValue=""; return; }
      if(EXACT[k]) out=t.replace(k, EXACT[k]);
      SUBS.forEach(function(p){ if(out.indexOf(p[0])>-1) out=out.split(p[0]).join(p[1]); });
      if(out!==t) node.nodeValue=out;
    } else if(node.nodeType===1 && !/^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(node.tagName)){
      var txt=(node.textContent||"");
      if(node.children.length===0 && txt.length<80){
        for(var h=0;h<HIDE.length;h++){
          if(txt.indexOf(HIDE[h])>-1){ node.style.display="none"; return; }
        }
      }
      for(var i=0;i<node.childNodes.length;i++) fix(node.childNodes[i]);
    }
  }

  // ── رصد توفر الصوت العربي ────────────────────────────────
  var ITEMS={};              // posterPath -> {kind,id}
  var COMING={};             // posterPath -> لم يصدر بعد
  var AR={};                 // kind:id -> bool
  var Q=[], RUN=0;
  try{ AR=JSON.parse(localStorage.getItem("flixy_ar")||"{}"); }catch(e){ AR={}; }
  function save(){ try{ localStorage.setItem("flixy_ar", JSON.stringify(AR)); }catch(e){} }
  function harvest(obj){
    if(!obj || typeof obj!=="object") return;
    if(Array.isArray(obj)){ obj.forEach(harvest); return; }
    var id=obj.id, kind=obj.mediaType||obj.media_type, poster=obj.posterPath||obj.poster_path;
    if(id && poster && (kind==="movie"||kind==="tv")){
      ITEMS[poster]={kind:kind, id:id};
      if(obj._comingSoon) COMING[poster]=true;
      if(Array.isArray(obj.spokenLanguages)){
        AR[kind+":"+id]=obj.spokenLanguages.some(function(l){ return l.iso_639_1==="ar"; });
        save();
      }
    }
    for(var k in obj){ if(obj[k] && typeof obj[k]==="object") harvest(obj[k]); }
  }
  var of=window.fetch;
  window.fetch=function(){
    return of.apply(this, arguments).then(function(res){
      try{
        var u=(res.url||"");
        if(u.indexOf("/api/v1/")>-1 && u.indexOf("/movie/")===-1 && u.indexOf("/tv/")===-1){
          res.clone().json().then(harvest).catch(function(){});
        }
      }catch(e){}
      return res;
    });
  };
  function pump(){
    while(RUN<3 && Q.length){ var t=Q.shift(); (function(it){
      RUN++;
      fetch("/api/v1/"+it.kind+"/"+it.id,{credentials:"include"}).then(function(r){ return r.ok?r.json():null; })
        .then(function(d){ if(d){ var l=(d.spokenLanguages||[]).map(function(x){return x.iso_639_1;}); AR[it.kind+":"+it.id]=l.indexOf("ar")>-1; save(); scan(); } })
        .catch(function(){}).then(function(){ RUN--; pump(); });
    })(t); }
  }
  function note(text){
    var d=document.createElement("div");
    d.className="flixy-ar-warn";
    d.textContent=text;
    d.style.cssText="position:absolute;z-index:40;inset-inline-start:6px;top:6px;background:rgba(19,16,14,.88);color:#C9FF4E;font-size:11px;line-height:1.5;padding:2px 7px;border-radius:999px;border:1px solid rgba(201,255,78,.45);pointer-events:none";
    return d;
  }
  function scan(){
    var imgs=document.querySelectorAll('img[src*="image.tmdb.org"]');
    for(var i=0;i<imgs.length;i++){
      var img=imgs[i], src=img.getAttribute("src")||"";
      var m=src.match(/image\\.tmdb\\.org\\/t\\/p\\/[^/]+(\\/[^?]+)/); if(!m) continue;
      var poster=m[1], it=ITEMS[poster]; if(!it) continue;
      var key=it.kind+":"+it.id;
      var card=img.closest('[role="link"]') || img.parentElement.parentElement;
      if(!card || card.querySelector(".flixy-ar-warn")) continue;
      if(AR[key]===undefined){ if(Q.length<40) Q.push(it); continue; }
      if(COMING[poster] && !card.querySelector(".flixy-soon")){
        var p2=getComputedStyle(card).position;
        if(p2==="static") card.style.position="relative";
        var sn=document.createElement("div");
        sn.className="flixy-soon";
        sn.textContent="قريباً";
        sn.style.cssText="position:absolute;z-index:41;inset-inline-end:6px;top:6px;background:#F0B429;color:#13100E;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;pointer-events:none";
        card.appendChild(sn);
      }
      if(AR[key]===false){
        var pos=getComputedStyle(card).position;
        if(pos==="static") card.style.position="relative";
        card.appendChild(note("بدون صوت عربي"));
      }
    }
    pump();
  }
  // إشعار داخل صفحة المحتوى
  function detailNotice(){
    var md=location.pathname.match(/^\\/(movie|tv)\\/(\\d+)/); if(!md) return;
    var key=md[1]+":"+md[2];
    if(AR[key]===undefined){
      fetch("/api/v1/"+md[1]+"/"+md[2],{credentials:"include"}).then(function(r){return r.ok?r.json():null;})
        .then(function(d){ if(d){ var l=(d.spokenLanguages||[]).map(function(x){return x.iso_639_1;}); AR[key]=l.indexOf("ar")>-1; save(); setTimeout(detailNotice,200); } }).catch(function(){});
      return;
    }
    if(AR[key]!==false) return;
    if(document.querySelector(".flixy-ar-detail")) return;
    var host=document.querySelector("main")||document.body;
    if(localStorage.getItem("flixy_ar_hide")==="1") return;
    var d=note("بدون صوت عربي · الترجمة العربية تُضاف تلقائياً");
    d.className="flixy-ar-warn flixy-ar-detail";
    d.style.position="static"; d.style.display="inline-flex"; d.style.alignItems="center"; d.style.gap="8px";
    d.style.margin="6px 0"; d.style.fontSize="12px"; d.style.opacity=".9"; d.style.pointerEvents="auto";
    var x=document.createElement("span"); x.textContent="✕"; x.style.cssText="cursor:pointer;opacity:.7";
    x.onclick=function(e){ e.stopPropagation(); localStorage.setItem("flixy_ar_hide","1"); d.remove(); };
    d.appendChild(x);
    host.insertBefore(d, host.firstChild);
  }
  function prefetch(){
    ["/api/v1/discover/movies?page=1","/api/v1/discover/tv?page=1","/api/v1/discover/movies?page=2"].forEach(function(u){
      fetch(u,{credentials:"include"}).then(function(r){return r.ok?r.json():null;}).then(function(d){
        if(d){ harvest(d); window.__flixyItems=Object.keys(ITEMS).length; scan(); }
      }).catch(function(){});
    });
  }

  // ── حالة التجهيز + التشغيل + التحميل للجهاز ───────────────
  var timer=null;
  function fmtEta(t){
    if(!t) return "";
    var m=t.match(/(?:(\d+)\.)?(\d{2}):(\d{2}):(\d{2})/);
    if(!m) return t;
    var d=parseInt(m[1]||"0"), h=parseInt(m[2]), mi=parseInt(m[3]);
    var out=[];
    if(d) out.push(d+" يوم");
    if(h) out.push(h+" ساعة");
    if(mi) out.push(mi+" دقيقة");
    return out.join(" و ") || "أقل من دقيقة";
  }
  function fmtGB(b){ return (b/1073741824).toFixed(1)+" GB"; }
  function widget(md){
    if(window.__flixySoon){
      var h0=document.getElementById("flixy-progress");
      if(h0){ h0.innerHTML='<div style="font-size:13px;opacity:.85">لم يصدر بعد · <span dir="ltr">'+window.__flixySoon+'</span></div>'; }
      return;
    }
    var host=document.getElementById("flixy-progress");
    if(!host){
      host=document.createElement("div");
      host.id="flixy-progress";
      host.style.cssText="margin:16px 0;padding:16px 18px;border-radius:16px;background:#171412;border:1px solid #2b2622;box-shadow:0 8px 24px rgba(0,0,0,.45);max-width:520px;position:relative;z-index:5";
      var main=document.querySelector("main")||document.body;
      var heads=[].slice.call(main.querySelectorAll("h2,h3,div,span")).filter(function(e){
        return (e.textContent||"").trim()==="نظرة عامة" && e.children.length===0;
      });
      if(heads.length){ heads[0].parentElement.insertBefore(host, heads[0]); }
      else { main.insertBefore(host, main.firstElementChild); }
    }
    fetch("/flixy/progress?kind="+md[1]+"&tmdb="+md[2],{credentials:"include"})
      .then(function(r){ return r.ok? r.json(): null; })
      .then(function(d){
        if(!d) return;
        if(d.status==="downloading"){
          host.innerHTML='<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px">'
            +'<span style="font-size:13px;opacity:.75">جاري التجهيز</span>'
            +'<span style="font-size:22px;font-weight:700;color:#C9FF4E">'+d.percent+'%</span></div>'
            +'<div style="height:10px;background:#2c2824;border-radius:99px;overflow:hidden"><div style="height:100%;width:'+d.percent+'%;background:#C9FF4E;border-radius:99px"></div></div>'
            +'<div style="display:flex;justify-content:space-between;font-size:12px;opacity:.7;margin-top:8px"><span>متبقٍ '+fmtEta(d.eta)+'</span><span>'+fmtGB(d.sizeLeft)+'</span></div>';
        } else if(d.status==="available"){
          host.innerHTML='<div style="display:flex;align-items:center;justify-content:center;padding:6px 0 12px">'
            +'<a href="/flixy/play?q=' + encodeURIComponent(d.title||"") + '" '
                        +'style="width:84px;height:84px;border-radius:50%;background:#C9FF4E;display:flex;align-items:center;justify-content:center;text-decoration:none;box-shadow:0 10px 30px rgba(0,0,0,.55)">' 
            +'<i style="width:0;height:0;border-left:24px solid #13100E;border-top:15px solid transparent;border-bottom:15px solid transparent;display:block;margin-left:7px;direction:ltr"></i></a></div>'
            +'<div style="text-align:center;font-size:12px;opacity:.7;margin-bottom:10px">جاهز — اضغط للتشغيل</div>'
            +'<div style="display:flex;gap:8px;justify-content:center">'
            +'<a href="/flixy/dl?kind='+md[1]+'&tmdb='+md[2]+'" style="font-size:11px;padding:6px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.25);color:#F5F0E4;text-decoration:none">تحميل</a>'
            +'<a href="/flixy/dl?kind='+md[1]+'&tmdb='+md[2]+'&q=1080" style="font-size:11px;padding:6px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.25);color:#F5F0E4;text-decoration:none">1080p</a>'
            +'</div>';
        } else {
          host.innerHTML='<div style="font-size:13px;opacity:.6">لم يبدأ التجهيز بعد — اضغط «تجهيز».</div>';
        }
      }).catch(function(){});
  }
  var SOON=null;
  function applySoonButtons(){
    if(!SOON) return;
    [].slice.call(document.querySelectorAll("button,a")).forEach(function(b){
      if(b.dataset.flixySoonDone) return;
      var t=(b.textContent||"").trim();
      if(!/^(تجهيز|طلب|Request)$/.test(t)) return;
      b.dataset.flixySoonDone="1";
      var clone=document.createElement("span");
      clone.className=b.className;
      clone.textContent="قريباً";
      clone.style.cssText += ";pointer-events:none;opacity:.42;filter:grayscale(1);cursor:not-allowed;display:inline-flex;align-items:center;justify-content:center";
      b.parentElement.insertBefore(clone, b);
      b.style.display="none";
    });
  }
  // حارس: أي نقرة على زر طلب/تجهيز تُلغى entirely
  if(!window.__flixySoonGuard){
    window.__flixySoonGuard=1;
    document.addEventListener("click", function(e){
      if(!SOON) return;
      var el=e.target;
      for(var i=0;i<4 && el;i++){
        var t=(el.textContent||"").trim();
        if(t && /^(تجهيز|طلب|Request)$/.test(t) && !el.dataset.flixySoonDone){
          e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
          return false;
        }
        el=el.parentElement;
      }
    }, true);
  }
  function comingChip(){
    var md=location.pathname.match(/^\/(movie|tv)\/(\d+)/);
    if(!md) return;
    if(SOON){ applySoonButtons(); return; }
    if(document.getElementById("flixy-soon-chip")) return;
    fetch("/flixy/release?kind="+md[1]+"&tmdb="+md[2],{credentials:"include"})
      .then(function(r){ return r.ok? r.json(): null; })
      .then(function(d){
        if(!d || !d.coming) return;
        SOON={date:d.date}; window.__flixySoon=d.date;
        var chip=document.createElement("div");
        chip.id="flixy-soon-chip";
        chip.innerHTML='قريباً · يُتاح للتجهيز في <span dir="ltr" style="unicode-bidi:isolate">'+(d.date||"غير معلن")+'</span>';
        chip.style.direction="rtl";
        chip.style.cssText="margin:10px 0;padding:10px 16px;border-radius:10px;background:#F0B429;color:#13100E;font-size:14px;font-weight:700;display:inline-block";
        var main=document.querySelector("main")||document.body;
        main.insertBefore(chip, main.firstElementChild);
        applySoonButtons();
      }).catch(function(){});
  }
  function widgetTick(){
    var md=location.pathname.match(/^\/(movie|tv)\/(\d+)/);
    if(md){
      fetch("/flixy/release?kind="+md[1]+"&tmdb="+md[2],{credentials:"include"})
        .then(function(r){ return r.ok? r.json(): null; })
        .then(function(d){
          if(!d || !d.coming) return;
          var h=document.getElementById("flixy-progress");
          if(h){ h.innerHTML='<div style="font-size:13px;opacity:.8">لم يصدر بعد · '+d.date+'</div>'; }
        }).catch(function(){});
    }
    var md=location.pathname.match(/^\/(movie|tv)\/(\d+)/);
    if(!md){ var h=document.getElementById("flixy-progress"); if(h) h.remove(); return; }
    widget(md);
  }

  // رابط الوصول إلى منصة الأوفلاين
  function routeDownloads(){
    var links=[].slice.call(document.querySelectorAll("a[href]"));
    for(var i=0;i<links.length;i++){
      var txt=(links[i].textContent||"").trim(), href=links[i].getAttribute("href")||"";
      if(txt==="المكتبة" || href==="/requests"){
        if(links[i].getAttribute("href")!=="/requests"){
          links[i].setAttribute("href","/requests");
        }
      }
    }
  }
  function offlineLink(){
    if(document.getElementById("flixy-offline-link")) return;
    var a=document.createElement("a");
    a.id="flixy-offline-link";
    a.href="/flixy/offline";
    a.textContent="مشاهدة أوفلاين";
    a.style.cssText="position:fixed;inset-inline-start:16px;bottom:16px;z-index:60;background:#13100E;color:#C9FF4E;border:1px solid rgba(201,255,78,.45);padding:9px 14px;border-radius:999px;font-size:13px;text-decoration:none;box-shadow:0 6px 18px rgba(0,0,0,.35)";
    document.body.appendChild(a);
  }
  function loadFilters(){
    if(!/^\/(movies|tv)?\/?$/.test(location.pathname)) return;
    if(document.getElementById("flixy-filters-js")) return;
    fetch("/api/v1/auth/me",{credentials:"include"}).then(function(r){
      if(!r.ok) return;
      var s=document.createElement("script");
      s.id="flixy-filters-js"; s.src="/flixy/filters.js";
      document.body.appendChild(s);
    }).catch(function(){});
  }

  // ── أزرار التشغيل والتحميل داخل بطاقات المكتبة ───────────────
  function libButtons(){
    if(location.pathname.indexOf("/requests")!==0) return;
    // اجعل فلتر الحالة "الكل" افتراضياً
    var sels=[].slice.call(document.querySelectorAll("select"));
    var st=sels.filter(function(s){ return [].some.call(s.options,function(o){return o.value==="pending";}); })[0];
    if(st && st.value==="pending"){
      var setter=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set;
      setter.call(st,"all");
      st.dispatchEvent(new Event("change",{bubbles:true}));
    }
    var imgs=[].slice.call(document.querySelectorAll('img[src*="image.tmdb.org"]'));
    imgs.forEach(function(img){
      var row=img;
      for(var i=0;i<6 && row;i++){
        if(row.querySelector && row.offsetHeight>90 && row.offsetHeight<260) break;
        row=row.parentElement;
      }
      if(!row || row.querySelector(".flixy-row-actions")) return;
      var title="";
      var strongs=[].slice.call(row.querySelectorAll("strong,b,h3,h4,a,span"));
      for(var j=0;j<strongs.length;j++){
        var t=(strongs[j].textContent||"").trim();
        if(t && t.length>1 && t.length<60 && !/admin|متوفر|تم طلبه|TRaSH|Radarr|طلب|حذف/i.test(t)){ title=t; break; }
      }
      if(!title) return;
      var box=document.createElement("div");
      box.className="flixy-row-actions";
      box.style.cssText="display:flex;gap:8px;align-items:center;margin-inline-end:10px";
      var play=document.createElement("a");
      play.href="/flixy/play?q="+encodeURIComponent(title);
      play.style.cssText="display:flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:50%;background:#C9FF4E;text-decoration:none";
      play.innerHTML='<i style="width:0;height:0;border-left:13px solid #13100E;border-top:8px solid transparent;border-bottom:8px solid transparent;display:block;margin-left:4px;direction:ltr"></i>';
      var dl=document.createElement("a");
      dl.href="/flixy/dlq?q="+encodeURIComponent(title);
      dl.textContent="تحميل";
      dl.style.cssText="font-size:12px;padding:9px 14px;border-radius:10px;border:1px solid rgba(255,255,255,.28);color:#F5F0E4;text-decoration:none";
      box.append(play,dl);
      var delBtn=[].slice.call(row.querySelectorAll("button")).filter(function(b){
        return (b.textContent||"").indexOf("حذف")>-1;
      })[0];
      // طبقة تشغيل فوق البوستر
      var cover=img.parentElement;
      if(cover){
        cover.style.position="relative";
        var scrim=document.createElement("div");
        scrim.style.cssText="position:absolute;inset:0;background:linear-gradient(rgba(0,0,0,.35),rgba(0,0,0,.65));display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;z-index:5;border-radius:10px";
        play.style.cssText="display:flex;align-items:center;justify-content:center;width:52px;height:52px;border-radius:50%;background:#C9FF4E;text-decoration:none;box-shadow:0 6px 18px rgba(0,0,0,.5)";
        dl.textContent="تحميل";
        dl.style.cssText="font-size:11px;padding:4px 10px;border-radius:8px;background:rgba(19,16,14,.8);border:1px solid rgba(201,255,78,.5);color:#C9FF4E;text-decoration:none";
        scrim.append(play,dl);
        cover.appendChild(scrim);
      } else { row.appendChild(box); }
      row.style.cursor="pointer";
      row.addEventListener("click", function(e){
        if(e.target.closest(".flixy-row-actions")) return;
        location.href="/flixy/play?q="+encodeURIComponent(title);
      });
    });
  }
  function boot(){
    fix(document.body);
    routeDownloads(); setInterval(routeDownloads, 2500);
    libButtons(); setInterval(libButtons, 3000);
    loadFilters();
    prefetch();
    new MutationObserver(function(ms){
      var dirty=false;
      ms.forEach(function(m){ m.addedNodes.forEach(function(n){ fix(n); dirty=true; }); });
      if(dirty){ scan(); }
    }).observe(document.body,{childList:true,subtree:true});
    scan(); widgetTick(); comingChip();
    setInterval(function(){ scan(); widgetTick(); comingChip(); }, 5000);
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",boot); else boot();
})();
</script>
""".encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D401 - صامت
        pass



    def _user_email(self) -> str:
        cookie = self.headers.get("Cookie") or ""
        if not cookie:
            return "anon"
        try:
            req = urllib.request.Request(f"{UPSTREAM}/api/v1/auth/me",
                                         headers={"Cookie": cookie, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read())
            return data.get("email") or data.get("displayName") or "anon"
        except Exception:
            return "anon"

    def _session_ok(self) -> bool:
        cookie = self.headers.get("Cookie") or ""
        return bool(cookie) and fx._seerr_session(cookie) is not None

    def _json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _text(self, text, ctype="text/html; charset=utf-8", status=200):
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream_url(self, url: str, filename: str):
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                self.send_response(200)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "video/mp4"))
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                length = resp.headers.get("Content-Length")
                if length:
                    self.send_header("Content-Length", length)
                self.end_headers()
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._json({"error": "transcode-failed"}, 502)


    def _relay(self, url: str, attachment: str | None = None):
        headers = {}
        rng = self.headers.get("Range")
        if rng:
            headers["Range"] = rng
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    if key.lower() not in HOP:
                        self.send_header(key, value)
                if attachment:
                    self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
                self.end_headers()
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return
        except urllib.error.HTTPError as exc:
            self.send_error(exc.code)
        except Exception:
            self.send_error(502)

    def _serve_range(self, path: str, filename: str):
        size = os.path.getsize(path)
        start, end = 0, size - 1
        header = self.headers.get("Range") or ""
        match = re.match(r"bytes=(\d*)-(\d*)", header)
        partial = False
        if match:
            partial = True
            if match.group(1):
                start = int(match.group(1))
            if match.group(2):
                end = min(int(match.group(2)), size - 1)
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        import urllib.parse as _up
        ascii_name = (filename.encode("ascii", "ignore").decode() or "flixy-download").replace('"', "")
        self.send_header(
            "Content-Disposition",
            f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{_up.quote(filename)}",
        )
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(1024 * 512, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)

    def _upstream(self) -> tuple[str, bytes]:
        host = (self.headers.get("Host") or "").lower()
        if host.startswith("watchflixy") or host.startswith("watch.flixy"):
            return "http://127.0.0.1:8096", JF_SCRIPT
        return UPSTREAM, LABEL_SCRIPT

    def _proxy(self, method: str):
        parsed = urllib.parse.urlsplit(self.path)
        body = None
        if method in ("POST", "PUT", "PATCH"):
            prefetched = getattr(self, "_prefetched_body", None)
            if prefetched is not None:
                body = prefetched
                self._prefetched_body = None
            else:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""

        if method == "GET" and parsed.path == "/flixy/filters.js":
            try:
                with open("/home/ubuntu/ai-job-search/ops/flixy_filters.js", "rb") as handle:
                    data = handle.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                self._json({"error": "missing"}, 404)
            return

        if method == "GET" and parsed.path == "/flixy/play":
            self._text(fx.PLAY_HTML)
            return

        if method == "GET" and parsed.path in ("/flixy/downloads", "/flixy/library", "/flixy/offline"):
            self._text(fx.LIBRARY_HTML if parsed.path != "/flixy/offline" else fx.OFFLINE_HTML)
            return

        if method == "GET" and parsed.path == "/flixy/sw.js":
            data = fx.SW_JS.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("Service-Worker-Allowed", "/flixy/")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if method == "GET" and parsed.path.startswith("/flixy/"):
            PUBLIC = ("/flixy/tracks", "/flixy/stream", "/flixy/sub", "/flixy/episodes",
                      "/flixy/resolve", "/flixy/series", "/flixy/release", "/flixy/pget", "/flixy/pall")
            if parsed.path not in PUBLIC and not self._session_ok():
                self._json({"error": "auth"}, 401)
                return
            if parsed.path == "/flixy/resolve":
                params = urllib.parse.parse_qs(parsed.query)
                q = (params.get("q") or [""])[0]
                tmdb = (params.get("tmdb") or [""])[0]
                item = None
                if tmdb:
                    try:
                        base, key = fx._arr("movie")
                        rows = fx._get(f"{base}/api/v3/movie?tmdbId={tmdb}", {"X-Api-Key": key}) or []
                        if rows:
                            item = fx.jf_find_item(rows[0].get("title") or "")
                    except Exception:
                        item = None
                if not item and q:
                    item = fx.jf_find_item(q)
                self._json({"item": item or ""})
                return
            if parsed.path == "/flixy/tstream":
                params = urllib.parse.parse_qs(parsed.query)
                item = (params.get("item") or [""])[0]
                h = (params.get("h") or ["720"])[0]
                if not item:
                    self._json({"error": "no-item"}, 400)
                    return
                self.send_response(302)
                self.send_header("Location", fx.transcode_public(item, h))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if parsed.path == "/flixy/series":
                self._text(fx.SERIES_HTML)
                return
            if parsed.path == "/flixy/episodes":
                q = (urllib.parse.parse_qs(parsed.query).get("q") or [""])[0]
                self._json(fx.series_episodes(q) if q else {"episodes": []})
                return
            if parsed.path == "/flixy/pget":
                params = urllib.parse.parse_qs(parsed.query)
                item = (params.get("item") or [""])[0]
                self._json(fx.progress_get(self._user_email(), item))
                return
            if parsed.path == "/flixy/pall":
                self._json(fx.progress_all(self._user_email()))
                return
            if parsed.path == "/flixy/release":
                _p = urllib.parse.parse_qs(parsed.query)
                self._json(fx.release_info((_p.get("kind") or ["movie"])[0], (_p.get("tmdb") or [""])[0]))
                return
            if parsed.path == "/flixy/tracks":
                params = urllib.parse.parse_qs(parsed.query)
                item = (params.get("item") or [""])[0]
                subs = []
                if item:
                    try:
                        subs = fx.local_subtitles(item)
                    except Exception:
                        subs = []
                self._json({"subtitles": subs})
                return
            if parsed.path == "/flixy/stream":
                item = (urllib.parse.parse_qs(parsed.query).get("item") or [""])[0]
                if not item:
                    self._json({"error": "no-item"}, 400)
                    return
                # إعادة توجيه إلى بث Jellyfin مباشرة: أسرع بكثير ويدعم Range بلا وسيط
                self.send_response(302)
                self.send_header("Location", fx.jf_item_stream(item))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if parsed.path == "/flixy/sub":
                params = urllib.parse.parse_qs(parsed.query)
                item = (params.get("item") or [""])[0]
                code = (params.get("code") or [""])[0]
                try:
                    text = fx.local_subtitle_text(item, code or "ar")
                except Exception:
                    text = None
                if not text:
                    self.send_error(404)
                    return
                body = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/vtt; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/flixy/dlq":
                q = (urllib.parse.parse_qs(parsed.query).get("q") or [""])[0]
                path = fx.jf_item_file(q)
                if not path or not os.path.exists(path):
                    self._json({"error": "not-found"}, 404)
                    return
                safe = (q or "flixy") + os.path.splitext(path)[1]
                self._serve_range(path, safe)
                return
            if parsed.path == "/flixy/progress":
                kind, tmdb = fx._tmdb_param(parsed.query)
                payload = fx.progress_payload(kind, tmdb)
                if payload.get("status") != "available":
                    try:
                        seerr_key = fx.ENV.get("SEERR_KEY", "")
                    except Exception:
                        seerr_key = ""
                self._json(payload)
                return
            if parsed.path == "/flixy/library.json":
                self._json(fx.library_payload())
                return
            if parsed.path == "/flixy/dl":
                kind, tmdb = fx._tmdb_param(parsed.query)
                params = urllib.parse.parse_qs(parsed.query)
                quality = (params.get("q") or [""])[0]
                if quality in ("720", "1080"):
                    payload = fx.progress_payload(kind, tmdb)
                    item_id = fx.jf_find_item(payload.get("title") or "")
                    if not item_id:
                        self._json({"error": "not-indexed-yet"}, 404)
                        return
                    name = f"Flixy-{tmdb}-{quality}p.mp4"
                    self._stream_url(fx.transcode_url(item_id, quality), name)
                    return
                path = fx.file_path(kind, tmdb)
                if not path or not os.path.exists(path):
                    self._json({"error": "not-ready"}, 404)
                    return
                name = os.path.basename(path).replace('"', "")
                self._serve_range(path, name)
                return
            self._json({"error": "not-found"}, 404)
            return

        if method == "GET" and parsed.path in ("/logo_stacked.svg", "/logo_full.svg"):
            data = LOGO_SVG.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return

        if method == "GET" and parsed.path == "/api/v1/search":
            params = urllib.parse.parse_qs(parsed.query)
            query = (params.get("query") or [""])[0]
            fwd = {k: v for k, v in self.headers.items() if k.lower() in ("authorization", "x-api-key", "cookie")}
            clean = "&".join(
                f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}"
                for k, vals in params.items()
                for v in vals
            )
            payload = smart_search(parsed.path + "?" + clean, query, fwd) if query else None
            if payload is not None:
                data = json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

        upstream, script = self._upstream()
        req = urllib.request.Request(upstream + self.path, data=body, method=method)
        for key, value in self.headers.items():
            # لا نطلب ضغطاً من الخلف: نحتاج جسم HTML صريحاً لحقن سكربت التسمية
            if key.lower() not in HOP | {"accept-encoding"}:
                req.add_header(key, value)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                ctype = resp.headers.get("Content-Type", "")
                if method == "GET" and ("application/json" in ctype) and ("/api/v1/" in parsed.path):
                    content = resp.read()
                    try:
                        payload = json.loads(content.decode())
                        filter_future(payload)
                        content = json.dumps(payload, ensure_ascii=False).encode()
                    except Exception:
                        pass
                    self.send_response(resp.status)
                    for key, value in resp.headers.items():
                        if key.lower() not in HOP:
                            self.send_header(key, value)
                    self.send_header("Content-Length", str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                elif method == "GET" and "text/html" in ctype:
                    content = resp.read().replace(b"</body>", script + b"</body>", 1)
                    self.send_response(resp.status)
                    for key, value in resp.headers.items():
                        if key.lower() not in HOP:
                            self.send_header(key, value)
                    self.send_header("Content-Length", str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                else:
                    # بث مباشر للفيديو والملفات الكبيرة بدل تحميلها كاملة في الذاكرة
                    self.send_response(resp.status)
                    for key, value in resp.headers.items():
                        if key.lower() not in HOP:
                            self.send_header(key, value)
                    length = resp.headers.get("Content-Length")
                    if length:
                        self.send_header("Content-Length", length)
                    self.end_headers()
                    try:
                        while True:
                            chunk = resp.read(262144)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
        except urllib.error.HTTPError as exc:
            content = exc.read()
            self.send_response(exc.code)
            for key, value in exc.headers.items():
                if key.lower() not in HOP:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception:  # noqa: BLE001
            self.send_error(502, "upstream unavailable")

    def do_GET(self):
        self._proxy("GET")

    def _future_block(self, body: bytes) -> bool:
        try:
            payload = json.loads(body.decode() or "{}")
            media_type = payload.get("mediaType")
            media_id = payload.get("mediaId")
            if media_type in ("movie", "tv") and media_id:
                _key = ""
                try:
                    _key = json.load(open("/opt/media-stack/config/jellyseerr/settings.json"))["main"]["apiKey"]
                except Exception:
                    _key = ""
                with urllib.request.urlopen(
                        urllib.request.Request(f"{UPSTREAM}/api/v1/{media_type}/{media_id}",
                                               headers={"X-Api-Key": _key}), timeout=20) as resp:
                    detail = json.loads(resp.read())
                date = (detail.get("releaseDate") or detail.get("firstAirDate") or "")[:10]
                import datetime as _dt
                if date and date > _dt.date.today().isoformat():
                    self._json({"message": f"هذا العمل لم يصدر بعد. سيُتاح للتجهيز في {date}."}, 409)
                    return True
        except Exception:
            return False
        return False

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/api/v1/request":
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            if self._future_block(body):
                return
            self._prefetched_body = body
            self._proxy("POST")
            return
        if parsed.path == "/flixy/psave":
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads((self.rfile.read(length) if length else b"{}").decode() or "{}")
                fx.progress_set(self._user_email(), str(payload.get("item", "")),
                                float(payload.get("pos") or 0), float(payload.get("dur") or 0))
                self._json({"ok": True})
            except Exception:
                self._json({"ok": False}, 400)
            return
        if parsed.path == "/flixy/remove":
            if not self._session_ok():
                self._json({"error": "auth"}, 401)
                return
            kind, tmdb = fx._tmdb_param(parsed.query)
            ok = fx.remove_item(kind, tmdb)
            self._json({"removed": ok}, 200 if ok else 404)
            return
        self._proxy("POST")

    def do_PUT(self):
        self._proxy("PUT")

    def do_PATCH(self):
        self._proxy("PATCH")

    def do_DELETE(self):
        self._proxy("DELETE")

    def do_HEAD(self):
        self._proxy("GET")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    Server(LISTEN, Handler).serve_forever()

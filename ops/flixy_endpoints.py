#!/usr/bin/env python3
"""نقاط Flixy الإضافية: حالة التجهيز، التحميل للجهاز، ومنصة أوفلاين.

تُركَّب على الوكيل (flixy_proxy.py) وتخدم:
  GET /flixy/progress?kind=movie|tv&tmdb=<id>   → نسبة التجهيز والوقت المتبقي ورابط التشغيل
  GET /flixy/dl?kind=movie|tv&tmdb=<id>         → الملف نفسه (بدعم Range) للتحميل على الجهاز
  GET /flixy/offline                            → صفحة أوفلاين (PWA) تشغّل ما حُمّل على الجهاز

كلها تتطلب جلسة Seerr صالحة (كوكي) — لا وصول مجهول.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV_PATH = Path("/opt/media-stack/.env")
RADARR = "http://127.0.0.1:7878"
SONARR = "http://127.0.0.1:8989"
SEERR = "http://127.0.0.1:5056"


def _env() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip()
    except OSError:
        pass
    return out


ENV = _env()


def _get(url: str, headers: dict | None = None, timeout: int = 20):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _arr(kind: str):
    if kind == "movie":
        return RADARR, ENV.get("RADARR_API_KEY", "")
    return SONARR, ENV.get("SONARR_API_KEY", "")


def _seerr_session(cookie: str) -> dict | None:
    """يتحقق من جلسة المستخدم عبر Seerr نفسه."""
    try:
        return _get(f"{SEERR}/api/v1/auth/me", {"Cookie": cookie, "Accept": "application/json"}, timeout=10)
    except Exception:  # noqa: BLE001
        return None


def _tmdb_param(query: str) -> tuple[str, int]:
    params = urllib.parse.parse_qs(query)
    kind = (params.get("kind") or ["movie"])[0]
    tmdb = int((params.get("tmdb") or ["0"])[0] or 0)
    return kind, tmdb


def progress_payload(kind: str, tmdb: int) -> dict:
    base, key = _arr(kind)
    headers = {"X-Api-Key": key}
    result = {"status": "unknown", "percent": 0, "eta": "", "title": "", "playUrl": "", "sizeLeft": 0}
    try:
        queue = _get(f"{base}/api/v3/queue?pageSize=250&includeMovie=true&includeSeries=true", headers)
    except Exception:  # noqa: BLE001
        queue = {"records": []}
    for record in queue.get("records", []):
        if kind == "movie":
            matched = (record.get("movie") or {}).get("tmdbId") == tmdb
        else:
            matched = (record.get("series") or {}).get("tvdbId") == tmdb
        if not matched:
            continue
        size = record.get("size") or 0
        left = record.get("sizeleft") or 0
        pct = round((1 - left / size) * 100, 1) if size else 0
        return {
            "status": record.get("status", "downloading"),
            "percent": pct,
            "eta": record.get("timeleft") or "",
            "title": record.get("title") or "",
            "playUrl": "",
            "sizeLeft": left,
        }
    # ليس في الطابور — هل الملف موجود؟
    try:
        if kind == "movie":
            rows = _get(f"{base}/api/v3/movie?tmdbId={tmdb}", headers)
            if rows and rows[0].get("hasFile"):
                result.update(status="available", percent=100, title=rows[0].get("title", ""))
        else:
            result.update(status="unknown")
    except Exception:  # noqa: BLE001
        pass
    return result


MOUNTS = {"/data/media": "/opt/media-stack/data/media", "/data/torrents": "/opt/media-stack/data/torrents"}


def host_path(path: str) -> str:
    """يحوّل مسار الحاوية إلى مسار السيرفر الحقيقي."""
    for inside, outside in MOUNTS.items():
        if path.startswith(inside):
            return outside + path[len(inside):]
    return path


def file_path(kind: str, tmdb: int) -> str | None:
    base, key = _arr(kind)
    headers = {"X-Api-Key": key}
    try:
        if kind == "movie":
            rows = _get(f"{base}/api/v3/movie?tmdbId={tmdb}", headers)
            if not rows or not rows[0].get("hasFile"):
                return None
            movie_id = rows[0]["id"]
            files = _get(f"{base}/api/v3/moviefile?movieId={movie_id}", headers)
            return host_path(files[0].get("path")) if files else None
        rows = _get(f"{base}/api/v3/series?tvdbId={tmdb}", headers)
        if not rows:
            return None
        episodes = _get(f"{base}/api/v3/episodefile?seriesId={rows[0]['id']}", headers)
        return host_path(episodes[0].get("path")) if episodes else None
    except Exception:  # noqa: BLE001
        return None


OFFLINE_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Flixy أوفلاين</title>
<style>
  :root{--paper:#F5F0E4;--ink:#13100E;--lemon:#C9FF4E}
  *{box-sizing:border-box}
  body{margin:0;background:var(--ink);color:var(--paper);font-family:system-ui,"Segoe UI",Tahoma,sans-serif}
  header{padding:20px 18px;border-bottom:1px solid #2a2622;display:flex;align-items:center;gap:10px}
  h1{font-size:22px;margin:0;font-weight:600}
  .dot{width:10px;height:10px;border-radius:50%;background:var(--lemon)}
  .hint{opacity:.6;font-size:13px;padding:10px 18px}
  ul{list-style:none;padding:0 14px;margin:0}
  li{background:#1c1916;border:1px solid #2a2622;border-radius:14px;padding:12px;margin:10px 0;display:flex;justify-content:space-between;align-items:center;gap:12px}
  button{background:var(--lemon);color:var(--ink);border:0;border-radius:10px;padding:8px 14px;font-weight:700;cursor:pointer}
  button.ghost{background:transparent;color:var(--paper);border:1px solid #3a3531}
  video{width:100%;max-height:70vh;background:#000;border-radius:12px;margin:10px 0}
  .empty{padding:40px 18px;text-align:center;opacity:.6}
</style>
</head>
<body>
<header><span class="dot"></span><h1>Flixy — مشاهدة أوفلاين</h1></header>
<p class="hint">هذه الصفحة تعمل بلا إنترنت. حمّل الملف من صفحة الفيلم («تحميل للجهاز») ثم أضفه هنا ليصبح داخل المنصة.</p>
<p style="padding:0 18px"><input id="pick" type="file" accept="video/*" style="color:#F5F0E4"><button id="add" style="margin-inline-start:8px">إضافة إلى المنصة</button></p>
<video id="player" controls playsinline hidden></video>
<ul id="list"></ul>
<p class="empty" id="empty">لا يوجد محتوى محمّل على هذا الجهاز بعد.</p>
<script>
const DB="flixy-offline", STORE="files";
function openDB(){return new Promise((res,rej)=>{const r=indexedDB.open(DB,1);r.onupgradeneeded=()=>r.result.createObjectStore(STORE);r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error);});}
async function all(){const db=await openDB();return new Promise((res)=>{const tx=db.transaction(STORE,"readonly");const rq=tx.objectStore(STORE).getAllKeys();rq.onsuccess=()=>{const keys=rq.result;const out=[];keys.forEach(k=>{const g=tx.objectStore(STORE).get(k);g.onsuccess=()=>out.push({key:k,blob:g.result});});setTimeout(()=>res(out),120);};});}
async function del(k){const db=await openDB();return new Promise(res=>{const tx=db.transaction(STORE,"readwrite");tx.objectStore(STORE).delete(k);tx.oncomplete=res;});}
async function play(blob){const v=document.getElementById("player");v.hidden=false;v.src=URL.createObjectURL(blob);v.play();window.scrollTo({top:0,behavior:"smooth"});}
async function render(){
  const items=await all(); const list=document.getElementById("list");
  list.innerHTML=""; document.getElementById("empty").hidden=items.length>0;
  items.forEach(it=>{
    const li=document.createElement("li");
    const size=(it.blob.size/1073741824).toFixed(2)+" GB";
    li.innerHTML='<div><div style="font-weight:600">'+it.key+'</div><div style="opacity:.6;font-size:13px">'+size+'</div></div>';
    const b=document.createElement("button"); b.textContent="تشغيل"; b.onclick=()=>play(it.blob);
    const d=document.createElement("button"); d.className="ghost"; d.textContent="حذف"; d.onclick=async()=>{await del(it.key);render();};
    const box=document.createElement("div"); box.style.display="flex"; box.style.gap="8px"; box.append(b,d);
    li.append(box); list.append(li);
  });
}
document.getElementById("pick").onchange=function(e){
  var f=e.target.files[0]; if(!f) return;
  openDB().then(function(db){ var tx=db.transaction("files","readwrite"); tx.objectStore("files").put(f,f.name); tx.oncomplete=function(){ load(); }; });
};
if("serviceWorker" in navigator){navigator.serviceWorker.register("/flixy/sw.js").catch(()=>{});}
document.getElementById("add").onclick=async()=>{
  const f=document.getElementById("pick").files[0]; if(!f) return;
  const db=await openDB();
  await new Promise(res=>{const tx=db.transaction(STORE,"readwrite");tx.objectStore(STORE).put(f,f.name);tx.oncomplete=res;});
  render();
};
render();
</script>
</body>
</html>"""

SW_JS = r"""const CACHE="flixy-offline-v2";
const SHELL=["/flixy/downloads","/flixy/offline"];
self.addEventListener("install", e=>{ e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", e=>{ e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k))))); self.clients.claim(); });
self.addEventListener("fetch", e=>{
  if(e.request.method!=="GET") return;
  const u=new URL(e.request.url);
  if(u.pathname==="/flixy/library.json"){
    // شبكة أولاً، ومن ثم نسخة مخزّنة
    e.respondWith(fetch(e.request).then(r=>{ const cp=r.clone(); caches.open(CACHE).then(c=>c.put(e.request,cp)); return r; })
      .catch(()=>caches.match(e.request)));
    return;
  }
  if(SHELL.indexOf(u.pathname)>-1){
    e.respondWith(fetch(e.request).catch(()=>caches.match(u.pathname)));
  }
});
"""


def remove_item(kind: str, tmdb: int) -> bool:
    base, key = _arr(kind)
    headers = {"X-Api-Key": key}
    try:
        if kind == "movie":
            rows = _get(f"{base}/api/v3/movie?tmdbId={tmdb}", headers)
            if not rows:
                return False
            req = urllib.request.Request(
                f"{base}/api/v3/movie/{rows[0]['id']}?deleteFiles=true&addImportExclusion=false",
                method="DELETE", headers=headers,
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status < 300
        rows = _get(f"{base}/api/v3/series?tvdbId={tmdb}", headers)
        if not rows:
            return False
        req = urllib.request.Request(
            f"{base}/api/v3/series/{rows[0]['id']}?deleteFiles=true&addImportExclusion=false",
            method="DELETE", headers=headers,
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status < 300
    except Exception:  # noqa: BLE001
        return False


# ── التحميل بجودة مناسبة للجوال (تحويل على الخادم) ──────────────
_JF = {"token": "", "at": 0.0}
JELLYFIN = "http://127.0.0.1:8096"


def jf_token(force: bool = False) -> str:
    import time as _t
    if not force and _JF["token"] and _t.time() - _JF["at"] < 1800:
        return _JF["token"]
    body = json.dumps({
        "Username": ENV.get("JELLYFIN_ADMIN_USER", "admin"),
        "Pw": ENV.get("JELLYFIN_ADMIN_PASS", ""),
    }).encode()
    req = urllib.request.Request(
        f"{JELLYFIN}/Users/AuthenticateByName", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": 'MediaBrowser Client="flixy", Device="proxy", DeviceId="flixy-proxy", Version="1.0"'},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        token = json.loads(resp.read())["AccessToken"]
    _JF.update(token=token, at=_t.time())
    return token


def jf_find_item(title: str) -> str | None:
    """يبحث عن معرّف العنصر في Jellyfin بعنوان الفيلم."""
    token = jf_token()
    clean = re.sub(r"\(\d{4}\)", "", title or "").strip()
    term = urllib.parse.quote(clean[:60])
    req = urllib.request.Request(
        f"{JELLYFIN}/Items?Recursive=true&IncludeItemTypes=Movie,Episode&Limit=3&SearchTerm={term}",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        items = json.loads(resp.read()).get("Items", [])
    return items[0]["Id"] if items else None


def transcode_public(item_id: str, height: str = "720") -> str:
    token = jf_token()
    bitrate = "1800000" if height == "720" else "4000000"
    return (
        f"{PUBLIC_JF}/videos/{item_id}/stream.mp4?static=false&videoCodec=h264&audioCodec=aac"
        f"&maxHeight={height}&videoBitrate={bitrate}&audioBitrate=128000&api_key={token}"
    )


def transcode_url(item_id: str, quality: str) -> str:
    height = "720" if quality == "720" else "1080"
    bitrate = "1800000" if quality == "720" else "4000000"
    token = jf_token()
    return (
        f"{JELLYFIN}/videos/{item_id}/stream.mp4?static=false&videoCodec=h264&audioCodec=aac"
        f"&maxHeight={height}&videoBitrate={bitrate}&audioBitrate=128000&api_key={token}"
    )


# ── المكتبة: تجهيز + جاهز، مع التقدم لكل عنصر ─────────────────
def library_payload() -> list[dict]:
    out: list[dict] = []
    # قيد التنزيل
    for kind, base, key_name in (("movie", RADARR, "RADARR_API_KEY"), ("tv", SONARR, "SONARR_API_KEY")):
        key = ENV.get(key_name, "")
        if not key:
            continue
        headers = {"X-Api-Key": key}
        try:
            queue = _get(f"{base}/api/v3/queue?pageSize=100&includeMovie=true&includeSeries=true", headers)
        except Exception:  # noqa: BLE001
            queue = {"records": []}
        for record in queue.get("records", []):
            media = record.get("movie") or record.get("series") or {}
            size = record.get("size") or 0
            left = record.get("sizeleft") or 0
            out.append({
                "kind": kind,
                "title": media.get("title") or record.get("title", ""),
                "year": media.get("year"),
                "tmdb": media.get("tmdbId"),
                "status": "downloading",
                "percent": round((1 - left / size) * 100, 1) if size else 0,
                "eta": record.get("timeleft") or "",
                "sizeLeft": left,
                "poster": ((media.get("images") or [{}])[0].get("remoteUrl") or ""),
                "sizeonDisk": 0,
            })
        # الجاهز
        try:
            items = _get(f"{base}/api/v3/movie" if kind == "movie" else f"{base}/api/v3/series", headers) or []
        except Exception:  # noqa: BLE001
            items = []
        for item in items:
            if not item.get("hasFile"):
                continue
            out.append({
                "kind": kind,
                "title": item.get("title", ""),
                "year": item.get("year"),
                "tmdb": item.get("tmdbId") or item.get("tvdbId"),
                "status": "available",
                "percent": 100,
                "eta": "",
                "sizeLeft": 0,
                "poster": ((item.get("images") or [{}])[0].get("remoteUrl") or ""),
                "sizeonDisk": item.get("sizeOnDisk") or 0,
            })
    # أضف ما هو موجود في Jellyfin وليس في Radarr/Sonarr (مكتبة مُدارة يدوياً)
    try:
        token = jf_token()
        req = urllib.request.Request(
            f"{JELLYFIN}/Items?Recursive=true&IncludeItemTypes=Movie,Series&Fields=Path,ProductionYear&Limit=500",
            headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            items = json.loads(resp.read()).get("Items", [])
        known = {(row["title"] or "").lower() for row in out}
        arr_folders = []
        for row in out:
            folder = (row.get("title") or "").lower()
            if folder:
                arr_folders.append(folder)
        for item in items:
            title = item.get("Name") or ""
            path = (item.get("Path") or "").lower()
            if title.lower() in known:
                continue
            # تجاهل العنصر إن كان مجلد Radarr/Sonarr نفسه (نفس المحتوى باسم عربي)
            if any(f and f in path for f in arr_folders):
                continue
            out.append({
                "kind": "tv" if item.get("Type") == "Series" else "movie",
                "title": title,
                "year": item.get("ProductionYear"),
                "tmdb": 0,
                "status": "available",
                "percent": 100,
                "eta": "",
                "sizeLeft": 0,
                "poster": "",
                "sizeonDisk": 0,
            })
    except Exception:  # noqa: BLE001
        pass
    return out


LIBRARY_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>المكتبة — Flixy</title>
<style>
:root{--lemon:#C9FF4E;--paper:#F5F0E4;--ink:#13100E}
*{box-sizing:border-box}
body{margin:0;background:var(--ink);color:var(--paper);font-family:system-ui,"Segoe UI",Tahoma,sans-serif}
header{padding:20px;border-bottom:1px solid #26221f;display:flex;gap:10px;align-items:center;justify-content:space-between}
h1{font-size:21px;margin:0;font-weight:600}
.dot{width:9px;height:9px;border-radius:50%;background:var(--lemon);display:inline-block;margin-inline-end:10px}
.offline{font-size:12px;background:#3a2a12;color:#ffd591;padding:6px 12px;border-radius:999px;display:none}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:18px;padding:20px}
.card{position:relative;border-radius:18px;overflow:hidden;background:#1a1714;border:1px solid #2a2521;cursor:pointer;transition:transform .15s ease,box-shadow .15s ease}
.card:hover{transform:translateY(-3px);box-shadow:0 14px 34px rgba(0,0,0,.5)}
.cover{position:relative;aspect-ratio:16/9;background:#111}
.cover img{width:100%;height:100%;object-fit:cover;display:block}
.cover::after{content:"";position:absolute;inset:0;background:linear-gradient(transparent 30%,rgba(10,8,7,.92))}
.playbig{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;z-index:3}
.playbig span{width:74px;height:74px;border-radius:50%;background:var(--lemon);color:var(--ink);
  display:flex;align-items:center;justify-content:center;font-size:28px;box-shadow:0 10px 30px rgba(0,0,0,.55)}
.info{position:absolute;inset-inline:0;bottom:0;padding:14px;z-index:4}
.title{font-weight:700;font-size:15px}
.sub{font-size:12px;opacity:.75;margin-top:3px}
.progress{padding:14px}
.bar{height:8px;background:#2c2824;border-radius:99px;overflow:hidden;margin:8px 0}
.fill{height:100%;background:var(--lemon)}
.row{display:flex;justify-content:space-between;font-size:12px;opacity:.8}
.actions{display:flex;gap:8px;padding:0 14px 14px}
.mini{font-size:11px;padding:5px 10px;border-radius:8px;border:1px solid #3a3430;background:transparent;color:#cfc8bd;cursor:pointer;text-decoration:none}
.mini.danger{color:#ff8f8f;border-color:#5a2d2d}
.empty{padding:70px 20px;text-align:center;opacity:.6}
</style></head>
<body>
<header><h1><span class="dot"></span>المكتبة</h1><span style="font-size:12px;opacity:.6;margin-inline-start:10px">كل ما هو متاح للجميع</span>
<div style="display:flex;gap:10px;align-items:center">
  <span class="offline" id="off">أوفلاين — تعرض ما هو محمّل على جهازك</span>
  <input id="pick" type="file" accept="video/*" hidden>
  <button class="mini" onclick="document.getElementById('pick').click()">إضافة ملف من الجهاز</button>
</div></header>
<div class="grid" id="grid"></div>
<p class="empty" id="empty" hidden>لا يوجد محتوى بعد — ابدأ بالتجهيز من صفحة الاستكشاف.</p>
<script>
var CACHE_KEY="flixy_library_cache";
function gb(b){ return (b/1073741824).toFixed(1)+" جيجا"; }
function fmtEta(t){ if(!t) return ""; var m=t.match(/(?:(\d+)\.)?(\d{2}):(\d{2}):(\d{2})/); if(!m) return t;
  var h=+m[2], mi=+m[3]; return (h?h+" ساعة ":"")+(mi?mi+" دقيقة":"")||"أقل من دقيقة"; }
function playUrl(t){ return "https://watchflixy.qutb.dev/web/#/search?query="+encodeURIComponent(t); }
function render(items, cached){
  var g=document.getElementById("grid"); g.innerHTML="";
  document.getElementById("empty").hidden = items.length>0;
  document.getElementById("off").style.display = navigator.onLine? "none":"inline-block";
  items.forEach(function(it){
    var c=document.createElement("div"); c.className="card";
    var ready = it.status==="available";
    if(ready){
      c.onclick=function(){ location.href = (it.kind==="tv")
        ? "/flixy/series?q="+encodeURIComponent(it.title)
        : "/flixy/play?q="+encodeURIComponent(it.title)+(it.tmdb?("&tmdb="+it.tmdb):""); };
      c.innerHTML='<div class="cover">'+(it.poster?'<img src="'+it.poster+'" alt="">':'')+
        '<div class="playbig"><span><i style="width:0;height:0;border-left:20px solid #13100E;border-top:13px solid transparent;border-bottom:13px solid transparent;display:block;margin-left:6px;direction:ltr"></i></span></div>'+
        '<div class="info"><div class="title">'+it.title+(it.year?' ('+it.year+')':'')+'</div>'+
        '<div class="sub">'+gb(it.sizeonDisk||0)+' · اضغط للتشغيل</div></div></div>'+
        '<div class="actions">'+
          '<a class="mini" href="'+(it.tmdb? "/flixy/dl?kind="+it.kind+"&tmdb="+it.tmdb : "/flixy/play?q="+encodeURIComponent(it.title))+'">'+(it.tmdb?"تحميل":"تشغيل")+'</a>'+
          '<a class="mini" href="/flixy/dl?kind='+it.kind+'&tmdb='+it.tmdb+'&q=1080" onclick="event.stopPropagation()">1080p</a>'+
          '<span class="mini danger" onclick="event.stopPropagation();remove('+it.kind+','+it.tmdb+',this)">حذف</span>'+
        '</div>';
    } else {
      c.innerHTML='<div class="cover">'+(it.poster?'<img src="'+it.poster+'" alt="">':'')+
        '<div class="info"><div class="title">'+it.title+(it.year?' ('+it.year+')':'')+'</div></div></div>'+
        '<div class="progress"><div class="row"><span>جاري التجهيز</span><strong>'+it.percent+'%</strong></div>'+
        '<div class="bar"><div class="fill" style="width:'+it.percent+'%"></div></div>'+
        '<div class="row"><span>متبقٍ '+fmtEta(it.eta)+'</span><span>'+gb(it.sizeLeft)+'</span></div></div>';
    }
    g.append(c);
  });
}
function remove(kind,tmdb,el){
  if(!confirm("حذف هذا المحتوى من الخادم؟")) return;
  fetch("/flixy/remove?kind="+kind+"&tmdb="+tmdb,{method:"POST",credentials:"include"})
    .then(function(r){ if(r.ok){ el.closest(".card").remove(); } else { alert("تعذّر الحذف"); } });
}
// ── ملفات محمّلة على هذا الجهاز (تعمل بلا إنترنت) ──
function openDB(){return new Promise(function(res,rej){var r=indexedDB.open("flixy-offline",1);r.onupgradeneeded=function(){r.result.createObjectStore("files");};r.onsuccess=function(){res(r.result);};r.onerror=function(){rej(r.error);};});}
function localFiles(){
  return openDB().then(function(db){return new Promise(function(res){
    var tx=db.transaction("files","readonly"), store=tx.objectStore("files"), out=[];
    var rq=store.openCursor();
    rq.onsuccess=function(e){var cur=e.target.result; if(cur){out.push({key:cur.key,blob:cur.value}); cur.continue();} else {res(out);}};
    rq.onerror=function(){res([]);};
  });}).catch(function(){return [];});
}
function playLocal(blob){
  var v=document.getElementById("localplayer");
  if(!v){ v=document.createElement("video"); v.id="localplayer"; v.controls=true; v.style.cssText="position:fixed;inset:0;width:100%;height:100%;background:#000;z-index:99";
    v.onclick=function(e){ if(e.target===v){ v.pause(); v.remove(); } }; document.body.appendChild(v); }
  v.src=URL.createObjectURL(blob); v.play();
}
function renderLocal(files){
  if(!files.length) return;
  var g=document.getElementById("grid");
  var h=document.createElement("div"); h.style.cssText="grid-column:1/-1;padding:6px 2px;font-size:13px;opacity:.65"; h.textContent="على هذا الجهاز"; 
  g.appendChild(h);
  files.forEach(function(f){
    var c=document.createElement("div"); c.className="card";
    c.onclick=function(){ playLocal(f.blob); };
    c.innerHTML='<div class="cover"><div class="playbig"><span><i style="width:0;height:0;border-left:20px solid #13100E;border-top:13px solid transparent;border-bottom:13px solid transparent;display:block;margin-left:6px;direction:ltr"></i></span></div>'+
      '<div class="info"><div class="title">'+f.key+'</div><div class="sub">'+(f.blob.size/1073741824).toFixed(2)+' جيجا · يعمل بدون إنترنت</div></div></div>';
    g.appendChild(c);
  });
}
function load(){
  fetch("/flixy/library.json",{credentials:"include",cache:"no-store"})
    .then(function(r){ if(!r.ok) throw new Error("auth"); return r.json(); })
    .then(function(items){ try{localStorage.setItem(CACHE_KEY,JSON.stringify(items));}catch(e){} render(items,false); return localFiles().then(renderLocal); })
    .catch(function(){
      var cached=[]; try{ cached=JSON.parse(localStorage.getItem(CACHE_KEY)||"[]"); }catch(e){}
      render(cached,true); localFiles().then(renderLocal);
    });
}
function precache(){
  if(!("caches" in window)) return;
  caches.open("flixy-offline-v2").then(function(c){
    c.add("/flixy/downloads").catch(function(){});
    c.add("/flixy/library.json").catch(function(){});
  });
}
document.getElementById("pick").onchange=function(e){
  var f=e.target.files[0]; if(!f) return;
  openDB().then(function(db){ var tx=db.transaction("files","readwrite"); tx.objectStore("files").put(f,f.name); tx.oncomplete=function(){ load(); }; });
};
if("serviceWorker" in navigator){
  navigator.serviceWorker.register("/flixy/sw.js",{scope:"/flixy/"}).then(function(r){ r.update(); }).catch(function(){});
  navigator.serviceWorker.ready.then(precache).catch(function(){});
}
precache();
load(); setInterval(load, 12000);
window.addEventListener("online", load);
</script></body></html>"""


# ── مشغّل Flixy: تشغيل داخل المنصة (لا تحويل لمنصة أخرى) ─────────
PLAY_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>تشغيل — Flixy</title>
<style>
:root{--lemon:#C9FF4E;--paper:#F5F0E4;--ink:#13100E}
*{box-sizing:border-box}
body{margin:0;background:var(--ink);color:var(--paper);font-family:system-ui,"Segoe UI",Tahoma,sans-serif}
.top{display:flex;align-items:center;gap:12px;padding:16px 20px;border-bottom:1px solid #26221f}
.top a{color:var(--paper);text-decoration:none;opacity:.7;font-size:14px}
.wrap{padding:16px}
video{width:100%;max-height:78vh;background:#000;border-radius:14px;display:block}
.ctrl{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}
select,button{background:#1c1916;color:var(--paper);border:1px solid #332e29;border-radius:10px;padding:8px 12px;font-size:13px}
.err{padding:40px;text-align:center;opacity:.7}
</style></head>
<body>
<div class="top"><a href="/flixy/downloads">→ المكتبة</a><strong id="ttl">تشغيل</strong></div>
<div class="wrap">
  <video id="v" controls playsinline crossorigin="anonymous"></video>
  <div class="ctrl">
    <label style="font-size:12px;opacity:.6">الترجمة</label>
    <select id="subs"><option value="">بدون</option></select>
    <span style="font-size:12px;opacity:.65">تزامن النص</span>
    <button id="minus">−0.5 ث</button>
    <button id="plus">+0.5 ث</button>
    <button id="reset">تصفير</button>
    <span id="off" style="font-size:12px;opacity:.8">0.0 ث</span>
    <button id="prev">⟶ الحلقة السابقة</button>
    <button id="next">الحلقة التالية ⟵</button>
    <button id="dl">تحميل على جهازي</button>
    <div id="resume" style="font-size:12px;opacity:.7;margin-top:6px"></div>
  </div>
</div>
<script>
var q=new URLSearchParams(location.search), item=q.get("item")||"", title=q.get("q")||"";
var v=document.getElementById("v");
var curItem="";
if(title) document.getElementById("ttl").textContent=title;
document.title=(title||"تشغيل")+" — Flixy";
function startStream(it){
  curItem=it;
  v.src="/flixy/stream?item="+encodeURIComponent(it);
  setTimeout(function(){ if(v.videoWidth===0 && !v.getAttribute("data-fb")){ v.setAttribute("data-fb","1"); v.src="/flixy/tstream?item="+encodeURIComponent(curItem)+"&h=720"; v.play().catch(function(){}); } }, 6000);
  loadTracks(it);
}
function loadTracks(it){
  fetch("/flixy/tracks?item="+encodeURIComponent(it),{credentials:"include"}).then(r=>r.json()).then(applyTracks).catch(function(){});
}
if(item){ startStream(item); v.muted=false; setTimeout(function(){ v.play().catch(function(){}); }, 600); }
else if(title){ fetch("/flixy/resolve?q="+encodeURIComponent(title)+(q.get("tmdb")?("&tmdb="+q.get("tmdb")):""),{credentials:"include"}).then(r=>r.json()).then(function(d){ if(d.item) startStream(d.item); }); }
function applyTracks(d){
  var sel=document.getElementById("subs");
  (d.subtitles||[]).forEach(function(s,i){
    var o=document.createElement("option");
    o.value=s.url; o.dataset.code=s.code||""; o.textContent=(s.language||"؟")+(s.title?(" — "+s.title):"");
    sel.append(o);
  });
  // ── مزامنة النص: إزاحة زمنية محفوظة ──
  var seriesKey="flixy_off_"+(title.split(" - الحلقة")[0]||"general");
  var offset=0;
  try{ offset=parseFloat(localStorage.getItem(seriesKey)||localStorage.getItem("flixy_off")||"0")||0; }catch(e){}
  var currentUrl="";
  function shiftVtt(text, seconds){
    if(!seconds) return text;
    function pad(n,w){ n=Math.max(0,n); return String(Math.floor(n)).padStart(w,"0"); }
    function shift(ts){
      var m=ts.match(/(\d+):(\d+):(\d+)[.,](\d+)/); if(!m) return ts;
      var total=(+m[1])*3600+(+m[2])*60+(+m[3])+(+m[4])/1000 + seconds;
      if(total<0) total=0;
      var h=Math.floor(total/3600), mi=Math.floor((total%3600)/60), s=Math.floor(total%60), ms=Math.round((total-Math.floor(total))*1000);
      return pad(h,2)+":"+pad(mi,2)+":"+pad(s,2)+"."+pad(ms,3);
    }
    return text.replace(/(\d\d:\d\d:\d\d[.,]\d\d\d)\s*-->\s*(\d\d:\d\d:\d\d[.,]\d\d\d)/g, function(_,a,b){
      return shift(a)+" --> "+shift(b);
    });
  }
  function applySub(){
    v.querySelectorAll("track").forEach(t=>t.remove());
    if(!currentUrl) return;
    fetch(currentUrl,{credentials:"include"}).then(r=>r.text()).then(function(txt){
      var shifted=shiftVtt(txt, offset);
      var blob=new Blob([shifted],{type:"text/vtt;charset=utf-8"});
      var t=document.createElement("track");
      t.kind="subtitles"; t.label="ترجمة"; t.srclang="ar"; t.src=URL.createObjectURL(blob); t.default=true;
      v.appendChild(t);
      setTimeout(function(){ if(v.textTracks[0]) v.textTracks[0].mode="showing"; },200);
    }).catch(function(){});
  }
  function renderOffset(){
    var el=document.getElementById("off");
    if(el) el.textContent=(offset>0?"+":"")+offset.toFixed(1)+" ث";
  }
  function setOffset(delta){
    offset=Math.round((offset+delta)*10)/10;
    try{ localStorage.setItem(seriesKey,String(offset)); localStorage.setItem("flixy_off",String(offset)); }catch(e){}
    renderOffset(); applySub();
  }
  sel.onchange=function(){
    var opt=sel.options[sel.selectedIndex];
    if(opt){ try{ localStorage.setItem("flixy_sub", opt.dataset.code||opt.value); }catch(e){} }
    currentUrl=sel.value||"";
    applySub();
  };
  document.getElementById("minus").onclick=function(){ setOffset(-0.5); };
  document.getElementById("plus").onclick=function(){ setOffset(0.5); };
  document.getElementById("reset").onclick=function(){ offset=0; try{ localStorage.setItem(seriesKey,"0"); }catch(e){} renderOffset(); applySub(); };
  renderOffset();
  // طبّق التفضيل المحفوظ، وإلا العربية
  var saved=null; try{ saved=localStorage.getItem("flixy_sub"); }catch(e){}
  var pick=null;
  if(saved){ pick=[...sel.options].find(o=>(o.dataset.code||o.value)===saved); }
  if(!pick){ pick=[...sel.options].find(o=>/ar|عرب/.test(o.textContent)); }
  if(pick){ sel.value=pick.value; sel.onchange(); }
}
function fallback(){
  if(v.videoWidth>0) return;
  var b=document.getElementById("fb");
  if(b) return;
  b=document.createElement("button");
  b.id="fb"; b.textContent="تشغيل بنسخة متوافقة (تحويل)";
  b.style.cssText="margin-top:10px";
  b.onclick=function(){ v.src="/flixy/tstream?item="+encodeURIComponent(curItem)+"&h=720"; v.play(); b.remove(); };
  document.querySelector(".ctrl").appendChild(b);
}
// ── حفظ التقدم واستئناف المشاهدة ──
var saving=false;
function saveProgress(){
  if(!curItem || !v.duration) return;
  saving=true;
  fetch("/flixy/psave",{method:"POST",credentials:"include",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({item:curItem,pos:v.currentTime,dur:v.duration})})
    .catch(function(){}).then(function(){ saving=false; });
}
setInterval(function(){ if(!v.paused) saveProgress(); }, 5000);
window.addEventListener("beforeunload", saveProgress);
v.addEventListener("pause", saveProgress);
v.addEventListener("ended", function(){ fetch("/flixy/psave",{method:"POST",credentials:"include",headers:{"Content-Type":"application/json"},body:JSON.stringify({item:curItem,pos:v.duration,dur:v.duration})}); });

function fmt(t){ var m=Math.floor(t/60), s=Math.floor(t%60); return m+":"+String(s).padStart(2,"0"); }
function resumeFrom(){
  if(!curItem) return;
  fetch("/flixy/pget?item="+encodeURIComponent(curItem),{credentials:"include"})
    .then(function(r){ return r.ok? r.json(): null; })
    .then(function(d){
      if(!d || !d.pos || d.pos<15) return;
      if(!v.duration || d.pos >= v.duration-20) return;
      window.__resumePos=d.pos;
      function applyResume(){
        if(!window.__resumePos) return;
        try{ v.currentTime=window.__resumePos; }catch(e){}
        var el=document.getElementById("resume");
        if(el) el.textContent="تم الاستئناف من "+fmt(window.__resumePos);
        window.__resumePos=null;
      }
      if(v.readyState>=2) applyResume(); else v.addEventListener("canplay", applyResume, {once:true});
    }).catch(function(){});
}
v.addEventListener("loadedmetadata", resumeFrom);
setTimeout(resumeFrom, 2500);

// ── التنقل بين الحلقات ──
function seriesCtx(){
  var m=(title||"").match(/^(.*?)\s*-\s*الحلقة\s*(\d+)/);
  return m ? {name:m[1], num:parseInt(m[2])} : null;
}
function goEpisode(delta){
  var ctx=seriesCtx(); if(!ctx) return;
  fetch("/flixy/episodes?q="+encodeURIComponent(ctx.name),{credentials:"include"})
    .then(function(r){ return r.ok? r.json(): null; })
    .then(function(d){
      var eps=(d&&d.episodes)||[];
      var target=eps.find(function(e){ return e.number===ctx.num+delta; });
      if(target) location.href="/flixy/play?item="+encodeURIComponent(target.id)+"&q="+encodeURIComponent(ctx.name+" - الحلقة "+target.number);
    });
}
document.getElementById("prev").onclick=function(){ goEpisode(-1); };
document.getElementById("next").onclick=function(){ goEpisode(1); };

document.getElementById("dl").onclick=function(){ location.href="/flixy/dlq?q="+encodeURIComponent(title); };
</script></body></html>"""


PUBLIC_JF = "https://watchflixy.qutb.dev"


def jf_item_stream(item_id: str, public: bool = True) -> str:
    token = jf_token()
    base = PUBLIC_JF if public else JELLYFIN
    return f"{base}/Videos/{item_id}/stream?static=true&api_key={token}"


def jf_tracks(item_id: str) -> dict:
    token = jf_token()
    req = urllib.request.Request(
        f"{JELLYFIN}/Items/{item_id}/PlaybackInfo?UserId=" + _jf_user_id(token),
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        info = json.loads(resp.read())
    sources = info.get("MediaSources") or []
    subs = []
    if sources:
        source = sources[0]
        msid = source.get("Id")
        for stream in source.get("MediaStreams", []):
            if stream.get("Type") != "Subtitle":
                continue
            index = stream.get("Index")
            lang = stream.get("Language") or ""
            subs.append({
                "language": "العربية" if lang.startswith("ar") else (stream.get("DisplayLanguage") or lang),
                "title": stream.get("Title") or stream.get("DisplayTitle") or "",
                "url": f"/flixy/sub?item={item_id}&ms={msid}&index={index}",
                "code": lang,
            })
    return {"subtitles": subs}


_JF_UID = {"id": ""}


def _jf_user_id(token: str) -> str:
    if _JF_UID["id"]:
        return _JF_UID["id"]
    req = urllib.request.Request(f"{JELLYFIN}/Users", headers={"Authorization": f'MediaBrowser Client="flixy", Version="1.0", Token="{token}"'})
    with urllib.request.urlopen(req, timeout=20) as resp:
        users = json.loads(resp.read())
    admin = next((u for u in users if u.get("Policy", {}).get("IsAdministrator")), users[0] if users else None)
    _JF_UID["id"] = admin["Id"] if admin else ""
    return _JF_UID["id"]


def jf_subtitle_url(item_id: str, msid: str, index: str) -> str:
    token = jf_token()
    return f"{JELLYFIN}/Videos/{item_id}/{msid}/Subtitles/{index}/Stream.vtt?api_key={token}"


def jf_item_file(title: str) -> str | None:
    """مسار الملف على قرص السيرفر عبر Jellyfin PlaybackInfo."""
    item_id = jf_find_item(title)
    if not item_id:
        return None
    token = jf_token()
    uid = _jf_user_id(token)
    req = urllib.request.Request(
        f"{JELLYFIN}/Items/{item_id}/PlaybackInfo?UserId={uid}",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        info = json.loads(resp.read())
    sources = info.get("MediaSources") or []
    if not sources:
        return None
    path = sources[0].get("Path") or ""
    return host_path(path) if path else None


def jf_original_file(title: str) -> str | None:
    """رابط تنزيل أصلي (attachment) من Jellyfin للعنوان المطلوب."""
    item_id = jf_find_item(title)
    if not item_id:
        return None
    token = jf_token()
    return f"{PUBLIC_JF}/Items/{item_id}/Download?api_key={token}"


SERIES_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>الحلقات — Flixy</title>
<style>
:root{--lemon:#C9FF4E;--paper:#F5F0E4;--ink:#13100E}
*{box-sizing:border-box}
body{margin:0;background:var(--ink);color:var(--paper);font-family:system-ui,"Segoe UI",Tahoma,sans-serif}
header{padding:18px 20px;border-bottom:1px solid #26221f;display:flex;gap:12px;align-items:center}
header a{color:var(--paper);text-decoration:none;opacity:.7;font-size:14px}
h1{font-size:20px;margin:0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px;padding:18px}
.ep{background:#1a1714;border:1px solid #2a2521;border-radius:12px;padding:14px;cursor:pointer;text-decoration:none;color:var(--paper);display:flex;align-items:center;gap:10px;transition:border-color .15s}
.ep:hover{border-color:var(--lemon)}
.num{width:42px;height:42px;border-radius:50%;background:#2a2521;display:flex;align-items:center;justify-content:center;font-weight:700;color:var(--lemon);flex:0 0 auto}
.meta{font-size:12px;opacity:.65}
</style></head>
<body>
<header><a href="/flixy/downloads">→ المكتبة</a><h1 id="ttl">الحلقات</h1></header>
<div class="grid" id="g"></div>
<script>
var q=new URLSearchParams(location.search).get("q")||"";
document.getElementById("ttl").textContent=q||"الحلقات";
document.title=(q||"الحلقات")+" — Flixy";
Promise.all([
  fetch("/flixy/episodes?q="+encodeURIComponent(q),{credentials:"include"}).then(r=>r.ok?r.json():{episodes:[]}),
  fetch("/flixy/pall",{credentials:"include"}).then(r=>r.ok?r.json():{}).catch(()=>({}))
]).then(function(res){
   var d=res[0], prog=res[1]||{};
   var g=document.getElementById("g");
   var lastWatched=null;
   (d.episodes||[]).forEach(function(e){
     var a=document.createElement("a");
     a.className="ep";
     a.href="/flixy/play?item="+encodeURIComponent(e.id)+"&q="+encodeURIComponent(q+" - الحلقة "+e.number);
     var p=prog[e.id]||null, pct=p&&p.dur?Math.min(100,Math.round(p.pos/p.dur*100)):0;
     var extra="";
     if(pct>0 && pct<97){
       extra='<div style="height:4px;background:#2a2521;border-radius:99px;margin-top:6px;overflow:hidden"><div style="height:100%;width:'+pct+'%;background:#C9FF4E"></div></div>'
             +'<div class="meta">متابعة من '+(Math.floor(p.pos/60))+':'+String(Math.floor(p.pos%60)).padStart(2,"0")+'</div>';
       if(!lastWatched || p.ts>lastWatched.ts) lastWatched={id:e.id,num:e.number,ts:p.ts};
     } else if(pct>=97){
       extra='<div class="meta" style="color:#C9FF4E">تمت المشاهدة ✓</div>';
     } else {
       extra='<div class="meta">'+(e.hasSubs?"عربي متوفر":"")+'</div>';
     }
     a.innerHTML='<span class="num">'+e.number+'</span><div style="flex:1"><div>'+(e.name||("الحلقة "+e.number))+'</div>'+extra+'</div>';
     g.appendChild(a);
   });
   if(lastWatched){
     var bar=document.createElement("div");
     bar.style.cssText="grid-column:1/-1;padding:6px 2px";
     bar.innerHTML='<a href="/flixy/play?item='+encodeURIComponent(lastWatched.id)+'&q='+encodeURIComponent(q+" - الحلقة "+lastWatched.num)+'" style="display:inline-flex;align-items:center;gap:10px;background:#C9FF4E;color:#13100E;font-weight:700;padding:12px 20px;border-radius:12px;text-decoration:none">▶ متابعة الحلقة '+lastWatched.num+'</a>';
     g.insertBefore(bar, g.firstChild);
   }
   if(!(d.episodes||[]).length) g.innerHTML='<div style="padding:20px;opacity:.6">لا حلقات.</div>';
 });
</script></body></html>"""


def jf_find_series(title: str) -> str | None:
    token = jf_token()
    term = urllib.parse.quote((title or "")[:60])
    req = urllib.request.Request(
        f"{JELLYFIN}/Items?Recursive=true&IncludeItemTypes=Series&Limit=3&SearchTerm={term}",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        items = json.loads(resp.read()).get("Items", [])
    return items[0]["Id"] if items else None


def series_episodes(title: str) -> dict:
    item_id = jf_find_series(title)
    if not item_id:
        return {"episodes": []}
    token = jf_token()
    uid = _jf_user_id(token)
    req = urllib.request.Request(
        f"{JELLYFIN}/Shows/{item_id}/Episodes?UserId={uid}&Fields=MediaStreams&Limit=500",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    episodes = []
    for ep in data.get("Items", []):
        streams = ep.get("MediaStreams") or []
        has_ar = any((s.get("Language") or "").startswith("ar") for s in streams if s.get("Type") == "Subtitle")
        episodes.append({
            "id": ep["Id"],
            "number": ep.get("IndexNumber") or 0,
            "name": ep.get("Name"),
            "hasSubs": has_ar,
        })
    episodes.sort(key=lambda e: e["number"])
    return {"episodes": episodes}


LANG_NAMES = {"ar": "العربية", "en": "English", "fr": "Français"}


def local_subtitles(item_id: str) -> list[dict]:
    """ترجماتنا الجانبية المحفوظة بجانب الملف (سريعة ومضمونة)."""
    token = jf_token()
    uid = _jf_user_id(token)
    req = urllib.request.Request(
        f"{JELLYFIN}/Items/{item_id}/PlaybackInfo?UserId={uid}",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        info = json.loads(resp.read())
    sources = info.get("MediaSources") or []
    if not sources:
        return []
    path = Path(host_path(sources[0].get("Path") or ""))
    out = []
    if not path.name:
        return out
    for candidate in sorted(path.parent.glob(path.stem + ".*.srt")):
        code = candidate.name[len(path.stem) + 1:-4].lower()
        out.append({
            "language": LANG_NAMES.get(code, code),
            "title": "",
            "code": code,
            "url": f"/flixy/sub?item={item_id}&code={code}",
        })
    return out


def local_subtitle_text(item_id: str, code: str) -> str | None:
    token = jf_token()
    uid = _jf_user_id(token)
    req = urllib.request.Request(
        f"{JELLYFIN}/Items/{item_id}/PlaybackInfo?UserId={uid}",
        headers={"Authorization": f'MediaBrowser Client="flixy", Device="proxy", Version="1.0", Token="{token}"'},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        info = json.loads(resp.read())
    sources = info.get("MediaSources") or []
    if not sources:
        return None
    path = Path(host_path(sources[0].get("Path") or ""))
    srt = path.parent / f"{path.stem}.{code}.srt"
    if not srt.exists():
        return None
    text = srt.read_text(encoding="utf-8", errors="ignore")
    text = text.replace("\r\n", "\n")
    import re as _re
    text = _re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", text)
    return "WEBVTT\n\n" + text


def _seerr_key() -> str:
    try:
        return json.load(open("/opt/media-stack/config/jellyseerr/settings.json"))["main"]["apiKey"]
    except Exception:  # noqa: BLE001
        return ""


def release_info(kind: str, tmdb: str) -> dict:
    try:
        with urllib.request.urlopen(
                urllib.request.Request(f"{SEERR}/api/v1/{kind}/{tmdb}",
                                       headers={"X-Api-Key": _seerr_key()}), timeout=20) as resp:
            data = json.loads(resp.read())
        date = (data.get("releaseDate") or data.get("firstAirDate") or "")[:10]
        import datetime as _dt
        return {"date": date, "coming": bool(date and date > _dt.date.today().isoformat())}
    except Exception:  # noqa: BLE001
        return {"date": "", "coming": False}


# ── حفظ التقدم ومتابعة المشاهدة ────────────────────────────────
PROGRESS_FILE = Path("/home/ubuntu/flixy-progress.json")


def _load_progress() -> dict:
    try:
        return json.loads(PROGRESS_FILE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save_progress_file(data: dict) -> None:
    try:
        PROGRESS_FILE.write_text(json.dumps(data, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        pass


def progress_set(user: str, item: str, position: float, duration: float) -> None:
    data = _load_progress()
    bucket = data.setdefault(user or "anon", {})
    if duration and position > duration - 20:
        bucket.pop(item, None)          # اكتمل
    else:
        bucket[item] = {"pos": round(position, 1), "dur": round(duration, 1), "ts": int(__import__("time").time())}
    _save_progress_file(data)


def progress_get(user: str, item: str) -> dict:
    return _load_progress().get(user or "anon", {}).get(item, {})


def progress_all(user: str) -> dict:
    return _load_progress().get(user or "anon", {})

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
            return files[0].get("path") if files else None
        rows = _get(f"{base}/api/v3/series?tvdbId={tmdb}", headers)
        if not rows:
            return None
        episodes = _get(f"{base}/api/v3/episodefile?seriesId={rows[0]['id']}", headers)
        return episodes[0].get("path") if episodes else None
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

SW_JS = r"""const CACHE="flixy-offline-v1";
self.addEventListener("install", e=>{ e.waitUntil(caches.open(CACHE).then(c=>c.addAll(["/flixy/offline"]))); self.skipWaiting(); });
self.addEventListener("activate", e=>self.clients.claim());
self.addEventListener("fetch", e=>{
  if(e.request.method!=="GET") return;
  e.respondWith(fetch(e.request).catch(()=>caches.match(e.request).then(r=>r||caches.match("/flixy/offline"))));
});
"""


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
    return out


LIBRARY_HTML = r"""<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>المكتبة — Flixy</title>
<style>
:root{--lemon:#C9FF4E;--paper:#F5F0E4;--ink:#13100E}
*{box-sizing:border-box}
body{margin:0;background:var(--ink);color:var(--paper);font-family:system-ui,"Segoe UI",Tahoma,sans-serif}
header{padding:18px;border-bottom:1px solid #2a2622;display:flex;gap:10px;align-items:center}
h1{font-size:20px;margin:0}
.dot{width:9px;height:9px;border-radius:50%;background:var(--lemon)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px;padding:18px}
.card{background:#1b1815;border:1px solid #2a2622;border-radius:16px;overflow:hidden;display:flex;flex-direction:column}
.poster{width:100%;aspect-ratio:16/9;object-fit:cover;background:#111}
.body{padding:12px;display:flex;flex-direction:column;gap:8px}
.title{font-weight:600;font-size:14px}
.meta{font-size:12px;opacity:.65}
.bar{height:8px;background:#2c2824;border-radius:99px;overflow:hidden}
.fill{height:100%;background:var(--lemon)}
.row{display:flex;justify-content:space-between;font-size:12px;opacity:.85}
.btns{display:flex;gap:8px;margin-top:4px}
a.btn,button.btn{flex:1;text-align:center;text-decoration:none;border-radius:10px;padding:8px;font-size:12px;font-weight:700;cursor:pointer;border:0}
.play{background:var(--lemon);color:var(--ink)}
.dl{background:transparent;color:var(--paper);border:1px solid #3a3531}
.empty{padding:60px 20px;text-align:center;opacity:.6}
</style></head>
<body>
<header><span class="dot"></span><h1>المكتبة</h1></header>
<div class="grid" id="grid"></div>
<p class="empty" id="empty" hidden>لا يوجد محتوى بعد — ابدأ بالتجهيز من صفحة الاستكشاف.</p>
<script>
function fmtEta(t){ if(!t) return ""; var m=t.match(/(?:(\d+)\.)?(\d{2}):(\d{2}):(\d{2})/); if(!m) return t;
  var d=+(m[1]||0),h=+m[2],mi=+m[3],o=[]; if(d)o.push(d+" يوم"); if(h)o.push(h+" ساعة"); if(mi)o.push(mi+" دقيقة"); return o.join(" و ")||"أقل من دقيقة"; }
function gb(b){ return (b/1073741824).toFixed(1)+" جيجا"; }
async function load(){
  const r=await fetch('/flixy/library.json',{credentials:'include'});
  if(!r.ok){ document.getElementById('empty').hidden=false; return; }
  const items=await r.json(); const g=document.getElementById('grid');
  g.innerHTML='';
  document.getElementById('empty').hidden = items.length>0;
  items.forEach(it=>{
    const c=document.createElement('div'); c.className='card';
    const poster=it.poster? '<img class="poster" src="'+it.poster+'" alt="">':'';
    let inner='';
    if(it.status==='downloading'){
      inner='<div class="row"><span>جاري التجهيز</span><span>'+it.percent+'%</span></div>'+
            '<div class="bar"><div class="fill" style="width:'+it.percent+'%"></div></div>'+
            '<div class="meta">متبقٍ '+fmtEta(it.eta)+' · '+gb(it.sizeLeft)+'</div>';
    } else {
      inner='<div class="row"><span>جاهز</span><span>'+gb(it.sizeonDisk||0)+'</span></div>'+
            '<div class="btns">'+
              '<a class="btn play" target="_blank" href="https://watchflixy.qutb.dev/web/#/search?query='+encodeURIComponent(it.title)+'">تشغيل</a>'+
              '<a class="btn dl" href="/flixy/dl?kind='+it.kind+'&tmdb='+it.tmdb+'">تحميل</a>'+
              '<a class="btn dl" href="/flixy/dl?kind='+it.kind+'&tmdb='+it.tmdb+'&q=1080">1080p</a>'+
            '</div>';
    }
    c.innerHTML=poster+'<div class="body"><div class="title">'+it.title+(it.year?' ('+it.year+')':'')+'</div>'+inner+'</div>';
    g.append(c);
  });
}
load(); setInterval(load, 10000);
</script></body></html>"""

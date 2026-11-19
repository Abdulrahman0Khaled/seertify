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


def rank_key(item: dict, query: str):
    titles = [item.get("title") or item.get("name") or "", item.get("originalTitle") or item.get("originalName") or ""]
    q = norm(query)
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


def smart_search(path: str, query: str, headers: dict | None = None) -> dict:
    first = call_upstream(path, headers)
    if not first:
        return {"page": 1, "totalPages": 0, "totalResults": 0, "results": []}
    results = list(first.get("results") or [])
    seen = {(r.get("mediaType"), r.get("id")) for r in results}

    if len(results) < 5:
        for variant in variants(query):
            data = call_upstream(
                f"/api/v1/search?query={urllib.parse.quote(variant, safe='')}&page=1", headers
            )
            for item in (data or {}).get("results", []):
                key = (item.get("mediaType"), item.get("id"))
                if key in seen:
                    continue
                seen.add(key)
                item["_via"] = variant
                results.append(item)

    results.sort(key=lambda item: (rank_key(item, query), 0 if "_via" not in item else 1))
    return {**first, "results": results[:40], "totalResults": max(first.get("totalResults") or 0, len(results))}


LABEL_SCRIPT = """
<script>
(function(){
  // استبدال دقيق للنص الظاهر فقط (وليس داخل الكلمات) — لا يمس أي محتوى آخر.
  var MAP={"طلب":"تجهيز","طلبات":"تجهيزات","طلب المزيد":"تجهيز المزيد","الطلب":"التجهيز","طلباتي":"تجهيزاتي"};
  function fix(node){
    if(node.nodeType===3){
      var t=node.nodeValue, k=t.trim();
      if(MAP[k]){
        node.nodeValue = t.replace(k, MAP[k]);
      }
    } else if(node.nodeType===1 && !/^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(node.tagName)){
      for(var i=0;i<node.childNodes.length;i++) fix(node.childNodes[i]);
    }
  }
  function boot(){
    fix(document.body);
    new MutationObserver(function(ms){
      ms.forEach(function(m){ m.addedNodes.forEach(fix); });
    }).observe(document.body,{childList:true,subtree:true});
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",boot); else boot();
})();
</script>
""".encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: D401 - صامت
        pass

    def _proxy(self, method: str):
        parsed = urllib.parse.urlsplit(self.path)
        body = None
        if method in ("POST", "PUT", "PATCH"):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""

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

        req = urllib.request.Request(UPSTREAM + self.path, data=body, method=method)
        for key, value in self.headers.items():
            # لا نطلب ضغطاً من الخلف: نحتاج جسم HTML صريحاً لحقن سكربت التسمية
            if key.lower() not in HOP | {"accept-encoding"}:
                req.add_header(key, value)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                content = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                if method == "GET" and "text/html" in ctype:
                    content = content.replace(b"</body>", LABEL_SCRIPT + b"</body>", 1)
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    if key.lower() not in HOP:
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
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

    def do_POST(self):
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

"""Bounded, site-scoped HTTP sessions for the public job portals.

Only these sessions opt into the loopback WARP proxy. Application-wide proxy,
DNS, routing, identity and AI clients are never changed.
"""
import hashlib
import json
import os
import re
import tempfile
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import requests

from tools.robots_check import allowed, has_undecodable_rule, is_robots_body


ROOT = Path(__file__).resolve().parent
HOSTS = {"tanqeeb": ("saudi.tanqeeb.com",), "bayt": ("www.bayt.com", "bayt.com"),
         "jadarat": ("jadarat.sa",)}
MAX_BODY = 4 * 1024 * 1024


class PortalFailure(RuntimeError):
    def __init__(self, code="SOURCE_RESPONSE_INVALID", status=502, *, provider="", retry_after=None):
        super().__init__("The public job source could not be read")
        self.code, self.status, self.provider = code, status, provider
        self.retry_after = retry_after

    def warning(self, portal):
        value = {"code": self.code, "status": self.status, "provider": self.provider or portal,
                 "message": "The public job source could not be read."}
        if self.retry_after is not None:
            value["retry_after"] = self.retry_after
        return value


def proxy_url(portal):
    enabled = os.environ.get("PORTAL_PROXY_ENABLED", "false").lower() in ("1", "true", "yes")
    selected = os.environ.get("PORTAL_PROXY_PORTALS", "tanqeeb,bayt,jadarat").split(",")
    if not enabled or portal not in [item.strip() for item in selected]:
        return ""
    value = os.environ.get("PORTAL_PROXY_URL", "http://127.0.0.1:40000").strip()
    try:
        parts = urlsplit(value)
        valid = (parts.scheme in ("http", "https") and parts.hostname in ("127.0.0.1", "localhost", "::1")
                 and parts.port and not parts.username and not parts.password and parts.path in ("", "/")
                 and not parts.query and not parts.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise PortalFailure("SOURCE_CONFIGURATION", 503, provider="warp_proxy")
    return value


def route_scope(portal):
    route = proxy_url(portal)
    return "search:portal:" + portal + ":" + hashlib.sha256((route or "direct").encode()).hexdigest()[:16]


def retry_delay(value):
    try:
        return max(1, min(86400, int(value)))
    except (ValueError, TypeError):
        try:
            return max(1, min(86400, int(parsedate_to_datetime(value).timestamp() - time.time())))
        except (ValueError, TypeError, OverflowError):
            return 30


class PortalHTTP:
    def __init__(self, portal):
        self.portal = portal
        self.hosts = HOSTS[portal]
        self.base = "https://" + self.hosts[0] + "/"
        self.proxy = proxy_url(portal)
        self.session = requests.Session()
        self.session.trust_env = False
        if self.proxy:
            self.session.proxies.update({"http": self.proxy, "https": self.proxy})
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Accept-Language": "ar,en;q=0.8"})
        self.robots = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.session.close()

    def safe_url(self, path):
        url = urljoin(self.base, str(path))
        try:
            parts = urlsplit(url)
            valid = (parts.scheme == "https" and parts.hostname in self.hosts and parts.port in (None, 443)
                     and not parts.username and not parts.password)
        except ValueError:
            valid = False
        if not valid:
            raise PortalFailure("SOURCE_URL_REJECTED", 400)
        return url

    def _cache_path(self, url):
        directory = Path(os.environ.get("PORTAL_HTTP_CACHE_DIR", ROOT / ".runtime/portal-http-cache"))
        digest = hashlib.sha256((self.proxy + "|" + url).encode()).hexdigest()
        return directory / (digest + ".json")

    def _cached(self, url):
        path = self._cache_path(url)
        try:
            if time.time() - path.stat().st_mtime > 300 or path.stat().st_size > MAX_BODY * 2:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("url") == url and isinstance(data.get("text"), str):
                return data["text"]
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _save(self, url, text):
        path = self._cache_path(url)
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as output:
                temporary = Path(output.name)
                os.fchmod(output.fileno(), 0o600)
                json.dump({"url": url, "text": text}, output, ensure_ascii=False)
            os.replace(temporary, path)
        except OSError:
            pass
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def _gate(self, url):
        host = urlsplit(url).hostname
        if host not in self.robots:
            status, text = self._request("GET", "https://" + host + "/robots.txt", gate=False,
                                         accepted=(404,))
            if status == 404:
                self.robots[host] = ""
            elif is_robots_body(text) and not has_undecodable_rule(text):
                self.robots[host] = text
            else:
                raise PortalFailure("SOURCE_ROBOTS_UNCONFIRMED", 503)
        parts = urlsplit(url)
        target = unquote(parts.path) + (("?" + parts.query) if parts.query else "")
        if any(not allowed(self.robots[host], agent, target) for agent in ("*", "Claude-User")):
            raise PortalFailure("SOURCE_ROBOTS_DISALLOWED", 403)

    def _request(self, method, path, *, payload=None, headers=None, gate=True, accepted=()):
        url = self.safe_url(path)
        for _ in range(4):
            if gate:
                self._gate(url)
            try:
                with self.session.request(method, url, json=payload, headers=headers, timeout=(3, 8),
                                          allow_redirects=False, stream=True) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        if method != "GET" or not response.headers.get("Location"):
                            raise PortalFailure()
                        url = self.safe_url(urljoin(url, response.headers["Location"]))
                        continue
                    status = response.status_code
                    if status >= 400 and status not in accepted:
                        code = {401: "SOURCE_UNAUTHORIZED", 403: "SOURCE_FORBIDDEN", 404: "SOURCE_NOT_FOUND",
                                429: "SOURCE_RATE_LIMITED", 503: "SOURCE_UNAVAILABLE"}.get(status, "SOURCE_ERROR")
                        raise PortalFailure(code, status, retry_after=retry_delay(response.headers.get("Retry-After"))
                                            if status == 429 else None)
                    body = bytearray()
                    started = time.monotonic()
                    for chunk in response.iter_content(65536):
                        body.extend(chunk)
                        if len(body) > MAX_BODY:
                            raise PortalFailure("SOURCE_PAYLOAD_TOO_LARGE", 413)
                        if time.monotonic() - started > 10:
                            raise PortalFailure("SOURCE_TIMEOUT", 504)
                    return status, bytes(body).decode("utf-8-sig", "replace")
            except requests.exceptions.ProxyError:
                raise PortalFailure("SOURCE_PROXY_UNAVAILABLE", 503, provider="warp_proxy") from None
            except requests.exceptions.Timeout:
                raise PortalFailure("SOURCE_TIMEOUT", 504) from None
            except requests.exceptions.RequestException:
                raise PortalFailure("SOURCE_NETWORK_ERROR", 502) from None
        raise PortalFailure("SOURCE_REDIRECT_LIMIT", 502)

    def text(self, path, *, static=False):
        url = self.safe_url(path)
        self._gate(url)
        if static:
            cached = self._cached(url)
            if cached is not None:
                return cached
        _, text = self._request("GET", url)
        if static:
            self._save(url, text)
        return text

    def json(self, path, *, payload=None, headers=None, static=False):
        if payload is None:
            text = self.text(path, static=static)
        else:
            _, text = self._request("POST", path, payload=payload, headers=headers)
        try:
            data = json.loads(text)
            if not isinstance(data, dict) or data.get("exception"):
                raise ValueError()
            return data
        except (ValueError, TypeError):
            raise PortalFailure() from None


def plain(value):
    import html
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()

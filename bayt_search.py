"""مُهايئ Bayt.com (السعودية) عبر فهرس Brave Search.

نفس مبدأ تنقيب: Bayt يرد 403 على كل طلب من عناوين مراكز البيانات، لكن فهرس
محرك البحث يحتوي صفحاته — بما فيها الإعلانات المفردة. وميزة Bayt أن عنوانه
المفهرس غني: «Accountant at شركة نجمة اسراء - Mecca - Bayt.com» ⇒ نستخرج
الوظيفة والشركة والمدينة بلا جلب الصفحة.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
BAYT_HOST = "bayt.com"
SITE_FILTER = "site:bayt.com/en/saudi-arabia/jobs"

# إعلان مفرد: آخر مقطع في المسار ينتهي بأرقام ‎(…-74276615/) مقابل صفحات
# التصنيف التي تنتهي بـ‎-jobs/ (‎accountant-jobs/)
_POSTING_RE = re.compile(r"-\d{4,}/?$")


def _api_key() -> str:
    key = (os.environ.get("BRAVE_SEARCH_API_KEY") or "").strip()
    if key:
        return key
    for path in (Path.home() / ".hermes" / ".env", Path(__file__).resolve().parent / ".env"):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("BRAVE_SEARCH_API_KEY="):
                    return line.split("=", 1)[1].strip().strip("'\"")
        except OSError:
            continue
    return ""


def _plain(text: str) -> str:
    import html as _html

    value = _html.unescape(text or "")
    return re.sub(r"\s{2,}", " ", re.sub(r"<[^>]+>", " ", value)).strip()


def _parse_title(raw: str) -> tuple[str, str, str]:
    """«Accountant at شركة نجمة اسراء - Mecca - Bayt.com» ⇒ (وظيفة, شركة, مدينة)."""
    text = re.sub(r"\s*[-–|]\s*Bayt\.com\s*$", "", (raw or "").strip(), flags=re.IGNORECASE)
    text = re.sub(r"\s*Jobs in .*$", "", text)
    # بعض عناوين Bayt المفهرسة تستخدم «|» بدل «at»: «Graphic Designer | alfanar»
    text = re.sub(r"\s+\|\s+", " at ", text, count=1)
    title, company, city = text, "", ""
    if " at " in text:
        head, rest = text.split(" at ", 1)
        title = head.strip()
        parts = [part.strip() for part in re.split(r"\s+[-–]\s+", rest) if part.strip()]
        if parts:
            company = parts[0]
        if len(parts) > 1:
            city = parts[-1]
    return title[:200], company[:160], city[:80]


def _is_posting(url: str) -> bool:
    return bool(_POSTING_RE.search(urllib.parse.urlparse(url).path.rstrip("/")))


def search(queries, limit: int = 20, country_filter: bool = True) -> tuple[list[dict], list[str], int]:
    """يبحث وظائف Bayt السعودية عبر Brave. يرجّع (عناصر, تحذيرات, 0)."""
    key = _api_key()
    if not key:
        return [], ["Bayt: مفتاح Brave غير مضبوط"], 0

    query_list = [str(query).strip() for query in (queries or []) if str(query).strip()]
    if not query_list:
        return [], ["Bayt: لا استعلام"], 0

    items: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    per_query = max(5, min(20, limit))

    for query in query_list:
        url = f"{BRAVE_ENDPOINT}?" + urllib.parse.urlencode({"q": f"{SITE_FILTER} {query}", "count": per_query})
        request = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "X-Subscription-Token": key,
        })
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            warnings.append(f"Bayt: فشل البحث ({exc.code})")
            continue
        except (urllib.error.URLError, TimeoutError, ValueError):
            warnings.append("Bayt: تعذّر الوصول إلى Brave")
            continue

        for result in ((payload.get("web") or {}).get("results") or []):
            link = str(result.get("url") or "")
            if BAYT_HOST not in link or not _is_posting(link):
                continue
            title_raw = _plain(str(result.get("title") or ""))
            title, company, city = _parse_title(title_raw)
            if not title:
                continue
            job_id = "bayt-" + urllib.parse.urlparse(link).path.rstrip("/").split("/")[-1]
            if job_id in seen:
                continue
            seen.add(job_id)
            items.append({
                "id": job_id,
                "title": title,
                "company": company,
                "description": _plain(str(result.get("description") or ""))[:2000],
                "location": (f"{city}, Saudi Arabia" if city else "Saudi Arabia") if country_filter else "",
                "url": link,
                "date": str(result.get("age") or result.get("page_age") or "")[:20],
                "skills": [],
                "source_detail": "bayt_via_brave",
                "is_posting": True,
                "search_query": query,
            })
    return items, warnings, 0

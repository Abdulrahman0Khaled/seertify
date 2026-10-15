"""مُهايئ تنقيب (Saudi Tanqeeb) عبر فهرس Brave Search.

لماذا لا نجلب الموقع مباشرة: تنقيب يستخدم AWS ALB+WAF يحجب عناوين مراكز
البيانات، فيرد 403 على كل طلب — حتى من متصفح Chromium حقيقي (مُثبت بالتجربة).
الحل: محرك البحث هو من جلب الصفحة وفهرسها، فنستعلم فهرسه بدل خوادمه،
ويسقط الحجب من أساسه.

المقايضة: نحصل على العنوان والشركة والرابط والمقتطف — لا الوصف الكامل.
والمستخدم يفتح الرابط من متصفحه (عنوانه غير محجوب) فيكمل التفاصيل بنفسه.

المفتاح: BRAVE_SEARCH_API_KEY من ~/.hermes/.env أو .env المشروع.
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
TANQEEB_HOST = "saudi.tanqeeb.com"
SITE_FILTER = "site:saudi.tanqeeb.com/jobs-in-saudi"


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


def _clean_title(raw: str) -> str:
    """عنوان تنقيب يأتي «مطلوب محاسب مالي | وظائف جدة | وظائف تنقيب» — نُبقي الوظيفة."""
    text = re.sub(r"\s*\|\s*(?:وظائف\s*)?تنقيب\s*$", "", (raw or "").strip())
    text = re.sub(r"\s*\|\s*وظائف[^|]*$", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()[:200]


_SA_CITY_RE = re.compile(
    r"وظائف\s+(مكة المكرمة|المدينة المنورة|الرياض|جدة|الدمام|الخبر|مكة|المدينة|أبها|تبوك|بريدة|الطائف|جيزان|نجران|حائل|ينبع)")


def _city_from(raw: str) -> str:
    """يستخرج المدينة من عنوان تنقيب («| وظائف الرياض»)."""
    match = _SA_CITY_RE.search(raw or "")
    return f"{match.group(1)}, Saudi Arabia" if match else ""


def _company_from(raw: str) -> str:
    match = re.search(r"في\s+(.+?)(?:\s*[-–|]|$)", raw or "")
    return match.group(1).strip()[:120] if match else ""


def _plain(text: str) -> str:
    """يُزيل وسوم HTML وكياناتها من مقتطفات Brave (تأتي مثل &lt;p&gt;<strong>)."""
    import html as _html

    value = _html.unescape(text or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s{2,}", " ", value).strip()


def _is_posting(url: str) -> bool:
    """صفحة إعلان واحد (‎/jobs/123.html) أفضل من صفحة تصنيف (‎/ar/s/وظائف/...)."""
    path = urllib.parse.urlparse(url).path
    return bool(re.search(r"/jobs?/[^/]+\.html?$", path)) or "/jobs-in-" in path


def _job_id(url: str, title: str) -> str:
    slug = urllib.parse.urlparse(url).path.rstrip("/").split("/")[-1]
    slug = urllib.parse.unquote(slug)
    return (slug or title)[:120]


def search(queries, limit: int = 20, country_filter: bool = True) -> tuple[list[dict], list[str], int]:
    """يبحث عن وظائف تنقيب عبر Brave. يرجّع (عناصر, تحذيرات, عدد مخزّن مؤقتاً).

    العناصر بالشكل نفسه الذي تنتجه البوابات، فتنساب في كل مسار المنصة:
    التقييم المحلي، الترتيب، والأرشفة الدائم.
    """
    key = _api_key()
    if not key:
        return [], ["تنقيب: مفتاح Brave غير مضبوط"], 0

    query_list = [str(query).strip() for query in (queries or []) if str(query).strip()]
    if not query_list:
        return [], ["تنقيب: لا استعلام"], 0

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
            warnings.append(f"تنقيب: فشل البحث ({exc.code})")
            continue
        except (urllib.error.URLError, TimeoutError, ValueError):
            warnings.append("تنقيب: تعذّر الوصول إلى Brave")
            continue

        for result in ((payload.get("web") or {}).get("results") or []):
            link = str(result.get("url") or "")
            if TANQEEB_HOST not in link:
                continue
            title_raw = str(result.get("title") or "")
            title = _clean_title(title_raw)
            if not title:
                continue
            job_id = _job_id(link, title)
            if job_id in seen:
                continue
            seen.add(job_id)
            posting = _is_posting(link)
            items.append({
                "id": job_id,
                "title": title,
                "company": "" if not posting else _company_from(title_raw),
                "description": _plain(str(result.get("description") or ""))[:2000],
                "location": (_city_from(title_raw) or "Saudi Arabia") if country_filter else "",
                "url": link,
                "date": str(result.get("age") or result.get("page_age") or "")[:20],
                "skills": [],
                "source_detail": "tanqeeb_via_brave",
                # إعلان مفرد أولاً، ثم صفحات التصنيف (مفيدة كمدخل للبحث في الموقع)
                "is_posting": posting,
                "search_query": query,
            })
    # إعلانات مفردة أولاً — هي الوظائف الفعلية القابلة للتقديم
    items.sort(key=lambda item: not item.get("is_posting"))
    return items, warnings, 0

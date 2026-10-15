"""مُهايئ جدارات.sa (المنصة الوطنية الموحدة للتوظيف) عبر فهرس Brave Search.

جدارات مختلفة عن تنقيب وBayt: **ليست محجوبة** (ترد 200) لكنها تطبيق OutSystems
خلف Cloudflare — صفحة JavaScript لا تُنتج محتوى بـcurl، وواجهاتها الداخلية
ليست REST مسمّاة بشكل معروف. لذلك نستخدم نفس الطريق: فهرس محرك البحث، الذي
يحوي صفحات الوظائف المفردة (jadarat.sa/JobDetails?Param=…) بعناوينها النظيفة.

قيمة جدارات: وظائف **حكومية/رسمية سعودية** لا تظهر في تنقيب وBayt.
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
JADARAT_HOST = "jadarat.sa"
SITE_FILTER = "site:jadarat.sa"

# توسيع الاستعلام: فهرس Brave لا يغطي كل صيغة، فنسأل بالمقابل الإنجليزي/العربي
# أيضاً. مثال: «محاسب» قد لا تُعيد شيئاً بينما «accountant» تُعيد إعلانات.
QUERY_VARIANTS: dict[str, list[str]] = {
    "محاسب": ["accountant", "محاسبة", "accounting"],
    "مهندس مدني": ["civil engineer", "مهندس"],
    "مهندس": ["engineer", "specialist"],
    "معلم": ["teacher", "instructor"],
    "ممرض": ["nurse", "nursing"],
    "مدير مشاريع": ["project manager", "project management"],
    "محلل بيانات": ["data analyst", "business intelligence"],
    "مصمم جرافيك": ["graphic designer", "designer"],
    "مسوق": ["marketing", "digital marketing"],
    "أخصائي موارد بشرية": ["human resources", "hr specialist"],
    "مندوب مبيعات": ["sales", "business development"],
    "سكرتير": ["administrative", "secretary"],
    "مستشار قانوني": ["legal", "legal counsel", "compliance"],
    "مشتريات": ["procurement", "supply chain"],
    "صيدلي": ["pharmacist", "pharmacy"],
    # ومقابلها الإنجليزي (حتى تُغطّى الحالتان)
    "accountant": ["محاسب", "accounting"],
    "engineer": ["مهندس", "specialist"],
    "teacher": ["معلم", "instructor"],
    "nurse": ["ممرض", "nursing"],
    "designer": ["مصمم", "graphic designer"],
    "developer": ["مطور", "مبرمج"],
    "manager": ["مدير", "specialist"],
    "analyst": ["محلل", "specialist"],
    "specialist": ["أخصائي", "مهندس"],
    "technician": ["فني", "specialist"],
    "supervisor": ["مشرف", "specialist"],
}


def _expand(queries: list[str]) -> list[str]:
    """يضيف صيغاً بديلة لكل استعلام (عربي/إنجليزي) لرفع التغطية."""
    expanded: list[str] = []
    for query in queries:
        expanded.append(query)
        for variant in QUERY_VARIANTS.get(query.strip().lower(), QUERY_VARIANTS.get(query, [])):
            if variant not in expanded:
                expanded.append(variant)
    return expanded[:6]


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


def _is_posting(url: str) -> bool:
    return "jobdetails" in urllib.parse.urlparse(url).path.lower()


def _job_id(url: str) -> str:
    """معرّف ثابت من مُعامل Param (مشفّر base64) أو من المسار."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    param = (query.get("Param") or query.get("param") or [""])[0]
    return "jadarat-" + (param[:80] or urllib.parse.urlparse(url).path.strip("/").replace("/", "-"))[:80]


def search(queries, limit: int = 20, country_filter: bool = True) -> tuple[list[dict], list[str], int]:
    """يبحث وظائف جدارات عبر Brave. يرجّع (عناصر, تحذيرات, 0)."""
    key = _api_key()
    if not key:
        return [], ["جدارات: مفتاح Brave غير مضبوط"], 0

    query_list = [str(query).strip() for query in (queries or []) if str(query).strip()]
    if not query_list:
        return [], ["جدارات: لا استعلام"], 0
    # توسيع بالصيغ البديلة (عربي/إنجليزي) لأن فهرس Brave لا يغطي كل صيغة
    query_list = _expand(query_list)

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
            warnings.append(f"جدارات: فشل البحث ({exc.code})")
            continue
        except (urllib.error.URLError, TimeoutError, ValueError):
            warnings.append("جدارات: تعذّر الوصول إلى Brave")
            continue

        for result in ((payload.get("web") or {}).get("results") or []):
            link = str(result.get("url") or "")
            if JADARAT_HOST not in link or not _is_posting(link):
                continue
            title = re.sub(r"\s*[-–|]\s*(?:جدارات|Jadarat).*$", "", _plain(str(result.get("title") or "")), flags=re.IGNORECASE)
            if not title:
                continue
            job_id = _job_id(link)
            if job_id in seen:
                continue
            seen.add(job_id)
            items.append({
                "id": job_id,
                "title": title[:200],
                "company": "المنصة الوطنية الموحدة للتوظيف (جدارات)",
                "description": _plain(str(result.get("description") or ""))[:2000],
                "location": "Saudi Arabia" if country_filter else "",
                "url": link,
                "date": str(result.get("age") or result.get("page_age") or "")[:20],
                "skills": [],
                "source_detail": "jadarat_via_brave",
                "is_posting": True,
                "search_query": query,
            })
    return items, warnings, 0

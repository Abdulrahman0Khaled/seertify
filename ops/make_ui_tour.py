"""يولّد docs/UI-TOUR.md من لقطات الشاشة وجرد العناصر (ops/ui_tour.cjs)."""
import json
import re
from pathlib import Path

ROOT = Path("/home/ubuntu/seertify")
TOUR = ROOT / "docs" / "ui-tour"
OUT = ROOT / "docs" / "UI-TOUR.md"

PAGE_INFO = {
    "home-search": ("الرئيسية — محرك البحث", "نقطة البداية: بحث متعدد المصادر، ملخص الخطة، آخر نشاط، وشريط جانبي لكل الأقسام."),
    "tab-bookmarks": ("المحفوظات", "الفرص التي حفظتها من نتائج البحث، مع إمكانية فتحها أو حذفها."),
    "tab-tracker": ("متابعة الطلبات", "جدول كانبان لكل طلب: مسودة → مُقدَّم → مقابلة → عرض → نتيجة."),
    "tab-evaluator": ("تقييم الوظيفة", "لصق وصف وظيفة وحساب التوافق مع سيرتك عبر نموذج لغوي."),
    "tab-salary": ("استعلام الرواتب", "نطاقات رواتب تقديرية حسب الدور والمدينة وسنوات الخبرة."),
    "tab-career": ("مساري المهني", "مركز القرار المهني: الجاهزية، الفجوات، المسارات، التوصيات، خريطة الطريق، ومستشار الذكاء الاصطناعي."),
    "tab-profile": ("الملف الشخصي والمهارات", "بياناتك، سيرك الذاتية المتعددة، تفضيلاتك، وإدارة حسابك."),
    "tab-admin": ("الإدارة", "لوحة المسؤول: المستخدمون، مزوّد الذكاء الاصطناعي، والتكلفة — تظهر لحساب admin فقط."),
    "resume-studio": ("استوديو السيرة (Resume Studio)", "محرّر سيرة بصري: قوالب، معاينة حيّة، تقييم ATS، وتصدير PDF."),
    "preview-orbit-search": ("معاينة تصميم Orbit — البحث", "نسخة Orbit من صفحة البحث (تصميم بديل) للمقارنة والاعتماد."),
    "preview-orbit-tracker": ("معاينة تصميم Orbit — المتابعة", "نسخة Orbit من صفحة متابعة الطلبات."),
    "admin-ai-costs": ("تكاليف الذكاء الاصطناعي", "تقرير استهلاك النموذج: عدد النداءات، التوكنات، والتكلفة التقديرية."),
    "privacy": ("سياسة الخصوصية", "ما يُخزَّن، ولماذا، وحقوقك في الحذف والتصدير."),
    "terms": ("شروط الاستخدام", "حدود الخدمة والمسؤولية والاستخدام المقبول."),
}

HANDLERS = {
    "switchTab": "ينقل إلى قسم آخر داخل نفس الصفحة دون إعادة تحميل، ويحدّث الرابط والتبويب النشط.",
    "handleLogout": "ينهي جلسة الدخول في الخادم ويحذف الكوكي ويعيدك إلى شاشة الدخول.",
    "toggleLanguage": "يبدّل لغة الواجهة بين العربية والإنجليزية ويحفظ الاختيار.",
    "toggleDarkMode": "يبدّل المظهر الفاتح/الداكن ويحفظه في المتصفح.",
    "performSearch": "يشغّل البحث متعدد المصادر بالمرشحات الحالية ويرسل طلبًا إلى /api/search.",
    "refineSearch": "يعيد البحث بصياغة محسّنة (مسمّى أوسع أو مرادفات) لزيادة النتائج.",
    "discoverForMe": "يقترح مسمّيات مناسبة من ملفك وسيرتك بدل كتابتها يدويًا.",
    "addSuggestedRole": "يضيف مسمّى مقترحًا إلى قائمة المرشحات.",
    "toggleRolesDropdown": "يفتح/يغلق قائمة المسميات الوظيفية (اختيار متعدد مع بحث).",
    "toggleLocationDropdown": "يفتح/يغلق قائمة المواقع (السعودية، الرياض، جدة، الدمام، عن بُعد، ودول أخرى).",
    "openAddTrackerModal": "يفتح نافذة إضافة طلب جديد إلى جدول المتابعة.",
    "evaluateJob": "يقارن وصف الوظيفة بسيرتك ويعيد درجة توافق ونقاط قوة وفجوات.",
    "lookupSalary": "يجلب نطاق راتب تقديريًا للدور والموقع وسنوات الخبرة المحددة.",
    "loadMarketInsights": "يحلّل سوق الوظائف المخزَّن: المهارات المطلوبة، الشهادات، والاتجاهات.",
    "loadCareerInsights": "يجلب رؤى المسار المهني من محرك السوق (أدوار مجاورة، فجوات مهارية).",
    "refreshCareerHub": "يعيد حساب حالة المسار: الجاهزية والفجوات والمسارات والتوصيات.",
    "runRoleSimulation": "يحاكي الانتقال إلى دور آخر ويقدّر الجهد والزمن والفجوات المطلوبة.",
    "reframeExperience": "يعيد صياغة خبرة سابقة بلغة مهنية موجّهة للدور المستهدف.",
    "generateFreshRoadmap": "يولّد خريطة طريق جديدة بمراحل ومهام من الجاهزية والفجوات الحالية.",
    "sendAdvisorMessage": "يرسل سؤالك إلى مستشار المسار المهني ويعرض إجابته.",
    "createNewPathDraft": "ينشئ مسودة مسار جديدة لتجربة سيناريو بديل دون تغيير الحالي.",
    "resetPersonalizationHistory": "يمسح سجل التخصيص ويبدأ التوصيات من جديد.",
    "openAcceptedRecommendations": "يفتح قائمة التوصيات المقبولة/المطبَّقة على خطتك.",
    "uploadCV": "يرفع ملف سيرة (PDF/DOCX) ويستخرج منه البيانات.",
    "reviewCV": "يعرض السيرة المستخرجة للمراجعة والتأكيد قبل الحفظ.",
    "reviewSelectedCV": "يفتح مراجعة السيرة المحددة في المكتبة.",
    "renameSelectedCV": "يعيد تسمية السيرة المحددة داخل مكتبتك.",
    "downloadOriginalCV": "ينزّل الملف الأصلي المرفوع كما هو.",
    "generateCVDraft": "يولّد مسودة سيرة جديدة من بيانات ملفك.",
    "assessCV": "يحسب تقييم السيرة: الوضوح، الكلمات المفتاحية، وقابلية قراءة ATS.",
    "loadCVDrafts": "يعرض المسودات المحفوظة في الاستوديو.",
    "openCreateUserModal": "يفتح نافذة إنشاء مستخدم جديد (إدارة).",
    "deleteKeycloakUser": "يحذف المستخدم من Keycloak ويمنع دخوله فورًا (إدارة).",
    "switchAIProvider": "يغيّر مزوّد النموذج المستخدم (إدارة) بعد التحقق من صلاحيتك.",
    "telegramDigestAction": "يربط/يفصل موجز تيليجرام اليومي لحسابك.",
}

INPUT_HINTS = {
    "searchPortal": "اختيار بوابة الوظائف (كل البوابات أو مصدر بعينه).",
    "searchRoles": "المسميات الوظيفية المستهدفة (حتى أربع).",
    "searchLocation": "المواقع المستهدفة.",
    "roleSearchInput": "بحث داخلي ضمن خيارات المسميات.",
    "locationSearchInput": "بحث داخلي ضمن خيارات المواقع، أو إضافة موقع مخصص.",
    "evalJobDesc": "لصق وصف الوظيفة الكامل هنا.",
    "cvFile": "ملف السيرة الذاتية (PDF أو DOCX).",
}

STATUS = """## كيف يعمل النظام — خط الأنبوب الكامل

```
1) الاستيعاب   مجمّع الوظائف يسحب من بوابات متعددة ويخزّنها في market_corpus.sqlite3
               (freehire · LinkedIn · Tanqeeb · Greenhouse …) مع وصف الوظيفة وتاريخها.
2) البحث       /api/search يطابق مسمّياتك ومواقعك ويصفّي المكرر ويعيد بطاقات وظائف.
3) التقييم     /api/evaluate يقارن وصف الوظيفة بسيرتك ويعيد درجة توافق + أسباب.
4) المتابعة    /api/tracker يحفظ كل طلب وحالته؛ الحالات: drafted → applied → interview → offer → rejected.
5) السيرة      استوديو السيرة يبني نسخة موجّهة للوظيفة، يقيّمها، ويصدّرها PDF.
6) المسار      /api/career/hub يجمع الجاهزية والفجوات والمسارات وخريطة الطريق من نفس بيانات السوق.
7) الرواتب     /api/salary يقدّر النطاق حسب الدور والمدينة والخبرة.
8) الإدارة     مستخدمون، مزوّد النموذج، تكلفة النداءات، ومراقبة الصحة.
```

**الخصوصية:** كل حساب له مساحة `user_spaces/<id>` منفصلة؛ بياناتك لا تُخلط بغيرك.
**المصادقة:** Keycloak (OIDC) — الجلسة في الخادم، والكوكي موقّع HttpOnly.
"""


def describe(item):
    handler = re.match(r"\s*([A-Za-z_$][\w$]*)\(", item["onclick"] or "")
    if handler and handler.group(1) in HANDLERS:
        return HANDLERS[handler.group(1)]
    if item["id"] in INPUT_HINTS:
        return INPUT_HINTS[item["id"]]
    if item["tag"] == "select":
        return "قائمة اختيار — تغيير القيمة يحدّث المرشحات المستخدمة في الطلب التالي."
    if item["tag"] in ("input", "textarea"):
        return "حقل إدخال — القيمة تُرسل مع الطلب المرتبط بهذا القسم."
    if item["href"].startswith("/"):
        return f"رابط داخلي إلى `{item['href']}`."
    if item["role"] == "button" or item["tag"] == "button":
        return "زر إجراء داخل هذا القسم."
    return "عنصر تفاعلي في هذه الصفحة."


def table(items):
    seen, rows = set(), []
    for it in items:
        key = (it["id"], it["label"], it["tag"])
        if key in seen:
            continue
        seen.add(key)
        name = it["label"] or it["aria"] or it["id"] or it["name"] or it["tag"]
        ident = it["id"] and f"`#{it['id']}`" or (it["name"] and f"`{it['name']}`" or "—")
        rows.append(f"| {name[:70]} | {ident} | `{it['tag']}` | {describe(it)} |")
    if not rows:
        return "_لا عناصر تفاعلية في هذه الصفحة._"
    head = "| العنصر | المعرّف | النوع | ما يفعله |\n|---|---|---|---|"
    return head + "\n" + "\n".join(rows)


def main():
    pages = json.loads((TOUR / "inventory.json").read_text())
    total = sum(len(p["items"]) for p in pages)
    parts = [
        "# دليل واجهات سيرتيفاي — صور وشرح كل عنصر\n",
        f"لقطات حقيقية من النظام العامل (127.0.0.1:5000) — **{len(pages)} شاشة** و **{total} عنصرًا تفاعليًا** مسجّلًا آليًا.\n",
        "> كل صورة مأخوذة بصفحة كاملة (1440×1000). الأسماء العربية كما تظهر للمستخدم.\n",
        STATUS,
    ]
    for p in pages:
        title, purpose = PAGE_INFO.get(p["slug"], (p["slug"], ""))
        img = f"![{title}](ui-tour/{p['slug']}.png)"
        parts.append(f"\n---\n\n## {title}\n\n{purpose}\n\n{img}\n")
        if p.get("error"):
            parts.append(f"\n_تعذّر الوصول: `{p['error']}`_\n")
        parts.append(f"\n### عناصر هذه الشاشة ({len(p['items'])})\n\n{table(p['items'])}\n")
    parts.append("\n---\n\n## الوظائف الأساسية — مرجع سريع\n")
    for fn, desc in HANDLERS.items():
        parts.append(f"- **`{fn}()`** — {desc}")
    parts.append("\n## واجهات API التي تستخدمها الشاشات\n")
    parts.append("```\nGET  /api/auth/me            حالة الجلسة\nPOST /api/search             بحث متعدد المصادر\n"
                 "POST /api/evaluate           تقييم توافق وظيفة\nPOST /api/tracker            إضافة/تحديث طلب\n"
                 "GET  /api/career/hub         حالة المسار الكاملة\nPOST /api/salary             استعلام راتب\n"
                 "POST /api/cv                 رفع/حفظ سيرة\nGET  /api/bookmarks          المحفوظات\n"
                 "GET  /api/admin/users        قائمة المستخدمين (admin)\nGET  /api/admin/ai/costs     تكلفة النموذج (admin)\n```\n")
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes, {len(pages)} pages, {total} controls)")


if __name__ == "__main__":
    main()

"""Feature inventory and operational budgets, shared by tracing and the audit."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    seconds: int
    impact: str
    risks: str
    action: str


FEATURES = {
    "email": Feature("email", "بريد المعاملات وأحداث التسليم", 20, "إرسال البريد التشغيلي ومعالجة أحداث المزود",
        "توقيع Webhook غير صالح؛ فشل مزود البريد؛ تكرار الأحداث؛ تجاوز الحد اليومي",
        "ارفض الطلب غير الموقّع؛ تجاهل الأحداث المكررة؛ لا تعد المحاولة على خطأ دائم؛ اظبط الحدود قبل الإرسال."),
    "auth": Feature("auth", "الدخول وتجديد الجلسة والخروج", 20, "تسجيل الدخول والجلسات",
        "انقطاع Keycloak أو JWKS؛ انتهاء الجلسة؛ بيانات دخول أو صلاحيات غير صحيحة", "تحقق من خدمة الهوية والشبكة والصلاحيات؛ لا تتجاوز التحقق من الهوية."),
    "accounts": Feature("accounts", "إدارة حسابات المستخدمين", 30, "إدارة الحسابات فقط",
        "رفض صلاحيات الإدارة؛ فشل إنشاء أو حذف الحساب؛ استجابة هوية تالفة", "راجع صلاحيات حساب الإدارة وتحقق من حالة الحساب قبل تكرار عملية تغييره."),
    "settings": Feature("settings", "إعداد مزود الذكاء الاصطناعي وحالته", 15, "الميزات الذكية",
        "مفتاح أو نموذج أو إعداد غير صالح؛ فشل حفظ الإعداد", "صحح الإعداد على الخادم؛ تبقى الأدوات المحلية متاحة."),
    "profile": Feature("profile", "الملف الشخصي والتفضيلات", 15, "بيانات المستخدم المعني",
        "JSON تالف؛ رفض الكتابة أو امتلاء القرص؛ حقول غير صحيحة", "راجع سلامة الملف وصلاحيات التخزين؛ لا تستبدل البيانات التالفة تلقائياً بملف فارغ."),
    "cv": Feature("cv", "رفع وإدارة واختيار السيرة الأصلية", 210, "طلب رفع السيرة أو مكتبتها",
        "تجاوز 5 MiB؛ نوع ملف غير مسموح؛ ملف مضغوط متضخم أو PDF معقد؛ تعارض حفظ", "ارفض الملف غير المقبول؛ أنهِ عملية التحليل المعزولة إذا تجاوزت حدودها، واحتفظ بالسيرة السابقة."),
    "cv_analysis": Feature("cv_analysis", "تقييم السيرة ومراجعتها واستكمال أدلتها", 420, "التحليل المطلوب فقط",
        "غياب سيرة أو أدلة؛ فساد بيانات؛ فشل النموذج أو بيانات السوق", "أظهر حدود التحليل بوضوح؛ استخدم البديل المحلي عند توفره ولا تضف ادعاءات مختلقة."),
    "drafts": Feature("drafts", "توليد وتعديل ومقارنة وتصدير المسودات", 420, "المسودة المطلوبة فقط",
        "تجاوز الميزانية؛ أدلة غير معروفة؛ مسودة غير موجودة؛ صيغة تصدير غير صالحة؛ فشل التخزين", "ارفض النتيجة غير الموثقة؛ لا تعدل الأصل؛ لا تكرر التوليد المدفوع عند مهلة غير محسومة."),
    "resumes": Feature("resumes", "استوديو السيرة والحقائق والإصدارات والتصدير", 420, "سيرة المستخدم والعملية المطلوبة فقط",
        "ملف غير مقروء؛ مصدر غير مؤكد؛ إصدار قديم؛ فشل التحقق من النص أو غياب OCR أو محوّل PDF؛ تجاوز الميزانية", "تحقق من الملكية والإصدار والأدلة؛ اعزل التحليل؛ ارفض التصدير الفاقد للحقائق؛ وضّح غياب القدرات ولا تعِد طلب AI غير المحسوم تلقائيًا."),
    "search": Feature("search", "سحب الفرص والبحث عبر البوابات", 160, "مصدر واحد أو نتائج البحث بحسب نطاق الفشل",
        "حظر أو 429؛ مهلة؛ تغيّر صيغة المصدر؛ غياب Bun أو CLI؛ ازدحام طوابير البحث", "أعد النتائج السليمة مع بيان المصادر المتعثرة؛ احترم حدود المصدر وميّز النتائج الفارغة عن فشل الاتصال."),
    "detail": Feature("detail", "تفاصيل فرصة العمل", 40, "تفاصيل الفرصة المطلوبة",
        "انتهاء الإعلان؛ مهلة المصدر؛ استجابة تالفة أو أداة غير متاحة", "احتفظ بالنتيجة الأساسية والرابط العام؛ لا تجلب روابط داخلية يرسلها المستخدم."),
    "evaluation": Feature("evaluation", "مطابقة الوظائف ومقارنتها", 420, "المطابقة أو المقارنة المطلوبة",
        "فشل الذكاء الاصطناعي؛ أدلة ناقصة؛ قيود أهلية مؤكدة", "احتفظ بالقيود المؤكدة واستخدم المطابقة المحلية المتاحة؛ لا تعرض تقديراً كحقيقة."),
    "writing": Feature("writing", "خطاب التقديم وتحضير المقابلة", 420, "محتوى المساعدة المطلوب",
        "سياق كبير؛ رد نموذج غير مكتمل؛ خطأ مزود أو ميزانية", "حافظ على حدود التكلفة وصحة الحقائق؛ قدم رسالة آمنة عند تعذر التوليد."),
    "market": Feature("market", "تحليل السوق والتوصيات", 420, "تحليل السوق والتوصيات",
        "توقف السحب؛ أرشيف قديم أو فارغ؛ تعطل SQLite؛ استخدام بديل دون تنبيه", "راقب عمر آخر جولة ناجحة، وسلامة الأرشيف؛ ميّز بيانات السوق الفعلية عن القوالب البديلة."),
    "tracker": Feature("tracker", "متابعة التقديم والمحفوظات والنشاط", 15, "سجل المستخدم المعني",
        "تعارض إصدار؛ CSV أو JSON تالف؛ قفل أو فشل كتابة؛ محاولة وصول لحساب آخر", "احتفظ بعزل المستخدمين والكتابة الذرية؛ حدّث الإصدار عند التعارض دون تكرار الكتابة تلقائياً."),
    "career": Feature("career", "الخطة المهنية والمحاكاة والمراحل والتشخيص", 60, "ميزة التخطيط المطلوبة",
        "تلف قاعدة الخطط؛ بيانات سوق ناقصة؛ فشل مزامنة الإنجاز مع السيرة", "سجل التدهور الجزئي حتى عند نجاح الرد؛ تحقق من اتساق الخطة والسيرة قبل تعديلهما مجدداً."),
    "advisor": Feature("advisor", "المستشار المهني ومحادثاته", 420, "جلسة المحادثة المعنية",
        "ملكية جلسة غير صحيحة؛ فشل حفظ الرسائل؛ تعطل النموذج أو السوق", "تحقق من مالك الجلسة؛ استخدم رداً محلياً صريح المصدر عند تعذر النموذج."),
    "salary": Feature("salary", "مرجع الرواتب", 20, "مرجع الرواتب فقط",
        "ملف مرجعي مفقود؛ مهلة أو فشل الأداة؛ مخرجات JSON غير صالحة", "لا تختلق راتباً؛ راجع ملف المرجع وأداة الاستعلام."),
    "visuals": Feature("visuals", "تمثيل مهارات الفرص", 15, "العرض البصري فقط",
        "وصف غير صالح؛ أداة رسم أو خط غير متاح", "أبق نص الفرصة متاحاً وسجل فشل المكوّن البصري."),
    "monitoring": Feature("monitoring", "الصحة والسجلات وإرسال التنبيهات", 10, "قدرة اكتشاف الأعطال وإبلاغ المالك",
        "تعطل عامل الإرسال؛ طابور متأخر؛ فساد قاعدة السجلات؛ حظر البوت أو انقطاع تيليجرام", "يفحص المراقب المستقل عامل الإرسال والتخزين؛ يستخدم إرسالاً طارئاً عند تعطل الطابور أو العامل."),
    "frontend": Feature("frontend", "واجهة المنصة والأصول الثابتة", 10, "الوصول إلى الواجهة",
        "توقف التطبيق أو النفق؛ أصل مفقود؛ خطأ JavaScript", "افحص حيوية التطبيق والأصول والنفق؛ سجل أخطاء الواجهة دون إرسال بيانات الصفحة الخاصة."),
}


def feature_for(path):
    if path.startswith(("/health/", "/api/admin/observability", "/api/client-error")):
        key = "monitoring"
    elif path.startswith("/admin/ai-costs"):
        key = "monitoring"
    elif path.startswith("/api/email/"):
        key = "email"
    elif path.startswith("/api/auth/") or path == "/api/signup":
        key = "auth"
    elif path.startswith("/api/admin/users") or path.startswith("/api/account/"):
        key = "accounts"
    elif path in ("/privacy.html", "/terms.html"):
        key = "frontend"
    elif path.startswith(("/api/admin/ai/", "/api/ai/")):
        key = "settings"
    elif path.startswith(("/api/profile", "/api/preferences", "/api/onboarding", "/api/next-steps")):
        key = "profile"
    elif path.startswith(("/api/resumes", "/api/studio/")):
        key = "resumes"
    elif path.startswith("/api/cv/drafts"):
        key = "drafts"
    elif path.startswith(("/api/application-packages", "/api/applications")):
        key = "drafts"
    elif path.startswith("/api/telegram-digest"):
        key = "settings"
    elif path.startswith(("/api/cv/review", "/api/cv/assess", "/api/cv/elicit")):
        key = "cv_analysis"
    elif path.startswith(("/api/cv", "/api/cvs")):
        key = "cv"
    elif path.startswith("/api/jobs/detail"):
        key = "detail"
    elif path.startswith("/api/jobs/cloud"):
        key = "visuals"
    elif path.startswith(("/api/evaluate", "/api/jobs/compare")):
        key = "evaluation"
    elif path.startswith(("/api/search",)):
        key = "search"
    elif path.startswith(("/api/generate-cover-letter", "/api/interview")):
        key = "writing"
    elif path.startswith(("/api/market/", "/api/recommendations/", "/api/career-insights")):
        key = "market"
    elif path.startswith(("/api/tracker", "/api/bookmarks", "/api/activity")):
        key = "tracker"
    elif path.startswith("/api/career/advisor/"):
        key = "advisor"
    elif path.startswith("/api/career/"):
        key = "career"
    elif path.startswith("/api/salary"):
        key = "salary"
    elif path.startswith("/api/v2/resumes/"):
        key = "resumes"
    elif path.startswith("/api/v2/settings"):
        key = "profile"
    elif path.startswith("/app/jobs/"):
        key = "detail"
    elif path.startswith("/app/applications/"):
        key = "tracker"
    elif path.startswith(("/app/", "/jobs.html")) or path == "/app":
        key = "frontend"
    elif path in ("/", "/favicon.ico", "/resume-studio", "/resume-studio/visual") or path.startswith(("/static/", "/preview/")):
        key = "frontend"
    else:
        return None
    return FEATURES[key]

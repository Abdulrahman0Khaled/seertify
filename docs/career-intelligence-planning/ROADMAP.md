# الملخص التنفيذي لخارطة الطريق المرحلية (Incremental Roadmap Checkpoint)

توضح هذه الوثيقة التسلسل التنفيذي المرحلي لتحويل المنصة الحالية إلى **منظومة ذكاء وتطوير مهني متكاملة (Career Intelligence System)** عبر 4 مراحل متدرجة لا تكسر أي وظيفة حالية. (التفاصيل الهندسية الكاملة لكل تذكرة موجودة في الوثيقة [`07-Prioritized-Implementation-Roadmap.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/07-Prioritized-Implementation-Roadmap.md)).

---

## نظرة عامة على المراحل التنفيذية الأربع

```mermaid
flowchart LR
    P1["المرحلة 1: توحيد البيانات والأساس الهيكلي\n(Quick Wins & Data Foundations)\nالتذاكر: CI-101 إلى CI-105"] --> P2["المرحلة 2: محرك الفجوات والجاهزية واستوديو السيرة\n(Core Intelligence & CV Studio)\nالتذاكر: CI-201 إلى CI-205"]
    P2 --> P3["المرحلة 3: المسارات المهنية وخارطة الطريق وتبويب مساري\n(Pathways, Roadmap & Career Hub UX)\nالتذاكر: CI-301 إلى CI-305"]
    P3 --> P4["المرحلة 4: المستشار الحواري وحلقة التغذية الراجعة\n(Conversational Advisor & Outcome Loop)\nالتذاكر: CI-401 إلى CI-404"]
```

---

## جدول التذاكر الهندسية حسب المرحلة (Engineering Tickets Summary)

| المرحلة | رمز التذكرة | عنوان التذكرة الهندسية | الفئة | المكونات المتأثرة |
| :--- | :---: | :--- | :---: | :--- |
| **Phase 1: Data & Profile Foundations** | **CI-101** | توحيد قاموس المهارات والشهادات عبر القطاعات (`market_taxonomy.py`) وإصلاح خلل النفي السياقي | Quick Win / Core | `market_insights.py`, `job_archive.py`, `cv_parser.py` |
| **Phase 1** | **CI-102** | ربط `ops/market_sweep.py` بـ `MarketCorpus` وترحيل الـ `2,984` وظيفة من `job_archive.sqlite3` | Quick Win | `ops/market_sweep.py`, `market_insights.py`, `web_app.py` |
| **Phase 1** | **CI-103** | الحفاظ على الهيكلة الغنية للسيرة الذاتية (`experience_entries`, `certifications`, `projects`, `skill_evidence`) في الملف المهني | Core Foundation | `web_app.py`, `cv_library.py`, `cv_parser.py` |
| **Phase 1** | **CI-104** | إزالة التحيز التقني من `evaluate_job_match` ودعم الأوزان السياقية (`Required` مقابل `Preferred`) | Quick Win | `web_app.py`, `market_taxonomy.py` |
| **Phase 1** | **CI-105** | ترقية مقياس تقييم السيرة المحلي (`resume_evaluation`) ليدعم العربية ومؤشرات الإثبات الكمي وجودة الـ ATS | Quick Win | `market_insights.py`, `cv_parser.py` |
| **Phase 2: Gap Engine & CV Studio** | **CI-201** | بناء محرك تحليل الفجوات السباعي (`career_engine.py`) وحساب الجاهزية المهنية (`Role Readiness Score`) | Core Foundation | `career_engine.py` (جديد), `web_app.py` |
| **Phase 2** | **CI-202** | بناء موصي الشهادات والمشاريع المسند ببيانات السوق (`Certification & Project ROI Recommender`) | Strategic Feature | `career_engine.py`, `market_insights.py` |
| **Phase 2** | **CI-203** | تطوير ميزة الاستجواب التفاعلي للسيرة الذاتية (`Interactive Gap-to-Bullet Elicitation`) لسد فجوات الإثبات | Strategic Feature | `ai_service.py`, `cv_drafts.py`, `web_app.py` |
| **Phase 2** | **CI-204** | دعم النسخ المتعددة للسيرة الذاتية حسب المسار (`Pathway CV Variants`) مع عارض الفروقات والإسناد (`Diff & Entailment Viewer`) | Strategic Feature | `cv_drafts.py`, `cv_library.py`, `web_app.py` |
| **Phase 2** | **CI-205** | ربط `/api/career-insights` الفعلي ببيانات السوق الحية والوظائف المتتبعة وتحديث `SCHEMA_CAREER_INSIGHT` | Core Foundation | `web_app.py`, `ai_service.py` |
| **Phase 3: Pathways, Roadmap & UX Hub** | **CI-301** | بناء محرك المسارات المهنية الأربعة (`Career Pathway Graph`: الحالي، المجاور، العمودي، الجسري) | Strategic Feature | `career_engine.py`, `web_app.py` |
| **Phase 3** | **CI-302** | بناء قاعدة بيانات وخدمة خارطة الطريق المهنية المستمرة (`Persistent 30/60/90-Day Career Roadmap`) | Strategic Feature | `career_roadmap.py` (جديد), `web_app.py`, `ai_service.py` |
| **Phase 3** | **CI-303** | إطلاق تبويب **"مساري المهني" (`Career Intelligence Hub`)** في الواجهة الأمامية وإعادة تنظيم `content-profile` | Strategic UX | `web_app.py` (HTML/CSS/JS) |
| **Phase 3** | **CI-304** | بناء محاكي الجاهزية المهنية الفوري (`"Am I Ready for Role X?" Simulator`) | Advanced Intelligence | `career_engine.py`, `web_app.py` |
| **Phase 3** | **CI-305** | بناء محول الخبرات المترجمة (`Experience-to-Value Reframer`) للتحول المهني وحديثي التخرج | Advanced Intelligence | `ai_service.py`, `web_app.py` |
| **Phase 4: Advisor & Feedback Loop** | **CI-401** | تفعيل المستشار المهني التفاعلي المسند عبر `BoundedConversation` (`/api/career/advisor/chat`) | Advanced Intelligence | `ai_service.py`, `web_app.py` |
| **Phase 4** | **CI-402** | بناء حلقة التغذية الراجعة من نتائج التقديم (`Application Outcome & Rejection Diagnostic Loop`) عبر ربط `TrackerStore` | Advanced Intelligence | `tracker_store.py`, `career_engine.py`, `web_app.py` |
| **Phase 4** | **CI-403** | بناء كاشف تشبع الشهادات النظري (`Certificate Saturation & Dilution Detector`) | Advanced Intelligence | `career_engine.py`, `web_app.py` |
| **Phase 4** | **CI-404** | بناء حزمة اختبارات التحقق الشاملة (`tests/test_career_intelligence.py`) ومراقبة جودة التوصيات | Quality & Verification | `tests/` |


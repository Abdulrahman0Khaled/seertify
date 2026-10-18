# 01 — تقييم الوضع الراهن والتدقيق المعماري (Current State Assessment)

- **الوثيقة**: `01-Current-State-Assessment.md`
- **تاريخ التدقيق**: `2026-10-17`
- **النطاق**: المرحلة 1 (Discovery & Architecture Mapping)، المرحلة 2 (Current Features & User Journey Assessment)، والمرحلة 3 (Data & AI Capabilities Analysis).

---

## 1. الملخص التنفيذي للوضع الراهن

تمتلك المنصة الحالية بنية تحتية قوية لجمع الوظائف من 8 بوابات توظيف (`FreeHire`, `LinkedIn`, `Bayt`, `Tanqeeb`, `Jadarat`, `Jobindex`, `Jobbank`, `Jobnet`/`Jobdanmark`)، ومحلل سير ذاتية (`cv_parser.py`) قادر على استخراج البيانات المهيكلة، وبوابة ذكاء اصطناعي آمنة (`ai_service.py`) تدعم التحقق الصارم من المخططات (`JSON Schemas`) وإخفاء بيانات الهوية (`PII Redaction`) وإدارة الميزانية اليومية (`$0.10/day`).

غير أن التدقيق الهندسي العميق للكود المصدري وقواعد البيانات الحية كشف أن **منظومة التطوير المهني الحالية تعمل كجزر معزولة (Disconnected Silos)**:
1. **انفصام قاعدة بيانات السوق (Split-Brain Market Data)**: يمتلك النظام `2,984` وظيفة مؤرشفة في `job_archive.sqlite3`، لكن واجهة الويب (`/api/market/insights` و`/api/cv/assess`) تقرأ حصرياً من قاعدة أخرى (`.runtime/market_corpus.sqlite3`) لا تحتوي إلا على **`347` وظيفة فقط** وتفتقر لـ 23 شهادة مهنية رئيسية في السوق السعودي!
2. **فقدان الهيكلة المهنية للمرشح (Lossy Profile Sync)**: يستخرج `cv_parser.py` الخبرات المهيكلة (`experience_entries`) والشهادات (`certifications`) والمشاريع (`projects`) وتكرار المهارات (`skill_counts`)، لكن الدالتين `_candidate_context()` و`apply_cv_to_profile()` في `web_app.py` تحذفان هذه الهيكلة بالكامل وتختزلان المرشح في قائمة مهارات نصية مسطحة ونص خام مقطوع.
3. **عزلة الرؤى المهنية عن الواقع (`/api/career-insights`)**: عندما يطلب المستخدم خطة تطوير مهني، لا يتم تمرير أي بيانات من سوق العمل الفعلي ولا من الوظائف التي يتابعها (`TrackerStore`) إلى الذكاء الاصطناعي، وتُعرض النتيجة لحظياً دون حفظ أو تتبع للتقدم.

---

## 2. جرد المكونات البرمجية المتعلقة بالتطوير المهني والسيرة الذاتية

### 2.1 طبقة تحليل وإدارة السيرة الذاتية (`CV Intelligence Layer`)

| الملف | الدوال والكلاسات المحورية | أرقام الأسطر | الوظيفة الفعلية والقصور المكتشف |
| :--- | :--- | :---: | :--- |
| [`cv_parser.py`](file:///home/ubuntu/ai-job-search/cv_parser.py) | `SKILL_ALIASES`, `parse_cv()`, `extract_skills()`, `extract_experience_entries()`, `extract_certifications()`, `extract_projects()`, `assess_extraction_quality()` | `72–338`, `879–1158`, `1271–1466` | **نقاط القوة**: يستخرج النص من PDF/DOCX/TXT/MD/LaTeX، يضم ~233 مهارة، يستخرج خبرات وشهادات ومشاريع مهيكلة، ويقيس جودة الاستخراج.<br>**القصور**: مخرجاته المهيكلة (`experience_entries`, `certifications`, `projects`) تُهمل في `web_app.py` ولا تصل لمحركات المطابقة والتطوير المهني. |
| [`cv_library.py`](file:///home/ubuntu/ai-job-search/cv_library.py) | `CV_MATCHING_FIELDS`, `add_cv_to_library()`, `get_active_cv()`, `list_cvs()` | `31–43`, `145–319` | **نقاط القوة**: يدعم تخزين حتى 20 سيرة ذاتية لكل مستخدم وتحديد السيرة النشطة.<br>**القصور**: الثابت `CV_MATCHING_FIELDS` (السطر `31`) لا يتضمن `certifications` ولا `experience_entries` ولا `skill_counts`، ولا يربط كل نسخة سيرة ذاتية بمسار مهني مستهدف (`Target Pathway`). |
| [`cv_evidence.py`](file:///home/ubuntu/ai-job-search/cv_evidence.py) | `build_cv_evidence()`, `allowed_evidence_ids()` | `13–61` | **نقاط القوة**: يقطع السيرة والملف إلى مقتطفات مرقمة (`ev-1` إلى `ev-40`) لمنع هلوسة الذكاء الاصطناعي.<br>**القصور**: يقطع النص الخام عشوائياً بالأسطر دون ربط كل `ev-id` بكيان مهيكل (أي وظيفة؟ أي سنة؟ أي مشروع؟). |
| [`cv_drafts.py`](file:///home/ubuntu/ai-job-search/cv_drafts.py) | `CVDraftStore`, `render_docx()`, `render_markdown()` | `46–413` | **نقاط القوة**: يحفظ حتى 100 مسودة و50 مراجعة في `.runtime/cv_drafts.sqlite3`.<br>**القصور**: يصدر ملف DOCX بسيط أو Markdown فقط؛ لا يوجد عارض فروقات بصري (Diff Viewer) يوضح ما تغير ولماذا، ولا توجد جسور لتحديث الملف المهني الأصلي من المسودة المحسنة. |

### 2.2 طبقة تحليل السوق والوظائف (`Market & Job Intelligence Layer`)

| الملف | الدوال والكلاسات المحورية | أرقام الأسطر | الوظيفة الفعلية والقصور المكتشف |
| :--- | :--- | :---: | :--- |
| [`market_insights.py`](file:///home/ubuntu/ai-job-search/market_insights.py) | `CERTIFICATION_PATTERNS`, `_context_status()`, `extract_job_requirements()`, `MarketCorpus`, `resume_evaluation()` | `31–46`, `169–215`, `248–434` | **نقاط القوة**: يصنف المتطلبات إلى `required`, `preferred`, `not_required` ويغذي واجهة الويب.<br>**القصور الحرج**:<br>1. يحتوي على `347` وظيفة فقط لأن `ops/market_sweep.py` لا يكتب فيه.<br>2. يقتصر على 14 شهادة تقنية/إدارية فقط.<br>3. خلل النفي (`_context_status`) يصنف الجملة كاملة كـ `not_required` إذا وردت فيها كلمة نفي واحدة.<br>4. التقييم المحلي للسيرة (`resume_evaluation`) سطحي جداً ولا يدعم الأفعال العربية. |
| [`job_archive.py`](file:///home/ubuntu/ai-job-search/job_archive.py) | `CERT_PATTERNS`, `extract_requirements()`, `JobArchive` | `39–63`, `92–271` | **نقاط القوة**: يضم **`2,984` وظيفة** و**`20,546` سطر متطلبات** و**37 شهادة مهنية** (بما فيها `SOCPA`, `STEP`, `NEBOSH`, `CPA`, `CFA`, `CMA`, `ACCA`, `SHRM`, `CIPD`).<br>**القصور الحرج**: **معزول تماماً عن واجهة الويب!** يُستخدم فقط عبر سكربتات CLI في `ops/`، ولا يصنف المتطلبات إلى إلزامي مقابل مفضل. |
| [`ops/market_sweep.py`](file:///home/ubuntu/ai-job-search/ops/market_sweep.py) | `DEFAULT_FIELD_QUERIES`, `run_sweep()` | `35–60`, `115–208` | **نقاط القوة**: يمسح 18 قطاعاً مهنياً في السوق السعودي والعالمي دورياً.<br>**القصور الحرج**: يكتب النتائج في `JobArchive` (`job_archive.sqlite3`) فقط ولا يحدث `MarketCorpus` (`.runtime/market_corpus.sqlite3`). |

### 2.3 طبقة الذكاء الاصطناعي والتخصيص والتتبع (`AI, Personalization & Tracking Layer`)

| الملف | الدوال والكلاسات المحورية | أرقام الأسطر | الوظيفة الفعلية والقصور المكتشف |
| :--- | :--- | :---: | :--- |
| [`ai_service.py`](file:///home/ubuntu/ai-job-search/ai_service.py) | `TASK_SCHEMAS` (10 مهام)، `BoundedConversation`, `AIService` | `175–450`, `610–650`, `880–1182` | **نقاط القوة**: تحقق صارم من المخططات، إخفاء PII، دعم Gemini وOpenRouter، وجود كلاس `BoundedConversation` جاهز للحوارات.<br>**القصور**:<br>1. `SCHEMA_CAREER_INSIGHT` (`267–278`) سطحي جداً (6 قوائم نصية قصيرة بدون أوزان أو تواريخ أو ربط بالسوق).<br>2. `BoundedConversation` غير مستخدم في أي مكان في `web_app.py`. |
| [`personalization.py`](file:///home/ubuntu/ai-job-search/personalization.py) | `PreferenceStore`, `EVENT_WEIGHTS`, `_decay()` | `21–29`, `38–240` | **نقاط القوة**: يحسب أوزان تفضيل المهارات والمسميات والشركات مع تضاؤل زمني (نصف عمر 30 يوماً).<br>**القصور**: يُستخدم لترتيب نتائج البحث فقط، ولا يُستثمر في اكتشاف التحول المهني الضمني للمستخدم أو تحديث خارطة طريقه. |
| [`tracker_store.py`](file:///home/ubuntu/ai-job-search/tracker_store.py) | `TrackerStore` (`saved`, `applied`, `interview`, `offer`, `rejected`) | `19–134` | **نقاط القوة**: لوحة Kanban نظيفة لتتبع الطلبات.<br>**القصور**: لا توجد أي تغذية راجعة (Feedback Loop) تحلل لماذا تتحول طلبات المستخدم إلى `rejected` أو تبقى عالقة في `applied` دون مقابلات. |
| [`.claude/skills/upskill/SKILL.md`](file:///home/ubuntu/ai-job-search/.claude/skills/upskill/SKILL.md) | منهجية `/upskill` للـ CLI | `1–263` | **نقاط القوة**: منهجية ممتازة لحساب `Gap Heatmap (Frequency × Importance)`، ترتيب التعلم، المشاريع العملية، وROI الشهادات.<br>**القصور**: مكتوبة كتعليمات نصية لوكيل CLI فقط؛ **غير مبرمجة في منصة الويب** ولا يمكن لمستخدمي المتصفح الاستفادة منها. |

---

## 3. تشريح رحلة المستخدم الحالية عبر المسارات البرمجية (End-to-End Flow Audit)

### المسار الأول: رفع السيرة الذاتية وبناء الملف المهني
1. يرفع المستخدم ملفه عبر `POST /api/profile/cv` (`web_app.py:2424`) أو `POST /api/cvs` (`web_app.py:2491`).
2. يستدعي الخادم `parse_cv(raw_bytes, filename)` (`cv_parser.py:1355`) ثم `_ai_enrich_cv(parsed)` (`web_app.py:1186`).
3. **نقطة الفقدان الهيكلي**: عند استدعاء `apply_cv_to_profile()` (`web_app.py:935-954`) و`_candidate_context()` (`web_app.py:1245-1263`):
   - يتم أخذ `parsed["skills"]` كقائمة نصوص مجردة (حتى 60 مهارة).
   - يتم استبدال الخبرات المهيكلة (`experience_entries`) والمشاريع المهيكلة بنص خام مقطوع (`sections[section][:4500]`).
   - يتم تجاهل `parsed["certifications"]` تماماً! لو كان المرشح يحمل شهادة `PMP` أو `SOCPA` وتم استخراجها بنجاح في `cv_parser.py:1047`، فإن `_candidate_context` **لا يمررها** إلى محرك المطابقة أو مستشار المسار المهني.

### المسار الثاني: تقييم ومراجعة السيرة الذاتية (`CV Studio` في تبويب `profile`)
1. **التقييم المحلي (`POST /api/cv/assess` — `web_app.py:2589`)**:
   - يستدعي `resume_evaluation(profile, cv_text)` (`market_insights.py:392`).
   - يقارن مهارات المرشح بمتطلبات الدور المستهدف عبر `_market_corpus().role_insights(...)` الذي يبحث في `347` وظيفة فقط!
   - يمنح درجات شكلية (مثلاً: `readability = 20/20` لأي نص يزيد عن 80 كلمة، و`outcomes = 15/15` لوجود سطرين بهما أرقام وأفعال إنجليزية فقط).
2. **المراجعة الذكية (`POST /api/cv/review` — `web_app.py:2559`)**:
   - يبني مقتطفات الإسناد عبر `build_cv_evidence(profile, cv_text)` (`cv_evidence.py:13`).
   - يستدعي `_ai().review_cv(...)` (`ai_service.py:926`) الذي يعيد `overall_fit`, `strengths`, `weaknesses`, `missing_information`, `suggested_rewrites`.
   - **الفجوة الوظيفية**: عندما يخبر النظام المستخدم بوجود `missing_information` (مثل: *"لم تذكر حجم الفريق أو نسبة خفض التكاليف في وظيفة مدير مشروع"*), لا يوجد حقل إدخال تفاعلي يتيح للمستخدم كتابة الإجابة لتحويلها إلى سطر إنجاز موثق وإضافتها لمسودة السيرة!

### المسار الثالث: استكشاف السوق وتوليد الخطة المهنية
1. **نبض السوق (`GET /api/market/insights` — `web_app.py:2659`)**:
   - يقع داخل عنصر `<details id="marketInsightsPanel">` مطوي افتراضياً داخل تبويب البحث (`web_app.py:3795`).
   - يعرض أعلى المهارات والشهادات من `.runtime/market_corpus.sqlite3` (`347` وظيفة) ويتجاهل `job_archive.sqlite3` (`2,984` وظيفة).
2. **خطة التطوير المهني (`POST /api/career-insights` — `web_app.py:2624`)**:
   - تقع في آخر بطاقة في أسفل تبويب الملف الشخصي (`web_app.py:4222`).
   - تستدعي `_ai().career_insight(profile=profile, behavior=behavior)` **دون تمرير أي بيانات من السوق (`MarketCorpus` / `JobArchive`) ودون تمرير الوظائف المحفوظة أو المتتبعة**.
   - النتيجة نصوص عامة مؤقتة تختفي بمجرد تحديث الصفحة.

---

## 4. التحليل الكمي لبيانات السوق الحية في المستودع (Live Market Data Audit)

أظهر الفحص المباشر لقاعدة البيانات `job_archive.sqlite3` (`2,984` وظيفة، منها `2,442` في السعودية) الحقائق الكمية التالية التي تغيب حالياً عن واجهة المستخدم بسبب انفصام القاعدتين:

### 4.1 أعلى المهارات طلباً في الأرشيف الحي (`job_archive.sqlite3`)
- **المهارات المهنية والتنظيمية العابرة للقطاعات**: `compliance` (529 وظيفة)، `communication` (450)، `leadership` (392)، `documentation` (376)، `reporting` (348)، `working-under-pressure` (291)، `attention-to-detail` (259)، `recruitment` (223)، `operations-management` (222)، `negotiation` (220).
- **المهارات التقنية والبيانية**: `ai` (360)، `cloud` (249)، `python` (176)، `troubleshooting` (175)، `excel` (172)، `sql` (138)، `sap` (128).

### 4.2 أعلى الشهادات والاختبارات المهنية طلباً في الأرشيف الحي
| الشهادة / الاختبار | عدد الوظائف في `job_archive.sqlite3` | هل يكتشفها `MarketCorpus` في الواجهة حالياً؟ | القطاع المرتبط |
| :--- | :---: | :---: | :--- |
| **STEP** (اختبار كفايات اللغة الإنجليزية) | **62** | ❌ لا (غير موجودة في `market_insights.py`) | حكومي / شبه حكومي / برامج الخريجين في السعودية |
| **PMP** (إدارة المشاريع الاحترافية) | **41** | ✅ نعم | إدارة المشاريع / الهندسة / التقنية |
| **CPA** (محاسب قانوني معتمد) | **25** | ❌ لا | المحاسبة والمراجعة والمالية |
| **NEBOSH** (السلامة والصحة المهنية) | **17** | ❌ لا | الهندسة / الإنشاءات / المصانع / HSE |
| **ACCA** (جمعية المحاسبين القانونيين المعتمدين) | **15** | ❌ لا | المالية والمحاسبة |
| **CFA** (محلل مالي معتمد) | **12** | ❌ لا | الاستثمار والمالية |
| **CMA** (محاسب إداري معتمد) | **12** | ❌ لا | الإدارة المالية والمحاسبة |
| **ITIL** (إدارة خدمات تقنية المعلومات) | **10** | ✅ نعم | تقنية المعلومات والتشغيل |
| **OSHA** (إدارة السلامة والصحة المهنية) | **9** | ❌ لا | السلامة المهنية HSE |
| **PMI / PRINCE2 / CISSP / CCNA / SOCPA / CIPD / SHRM** | **38 مجتمعة** | جزئياً (التقنية فقط) | قطاعات متعددة |

> [!IMPORTANT]
> **الخلاصة التشخيصية**: إن غياب شهادات مثل `STEP`, `CPA`, `NEBOSH`, `ACCA`, `CFA`, `CMA`, `SOCPA`, `SHRM`, `CIPD` عن `market_insights.py` يعني أن المستخدمين في القطاعات المالية، الإدارية، الهندسية، والموارد البشرية في السوق السعودي لا يحصلون على أي توصيات شهادات حقيقية من واجهة الويب رغم أن البيانات موجودة بالفعل على نفس الخادم في `job_archive.sqlite3`!

---

## 5. تقييم الفجوة بين الوضع الحالي والمنظومة المستهدفة (Gap Summary Matrix)

| البُعد التقييمي | الوضع الحالي في المنصة (As-Is) | الوضع المستهدف في منظومة الذكاء المهني (To-Be) |
| :--- | :--- | :--- |
| **تمثيل الملف المهني** | قائمة نصوص مهارات مسطحة (`list[str]`) + نص خام مقطوع (`4500 chars`) | رسم بياني مهيكل للأدلة المهنية (`Structured Career Graph`) يربط كل مهارة بمستوى الإثبات، الحداثة الزمنية، والشهادات والمشاريع |
| **بيانات سوق العمل** | منقسمة بين `job_archive` (2,984 وظيفة غير مرئية للويب) و`market_corpus` (347 وظيفة مع خلل نفي) | مخزن ذكاء سوق موحد (`Unified Market Store`) يضم +3,000 وظيفة مع مصنف سياقي دقيق (`Token-Window Required/Preferred/Negated`) و50+ شهادة |
| **تقييم وتطوير السيرة الذاتية** | تقييم شكلي سطحي (`resume_evaluation`) منفصل عن مراجعة الذكاء الاصطناعي (`review_cv`) | استوديو سيرة تفاعلي (`Interactive CV Studio`) يحول الفجوات إلى أسئلة استجواب تضيف إنجازات رقمية موثقة وتنتج نسخاً مخصصة لكل مسار |
| **تحليل الفجوات المهنية** | مقارنة ثنائية صماء (المهارة موجودة أو غائبة) مع تحيز تقني (`COMMON_TECH`) | تصنيف سباعي للفجوات (مؤكدة، كامنة بدون دليل، قابلة للتعلم السريع، تتطلب خبرة، ضعيفة الصياغة، بوابة إلزامية، مفضلة) across 18+ قطاعات |
| **المسارات المهنية وخارطة الطريق** | نصائح عامة مؤقتة (`career_insight`) بدون بيانات سوق ولا حفظ | محرك مسارات رباعي (حالي، مجاور، عمودي، جسري) + خارطة طريق تفاعلية مستمرة (30/60/90 يوماً) متصلة بنتائج التقديم الفعلية |
| **الإرشاد المهني الذكي** | غير موجود (استدعاءات فردية صماء) | مستشار مهني حواري مسند (`Grounded AI Career Advisor`) مبني على `BoundedConversation` ويعرف ملف المرشح والسوق وخارطة طريقه |


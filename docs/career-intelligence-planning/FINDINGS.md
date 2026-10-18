# النتائج الموثقة والأدلة البرمجية (Verified Findings & Codebase Evidence)

توثق هذه الوثيقة كافة الحقائق، المشكلات البنيوية، والفجوات الوظيفية التي تم التحقق منها مباشرة من الكود المصدري وقواعد البيانات الحية في المستودع. جميع الملاحظات أدناه **حقائق مؤكدة بالأدلة (Verified Facts)** وليست افتراضات.

---

## 1. إحصاءات قواعد البيانات الحية (Live Database Audit)

تم فحص قواعد البيانات الفعلية في النظام بتاريخ `2026-10-17` وتبين وجود **انفصام كامل (Split-Brain Architecture)** بين قاعدتي بيانات للوظائف:

| المؤشر | `job_archive.sqlite3` (`job_archive.py`) | `.runtime/market_corpus.sqlite3` (`market_insights.py`) | الأثر الهندسي والوظيفي |
| :--- | :--- | :--- | :--- |
| **إجمالي الوظائف المخزنة** | **2,984 وظيفة** (`20,546` سطر متطلبات) | **347 وظيفة فقط** (`694` سجل مصدر) | الواجهة الأمامية (`/api/market/insights` و`/api/cv/assess`) تقرأ من القاعدة الأصغر بـ **8.6x** وتتجاهل الأرشيف الأكبر! |
| **مصادر التغذية (Ingestion)** | `web_app.py:2402` (النتائج المعروضة فقط `[:limit]`) + `ops/market_sweep.py:139` (مسح مجدول لـ 18 قطاعاً) | `web_app.py:2290` (`raw_results` من بحث المستخدم الحي فقط) | المسح المجدول `ops/market_sweep.py` **لا يغذي** `market_corpus.sqlite3` إطلاقاً، مما يجعل إحصاءات السوق في الواجهة فقيرة ومتحيزة لعمليات البحث الفردية. |
| **التوزيع حسب البوابات** | `freehire` (1,496)، `linkedin` (854)، `tanqeeb` (295)، `bayt` (293)، `jadarat` (46) | `freehire` (258)، `tanqeeb` (172)، `jobindex` (70)، `linkedin` (52)، `jobnet` (50)، `jadarat` (36)، `jobdanmark` (36)، `bayt` (20) | الأرشيف غني بوظائف السوق السعودي (`sa = 2,442` وظيفة بنسبة **81.8%**)، بينما `market_corpus` يحتوي على خليط صغير غير ممثل للسوق. |
| **تغطية الشهادات المهنية** | **37 نمط شهادة** (`CERT_PATTERNS` في `job_archive.py:39-63`) تشمل `SOCPA`, `STEP`, `NEBOSH`, `CPA`, `CFA`, `CMA`, `ACCA`, `SHRM`, `CIPD`, `PMP` | **14 شهادة تقنية/إدارية فقط** (`CERTIFICATION_PATTERNS` في `market_insights.py:31-46`) | الواجهة الأمامية لا ترى أهم الشهادات المطلوبة في السوق السعودي غير التقني (`STEP`: 62، `CPA`: 25، `NEBOSH`: 17، `ACCA`: 15، `CFA`: 12، `CMA`: 12). |
| **تصنيف سياق المتطلبات** | **غير موجود**: يسجل وجود الكلمة فقط (`kind`: `skill`, `cert`, `degree`, `experience_years`) دون تمييز بين المطلوب والمفضل والمنفي | يصنف إلى `required`, `preferred`, `not_required` عبر `_context_status` (`market_insights.py:169-175`) | الأرشيف الضخم يفتقر لتصنيف الإلزامية، بينما `MarketCorpus` يعاني من خطأ منطقي في النفي (انظر F-03). |

---

## 2. قائمة المشكلات البنيوية المؤكدة بالأدلة (Verified Structural Findings)

### [F-01] ضياع البيانات المهيكلة للسيرة الذاتية عند التزامن مع الملف المهني (Lossy Profile Sync)
- **الدليل البرمجي**:
  - يستخرج `cv_parser.py` عبر الدالة `parse_cv()` (السطر `1355`) والدوال المساعدة:
    - `extract_experience_entries()` (السطور `952-1044`): قائمة مهيكلة بالخبرات تحتوي على `title`, `company`, `location`, `start`, `end`, `current`, `bullets`.
    - `extract_certifications()` (السطور `1047-1102`): قائمة مهيكلة بالشهادات تحتوي على `name`, `issuer`, `year`.
    - `extract_projects()` (السطور `1105-1158`): قائمة مهيكلة بالمشاريع تحتوي على `name`, `description`.
    - `extract_skills()` (السطور `879-915`): قاموس `skill_counts` لتكرار المهارات ومؤشرات الإثبات.
    - كما يضيف `_ai_enrich_cv()` في `web_app.py:1186-1242` حقول `field`, `sub_fields`, `tools`, `certifications`, `projects`, `strengths`, `cautions`.
  - **لكن** عند بناء سياق المرشح في `_candidate_context()` (`web_app.py:1245-1263`) وعند حفظ السيرة في الملف الشخصي عبر `apply_cv_to_profile()` (`web_app.py:935-954`) و`CV_MATCHING_FIELDS` (`cv_library.py:31-43`)، **يتم تجاهل وحذف** كل من:
    1. `parsed["experience_entries"]` (تُستبدل بنص خام مقطوع `sections["experience"][:4500]` في `web_app.py:1261`).
    2. `parsed["certifications"]` (لا يوجد حقل `certifications` أصلاً في `profile.json` ولا في `_candidate_context`!).
    3. `parsed["projects"]` المهيكلة (تُستبدل بنص خام `sections["projects"][:4500]`).
    4. `parsed["skill_counts"]` و`parsed["extraction_quality"]` و`parsed["ai"]`.
- **الأثر**: كل خدمات المطابقة والذكاء الاصطناعي اللاحقة (`evaluate_job_match`, `career_insight`, `review_cv`, `assess_cv`) تتعامل مع قائمة مهارات مسطحة (`skills: list[str]`) ونص خام غير مهيكل، ولا تعرف متى استُخدمت المهارة آخر مرة، ولا في أي وظيفة، ولا ما هي الشهادات المهنية التي يحملها المرشح فعلياً!

---

### [F-02] انفصام قاعدتي بيانات السوق (`job_archive.sqlite3` مقابل `market_corpus.sqlite3`)
- **الدليل البرمجي**:
  - `web_app.py:2290`: يستدعي `_market_corpus().record_jobs(raw_results)` عند بحث المستخدم، لكنه في السطر `2402` يستدعي `_job_archive().record_search_results(..., results)` (وهي القائمة المقطوعة `[:limit]` بعد الفلترة!).
  - `ops/market_sweep.py:139`: يكتب نتائج المسح الدوري لـ 18 قطاعاً في `JobArchive` فقط، ولا يستدعي `MarketCorpus.record_jobs()` أبداً.
  - `web_app.py:2659` (`/api/market/insights`) و`web_app.py:2597` (`/api/cv/assess`): يقرآن حصرياً من `_market_corpus()`.
- **الأثر**:
  1. لوحة "نبض السوق" وتقييم السيرة الذاتية ضد السوق يعملان على `347` وظيفة فقط بينما يمتلك النظام `2,984` وظيفة مخزنة في نفس الخادم.
  2. غياب 23 شهادة مهنية حيوية (مثل `SOCPA`, `STEP`, `CPA`, `CFA`, `CMA`, `NEBOSH`, `SHRM`, `CIPD`) من تحليلات الواجهة لأنها معرّفة في `job_archive.py:39-63` وغير موجودة في `market_insights.py:31-46`.

---

### [F-03] أخطاء منطقية في استخراج المتطلبات وتراكم البيانات القديمة في `MarketCorpus`
- **الدليل البرمجي**:
  1. **تعميم النفي على الجملة كاملة (`Clause-Level Negation Bleed`)**: في `market_insights.py:169-175`:
     ```python
     def _context_status(clause: str) -> str:
         if _NEGATED.search(clause):
             return "not_required"
     ```
     ويتم تقسيم الجمل في `_clauses()` (السطر `165`) عبر `[.!?\n;•▪◦]+` فقط (دون الفواصل أو حروف العطف). وبالتالي فإن جملة شائعة مثل: `"Python and SQL required, PMP is not required"` تُصنّف بالكامل كـ `not_required`، فيعتبر النظام أن `Python` و`SQL` غير مطلوبين!
  2. **تراكم المتطلبات للأبد عند تحديث الوظيفة (`Monotonic Union Bug`)**: في `market_insights.py:293-297`:
     عند تحديث وظيفة موجودة مسبقاً، يقوم الكود بعمل اتحاد تراكمي (`existing_skills | new_skills`) والاحتفاظ بالوصف الأطول (`len(description) >= len(existing_desc)`). إذا حذفت الشركة شرطاً أو صححت إعلاناً، يظل الشرط القديم عالقاً للأبد.

---

### [F-04] عزلة خدمة "الرؤى المهنية" (`/api/career-insights`) عن السوق والوظائف المستهدفة
- **الدليل البرمجي**:
  - في `web_app.py:2624-2636`:
    ```python
    @app.route("/api/career-insights", methods=["POST"])
    def api_career_insights():
        profile = _candidate_context(load_profile())
        behavior = _pref_store().summary(user_id=_uid(), limit=8)
        result = _ai().career_insight(profile=profile, behavior=behavior, user_id=_uid(), ...)
    ```
  - وفي `ai_service.py:1007-1020` (`career_insight`) والمخطط `SCHEMA_CAREER_INSIGHT` (`ai_service.py:267-278`):
    - لا يتم تمرير أي بيانات من `MarketCorpus` أو `JobArchive` (لا توجد نسب طلب حقيقية على المهارات أو الشهادات).
    - لا يتم تمرير الوظائف المحفوظة (`Bookmark`) أو المتتبعة (`TrackerStore`).
    - المخرجات عبارة عن 6 مصفوفات نصية قصيرة (`summary`, `strengths`, `skill_gaps`, `next_steps`, `suggested_positions`, `cautions` بحد أقصى 8 عناصر طول كل منها 320 حرفاً).
    - تُعرض المخرجات لحظياً في `#careerInsightsContent` (`web_app.py:4228`) وتختفي بمجرد إغلاق الصفحة أو تحديثها (لا يوجد حفظ لخارطة الطريق ولا تتبع للتقدم).
- **الأثر**: النصائح المهنية الحالية عامة، إنشائية، غير مسندة بأرقام طلب السوق الفعلي، وغير قابلة للتحول إلى خطة عمل مستمرة.

---

### [F-05] سطحية التقييم المحلي للسيرة الذاتية (`resume_evaluation`) وانفصاله عن المراجعة الذكية (`review_cv`)
- **الدليل البرمجي**:
  - في `market_insights.py:392-433` (`resume_evaluation`):
    - `readability` (20 نقطة): يمنح 20/20 لأي سيرة تحتوي على 80 كلمة فأكثر و4 أسطر طولها بين 25 و140 حرفاً!
    - `outcomes` (15 نقطة): يمنح العلامة الكاملة (15/15) لمجرد وجود سطرين فقط يحتويان على رقم أو رمز `%` مع فعل من قائمة قصيرة (`built, led, improved...`) باللغة الإنجليزية فقط (لا يدعم الأفعال العربية في السير الذاتية العربية!).
    - `evidence` (20 نقطة): يمنح العلامة الكاملة لمجرد وجود 4 أسطر نقطية (Bullets) في السيرة كاملة.
  - في الواجهة الأمامية (`web_app.py:4156-4169`):
    - يظهر للمستخدم زرّان منفصلان داخل تبويب الملف الشخصي: `فحص جاهزية السيرة` (`assessCV()`) و`مراجعة السيرة بالذكاء الاصطناعي` (`reviewCV()`).
    - عندما يكتشف `review_cv` (`ai_service.py:280-316`) معلومات ناقصة (`missing_information`) أو نقاط ضعف (`weaknesses`)، فإنه يعرضها كنص ثابت فقط؛ لا توجد أي آلية تفاعلية تمكّن المستخدم من الإجابة عن الأسئلة الناقصة لتحويلها تلقائياً إلى نقاط إنجاز (Bullets) في مسودة السيرة (`cv_drafts.py`) أو لتحديث ملفه المهني!

---

### [F-06] تحيز خوارزمية المطابقة المحلية للقطاع التقني (`Tech-Centric Matching Bias`)
- **الدليل البرمجي**:
  - في `web_app.py:1794-1910` (`evaluate_job_match`):
    - القائمة `COMMON_TECH` (السطور `1816-1825`) تحتوي حصرياً على 55 مصطلحاً برمجياً وتقنياً (`python, java, react, docker, kubernetes...`).
    - في السطر `1877`: يتم فحص كلمات الدور عبر القائمة الثابتة `["software", "developer", "engineer", "data", "programmer", "tech"]`.
    - لا يستفيد `evaluate_job_match` من قاموس `SKILL_ALIASES` الأوسع الموجود في `cv_parser.py:72-338` (الذي يضم ~233 مهارة تشمل المحاسبة، الموارد البشرية، سلاسل الإمداد، القانون، التصميم، إلخ)، ولا يفرق بين المهارة الإلزامية (`required`) والمهارة المفضلة (`preferred`) أو المنفية (`not_required`).

---

### [F-07] غياب المستشار التفاعلي (Conversational Career Advisor) رغم جاهزية البنية التحتية في `ai_service.py`
- **الدليل البرمجي**:
  - يحتوي `ai_service.py:610-650` بالفعل على الكلاس `BoundedConversation` المصمم لإدارة الحوارات متعددة الأدوار (Multi-turn conversation) مع سقف صارم للرسائل (`max_messages = 12`) وسقف للنص (`max_chars = 16,000`).
  - **لكن** عند البحث في كامل `web_app.py`، لا يتم استيراد أو استخدام `BoundedConversation` في أي مسار API! جميع استدعاءات الذكاء الاصطناعي في المنصة هي استدعاءات أحادية الطلقة (One-shot stateless calls).

---

### [F-08] تشتت رحلة التطوير المهني عبر التبويبات الـ 7 (Fragmented UX & Information Architecture)
- **الدليل البرمجي**:
  - التبويبات الحالية في `web_app.py:3625-3633` هي: `search` (البحث)، `evaluator` (تقييم إعلان)، `bookmarks` (المحفوظات)، `tracker` (متابعة الطلبات)، `salary` (الرواتب)، `profile` (ملفي المهني)، `admin` (الإدارة).
  - **أين تضيع ميزات التطوير المهني؟**
    1. **نبض السوق (`marketInsightsPanel`)**: مخفي داخل عنصر `<details>` مغلق افتراضياً في تبويب **البحث** (`web_app.py:3795`).
    2. **تقييم السيرة ومراجعتها ومسوداتها (`cvStudio`)**: مكدسة في منتصف تبويب **ملفي المهني** (`web_app.py:4130-4220`).
    3. **خطة التطوير المهني (`careerInsightsBtn`)**: مدفونة في آخر بطاقة في أسفل تبويب **ملفي المهني** (`web_app.py:4222-4232`).
    4. **تحليل فجوات إعلان معين (`evaluator`)**: معزول في تبويب مستقل (`web_app.py:3810`) ولا يغذي خطة التطوير المهني.
    5. **منهجية التطوير العميقة (`.claude/skills/upskill/SKILL.md`)**: تحتوي على مصفوفة أوزان ممتازة (`Frequency × Importance`، خطط 30/60/90 يوماً، مشاريع إثبات الكفاءة، ROI للشهادات)، لكنها حبيسة مهارات الـ CLI وغير مبرمجة إطلاقاً داخل منصة الويب!

---

### [F-09] غياب حلقة التغذية الراجعة من نتائج التقديم الفعلية (`TrackerStore` Disconnect)
- **الدليل البرمجي**:
  - يخزن `tracker_store.py` (`TrackerStore`) حالات التقديم (`saved`, `applied`, `interview`, `offer`, `rejected`) مع المسمى الوظيفي والشركة والملاحظات.
  - كما يخزن `personalization.py` (`PreferenceStore`) تفاعلات المستخدم (`bookmark`, `apply`, `view`, `dismiss`) مع الأوزان الزمنية المتناقصة (Half-life 30 days).
  - **لكن** لا يتم ربط هذه النتائج بتقييم السيرة الذاتية أو تحليل الفجوات (مثلاً: عندما يقدم المستخدم على 15 وظيفة بدور معين ويرفض أو لا يحصل على مقابلة، لا يقوم النظام بتحليل القواسم المشتركة بين تلك الوظائف لتشخيص سبب ضعف التحويل!).


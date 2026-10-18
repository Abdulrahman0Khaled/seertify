# 08 — إطار قياس الجودة والقبول ومصفوفة التتبع الشاملة (Quality, Evaluation & Traceability Framework)

- **الوثيقة**: `08-Quality-Evaluation-And-Acceptance-Framework.md`
- **تاريخ التحديث**: `2026-10-17`
- **النطاق**: المرحلة 6 (KPIs, Anti-Hallucination Guardrails, Evaluation Harness & End-to-End Traceability Matrix).

---

## 1. مؤشرات الأداء الرئيسية ومعايير القياس الكمي (KPIs & Measurement Framework)

لضمان أن منظومة التطوير المهني تحقق أثراً حقيقياً وقابلاً للقياس الهندسي والمنتجي، يتم اعتماد المؤشرات الثمانية التالية:

| # | مؤشر الأداء (KPI) | خط الأساس الحالي (Baseline) | الهدف المستهدف (Target) | طريقة القياس ومصدر البيانات |
| :-: | :--- | :---: | :---: | :--- |
| **1** | **حجم عينة السوق النشطة في الواجهة (`Active Market Corpus Coverage`)** | `347` وظيفة فقط (`14` شهادة تقنية) | **`>= 2,984` وظيفة** (`52` شهادة عبر 18 قطاعاً) | استعلام مباشر على `.runtime/market_corpus.sqlite3` واستجابة `/api/market/insights`. |
| **2** | **دقة تصنيف النفي والإلزامية في المتطلبات (`Modality Classification Precision`)** | تتلوث الجملة كاملة بالنفي (`~62%` في الجمل المركبة) | **`>= 95%`** على مجموعة اختبار الجمل المركبة ثنائية اللغة | حزمة اختبارات `test_token_window_modality` على 100 جملة معيارية (عربي/إنجليزي). |
| **3** | **معدل الاحتفاظ بالكيانات المهيكلة من السيرة (`Structured Entity Retention Rate`)** | `0%` للخبرات المهيكلة والشهادات في `_candidate_context` | **`100%`** لجميع الحقول المستخرجة في `cv_parser.py` | فحص تطابق مخرجات `parse_cv()` مع `profile["career_graph"]` بعد الحفظ. |
| **4** | **نسبة الإسناد الصحيح وخلو التوصيات من الهلوسة (`Grounding & Entailment Fidelity`)** | غير مطبق على `/api/career-insights` | **`100%`** (صفر ادعاءات عن المرشح غير مرتبطة بـ `ev-id` صالح) | فلتر التحقق البرمجي `_strip_invalid_evidence()` + فحص تطابق أرقام السوق مع `MarketCorpus`. |
| **5** | **معدل تحويل فجوات التمثيل عبر الاستجواب (`Elicitation-to-Bullet Conversion`)** | `0%` (لا توجد ميزة استجواب تفاعلي) | رفع نسبة المهارات الموثقة (`verified_impact`) بمقدار **`+25%`** بعد جلسة استجواب واحدة (3 أسئلة) | قياس الفرق في `Evidence-to-Claim Ratio` داخل مقياس السيرة السداسي قبل وبعد الجلسة. |
| **6** | **زمن استجابة لوحة الذكاء المهني ومحاكي الأدوار (`P95 Latency — Deterministic Hub`)** | يستغرق `/api/career-insights` من `3s` إلى `12s` (لأنه ينتظر LLM) | **`< 150ms`** للمحرك الحتمي (`/api/career/hub` و`/api/career/simulate-role`) | قياس زمن استجابة الخادم في الاختبارات الآلية. |
| **7** | **كفاءة استهلاك ميزانية الذكاء الاصطناعي (`Per-User Daily AI Cost`)** | استدعاء LLM كامل في كل فتح للتوصيات | **`<= $0.015`** لرحلة المستخدم الكاملة (أقل بـ 6 أضعاف من السقف اليومي `$0.10/day`) | جدول `ai_usage_log` في `.runtime/ai_usage.sqlite3`. |
| **8** | **توافر المنظومة في الوضع المحلي بدون مفتاح AI (`Offline / No-API Availability`)** | `0%` لميزة التطوير المهني (`/api/career-insights` يفشل بـ `503`) | **`100%`** للمسارات، الفجوات السباعية، الشهادات، مقياس السيرة، وهيكل خارطة الطريق | تشغيل كافة المسارات مع ضبط `GEMINI_API_KEY=""` و`OPENROUTER_API_KEY=""`. |

---

## 2. ضوابط منع الهلوسة والتحقق من جودة الذكاء الاصطناعي (`Anti-Hallucination & Quality Guardrails`)

تطبق المنظومة **4 طبقات دفاعية برمجية** تمنع النماذج اللغوية من اختلاق معلومات غير صحيحة:

1. **طبقة منع اختلاق خبرات المرشح (`Candidate Fact Guardrail`)**:
   - لا يُسمح لأي مهمة في `ai_service.py` بإضافة مهارة أو إنجاز إلى السيرة الذاتية إلا إذا كان مسنداً إلى معرّف دليل موجود في `allowed_evidence_ids(evidence)` (إما من النص الأصلي للسيرة `ev-1..40` أو من إجابة المستخدم الصريحة المسجلة في جدول `elicited_cv_facts` برمز `ev-user-1..N`).
   - أي سطر يعيده النموذج بمعرّف `ev-id` مزيف يُحذف برمجياً قبل عرضه للمستخدم.
2. **طبقة منع اختلاق إحصاءات السوق (`Market Fact Guardrail`)**:
   - النسب المئوية لطلب المهارات والشهادات وعدد الوظائف وحجم العينة (`sample_size`) تُحسب **حصرياً في الكود الحتمي (`career_engine.py`)** وتُعرض في الواجهة مباشرة من مخرجات قاعدة البيانات، ولا يُطلب من النموذج اللغوي أبداً تخمين نسبة طلب أي مهارة أو شهادة من ذاكرته التدريبية.
3. **طبقة الإفصاح الإلزامي عن حجم العينة (`Sample-Size Transparency Guardrail`)**:
   - يُرفق كل رقم سوقي بحجم العينة الفعلي `(N وظيفة)`. وإذا كان `N < 10` لدور فرعي نادر، يفعّل المحرك تلقائياً وضع التوسيع للعائلة الوظيفية (`Fallback to Role Family`) مع إظهار تنبيه واضح للمستخدم.
4. **طبقة التحقق من شروط الشهادات (`Certification Eligibility Guardrail`)**:
   - يفحص الكود الحتمي حقل `min_years_exp` في `UNIFIED_CERTIFICATIONS` قبل عرض أي توصية شهادة، مما يمنع التوصية بشهادات تشترط خبرة طويلة لحديثي التخرج.

---

## 3. مصفوفة التتبع الشاملة (End-to-End Traceability Matrix)

تربط المصفوفة التالية كل **مشكلة موثقة بالأدلة (`F-01` إلى `F-09` وأسئلة المستخدم العشرة)** بـ **الميزة المقترحة**، **المكونات البرمجية المتأثرة**، **التذكرة الهندسية (`Task ID`)**، و**اختبار القبول الآلي**:

| رمز المشكلة / الحاجة | وصف المشكلة في الوضع الحالي (مع الدليل البرمجي) | الميزة المقترحة في المنظومة الجديدة | المكونات والملفات المتأثرة | التذكرة الهندسية (`Task ID`) | اختبار القبول والتحقق (`Acceptance Test`) |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **F-01** | ضياع `experience_entries`, `certifications`, `projects`, `skill_counts` في `_candidate_context()` (`web_app.py:1245`) و`apply_cv_to_profile()` (`web_app.py:935`) | **وحدة (A): الرسم البياني المهيكل للأدلة المهنية (`Structured Career Graph`)** مع حساب درجة الإثبات والحداثة لكل مهارة | `web_app.py`, `cv_library.py`, `cv_parser.py` | **CI-103** | `test_career_graph_preserves_structured_entities_and_tiers`: التحقق من حفظ الشهادات والخبرات وتصنيف المهارات إلى `verified_impact` مقابل `declared_only`. |
| **F-02** | انفصام قاعدة بيانات السوق: الواجهة تقرأ من `market_corpus.sqlite3` (`347` وظيفة و14 شهادة) وتتجاهل `job_archive.sqlite3` (`2,984` وظيفة و37 شهادة) | **توحيد قاعدة بيانات السوق وترحيل الأرشيف** + قاموس `market_taxonomy.py` الشامل لـ 52 شهادة و18 قطاعاً | `market_taxonomy.py` (جديد), `market_insights.py`, `ops/market_sweep.py`, `web_app.py` | **CI-101**, **CI-102** | `test_archive_backfill_and_unified_cert_taxonomy`: التحقق من ارتفاع وظائف `MarketCorpus` إلى `+2,984` وظهور شهادات `STEP`, `SOCPA`, `NEBOSH`, `CPA`. |
| **F-03** | خطأ منطقي في `_context_status` (`market_insights.py:169`) يلوث الجملة كاملة بالنفي + اتحاد لانهائي للمهارات عند التحديث (السطر `293`) | **محلل نافذة الرموز السياقي (`Token-Window Modality Classifier`)** + تحديث السجل النظيف | `market_taxonomy.py`, `market_insights.py` | **CI-101** | `test_token_window_negation_isolation`: التحقق من أن `"SQL required, PMP not required"` تصنف `SQL=required` و`PMP=not_required`. |
| **F-04** | عزلة `/api/career-insights` (`web_app.py:2624`) عن بيانات السوق وعن الوظائف المتتبعة، وضياع الخطة فور تحديث الصفحة | **وحدة (F): خارطة الطريق التفاعلية المستمرة (`Persistent 30/60/90-Day Roadmap`)** المسندة بالسوق والمحفوظة في SQLite | `career_roadmap.py` (جديد), `web_app.py`, `ai_service.py` | **CI-205**, **CI-302** | `test_persistent_roadmap_lifecycle_and_readiness_delta`: التحقق من حفظ الخارطة وارتفاع الجاهزية تلقائياً عند إكمال مهمة. |
| **F-05** | سطحية التقييم المحلي `resume_evaluation` (`market_insights.py:392`) وعدم دعمه للعربية، وانفصاله عن `review_cv` وعن تحديث السيرة | **وحدة (B): استوديو السيرة الذكي** (المقياس السداسي ثنائي اللغة + **الاستجواب التفاعلي `Gap-to-Bullet`** + النسخ المتعددة وعارض الفروقات) | `market_insights.py`, `ai_service.py`, `cv_drafts.py`, `web_app.py` | **CI-105**, **CI-203**, **CI-204** | `test_bilingual_6d_rubric_and_elicitation_flow`: التحقق من تقييم السيرة العربية بدقة، وتحويل إجابة الاستجواب إلى سطر موثق بـ `ev-user-1`. |
| **F-06** | تحيز المطابقة المحلية `evaluate_job_match` (`web_app.py:1816, 1877`) للمجال التقني (`COMMON_TECH`) ومساواة المطلوب بالمنفي | **مطابقة شاملة لـ 18 قطاعاً موزونة بالإلزامية (`Modality-Weighted Multi-Sector Match`)** + **وحدة (C): محرك الفجوات السباعي (`G1–G7`)** | `web_app.py`, `career_engine.py` (جديد), `market_taxonomy.py` | **CI-104**, **CI-201** | `test_multisector_matching_and_7_category_gaps`: التحقق من عدالة المطابقة وتصنيف الفجوات السباعي لوظائف المحاسبة والموارد البشرية والهندسة والتقنية. |
| **F-07** | غياب المستشار المهني التفاعلي رغم وجود `BoundedConversation` جاهزاً في `ai_service.py:610` | **وحدة (G): المستشار المهني الحواري المسند (`Grounded AI Career Advisor`)** مع حقن السياق المهيكل وأزرار الإجراءات الفورية | `ai_service.py`, `career_roadmap.py`, `web_app.py` | **CI-401** | `test_grounded_career_advisor_conversation`: التحقق من الحوار متعدد الأدوار وحقن بيانات السوق والملف والتزام سقف الـ 12 رسالة. |
| **F-08** | تشتت ميزات التطوير المهني عبر التبويبات وإخفاء نبض السوق في `<details>` ودفن الخطة المهنية في أسفل `content-profile` | **وحدة (D) & (E) + إعادة هندسة الواجهة**: تبويب **"مساري المهني" (`content-career`)** الموحد + المسارات الأربعة + موصي الشهادات والمشاريع + محاكي الجاهزية ومترجم الخبرات | `career_engine.py`, `web_app.py` (HTML/CSS/JS & `/api/career/hub`) | **CI-202**, **CI-301**, **CI-303**, **CI-304**, **CI-305** | `test_career_hub_api_and_pathway_simulator`: التحقق من استجابة `/api/career/hub` و`/api/career/simulate-role` وتكامل المسارات الأربعة. |
| **F-09** | غياب أي ربط بين نتائج التقديم الفعلية في `TrackerStore` (`applied` / `rejected`) وبين تشخيص السيرة والفجوات + تكديس الشهادات النظرية | **وحدة (H): ابتكارات التغذية الراجعة** (حلقة تشخيص الرفض وعدم الرد `Outcome Diagnostic Loop` + كاشف تشبع الشهادات `Saturation Detector`) | `tracker_store.py`, `career_engine.py`, `web_app.py` | **CI-402**, **CI-403**, **CI-404** | `test_tracker_outcome_diagnostics_and_cert_saturation`: التحقق من كشف سبب الرفض المتكرر وتنبيه تشبع الدورات النظرية. |


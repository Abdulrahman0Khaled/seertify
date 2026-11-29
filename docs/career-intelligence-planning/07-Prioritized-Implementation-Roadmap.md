# 07 — مصفوفة الأولويات وخارطة الطريق التنفيذية والتذاكر الهندسية (Prioritized Implementation Roadmap)

- **الوثيقة**: `07-Prioritized-Implementation-Roadmap.md`
- **تاريخ التحديث**: `2026-10-17`
- **النطاق**: المرحلة 5 (10-Criteria Prioritization Matrix) والمرحلة 6 (Granular Engineering Tickets `CI-101` to `CI-404`).

---

## 1. منهجية ترتيب الأولويات عبر المعايير العشرة (10-Criteria Prioritization Matrix)

تم تقييم وترتيب كافة المزايا والتعديلات المقترحة استناداً إلى المعايير العشرة التالية (من 1 إلى 5 لكل معيار، مع عكس أوزان التكلفة والجهد والمخاطر):

1. **القيمة المباشرة للمستخدم (`User Value`)**: مدى تأثير الميزة في مساعدة الباحث عن عمل على فهم وضعه ورفع فرص حصوله على مقابلات.
2. **الأثر على جودة التوصيات والمطابقة (`Recommendation Quality`)**: مدى تحسين دقة الأرقام وتقليل النصائح العامة.
3. **الجهد الهندسي (`Engineering Effort`)**: سهولة وسرعة التنفيذ (5 = جهد منخفض/سريع، 1 = جهد ضخم).
4. **التعقيد التقني (`Technical Complexity`)**: بساطة الدمج مع الكود الحالي (5 = بسيط ومباشر).
5. **الاعتماد على تغييرات أخرى (`Dependency Independence`)**: (5 = مستقل تماماً ويمكن البدء به فوراً).
6. **المخاطر التشغيلية (`Operational Safety`)**: عدم التأثير على استقرار البحث أو الجلسات (5 = آمن تماماً).
7. **قابلية الاختبار والتحقق (`Testability`)**: سهولة كتابة اختبارات آلية حاسمة له (5 = حتمي وقابل للقياس الكمي).
8. **الأثر على استهلاك الذكاء الاصطناعي والتكلفة (`AI Budget Efficiency`)**: (5 = يوفر التوكنز ويعمل بـ `$0.00` ضمن سقف `$0.10/day`).
9. **تعميق التمايز التنافسي للمنصة (`Strategic Differentiation`)**: مدى تفوق المنصة على بوابات التوظيف التقليدية.
10. **شمولية القطاعات والشرائح (`Multi-Sector & Persona Reach`)**: خدمة كافة الـ 18 قطاعاً والـ 7 شرائح.

### تصنيف المبادرات إلى الأرباع التنفيذية الأربعة

| الفئة التنفيذية | التذاكر الهندسية | لماذا في هذه المرحلة؟ |
| :--- | :--- | :--- |
| **1. مكاسب سريعة عالية الأثر (`Quick Wins`)** | `CI-101`, `CI-102`, `CI-104`, `CI-105` | تحرر `2,984` وظيفة و`52` شهادة موجودة بالفعل على الخادم، وتصلح أخطاء النفي والتحيز التقني بتكلفة `$0.00` وفي وقت قياسي. |
| **2. الأساس البنيوي الجوهري (`Core Foundations`)** | `CI-103`, `CI-201`, `CI-205` | تبني `Structured Career Graph` ومحرك الفجوات السباعي الحتمي (`career_engine.py`) الذي تعتمد عليه كل ميزات الذكاء اللاحقة. |
| **3. المزايا الاستراتيجية (`Strategic Features`)** | `CI-202`, `CI-203`, `CI-204`, `CI-301`, `CI-302`, `CI-303` | تطلق استوديو السيرة التفاعلي، المسارات المهنية الأربعة، موصي الشهادات والمشاريع، خارطة الطريق المستمرة، وتبويب **"مساري المهني"**. |
| **4. الذكاء المتقدم والابتكارات (`Advanced Intelligence`)** | `CI-304`, `CI-305`, `CI-401`, `CI-402`, `CI-403`, `CI-404` | تفعل المستشار الحواري (`BoundedConversation`)، محاكي الجاهزية الفوري، مترجم الخبرات، وحلقة تشخيص نتائج التقديم (`TrackerStore`). |

---

## 2. التذاكر الهندسية التفصيلية (Actionable Engineering Tickets)

تم تفصيل خطة التنفيذ إلى **19 تذكرة هندسية (Engineering Tasks)** موزعة على 4 مراحل، ومكتوبة بالصيغة القياسية الجاهزة للتنفيذ والاختبار.

---

### المرحلة الأولى: توحيد البيانات والأساس الهيكلي (Phase 1: Data Unification & Profile Foundations)

#### [CI-101] توحيد قاموس المهارات والشهادات عبر القطاعات (`market_taxonomy.py`) وإصلاح خلل النفي السياقي
- **Title**: Create Unified Multi-Sector Skill/Certification Taxonomy & Token-Window Modality Classifier
- **Current State**:
  - `market_insights.py:31-46` يعرف 14 شهادة تقنية/إدارية فقط، بينما `job_archive.py:39-63` يعرف 37 شهادة تشمل `SOCPA`, `STEP`, `CPA`, `CFA`, `CMA`, `ACCA`, `NEBOSH`, `SHRM`, `CIPD`.
  - `market_insights.py:169-175` (`_context_status`) يطبق النفي على الجملة كاملة، فجملة `"Python required, PMP not required"` تجعل `Python` غير مطلوبة (`F-03`).
  - `market_insights.py:293-297` يراكم المهارات للأبد عند تحديث الوظيفة (`Monotonic Union`).
- **Proposed Change**:
  - إنشاء ملف `market_taxonomy.py` يجمع `+260` مهارة من `cv_parser.py` و`job_archive.py` و`52` شهادة مهنية عبر 18 قطاعاً مع بياناتها الوصفية (`sectors`, `is_license_gate`, `min_years_exp`), بالإضافة إلى تعريف عائلات الوظائف (`ROLE_FAMILIES`).
  - استبدال `_context_status` في `market_insights.py` بدالة `_token_window_modality(text, match_span)` تفحص نافذة `±5` كلمات حول المهارة فقط وتفصل عند الفواصل وحروف الاستدراك (`but`, `however`, `إلا أن`, `لكن`).
  - إصلاح تحديث السجل في `MarketCorpus.record_jobs()` لإعادة حساب المهارات من أحدث وصف كامل.
- **Technical Approach**:
  - كتابة وحدة `market_taxonomy.py` نقية بدون اعتمادات خارجية واستيرادها في كل من `market_insights.py`, `job_archive.py`, و`cv_parser.py`.
- **Dependencies**: لا يوجد (مستقلة تماماً).
- **Acceptance Criteria**:
  1. جملة `"SQL and Excel are required, while CPA is not required"` تصنف `SQL` و`Excel` كـ `required` و`CPA` كـ `not_required`.
  2. استخراج الشهادات في `market_insights.py` يلتقط `SOCPA`, `STEP`, `NEBOSH`, `CPA`, `CFA`, `CMA`, `SHRM`, `CIPD` بالعربية والإنجليزية.
- **Verification Method**:
  - اختبار وحدة آلي في `tests/test_career_intelligence.py` يفحص الجمل المركبة، النفي العربي والإنجليزي، واكتشاف الـ 52 شهادة.

---

#### [CI-102] ربط `ops/market_sweep.py` بـ `MarketCorpus` وترحيل الـ `2,984` وظيفة من `job_archive.sqlite3`
- **Title**: Unify Market Ingestion Pipeline & Backfill `MarketCorpus` from `JobArchive`
- **Current State**:
  - `job_archive.sqlite3` يضم `2,984` وظيفة، بينما `.runtime/market_corpus.sqlite3` الذي يغذي الواجهة يضم `347` وظيفة فقط لأن `ops/market_sweep.py` لا يكتب في `MarketCorpus` (`F-02`).
  - `web_app.py:2402` يمرر الشريحة المقطوعة `results` (`[:limit]`) إلى `JobArchive` بدلاً من `raw_results`.
- **Proposed Change**:
  - إضافة دالة `backfill_from_job_archive(archive_path)` داخل `MarketCorpus` (`market_insights.py`) تقرأ كافة السجلات من `job_archive.sqlite3` وتدرجها في `.runtime/market_corpus.sqlite3` مع استخراج المتطلبات السياقية المحدثة.
  - تعديل `ops/market_sweep.py:139` ليستدعي `MarketCorpus().record_jobs(raw_jobs)` جنباً إلى جنب مع `archive.record_search_results()`.
  - تعديل `web_app.py:2402` ليمرر `raw_results` الكاملة إلى `JobArchive`.
- **Technical Approach**:
  - تنفيذ الترحيل على دفعات (`batch_size = 500`) داخل معاملة SQLite واحدة (`with self._connect() as conn`) لضمان انتهاء الترحيل في أقل من `3` ثوانٍ.
- **Dependencies**: `CI-101`.
- **Acceptance Criteria**:
  1. ارتفاع عدد الوظائف في `.runtime/market_corpus.sqlite3` من `347` إلى `>= 2,984` وظيفة فور تشغيل دالة الترحيل.
  2. ظهور الشهادات السعودية وغير التقنية (`STEP`, `CPA`, `NEBOSH`, `SOCPA`, `PMP`) في استجابة `/api/market/insights`.
- **Verification Method**:
  - فحص عدد الصفوف في `market_corpus.sqlite3` عبر بايثون والتأكد من تطابق إحصاءات `/api/market/insights` مع الأرشيف الموحد.

---

#### [CI-103] الحفاظ على الهيكلة الغنية للسيرة الذاتية وبناء `Structured Career Graph` في الملف المهني
- **Title**: Preserve Structured CV Entities (`experience_entries`, `certifications`, `projects`) & Build `career_graph`
- **Current State**:
  - يحذف `apply_cv_to_profile()` (`web_app.py:935-954`) و`_candidate_context()` (`web_app.py:1245-1263`) و`CV_MATCHING_FIELDS` (`cv_library.py:31-43`) كافة الكيانات المهيكلة التي يستخرجها `cv_parser.py` (`F-01`).
- **Proposed Change**:
  - تحديث `CV_MATCHING_FIELDS` في `cv_library.py` و`apply_cv_to_profile()` و`_candidate_context()` في `web_app.py` للاحتفاظ بـ `experience_entries`, `certifications`, `structured_projects`, `skill_counts`, `extraction_quality`, و`ai`.
  - بناء دالة `build_career_graph(profile, parsed, evidence_list)` تحسب لكل مهارة:
    - `evidence_tier`: (`verified_impact`, `verified_experience`, `declared_only`).
    - `recency`: من تواريخ `experience_entries`.
    - `evidence_ids`: قائمة معرفات `ev-...` المرتبطة بها.
- **Technical Approach**:
  - الحفاظ التام على الحقول النصية المسطحة (`profile["skills"]`, `profile["experience"]`) للتوافق الخلفي، وإضافة `profile["career_graph"]` كقاموس مهيكل غني.
- **Dependencies**: `CI-101`.
- **Acceptance Criteria**:
  1. عند رفع سيرة ذاتية تحتوي على شهادة `PMP` وخبرة في شركة `X` من `2023` إلى `Present`، تظهر `PMP` في `profile["certifications"]` وتأخذ المهارات المذكورة في تلك الخبرة `evidence_tier = "verified_experience"` و`recency = 1.0`.
  2. المهارات المكتوبة في قسم `Skills` فقط بدون ذكر في الخبرات تأخذ `evidence_tier = "declared_only"`.
- **Verification Method**:
  - اختبار آلي يرفع سيرة نموذجية ويتحقق من مخرجات `_candidate_context(load_profile())`.

---

#### [CI-104] إزالة التحيز التقني من `evaluate_job_match` ودعم الأوزان السياقية (`Required` مقابل `Preferred`)
- **Title**: De-bias `evaluate_job_match` Across All 18 Sectors & Weight by Requirement Modality
- **Current State**:
  - `evaluate_job_match` (`web_app.py:1794-1910`) يفحص قائمة `COMMON_TECH` (55 مهارة تقنية فقط) وكلمات الدور التقنية (`software, developer...` في السطر `1877`) ويعامل جميع المهارات في الإعلان بوزن متساوٍ (`F-06`).
- **Proposed Change**:
  - استبدال `COMMON_TECH` بقاموس `UNIFIED_SKILL_ALIASES` من `market_taxonomy.py` ليغطي كافة القطاعات (المحاسبة، الموارد البشرية، الهندسة، القانون، الصحة، اللوجستيات، إلخ).
  - استخدام محلل السياق لإعطاء وزن `1.0` للمهارات `required`، ووزن `0.4` للمهارات `preferred`، واستبعاد المهارات `not_required` تماماً من المقام.
  - إضافة فحص البوابات الإلزامية (`gate_warnings`: مثل فرق سنوات الخبرة الكبير أو غياب ترخيص إلزامي).
- **Technical Approach**:
  - تعديل دالة `evaluate_job_match` في `web_app.py` مع الحفاظ على جميع مفاتيح القاموس المعاد (`score`, `matched_skills`, `missing_skills`, `reasons`, `Breakdown`) وإضافة `missing_required`, `missing_preferred`, و`gate_warnings`.
- **Dependencies**: `CI-101`, `CI-103`.
- **Acceptance Criteria**:
  1. إعلان وظيفة محاسب أو أخصائي موارد بشرية يستخرج مهاراته التخصصية بدقة ويحسب درجة مطابقة عادلة.
  2. المهارات المسبوقة بـ `"not required"` لا تظهر أبداً في قائمة `missing_skills`.
- **Verification Method**:
  - اختبارات وحدة تقارن نتائج `evaluate_job_match` على 5 إعلانات من قطاعات غير تقنية (محاسبة، HR، هندسة سلامة، تسويق، قانون).

---

#### [CI-105] ترقية مقياس تقييم السيرة المحلي (`resume_evaluation`) إلى المقياس السداسي ثنائي اللغة
- **Title**: Upgrade `resume_evaluation` to the 6-Dimension Bilingual (AR/EN) Evidence Rubric
- **Current State**:
  - `resume_evaluation` (`market_insights.py:392-433`) يمنح العلامة الكاملة للقراءة عند 80 كلمة، وللنتائج عند سطرين بأفعال إنجليزية فقط، ولا يقيس نسبة المهارات الموثقة مقابل المعلنة (`F-05`).
- **Proposed Change**:
  - إعادة بناء `resume_evaluation` ليحسب الأبعاد الـ 6 المفصلة في الوثيقة `04` (اكتمال الأقسام 15، عمق الإثبات 25، الأثر الكمي والأفعال ثنائية اللغة عربي/إنجليزي 25، سلامة ATS والتواريخ 15، مواءمة السوق 10، التركيز وخلو الحشو 10).
  - إرجاع قائمة تشخيصية محددة بالأسطر التي تحتاج لإعادة صياغة والمهارات التي تفتقر لدليل (`declared_only_skills`).
- **Technical Approach**:
  - تحديث `resume_evaluation` في `market_insights.py` مع دعم كامل للأفعال والمؤشرات العربية والإنجليزية.
- **Dependencies**: `CI-103`.
- **Acceptance Criteria**:
  1. سيرة ذاتية مكتوبة باللغة العربية بالكامل تحصل على تقييم عادل ودقيق في بُعد `outcomes` و`evidence`.
  2. سيرة تحتوي على 30 مهارة في قسم المهارات بدون أي ذكر لها في الخبرات تنخفض درجتها في بُعد `Evidence-to-Claim Ratio` مع تنبيه واضح.
- **Verification Method**:
  - اختبار آلي يفحص سيرة عربية، سيرة إنجليزية قوية، وسيرة محشوة بالكلمات المفتاحية بلا أدلة.

---

### المرحلة الثانية: محرك الفجوات والجاهزية واستوديو السيرة الذكي (Phase 2: Gap Engine & Interactive CV Studio)

#### [CI-201] بناء محرك تحليل الفجوات السباعي (`career_engine.py`) وحساب الجاهزية المهنية (`Role Readiness Score`)
- **Title**: Build Deterministic `career_engine.py` with 7-Category Gap Taxonomy & Readiness Scoring
- **Current State**:
  - لا يوجد تصنيف لنوع الفجوة ولا حساب لدرجة الجاهزية المهنية للدور المستهدف.
- **Proposed Change**:
  - إنشاء وحدة `career_engine.py` تنفذ:
    1. تصنيف الفجوات السباعي (`G1` إلى `G7`: نقطة قوة موثقة، مهارة معلنة بلا دليل، صياغة ضعيفة، مهارة كامنة مرجحة، مهارة قابلة للتعلم، بوابة عبور إلزامية، فجوة خبرة طويلة).
    2. معادلة ترتيب الأولويات $P(g, R) = 100 \times (0.45 \cdot \text{Demand} + 0.35 \cdot \text{Modality} + 0.20 \cdot \text{Actionability})$.
    3. حساب `Role Readiness Score` مع فصل حالة البوابات الإلزامية (`gates_passed: bool`).
- **Technical Approach**:
  - حساب حتمي بالكامل في Python يقرأ من `career_graph` و`MarketCorpus.role_insights()` بزمن `< 50ms`.
- **Dependencies**: `CI-101`, `CI-102`, `CI-103`.
- **Acceptance Criteria**:
  1. إرجاع كائن JSON مصنف إلى الفئات السبع `G1–G7` مع نسبة الطلب في السوق لكل عنصر وحجم العينة `sample_size`.
  2. حساب التغير في الجاهزية (`readiness_delta_if_fixed`) لكل فجوة من فجوات السيرة (`G2/G3/G4`).
- **Verification Method**:
  - اختبار وحدة يتحقق من دقة تصنيف `G1–G7` وحساب الأولويات لملفات مرشحين مختلفة.

---

#### [CI-202] بناء موصي الشهادات والمشاريع المسند ببيانات السوق (`Certification & Project ROI Recommender`)
- **Title**: Implement Evidence-Backed Certification ROI & Proof-Project Recommender
- **Current State**:
  - لا يوجد فصل بين طلب المهارة وطلب الشهادة، ولا يوجد فحص لشروط الأهلية (مثل سنوات الخبرة المطلوبة لشهادة `PMP`) ولا توجيه نحو المشاريع البديلة.
- **Proposed Change**:
  - إضافة دالة `recommend_certifications_and_projects(career_graph, target_role, location)` في `career_engine.py`:
    - تحسب نسبة طلب كل شهادة في وظائف الدور المستهدف من قاعدة السوق الموحدة.
    - تتحقق من `min_years_exp` للشهادة مقارنة بـ `career_graph.years_experience` (لتجنب التوصية بشهادة متقدمة لخريج جديد وإرشاده للبديل التأسيسي).
    - تصنف كل توصية إلى: `high_roi_gate`, `project_preferred`, `nice_to_have`, أو `skip_low_value`.
- **Technical Approach**:
  - دمج بيانات `UNIFIED_CERTIFICATIONS` مع إحصاءات `MarketCorpus`.
- **Dependencies**: `CI-101`, `CI-102`, `CI-201`.
- **Acceptance Criteria**:
  1. لمحاسب في السعودية، تظهر شهادة `SOCPA` / `CPA` / `CMA` مع نسب طلبها الحقيقية في السوق.
  2. لمهارة تطبيقية مثل `Python` أو `Power BI` حيث طلب الشهادة `< 5%` وطلب المهارة مرتفع، يوصي النظام بـ `project_preferred` بدلاً من شراء شهادة.
- **Verification Method**:
  - اختبارات وحدة لـ 4 قطاعات (محاسبة، تقنية، إدارة مشاريع، سلامة مهنية HSE).

---

#### [CI-203] تطوير ميزة الاستجواب التفاعلي للسيرة الذاتية (`Interactive Gap-to-Bullet Elicitation`)
- **Title**: Build Interactive Gap-to-Bullet Elicitation Flow (`/api/cv/elicit-questions` & `/api/cv/elicit-answer`)
- **Current State**:
  - يعرض `review_cv` الأسئلة الناقصة (`missing_information`) كنص ثابت دون أي وسيلة للإجابة عنها أو تحويلها لنقاط في السيرة (`F-05`).
- **Proposed Change**:
  - إضافة مسار `POST /api/cv/elicit-questions` يولد أهم 3–5 أسئلة محددة للمهارات المعلنة بلا دليل (`G2`) أو النقاط الضعيفة (`G3`) أو المهارات الكامنة (`G4`).
  - إضافة مسار `POST /api/cv/elicit-answer` يستقبل إجابة المستخدم، يحفظها في جدول `elicited_cv_facts` كدليل موثق (`ev-user-N`)، ويستدعي مهمة `synthesize_cv_bullet` في `ai_service.py` (أو قالب حتمي عند عدم توفر AI) لتوليد سطر إنجاز احترافي بالعربية والإنجليزية وإضافته للمسودة النشطة والملف المهني.
- **Technical Approach**:
  - إضافة `SCHEMA_CV_ELICIT_SYNTHESIS` في `ai_service.py` وربط المخرجات بـ `CVDraftStore` و`profile.json`.
- **Dependencies**: `CI-103`, `CI-201`.
- **Acceptance Criteria**:
  1. إجابة المستخدم تحول مهارة من حالة `declared_only` إلى `verified_impact` وترفع درجة تقييم السيرة ودرجة الجاهزية فوراً.
  2. السطر المصاغ يحمل إسناداً صريحاً إلى `ev-user-N` ولا يختلق أرقاماً لم يذكرها المستخدم.
- **Verification Method**:
  - اختبار تكامل للمسارين `/api/cv/elicit-questions` و`/api/cv/elicit-answer` مع التحقق من تحديث `career_graph`.

---

#### [CI-204] دعم النسخ المتعددة للسيرة الذاتية حسب المسار (`Pathway CV Variants`) مع عارض الفروقات والإسناد
- **Title**: Enable Pathway-Specific CV Variants & Side-by-Side Diff/Entailment Viewer in CV Studio
- **Current State**:
  - المسودات في `cv_drafts.py` مرتبطة بإعلان وظيفة مفرد فقط، ولا يوجد عارض فروقات بصري يوضح ما تغير ولماذا.
- **Proposed Change**:
  - توسيع `cv_drafts.py` و`cv_library.py` لدعم وسم المسودة أو السيرة بـ `target_pathway` و`target_role`.
  - إضافة مكون عارض الفروقات (`Diff & Entailment Viewer`) في واجهة استوديو السيرة يعرض النص الأصلي مقابل المعدل مع شارة الدليل `[ev-...]` وسبب التعديل السوقي، بالإضافة إلى تحسين تصدير `DOCX` وإضافة طباعة `PDF` نظيفة متوافقة مع ATS (ثنائية الاتجاه RTL/LTR).
- **Technical Approach**:
  - إضافة أعمدة `target_role` و`pathway_type` عبر ترحيل آمن (`ALTER TABLE ... ADD COLUMN`) في `cv_drafts.sqlite3`.
- **Dependencies**: `CI-103`, `CI-203`.
- **Acceptance Criteria**:
  1. قدرة المستخدم على حفظ نسختين مختلفتين لهدفين مهنيين وتبديل السيرة النشطة بضغطة زر.
  2. عرض الفروقات (`Before / After`) مع معرفات الإسناد `ev-...` لكل سطر معدل.
- **Verification Method**:
  - اختبار آلي لإنشاء وتصدير مسودات متعددة المسارات والتحقق من سلامة المخرجات.

---

#### [CI-205] ربط `/api/career-insights` ببيانات السوق الحية والوظائف المتتبعة وتحديث `SCHEMA_CAREER_INSIGHT`
- **Title**: Ground `/api/career-insights` in Live Market Corpus, Gap Engine, and Tracker Data
- **Current State**:
  - يستدعي `web_app.py:2624` دالة `_ai().career_insight(profile, behavior)` دون تمرير أي بيانات من السوق أو الوظائف المتتبعة (`F-04`).
- **Proposed Change**:
  - تحديث `/api/career-insights` ليمرر مخرجات `career_engine.py` (الفجوات السباعية، إحصاءات السوق الحية للدور، الشهادات الأعلى طلباً، وملخص `TrackerStore`) إلى `ai_service.py`.
  - توسيع `SCHEMA_CAREER_INSIGHT` ليشمل الإسناد السوقي (`market_evidence`) والإسناد الشخصي (`evidence_ids`).
- **Technical Approach**:
  - الحفاظ على الحقول الستة القديمة في الاستجابة للتوافق الخلفي مع إضافة الحقول المهيكلة الجديدة.
- **Dependencies**: `CI-201`, `CI-202`.
- **Acceptance Criteria**:
  1. كل فجوة أو خطوة مقترحة في مخرجات `/api/career-insights` تتضمن نسبة طلب حقيقية من قاعدة بيانات السوق وإشارة إلى `ev-...`.
- **Verification Method**:
  - اختبار API يتحقق من تمرير بيانات السوق لمهمة `career_insight` ومطابقة المخرجات للمخطط المحدث.

---

### المرحلة الثالثة: المسارات المهنية، خارطة الطريق المستمرة، وتبويب "مساري المهني" (Phase 3: Pathways, Persistent Roadmap & Career Hub UX)

#### [CI-301] بناء محرك المسارات المهنية الأربعة (`Career Pathway Graph`: الحالي، المجاور، العمودي، الجسري)
- **Title**: Implement 4-Tier Career Pathway & Mobility Engine in `career_engine.py`
- **Current State**:
  - لا يوجد محرك يحسب المسارات البديلة أو الوظائف الجسرية أو متطلبات الترقية العمودية.
- **Proposed Change**:
  - إضافة دالة `compute_career_pathways(career_graph, market_corpus, salary_lookup)` في `career_engine.py` تولد المسارات الأربعة (`Current-Fit`, `Adjacent Pivot`, `Vertical Upgrade`, `Bridge Role`) مع حساب درجة الجاهزية، حجم الطلب الحي في السوق، متوسط الراتب المتوقع، وأهم 3 فجوات فاصلة لكل مسار.
- **Technical Approach**:
  - الاعتماد على مصفوفة التقاطع المهاري مع `ROLE_FAMILIES_AND_BRIDGES` وإحصاءات الوظائف الحية في `MarketCorpus`.
- **Dependencies**: `CI-201`.
- **Acceptance Criteria**:
  1. إرجاع 4 مسارات مهنية متميزة ومقارنة رقمية كاملة لكل مسار في أقل من `80ms`.
- **Verification Method**:
  - اختبار وحدة يتحقق من توليد المسارات الأربعة لمرشح مبتدئ، مرشح متوسط، ومرشح راغب في التحول المهني.

---

#### [CI-302] بناء قاعدة بيانات وخدمة خارطة الطريق المهنية المستمرة (`Persistent 30/60/90-Day Career Roadmap`)
- **Title**: Create `career_roadmap.py` SQLite Persistence & Dynamic Readiness Update Service
- **Current State**:
  - النصائح المهنية مؤقتة وتختفي بمجرد إغلاق الصفحة؛ لا يوجد حفظ للمراحل أو تتبع للإنجاز (`F-04`).
- **Proposed Change**:
  - إنشاء وحدة `career_roadmap.py` تدير قاعدة البيانات `.runtime/career_intelligence.sqlite3` (الجداول: `career_roadmaps`, `roadmap_milestones`, `elicited_cv_facts`, `advisor_sessions`).
  - بناء المسارين `GET/POST /api/career/roadmap` و`PATCH /api/career/roadmap/milestone`.
  - عند تحديث حالة مهمة إلى `completed`، يتم تلقائياً تحديث `career_graph` وإعادة حساب `current_readiness`.
- **Technical Approach**:
  - توليد الهيكل الأساسي لخارطة الـ 30/60/90 يوماً حتمياً من الفجوات مرتبة الأولوية (`CI-201` و`CI-202`) مع إثراء نصي اختياري من `ai_service.py`، مما يضمن عمل الميزة حتى بدون مفتاح AI!
- **Dependencies**: `CI-201`, `CI-202`, `CI-301`.
- **Acceptance Criteria**:
  1. بقاء خارطة الطريق محفوظة عند إعادة تحميل الصفحة أو تسجيل الدخول مجدداً.
  2. ارتفاع `current_readiness` تلقائياً فور تعليم مهمة مهارة أو مشروع كمكتملة.
- **Verification Method**:
  - اختبار دورة حياة كاملة لخارطة الطريق (إنشاء $\leftarrow$ استرجاع $\leftarrow$ إكمال مهمة $\leftarrow$ التحقق من ارتفاع الجاهزية).

---

#### [CI-303] إطلاق تبويب "مساري المهني" (`Career Intelligence Hub`) في الواجهة الأمامية وإعادة تنظيم `content-profile`
- **Title**: Build Unified `content-career` ("مساري المهني") Tab & Streamline `content-profile` UX
- **Current State**:
  - ميزات التطوير المهني مبعثرة ومخفية في أسفل `content-profile` وداخل `<details>` في `content-search` (`F-08`).
- **Proposed Change**:
  - إضافة التبويب الرئيسي **"مساري المهني" (`content-career`)** في `web_app.py` مع شريط الجاهزية التنفيذي والأقسام الفرعية الأربعة (تشخيص الفجوات والجاهزية، المسارات المهنية الأربعة، الشهادات والمشاريع، خارطة الطريق والمستشار الذكي).
  - إضافة المسار المجمع `GET /api/career/hub` لتغذية التبويب بالكامل في طلب واحد سريع.
  - تنظيف تبويب `content-profile` ليركز بوضوح على الهوية المهنية واستوديو السيرة التفاعلي (`CV Studio`).
- **Technical Approach**:
  - تصميم متجاوب (Responsive RTL/LTR) يتبع نظام التصميم الحالي في `web_app.py` ويدعم كافة حالات الواجهة الـ 7 (بما فيها حالة المبتدئ وحالة العمل المحلي بدون AI).
- **Dependencies**: `CI-201`, `CI-202`, `CI-301`, `CI-302`.
- **Acceptance Criteria**:
  1. ظهور تبويب "مساري المهني" في شريط التنقل الرئيسي وتحميل بياناته في `< 200ms`.
  2. عمل التبويب بكامل أقسامه الأربعة سواء كان مزود الـ AI مفعلاً أم غير مفعل.
- **Verification Method**:
  - فحص DOM واختبار استجابة الواجهة والمسار `/api/career/hub`.

---

#### [CI-304] بناء محاكي الجاهزية المهنية الفوري (`"Am I Ready for Role X?" Simulator`)
- **Title**: Implement Instant Role Readiness Simulator (`/api/career/simulate-role`)
- **Current State**:
  - لا يستطيع المستخدم اختبار جاهزيته لأي مسمى وظيفي افتراضي في السوق بضغطة زر.
- **Proposed Change**:
  - إضافة مسار `POST /api/career/simulate-role` وواجهة المحاكي الفوري في أعلى تبويب "مساري المهني" لإعطاء حكم جاهزية فوري لأي دور ومدينة مع تفصيل البوابات الإلزامية وأسرع 3 خطوات.
- **Dependencies**: `CI-201`, `CI-303`.
- **Acceptance Criteria**:
  1. استجابة فورية (`< 100ms`) تعرض حكم الجاهزية، حجم العينة في السوق، والبوابات الإلزامية.
- **Verification Method**:
  - اختبار آلي لمحاكاة 3 أدوار مختلفة لنفس الملف الشخصي.

---

#### [CI-305] بناء مترجم الخبرات القابلة للنقل (`Experience-to-Value Reframer`) للتحول المهني وحديثي التخرج
- **Title**: Implement Transferable Experience-to-Value Reframer (`/api/career/reframe-experience`)
- **Current State**:
  - المنتقلون مهنياً وحديثو التخرج لا يملكون أداة لترجمة خبراتهم الأكاديمية أو السابقة إلى لغة المجال الجديد.
- **Proposed Change**:
  - إضافة مسار `/api/career/reframe-experience` يحلل نقاط الخبرة والمشاريع الحالية ويعيد تأطيرها بلغة الكفاءات القياسية للدور المستهدف مع الحفاظ الصارم على الإسناد (`ev-...`).
- **Dependencies**: `CI-103`, `CI-301`.
- **Acceptance Criteria**:
  1. إنتاج جدول شفاف يربط كل مهمة سابقة بالكفاءة المكافئة في الدور الجديد والصياغة المقترحة المسندة.
- **Verification Method**:
  - اختبار آلي يتحقق من عدم اختلاق أي حقيقة غير موجودة في `ev-ids`.

---

### المرحلة الرابعة: المستشار الحواري وحلقة التغذية الراجعة والجودة (Phase 4: Grounded Advisor, Outcome Loop & QA)

#### [CI-401] تفعيل المستشار المهني الحواري المسند عبر `BoundedConversation` (`/api/career/advisor/chat`)
- **Title**: Activate Multi-Turn Grounded AI Career Advisor Using `BoundedConversation`
- **Current State**:
  - الكلاس `BoundedConversation` في `ai_service.py:610` غير مستخدم في التطبيق (`F-07`).
- **Proposed Change**:
  - إضافة مهمة `career_advisor_chat` ومخطط `SCHEMA_CAREER_ADVISOR_REPLY` في `ai_service.py`.
  - بناء المسار `POST /api/career/advisor/chat` الذي يسترجع جلسة الحوار من جدول `advisor_sessions`، ويحقن ملخص (`career_graph` + إحصاءات السوق للدور + الفجوات + خارطة الطريق + تشخيص `TrackerStore`)، ويعيد إجابة مسندة مع أزرار إجراءات فورية (`suggested_actions`).
  - توفير وضع إجابة تشخيصية حتمية (`Deterministic Advisor Fallback`) في حال عدم توفر مفتاح AI أو انتهاء الميزانية اليومية!
- **Dependencies**: `CI-201`, `CI-302`, `CI-303`.
- **Acceptance Criteria**:
  1. حفظ سياق المحادثة عبر عدة رسائل متتالية مع احترام سقف `BoundedConversation` (`max_messages=12`).
  2. إرجاع `evidence_ids` و`market_facts_used` وأزرار إجراءات قابلة للنقر في كل إجابة.
- **Verification Method**:
  - اختبار حوار متعدد الأدوار (3 رسائل متتالية) في الوضعين (مع AI وبدون AI).

---

#### [CI-402] بناء حلقة التغذية الراجعة من نتائج التقديم (`Application Outcome & Rejection Diagnostic Loop`)
- **Title**: Connect `TrackerStore` Outcomes to Gap Engine for Conversion & Rejection Diagnostics
- **Current State**:
  - `TrackerStore` معزول تماماً عن تحليل السيرة والفجوات (`F-09`).
- **Proposed Change**:
  - إضافة محلل `diagnose_application_outcomes(user_id, career_graph, tracker_items, market_corpus)` في `career_engine.py` يفحص الوظائف ذات الحالة `rejected` أو العالقة في `applied`، ويكتشف القواسم المشتركة (بوابات إلزامية، مهارات متكررة ناقصة، أو ضعف كثافة الأدلة في السيرة).
  - عرض بطاقة التشخيص في كل من تبويب `متابعة الطلبات (Tracker)` وتبويب `مساري المهني`.
- **Dependencies**: `CI-201`, `CI-303`.
- **Acceptance Criteria**:
  1. عند وجود 3+ وظائف مرفوضة أو غير مجاب عليها تشترك في مهارة ناقصة أو شرط خبرة، يكتشف المحرك هذا النمط ويعرض توصية تصحيحية محددة.
- **Verification Method**:
  - اختبار وحدة يغذي `TrackerStore` بـ 5 وظائف تشترك في فجوة محددة ويتحقق من دقة تقرير التشخيص.

---

#### [CI-403] بناء كاشف تشبع الشهادات النظري (`Certificate Saturation & Dilution Detector`)
- **Title**: Implement Certificate Saturation & Signal Dilution Detector in `career_engine.py`
- **Current State**:
  - لا ينبه النظام المستخدم الذي يكدس عشرات الدورات النظرية في سيرته على حساب المشاريع العملية.
- **Proposed Change**:
  - إضافة فحص حتمي في `career_engine.py` يقيس نسبة الدورات النظرية إلى المشاريع التطبيقية ونقاط الأثر الكمي، ويصدر تنبيهاً في استوديو السيرة وموصي الشهادات عند تجاوز حد التشبع.
- **Dependencies**: `CI-103`, `CI-202`.
- **Acceptance Criteria**:
  1. رصد حالة التشبع عندما تتجاوز الدورات النظرية 5 دورات مع وجود `0` مشاريع تطبيقية، وتحويل التوصية الأولى في خارطة الطريق إلى بناء مشروع عملي.
- **Verification Method**:
  - اختبار وحدة بملف مرشح مكدس بالدورات النظرية.

---

#### [CI-404] بناء حزمة اختبارات التحقق الشاملة (`tests/test_career_intelligence.py`)
- **Title**: Create Comprehensive End-to-End Automated Test Suite for Career Intelligence System
- **Current State**:
  - الاختبارات الحالية تغطي الميزات الأساسية ولكن لا توجد اختبارات لمنظومة الذكاء المهني الموحدة.
- **Proposed Change**:
  - إنشاء ملف اختبارات شامل `tests/test_career_intelligence.py` يغطي جميع التذاكر من `CI-101` إلى `CI-403`، بما في ذلك اختبارات عدم الانحدار (`Zero Regression`) على الاختبارات الحالية.
- **Dependencies**: `CI-101` إلى `CI-403`.
- **Acceptance Criteria**:
  1. نجاح 100% من اختبارات `tests/test_career_intelligence.py` وكافة اختبارات المستودع القائمة.
- **Verification Method**:
  - تشغيل `/usr/bin/python3 -m unittest discover -s tests` والتحقق من نجاح جميع الاختبارات.


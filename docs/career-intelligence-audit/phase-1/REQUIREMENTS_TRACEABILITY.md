# مصفوفة تتبع المتطلبات ومعايير القبول — Phase 1 Requirements Traceability Matrix

- **تاريخ التدقيق**: 2026-10-17
- **المصادر المرجعية**:
  - `docs/career-intelligence-planning/04-Feature-Specifications.md`
  - `docs/career-intelligence-planning/06-Technical-Architecture-Blueprint.md`
  - `docs/career-intelligence-planning/07-Prioritized-Implementation-Roadmap.md`
  - `docs/career-intelligence-planning/08-Quality-Evaluation-And-Acceptance-Framework.md`
  - `docs/career-intelligence-planning/DECISIONS.md`

---

## ملخص التتبع حسب التذكرة

| التذكرة | إجمالي المتطلبات الفرعية | مكتمل بالكامل (`PASS`) | مكتمل جزئياً (`PARTIAL`) | غير منفذ / معطوب (`FAIL`) | الحكم العام للتذكرة |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **CI-101** | 6 | 1 | 3 | 2 | **`PARTIAL`** |
| **CI-102** | 5 | 2 | 3 | 0 | **`PARTIAL`** |
| **CI-103** | 6 | 2 | 2 | 2 | **`FAIL`** |
| **CI-104** | 5 | 2 | 2 | 1 | **`PARTIAL`** |
| **CI-105** | 5 | 1 | 2 | 2 | **`PARTIAL`** |
| **المجموع** | **27** | **8 (29.6%)** | **12 (44.4%)** | **7 (25.9%)** | **`FAIL`** |

---

## 1. تتبع متطلبات التذكرة `CI-101`: Unified Taxonomy & Token-Window Classifier

| رمز المتطلب | المتطلب الأصلي في وثائق التخطيط (`06`, `07`, `08`) | حالة التنفيذ | الدليل البرمجي وموضع الفحص | الملاحظات المرتبطة |
| :---: | :--- | :---: | :--- | :---: |
| **CI-101-R1** | إنشاء `market_taxonomy.py` يضم `UNIFIED_CERTIFICATIONS` لـ `52` شهادة مهنية عبر 18 قطاعاً مع شروط الأهلية (`min_years_exp`, `is_license_gate`, `prep_weeks_estimate`). | **`PARTIAL`** | `market_taxonomy.py:217-755` يحتوي على `51` شهادة (وليس 52). والأخطر أن نمط شهادة `STEP` (`\bSTEP\b`) يُترجم مع `re.IGNORECASE` فيطابق كلمة `"step"` الإنجليزية العادية في 66 وظيفة من أصل 68. | `AUD-101`, `AUD-115` |
| **CI-101-R2** | تضمين `UNIFIED_SKILL_ALIASES` (`+260` مهارة) مع تصنيف القطاع (`sector`) ونوع المهارة (`skill_type`) وقابلية التعلم (`learnability`) واستيرادها في `market_insights.py` و`job_archive.py` و`cv_parser.py`. | **`FAIL`** | `market_taxonomy.py` لا يحتوي إطلاقاً على `UNIFIED_SKILL_ALIASES` ولا `UNIFIED_SKILL_TAXONOMY` (رغم ذكره في السطر 7 من docstring الملف!)، ولم يتم استيراده في `cv_parser.py` أو `job_archive.py`. | `AUD-110` |
| **CI-101-R3** | تعريف خريطة العائلات الوظيفية `ROLE_FAMILIES_CATALOG` لـ `18+` قطاعاً مع المسارات الجسرية المتجاورة (`adjacent_families`). | **`FAIL`** | `market_taxonomy.py:772-874` يعرّف **9 عائلات فقط**، ويغفل 9 عائلات كاملة (التسويق، القانون والامتثال، التصميم، المبيعات، الهندسة والإنشاءات، التعليم، الرعاية الصحية، خدمة العملاء، الإدارة/المنتجات). كما أن `resolve_role_family` يستخدم تطابق السلاسل الجزئي ثنائي الاتجاه فيصنف `"IT"` كـ `accounting_finance` و`"AI"` كـ `operations_supplychain`. | `AUD-105` |
| **CI-101-R4** | بناء محلل نافذة الرموز السياقي `classify_token_window_modality` لعزل النفي في الجمل المركبة بالعربية والإنجليزية بدقة `>= 95%`. | **`PARTIAL`** | `market_taxonomy.py:94-198` يجتاز اختبار الجملة البسيطة `"SQL and Excel are required, while CPA is not required"`، لكنه يفشل في 7 من 19 حالة حدية وعدائية (`63.2%`): منها اقتران العطف العربي بالواو (`ولكن`)، وجود `optional` بين قوسين، والقوائم النقطية التي تزيد عن 4 أسطر. | `AUD-106` |
| **CI-101-R5** | استبدال `_CERT_PATTERNS` في `market_insights.py` بالقاموس الموحد من `market_taxonomy.py`. | **`PARTIAL`** | `market_insights.py:36-57` أضاف مفاتيح `CERTIFICATIONS_CATALOG` فوق المفاتيح الـ 14 القديمة بدلاً من توحيدها، مما أنتج `64` مفتاحاً وتسبب في ازدواجية 13 شهادة (`PMP`, `CKA`, `CKAD`, `Security+`, `AZ-900`, `AZ-104`, `AZ-305`, `AWS SAA`, إلخ) في تقارير السوق. | `AUD-104` |
| **CI-101-R6** | إصلاح منطق تحديث المهارات في `MarketCorpus.record_jobs()` (`market_insights.py:293-300`) ليعتمد على النص الأحدث والأشمل بدلاً من الاتحاد اللانهائي `set(skills) | set(old["skills"])`. | **`PASS`** | `market_insights.py:294-300` يستبدل المهارات بـ `fresh_skills` عندما يكون الوصف الجديد مساوياً أو أطول من القديم، وتم التحقق منه في `test_market_corpus_record_jobs_update_cleans_skills`. | — |

---

## 2. تتبع متطلبات التذكرة `CI-102`: Unify Ingestion Pipeline & Backfill MarketCorpus

| رمز المتطلب | المتطلب الأصلي في وثائق التخطيط (`06`, `07`, `08`) | حالة التنفيذ | الدليل البرمجي وموضع الفحص | الملاحظات المرتبطة |
| :---: | :--- | :---: | :--- | :---: |
| **CI-102-R1** | كتابة دالة ترحيل ذرية ومحصنة ضد التكرار `MarketCorpus.backfill_from_job_archive()` لترحيل سجلات `job_archive.sqlite3` (`2,984` وظيفة). | **`PARTIAL`** | `market_insights.py:311-388` ينفذ الترحيل الذري وهو محصن ضد التكرار عند إعادة التشغيل (`before=3141, after=3141`). لكن السطر `331` يولّد رابطاً احتياطياً `archive://{portal}/{job_id}` يرفضه `canonical_url()` دائماً لأنه يقبل `http/https` فقط، كما يغيب الدمج الضبابي (`SequenceMatcher >= 0.94`) الموجود في `record_jobs`. | `AUD-112` |
| **CI-102-R2** | تعديل `ops/market_sweep.py` ليغذي كلاً من `JobArchive` و`MarketCorpus` في نفس الدورة. | **`PASS`** | `ops/market_sweep.py:221, 247-250` ينشئ كائن `MarketCorpus` ويستدعي `corpus.record_jobs(jobs, source=portal, ...)` داخل كتلة `try/except` آمنة. | — |
| **CI-102-R3** | ضمان تغذية `MarketCorpus` و`JobArchive` بشكل موحد في `web_app.py` (`/api/search`). | **`PARTIAL`** | `web_app.py:2424` يمرر `raw_results` قبل التوحيد القياسي ومع `source=""` عندما تكون `portal == "all"`، مما يؤدي لتجاهل أي وظيفة خام لا تحمل حقل `portal`/`source` صريح، بينما `_job_archive().record(standardized)` في السطر `2533` يستقبل الوظائف الموحدة بعد معالجتها. | `AUD-112` |
| **CI-102-R4** | ارتفاع حجم عينة الوظائف النشطة في `.runtime/market_corpus.sqlite3` إلى `>= 2,984` وظيفة. | **`PASS`** | فحص القراءة فقط على `.runtime/market_corpus.sqlite3` أكد وجود `3,141` وظيفة في جدول `public_jobs` و`6,295` سجل مصدر في `public_job_sources`. | — |
| **CI-102-R5** | ظهور الشهادات الاحترافية (`STEP`, `CPA`, `NEBOSH`, `SOCPA`, `PMP`) بدقة في `MarketCorpus.report()`. | **`PARTIAL`** | الشهادات تظهر في `MarketCorpus.report()`، لكن `STEP` مضخمة بـ `66` إيجابية كاذبة (`AUD-101`)، و`PMP` وغيرها مكررة مرتين بأسماء مختلفة (`AUD-104`). | `AUD-101`, `AUD-104` |

---

## 3. تتبع متطلبات التذكرة `CI-103`: Preserve Structured CV Entities & Build Career Graph

| رمز المتطلب | المتطلب الأصلي في وثائق التخطيط (`04`, `06`, `07`) | حالة التنفيذ | الدليل البرمجي وموضع الفحص | الملاحظات المرتبطة |
| :---: | :--- | :---: | :--- | :---: |
| **CI-103-R1** | تحديث `CV_MATCHING_FIELDS` في `cv_library.py` و`apply_cv_to_profile()` و`_candidate_context()` في `web_app.py` للاحتفاظ بـ `experience_entries`, `projects`, `certifications`, `skill_counts`, `extraction_quality` دون تسطيح. | **`PARTIAL`** | تم حفظ الكيانات في `apply_cv_to_profile` (`web_app.py:961-985`)، لكن عند تبديل السيرة الذاتية لسيرة أخرى لا تحتوي على إثراء ذكي، يتسرب حقل `ai_enrichment` من السيرة القديمة لأن `apply_cv_to_profile` لا يمسحه. | `AUD-113` |
| **CI-103-R2** | بناء `build_career_graph(profile, parsed_cv)` في `career_engine.py` وحساب `evidence_tier` (`verified_impact`, `verified_experience`, `declared_only`) و`proficiency_weight` (`1.0`, `0.85`, `0.45`). | **`FAIL`** | يعمل للسير الإنجليزية فقط، لكنه **يفشل بنسبة 100% في مطابقة المهارات داخل نقاط الخبرة المكتوبة بالعربية** (`career_engine.py:162` يبحث عن الاسم الإنجليزي المعياري `python` فقط ولا يتعرف على `بايثون` أو `الخدمات المصغرة`). كما أن `_QUANTIFIED_IMPACT_RE` يعتبر عبارة `"3 years"` أثراً كمياً (`verified_impact`). | `AUD-103`, `AUD-114` |
| **CI-103-R3** | حساب معامل الحداثة الزمنية `recency`: `1.0` (حالي أو آخر سنتين)، `0.75` (`2-5` سنوات)، `0.50` (`> 5` سنوات)، و`0.8` عند غياب التواريخ (`04-Feature-Specifications.md:34-37, 74`). | **`PARTIAL`** | `career_engine.py:55, 83` يعيد `0.75` عند غياب التواريخ (بينما المواصفة `04` نصت على `0.8` مع تنبيه، ووثيقة `tickets/CI-103.md` ادعت أنه يعيد `0.50`!). كما أنه يحسب العمر بطرح السنوات `current_year - end_year` معتبراً `diff <= 1` لـ `1.0` و`diff <= 3` لـ `0.75` بدلاً من `2` و`5` سنوات. | `AUD-109`, `AUD-113` |
| **CI-103-R4** | ربط كل مهارة في `skill_matrix` بمعرفات الأدلة النصية `evidence_ids` (`ev-1..40`) والوظائف المستخدمة فيها `roles_used`. | **`PASS`** | `career_engine.py:166-205` يربط `evidence_ids` من `build_cv_evidence` ويسجل `roles_used` (بشرط تطابق اللغة). | — |
| **CI-103-R5** | استنتاج المهارات الكامنة `latent_candidates` وفصلها تماماً عن `skill_matrix` و`profile["skills"]` حتى يؤكدها المستخدم. | **`PASS`** | `career_engine.py:217-231` يضع المهارات الكامنة في قائمة `latent_candidates` منفصلة دون تلويث `skill_matrix` أو `profile["skills"]`. | — |
| **CI-103-R6** | توافق هيكل `career_graph` مع المستهلكين في النظام (`evaluate_job_match` في `web_app.py`) ودقة توثيق التنفيذ. | **`FAIL`** | **خلل تكاملي حرج**: `web_app.py:1840` يقرأ `profile["career_graph"].get("skills", {})` كقاموس بينما `career_engine.py:254` ينتج `skill_matrix` كقائمة! كما أن `tickets/CI-103.md` يحتوي على توثيق مختلق يدعي تعديل قاعدة بيانات `cv_library.sqlite3` غير الموجودة. | `AUD-102`, `AUD-109` |

---

## 4. تتبع متطلبات التذكرة `CI-104`: De-bias Job Matching & Requirement Modality

| رمز المتطلب | المتطلب الأصلي في وثائق التخطيط (`04`, `06`, `07`) | حالة التنفيذ | الدليل البرمجي وموضع الفحص | الملاحظات المرتبطة |
| :---: | :--- | :---: | :--- | :---: |
| **CI-104-R1** | إزالة قائمة `COMMON_TECH` المتحيزة تقنياً من `evaluate_job_match` (`web_app.py:1831`) واستبدالها بقاموس المهارات متعدد القطاعات والشهادات المهنية. | **`PASS`** | تم حذف `COMMON_TECH` واستخدام `extract_skills(text)` و`extract_certifications_from_text(text)` في `web_app.py:1894, 1915`. | — |
| **CI-104-R2** | تطبيق أوزان الإلزامية السياقية (`required = 1.0`, `preferred = 0.4`, `not_required = 0.0` يُستثنى كلياً من المقام ومن `missing_skills`). | **`PASS`** | `web_app.py:1887-1926` يستثني `not_required` من المقام ومن `missing_skills` ويعطي وزن `0.4` لـ `preferred` مع فصله في `missing_preferred`. (يتأثر فقط بدقة المصنف في الحالات الحدية `AUD-106`). | `AUD-106` |
| **CI-104-R3** | إصدار تحذيرات بوابات العبور الإلزامية `gate_warnings` عند غياب ترخيص مهني إلزامي (`is_license_gate` / `hard_gate`) أو فارق خبرة `>= 3` سنوات، وانعكاس ذلك على التقييم. | **`PARTIAL`** | `web_app.py:1955-1956, 1986-1991` يصدر `gate_warnings`، لكن: (1) شهادة `STEP` تطلق تحذير ترخيص إلزامي كاذب على أي إعلان يحتوي كلمة `"step"` (`AUD-101`)، و(2) غياب ترخيص إلزامي قاطع (`SOCPA`) لا يمنع منح الوظيفة درجة `78/100` وتصنيف `"Strong Fit"` (`توافق قوي جداً`) (`AUD-111`). | `AUD-101`, `AUD-111` |
| **CI-104-R4** | مطابقة شهادات المرشح ومهاراته من الملف الشخصي ومن `career_graph` بدقة دون إيجابيات كاذبة. | **`FAIL`** | `web_app.py:1840` يفشل في قراءة مهارات `career_graph` لأن المفتاح الفعلي هو `skill_matrix` وليس `skills`، والسطر `1857` يحول قواميس الشهادات `cgc` إلى نص `str(cgc)` ثم يجري بحثاً جزئياً `c_canon.lower() in cc` في السطر `1948`، مما يمنح المرشح شهادات لم يحصل عليها (`CPA`, `STEP`). | `AUD-102` |
| **CI-104-R5** | إزالة التحيز التقني من حساب `career_score` عبر مطابقة العائلات الوظيفية الـ 18. | **`PARTIAL`** | `web_app.py:2000-2006` يستدعي `resolve_role_family`، لكن لأن `ROLE_FAMILIES_CATALOG` يضم 9 عائلات فقط ويعاني من خطأ التطابق الجزئي (`AUD-105`)، فإن 9 قطاعات غير تقنية (التسويق، القانون، التصميم، المبيعات، الهندسة المدنية...) تعود `None` ولا تحصل على نقاط العائلة الوظيفية. | `AUD-105` |

---

## 5. تتبع متطلبات التذكرة `CI-105`: Upgrade Resume Evaluation to 6D Bilingual Rubric

| رمز المتطلب | المتطلب الأصلي في وثائق التخطيط (`04`, `06`, `07`) | حالة التنفيذ | الدليل البرمجي وموضع الفحص | الملاحظات المرتبطة |
| :---: | :--- | :---: | :--- | :---: |
| **CI-105-R1** | ترقية `resume_evaluation` (`market_insights.py:506`) إلى 6 أبعاد موزونة (100 نقطة) حسب المواصفة `04-Feature-Specifications.md:88-93`: (1) Structure & Contact 15، (2) Evidence-to-Claim 25، (3) Quantified Outcomes & Action Verbs 25، (4) ATS Parseability & Chronology 15، (5) Target Role Market Alignment 10، (6) Signal Clarity & Focus 10. | **`FAIL`** | احتفظ الكود بالمفاتيح الستة القديمة (`readability` 15, `sections` 15, `evidence` 25, `outcomes` 25, `contact` 10, `skills` 10): فخصص `25` نقطة للأقسام والاتصال بدلاً من `15`، وأغفل كلياً البعد السادس **التركيز المهني وخلو السيرة من التشتت (`Signal Clarity & Focus`: 10 نقاط)**، وجعل بُعد `skills` يفحص وجود 5 مهارات فقط دون قياس المواءمة مع الدور المستهدف في الدرجة. | `AUD-108` |
| **CI-105-R2** | دعم قواميس أفعال الإنجاز ثنائية اللغة (عربي/إنجليزي) ومقاييس الأثر الكمي في بُعد `outcomes` (25 نقطة) بدقة. | **`PARTIAL`** | أُضيفت أفعال الإنجاز العربية والإنجليزية (`BILINGUAL_ACTION_VERBS`)، لكن `QUANTIFIED_METRICS` (`market_insights.py:500`) يحتوي على `\b(?:...|[1-9]\d{2,})\b` الذي يطابق أي عدد من 3 أرقام فأكثر بلا وحدة قياس، فيعتبر **السنوات الميلادية (`2022`, `2023`, `2024`) أرقام أثر كمي** ويمنح `25/25` لسير تخلو تماماً من أي إنجاز كمي! | `AUD-107` |
| **CI-105-R3** | حساب نسبة الإثبات مقابل الادعاء (`Evidence-to-Claim Ratio`) ومعاقبة حشو الكلمات المفتاحية (أكثر من 15 مهارة معلنة مع أقل من 35% موثقة في الخبرة). | **`PASS`** | `market_insights.py:594-637` يحسب النسبة بدقة، ويدعم المرادفات العربية الأساس، ويخفض درجة `evidence` إلى `<= 8 / 25` عند اكتشاف حشو المهارات، ويعيد `declared_only_skills` و`lines_needing_evidence`. | — |
| **CI-105-R4** | دمج `assess_extraction_quality()` من `cv_parser.py` في بُعد سلامة الاستخراج وتوافق ATS (`15` نقطة). | **`FAIL`** | `market_insights.py:560-567` لم يستورد ولم يستدعِ `assess_extraction_quality()` من `cv_parser.py`، واكتفى بفحص `len(words) >= 60` وعدم وجود `(cid:\d+)`. | `AUD-108` |
| **CI-105-R5** | التعامل الآمن مع النصوص الفارغة أو المفقودة وإرجاع حالة `unknown` دون أخطاء. | **`PASS`** | `market_insights.py:548-557` يعيد `score=None` وحالة `unknown` لجميع الأبعاد عند غياب نص السيرة الذاتية. | — |


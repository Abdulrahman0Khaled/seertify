# نتائج اختبارات التحقق المستقلة وتقييم جودة الاختبارات — Independent Test Results

- **تاريخ التدقيق**: 2026-10-17
- **بيئة الاختبار**: Python 3.12 (`unittest`) + سكربتات تحقق مستقلة وعدائية في الذاكرة وعلى نسخ مؤقتة معزولة (`tempfile.TemporaryDirectory`) دون مساس بالكود الإنتاجي أو قواعد البيانات الحية.

---

## 1. تقييم جودة اختبارات المنفذ الحالية (`tests/test_career_intelligence.py`)

قام الإيجنت المنفذ بإنشاء 17 اختباراً في `tests/test_career_intelligence.py` واجتازها جميعاً (`Ran 17 tests in 0.308s — OK`). غير أن تدقيق الكود المصدري لهذه الاختبارات كشف القصور المنهجي التالي:

| مجموعة الاختبار في `test_career_intelligence.py` | عدد الاختبارات | ما الذي تختبره فعلياً؟ | ما الذي أغفلته (Blind Spots) وتسبب في مرور أخطاء حرجة؟ | تقييم كفاية الاختبار |
| :--- | :---: | :--- | :--- | :---: |
| **`TestCI101TaxonomyAndModality`** | 6 | جملة إنجليزية واحدة (`SQL and Excel are required, while CPA is not required`)، جملة عربية واحدة بفاصلة (`، بينما لا يشترط PMP`)، فحص وجود 8 شهادات، واختبار `len(ROLE_FAMILIES_CATALOG) >= 8`. | 1. خفّضت سقف التحقق من العائلات الوظيفية في الاختبار إلى `>= 8` (`السطر 133`) بدلاً من `18` المطلوبة في المواصفة!<br>2. لم تختبر `STEP` على نصوص إنجليزية عادية تحتوي كلمة `"step"`.<br>3. لم تختبر ازدواجية الشهادات في `MarketCorpus.report()`.<br>4. لم تختبر `resolve_role_family` على مدخلات قصيرة (`IT`, `AI`, `BI`) أو قطاعات التسويق والقانون. | **ضعيفة (Happy-Path Only)** |
| **`TestCI102MarketIngestionAndBackfill`** | 2 | ترحيل وظيفتين اصطناعيتين بـ `https://`، وفحص أن عدد وظائف الكوربس الحي `>= 2984` وأن `_CERT_PATTERNS` يجد تطابقاً في أول 1000 وصف. | 1. لم تختبر وظيفة أرشيف بدون `url` خارجي (حيث يفشل `archive://`).<br>2. لم تفحص مخرجات `MarketCorpus.report()` الحية التي كانت ستكشف فوراً تكرار `PMP` و66 إيجابية كاذبة لـ `STEP`. | **سطحية** |
| **`TestCI103CareerGraphAndStructuredEntities`** | 1 | اختبار واحد فقط (`test_acceptance_criteria_career_graph_tiers_and_recency`) بسيرة إنجليزية بالكامل. | 1. **صفر اختبارات لسيرة ذاتية عربية** في `build_career_graph` (وهو ما أخفى الفشل الكامل `AUD-103`).<br>2. لم تختبر تمرير مخرجات `apply_cv_to_profile` إلى `evaluate_job_match` (وهو ما أخفى الكسر التكاملي `AUD-102`).<br>3. لم تختبر تبديل السيرة الذاتية (`CV1 -> CV2`). | **غير كافية إطلاقاً** |
| **`TestCI104MultiSectorJobMatch`** | 5 | 5 اختبارات قطاعية إنجليزية للمحاسبة، الموارد البشرية، السلامة، التسويق، والقانون. | 1. مررت `profile` يدوياً بدون `career_graph` في جميع الاختبارات الخمسة، فلم تكتشف أن `evaluate_job_match` يقرأ مفتاحاً خاطئاً `career_graph["skills"]` ويحول قواميس الشهادات إلى نصوص!<br>2. في اختبار السلامة (`HSE`)، لم تفحص `fit["score"]` أو `fit["fit_band"]` عند غياب الترخيص الإلزامي. | **متوسطة (تفتقر لاختبار التكامل)** |
| **`TestCI105BilingualResumeEvaluation`** | 3 | سيرة عربية قوية، سيرة محشوة بـ 25 مهارة، وسيرة فارغة. | 1. لم تختبر سيرة ذاتية تحتوي على سنوات زمنية (`2022`, `2023`) بدون مقاييس أثر (وهو ما أخفى `AUD-107`).<br>2. لم تختبر دمج `assess_extraction_quality()` ولا تأثير `target_job` أو `market_report` على درجة الأبعاد. | **جزئية** |

---

## 2. نتائج اختبارات التحقق المستقلة والعدائية (Independent Adversarial Test Suite Results)

تم تصميم وتشغيل **32 اختبار تحقق مستقل وعدائي** عبر التذاكر الخمس. فيما يلي جدول النتائج التفصيلي:

### A. نتائج الاختبارات المستقلة لتصنيف الإلزامية والنفي (`CI-101` — 19 حالة)

| # | النص المختبر | الكيان | التصنيف المتوقع | التصنيف الفعلي | النتيجة | سبب الفشل (إن وجد) |
| :-: | :--- | :---: | :---: | :---: | :---: | :--- |
| 01 | `SQL and Excel are required, while CPA is not required` | `SQL` | `required` | `required` | **PASS** | — |
| 02 | `SQL and Excel are required, while CPA is not required` | `Excel` | `required` | `required` | **PASS** | — |
| 03 | `SQL and Excel are required, while CPA is not required` | `CPA` | `not_required` | `not_required` | **PASS** | — |
| 04 | `يشترط إتقان بايثون وSQL، بينما لا يشترط PMP` | `بايثون` | `required` | `required` | **PASS** | — |
| 05 | `يشترط إتقان بايثون وSQL، بينما لا يشترط PMP` | `PMP` | `not_required` | `not_required` | **PASS** | — |
| 06 | `Python is required while PMP is not required` | `Python` | `required` | `required` | **PASS** | — |
| 07 | `Python is required while PMP is not required` | `PMP` | `not_required` | `not_required` | **PASS** | — |
| 08 | `SQL is mandatory but CPA is not required` | `SQL` | `required` | `required` | **PASS** | — |
| 09 | `SQL is mandatory but CPA is not required` | `CPA` | `not_required` | `not_required` | **PASS** | — |
| 10 | `يشترط إتقان SQL ولكن لا يشترط شهادة PMP` | `SQL` | `required` | `not_required` | **FAIL** | `CLAUSE_BOUNDARY_RE` لا يفصل عند `ولكن`، فينتقل النفي إلى `SQL` (`AUD-106`). |
| 11 | `يشترط إتقان SQL ولكن لا يشترط شهادة PMP` | `PMP` | `not_required` | `not_required` | **PASS** | — |
| 12 | `No PMP required though Python is required` | `PMP` | `not_required` | `required` | **FAIL** | `though` غير موجودة في فواصل الجمل، فغلبت `required` الثانية (`AUD-106`). |
| 13 | `No PMP required though Python is required` | `Python` | `required` | `not_required` | **FAIL** | تسرب النفي `No PMP required` إلى `Python` لغياب فاصل `though` (`AUD-106`). |
| 14 | `Required skills: Python, Docker, Kubernetes, PostgreSQL, Redis, Linux, Git, and AWS (Terraform is optional)` | `Python` | `required` | `required` | **PASS** | — |
| 15 | `Required skills: Python, Docker, Kubernetes, PostgreSQL, Redis, Linux, Git, and AWS (Terraform is optional)` | `AWS` | `required` | `not_required` | **FAIL** | كلمة `optional` في `(Terraform is optional)` موجودة في `NEGATION_WINDOW_RE` وتسربت إلى `AWS` (`AUD-106`). |
| 16 | `Required skills: ... and AWS (Terraform is optional)` | `Terraform` | `preferred` | `not_required` | **FAIL** | `optional` مصنفة كنفي `not_required` بدلاً من `preferred` (`AUD-106`). |
| 17 | `Python is not only preferred but required` | `Python` | `required` | `preferred` | **FAIL** | حساب المسافة الحرفية اختار `preferred` لأنها أقرب لـ `Python` (`AUD-106`). |
| 18 | `Requirements:\n- Item 1\n- Item 2\n- Item 3\n- Item 4\n- Item 5\n- Python proficiency` | `Python` | `required` | `unspecified` | **FAIL** | الفحص يقرأ 4 أسطر سابقة فقط (`previous_lines[-4:]`) (`AUD-106`). |
| 19 | `Preferred Qualifications:\n- Bullet 1..5\n- PMP certification` | `PMP` | `preferred` | `unspecified` | **FAIL** | الفحص يقرأ 4 أسطر سابقة فقط (`AUD-106`). |

> **نتيجة دقة المصنف على الحالات المركبة والعدائية**: `11 / 19` (`57.9%` عند احتساب `optional` كـ `preferred`، أو `12 / 19` `63.2%` حسب توقع الاختبار الأولي) — **أقل بكثير من معيار القبول `>= 95%`**.

---

### B. نتائج الاختبارات المستقلة للقاموس، الترحيل، الرسم البياني، المطابقة، ومقياس السيرة (`CI-101` إلى `CI-105` — 13 حالة)

| رمز الاختبار المستقل | التذكرة | وصف الاختبار | النتيجة المتوقعة | النتيجة الفعلية | الحكم |
| :---: | :---: | :--- | :--- | :--- | :---: |
| **IND-20** | `CI-101` | دقة نمط شهادة `STEP` على إعلانات الكوربس الحية (`3,141` وظيفة) | عدم مطابقة كلمة `"step"` الإنجليزية العادية | `66` من أصل `68` مطابقة هي إيجابيات كاذبة لكلمة `"step"` (`97.1% False Positive Rate`) | **FAIL (`AUD-101`)** |
| **IND-21** | `CI-101` | فحص عدم تكرار الشهادات في `MarketCorpus.report()` | شهادة واحدة لكل اسم معياري | `13` شهادة مكررة بمفتاحين مختلفين (`PMP`, `CKA`, `Security+`, إلخ) | **FAIL (`AUD-104`)** |
| **IND-22** | `CI-101` | دقة `resolve_role_family` على 11 مسمى ومختصراً عبر القطاعات | تصنيف صحيح لجميع القطاعات الـ 18 | `IT -> accounting_finance`, `AI -> operations_supplychain`, `BI -> software_engineering`، و6 مسميات غير تقنية تعود `None` | **FAIL (`AUD-105`)** |
| **IND-23** | `CI-101` | قياس الأداء (Latency Benchmark) لـ `1,000` استدعاء لـ `classify_token_window_modality` | `< 100ms` لكل 1000 استدعاء | `21.77ms` لكل 1000 استدعاء (`0.022ms` للاستدعاء الواحد) | **PASS** |
| **IND-24** | `CI-102` | اختبار عدم التكرار (`Idempotency`) لـ `backfill_from_job_archive` على نسخة مؤقتة من الكوربس | `added == 0` وثبات العدد عند `3,141` | `before=3141, after=3141, stats={'added': 0, 'updated': 2984, 'ignored': 0}` | **PASS** |
| **IND-25** | `CI-102` | اختبار الرابط الاحتياطي `archive://{portal}/{job_id}` عند غياب `url` | قبول السجل وترحيله | `canonical_url('archive://linkedin/12345') == ''` -> يتم تجاهل السجل | **FAIL (`AUD-112`)** |
| **IND-26** | `CI-103` | تصنيف المهارات الموثقة في سيرة ذاتية عربية بالكامل داخل `build_career_graph` | `evidence_tier = 'verified_impact'`, `recency = 1.0` | جميع المهارات الثلاث صُنفت كـ `'declared_only'` بحداثة `0.50` | **FAIL (`AUD-103`)** |
| **IND-27** | `CI-103` | فحص تسرب الحقول عند تبديل السيرة الذاتية (`apply_cv_to_profile(prof_cv1, cv2)`) | مسح جميع حقول `cv1` غير الموجودة في `cv2` | تسرب `ai_enrichment: {'field': 'Software'}` من السيرة الأولى إلى الثانية | **FAIL (`AUD-113`)** |
| **IND-28** | `CI-103` / `CI-104` | قراءة مهارات `career_graph` داخل `evaluate_job_match` عندما تكون `profile["skills"]` فارغة | قراءة المهارات من `career_graph["skill_matrix"]` | `matched_skills` خلت من جميع المهارات لأن الكود يبحث عن `career_graph.get("skills", {})` | **FAIL (`AUD-102`)** |
| **IND-29** | `CI-103` / `CI-104` | فحص عدم منح شهادات كاذبة من `career_graph["certifications"]` في `evaluate_job_match` | عدم مطابقة اسم الجهة المانحة أو مفاتيح القاموس كشهادة | منح المرشح شهادتي `CPA` و`STEP` كذباً بسبب `str(dict)` | **FAIL (`AUD-102`)** |
| **IND-30** | `CI-104` | تأثير غياب ترخيص إلزامي (`SOCPA`) على درجة وتصنيف `evaluate_job_match` | عدم منح `"Strong Fit"` مع وجود تحذير ترخيص إلزامي مفقود | حصل على `score = 78` وتصنيف `"Strong Fit"` (`توافق قوي جداً`) | **FAIL (`AUD-111`)** |
| **IND-31** | `CI-105` | تقييم سيرة ذاتية تخلو من أي أرقام أثر وتحتوي فقط على سنوات (`2022`, `2023`, `2024`) في نقاط الخبرة | حصول بُعد `outcomes` على `<= 10 / 25` | حصل بُعد `outcomes` على العلامة الكاملة **`25 / 25`**! | **FAIL (`AUD-107`)** |
| **IND-32** | `CI-101`..`CI-105` | تشغيل كامل حزمة اختبارات المشروع للتحقق من عدم وجود انحدار (`Regression Check`) | نجاح جميع الاختبارات السابقة | `Ran 784 tests in 43.35s — OK (skipped=3)` | **PASS** |


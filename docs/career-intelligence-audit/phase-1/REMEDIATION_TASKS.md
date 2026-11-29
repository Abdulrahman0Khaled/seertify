# خطة مهام المعالجة والتصحيح للمرحلة الأولى — Phase 1 Remediation Tasks

- **تاريخ التدقيق**: 2026-10-17
- **الهدف**: قائمة مهام هندسية محددة وقابلة للتنفيذ والاختبار لإغلاق جميع ملاحظات التدقيق (`AUD-101` إلى `AUD-116`) قبل السماح ببدء المرحلة الثانية (`Phase 2: Core Engines & Studio`).

---

## مصفوفة مهام المعالجة المرتبة حسب الأولوية

| رمز المهمة | الأولوية | الملاحظات المعالجة | التذكرة الأصلية | الملفات المستهدفة | التبعيات |
| :---: | :---: | :---: | :---: | :--- | :---: |
| **`REM-101`** | **P0 (Blocker)** | `AUD-101` | `CI-101`, `CI-104` | `market_taxonomy.py`, `web_app.py` | لا يوجد |
| **`REM-102`** | **P0 (Blocker)** | `AUD-102` | `CI-103`, `CI-104` | `web_app.py`, `career_engine.py` | لا يوجد |
| **`REM-103`** | **P0 (Blocker)** | `AUD-103`, `AUD-114`, `AUD-116` | `CI-103` | `career_engine.py`, `market_taxonomy.py` | لا يوجد |
| **`REM-104`** | **P1 (High)** | `AUD-104`, `AUD-115` | `CI-101`, `CI-102` | `market_insights.py`, `market_taxonomy.py` | `REM-101` |
| **`REM-105`** | **P1 (High)** | `AUD-105` | `CI-101`, `CI-104` | `market_taxonomy.py` | لا يوجد |
| **`REM-106`** | **P1 (High)** | `AUD-106` | `CI-101` | `market_taxonomy.py` | لا يوجد |
| **`REM-107`** | **P1 (High)** | `AUD-107` | `CI-105` | `market_insights.py` | لا يوجد |
| **`REM-108`** | **P1 (High)** | `AUD-108` | `CI-105` | `market_insights.py` | `REM-107` |
| **`REM-109`** | **P1 (High)** | `AUD-110` | `CI-101` | `market_taxonomy.py`, `cv_parser.py`, `job_archive.py` | `REM-105` |
| **`REM-110`** | **P2 (Medium)** | `AUD-111` | `CI-104` | `web_app.py` | `REM-101`, `REM-102` |
| **`REM-111`** | **P2 (Medium)** | `AUD-112` | `CI-102` | `market_insights.py`, `web_app.py` | `REM-104` |
| **`REM-112`** | **P2 (Medium)** | `AUD-109`, `AUD-113` | `CI-103` | `web_app.py`, `career_engine.py`, `docs/career-intelligence-implementation/` | جميع ما سبق |

---

## تفاصيل مهام المعالجة (Detailed Task Specifications)

### `REM-101` [P0 Blocker]: تقييد التعبير النمطي لشهادة `STEP` لمنع مطابقة كلمة `"step"` الإنجليزية العادية
- **المشكلة (`AUD-101`)**: `r"\bSTEP\b(?:\s+(?:exam|test|score))?"` مع `re.IGNORECASE` يطابق كلمة `"step"` في 66 وظيفة من أصل 68 ويطلق تحذير ترخيص إلزامي كاذب في `evaluate_job_match`.
- **التعديل المطلوب**:
  1. في `market_taxonomy.py:309`: تعديل النمط إلى:
     `pattern=r"\bSTEP\s+(?:exam|test|score|certificate|certification|proficiency)\b|(?:exam|test|score|qiyas)\s+STEP\b|اختبار\s+ستيب|كفايات\s+اللغة\s+الإنجليزي[ةه]|درجة\s+ستيب|شهادة\s+ستيب"`
  2. في `web_app.py:1915`: تمرير النص الأصلي `f"{title}\n{desc}"` إلى `extract_certifications_from_text` أو الاعتماد على النمط السياقي المقيد.
- **اختبار التحقق**:
  - التأكد من أن `"Requirements: build multi-step pipelines and take the next step"` لا تطابق `STEP`.
  - التأكد من أن `"Requirements: STEP exam score 75+ or اختبار ستيب"` تطابق `STEP`.

---

### `REM-102` [P0 Blocker]: إصلاح عقد التكامل بين `career_graph` و`evaluate_job_match` ومنع تطابق الشهادات عبر `str(dict)`
- **المشكلة (`AUD-102`)**: `web_app.py:1840` يبحث عن `career_graph.get("skills", {})` بدلاً من `skill_matrix`، والسطر `1857` يحول قواميس الشهادات إلى نص `str(cgc)` مما يسبب تطابقاً كاذباً مع `CPA` و`STEP`.
- **التعديل المطلوب**:
  1. في `web_app.py:1839-1844`: قراءة المهارات من `profile["career_graph"].get("skill_matrix", [])` (مع استخراج `item["skill"]` لكل عنصر عندما لا يكون `declared_only` أو بإدراجها ضمن مهارات المرشح)، مع الاحتفاظ بدعم `skills` القاموسي للتوافق.
  2. في `web_app.py:1855-1858`:
     ```python
     for cgc in profile["career_graph"].get("certifications", []):
         if isinstance(cgc, dict) and cgc.get("name"):
             cand_certs.add(str(cgc["name"]).lower().strip())
         elif isinstance(cgc, str) and cgc.strip():
             cand_certs.add(cgc.lower().strip())
     ```
  3. في `web_app.py:1948`: استبدال `c_canon.lower() in cc or cc in c_canon.lower()` بمطابقة حدود الكلمات أو مطابقة `CERTIFICATION_COMPILED_PATTERNS[c_canon].search(cc)`.
- **اختبار التحقق**:
  - تمرير ملف ناتج عن `apply_cv_to_profile` (حيث المهارات في `career_graph["skill_matrix"]` والشهادات قواميس تضم `issuer="CPA Global Steps"`) والتأكد من استخراج المهارات وعدم حدوث تطابق كاذب مع `CPA` أو `STEP`.

---

### `REM-103` [P0 Blocker]: دعم المهارات والمرادفات العربية في `build_career_graph` وإصلاح `_QUANTIFIED_IMPACT_RE`
- **المشكلة (`AUD-103`, `AUD-114`, `AUD-116`)**: `build_career_graph` يفشل بنسبة 100% في إثبات المهارات المكتوبة بالعربية داخل جمل الخبرة، ويصنف `"3 years"` كأثر كمي (`verified_impact`).
- **التعديل المطلوب**:
  1. توحيد قاموس المرادفات العربية `ARABIC_SKILL_ALIASES` في `market_taxonomy.py`.
  2. في `career_engine.py:160-195`: استخدام `extract_skills(entry_text)` و`_SKILL_PATTERNS.get(skill_clean)` والمرادفات العربية من `market_taxonomy.py` للتحقق من وجود المهارة داخل كل نقطة خبرة أو مشروع.
  3. في `career_engine.py:25`: إزالة `عام|سنة|years?` من `_QUANTIFIED_IMPACT_RE`.
- **اختبار التحقق**:
  - اختبار سيرة ذاتية عربية بالكامل في `build_career_graph` والتحقق من حصول `python`, `docker`, `microservices` المذكورة بالعربية في الخبرة على `verified_impact` و`recency = 1.0`.

---

### `REM-104` [P1 High]: إزالة ازدواجية الشهادات في `market_insights.CERTIFICATION_PATTERNS` وإكمال الشهادة الـ 52
- **المشكلة (`AUD-104`, `AUD-115`)**: وجود 64 مفتاحاً في `market_insights._CERT_PATTERNS` يسبب تكرار 13 شهادة مرتين في تقارير السوق، وعدد شهادات `CERTIFICATIONS_CATALOG` هو 51 بدلاً من 52.
- **التعديل المطلوب**:
  1. إضافة الشهادة الـ 52 إلى `CERTIFICATIONS_CATALOG` في `market_taxonomy.py` (مثل `CBAP` في تحليل الأعمال).
  2. في `market_insights.py:36-57`: بناء `CERTIFICATION_PATTERNS` و`_CERT_PATTERNS` مباشرة من `CERTIFICATIONS_CATALOG` بحيث يكون لكل شهادة مفتاح معياري واحد فقط (`52` مفتاحاً بالضبط).
- **اختبار التحقق**:
  - التأكد من أن `len(CERTIFICATIONS_CATALOG) == 52` و`len(market_insights._CERT_PATTERNS) == 52`، وعدم تكرار `PMP` أو `CKA` أو `Security+` في `MarketCorpus.report()`.

---

### `REM-105` [P1 High]: استكمال العائلات الوظيفية الـ 18 في `ROLE_FAMILIES_CATALOG` وإصلاح `resolve_role_family`
- **المشكلة (`AUD-105`)**: وجود 9 عائلات فقط في `ROLE_FAMILIES_CATALOG`، ومفاتيح مفقودة في `adjacent_families`، وتصنيف `"IT"` كمحاسبة و`"AI"` كسلاسل إمداد بسبب `role_norm in role_alias`.
- **التعديل المطلوب**:
  1. إضافة العائلات الـ 9 المفقودة إلى `ROLE_FAMILIES_CATALOG` في `market_taxonomy.py`: `marketing_growth`, `legal_compliance`, `product_management`, `engineering_construction`, `it_systems`, `design_creative`, `sales_business_dev`, `education_training`, `healthcare_medical`.
  2. تعديل `resolve_role_family` ليعتمد على مطابقة الكلمات الكاملة أو حدود الكلمات (`(?<![\w\u0600-\u06FF])...(?![\w\u0600-\u06FF])`) بدلاً من `role_norm in role_alias` غير المقيد.
- **اختبار التحقق**:
  - `len(ROLE_FAMILIES_CATALOG) >= 18`، وكل عنصر في `adjacent_families` موجود في `ROLE_FAMILIES_CATALOG`، و`resolve_role_family` يصنف `"IT"`, `"AI"`, `"BI"`, `"Marketing Manager"`, `"Legal Counsel"`, `"Civil Engineer"` بشكل صحيح.

---

### `REM-106` [P1 High]: رفع دقة `classify_token_window_modality` في الحالات المركبة والعدائية إلى `>= 95%`
- **المشكلة (`AUD-106`)**: فشل المصنف في `"ولكن"`, `"though"`, `"(Terraform is optional)"`, `"not only preferred but required"`, والقوائم النقطية الطويلة (`> 4` أسطر).
- **التعديل المطلوب**:
  1. تحديث `CLAUSE_BOUNDARY_RE` في `market_taxonomy.py:23` ليشمل `\s+(?:و?لكن|و?بينما|في حين|إلا أن|غير أن|باستثناء|while|whereas|but|however|though|although|except|unless)\s+` والأقواس `[()]`.
  2. إزالة `optional` و`اختياري` من `NEGATION_WINDOW_RE` (والإبقاء عليهما في `PREFERRED_RE`).
  3. في `classify_token_window_modality`: إذا وُجد مؤشر إيجابي (`REQUIRED_RE` / `PREFERRED_RE`) في `local_pre` ومؤشر نفي في `local_post`، مقارنة المسافة أو التبعية النحوية بدلاً من إرجاع `not_required` آلياً، ومعالجة تركيب `not only preferred but required`.
  4. في الخطوة 7 (`السطر 185`): توسيع البحث في الأسطر السابقة إلى `previous_lines[-15:]` (`left_bound - 900`) للعثور على أقرب عنوان قسم يسبق القائمة النقطية.
- **اختبار التحقق**:
  - اجتياز جميع الحالات الـ 19 في جدول الاختبارات العدائية بنسبة `>= 95%` (`18/19` أو `19/19`).

---

### `REM-107` [P1 High]: إصلاح `QUANTIFIED_METRICS` في `market_insights.py` لمنع مطابقة السنوات الميلادية كمقاييس أثر
- **المشكلة (`AUD-107`)**: الفرع `\b(?:10|...|[1-9]\d{2,})\b` يطابق السنوات `2020..2026` ويمنح `25/25` لسير بلا مقاييس أثر.
- **التعديل المطلوب**:
  - إزالة الفرع العاري `\b(?:10|20|30|40|50|100|200|300|500|1000|[1-9]\d{2,})\b` من `QUANTIFIED_METRICS` في `market_insights.py:500`، واشتراط وجود وحدة قياس أو مؤشر كمي (مع إضافة وحدات عربية وإنجليزية شائعة مثل `تقارير|تقرير|فرع|فروع|موظف|فريق|نظام|أخطاء|خطأ|طلب|معاملة|reports|branches|employees|team|systems|errors|requests|transactions`).
- **اختبار التحقق**:
  - التأكد من أن سيرة تحتوي على `"Developed backend services during 2022 and 2023"` بدون مقاييس أثر لا تُصنف كـ `strong_outcomes` وتحصل على `<= 10 / 25` في `outcomes`.

---

### `REM-108` [P1 High]: دمج `assess_extraction_quality()` ومواءمة السوق والتركيز المهني في `resume_evaluation`
- **المشكلة (`AUD-108`)**: غياب `assess_extraction_quality()` من `readability`، وعدم ارتباط درجة `skills` بمتطلبات الوظيفة/السوق أو التركيز المهني.
- **التعديل المطلوب**:
  1. استيراد واستدعاء `assess_extraction_quality(text, sections)` من `cv_parser.py` داخل حساب بُعد `readability` في `market_insights.py:560`.
  2. تحديث حساب بُعد `skills` (وملاحظات التركيز المهني `Signal Clarity & Focus`) ليأخذ في الاعتبار تغطية مهارات `target_job` أو `market_report` عند توفرها، ويكشف التشتت القطاعي الحاد.
- **اختبار التحقق**:
  - اختبار تأثر درجة `readability` بمخرجات `assess_extraction_quality` وتأثر درجة `skills` بتغطية الوظيفة المستهدفة.

---

### `REM-109` [P1 High]: إضافة `UNIFIED_SKILL_TAXONOMY` / `UNIFIED_SKILL_ALIASES` في `market_taxonomy.py`
- **المشكلة (`AUD-110`)**: غياب تصنيف المهارات الموحد (`sector`, `skill_type`, `learnability`) اللازم لمحرك الفجوات السباعي (`CI-201`).
- **التعديل المطلوب**:
  - تعريف `UNIFIED_SKILL_TAXONOMY` و`UNIFIED_SKILL_ALIASES` في `market_taxonomy.py` لجميع المهارات المعتمدة (`233+` مهارة عبر 18 قطاعاً) مع حقول `sector`, `skill_type` (`tool`, `domain`, `soft`, `methodology`), `learnability` (`fast_learnable`, `moderate`, `deep_experiential`)، وربطه بـ `cv_parser.py` و`market_insights.py`.
- **اختبار التحقق**:
  - التحقق من وجود `UNIFIED_SKILL_TAXONOMY` بتغطية كاملة للمهارات وخصائص `learnability`.

---

### `REM-110` [P2 Medium]: تطبيق سقف لدرجة المطابقة عند غياب ترخيص مهني إلزامي قاطع (`hard_gate`)
- **المشكلة (`AUD-111`)**: حصول مرشح يفتقر لترخيص `SOCPA` الإلزامي على درجة `78/100` وتصنيف `"Strong Fit"`.
- **التعديل المطلوب**:
  - في `web_app.py:2067`: إذا وُجد ترخيص إلزامي مفقود (`any(cert_is_gate.get(c) for c in missing_required)`), يتم تطبيق خصم أو سقف على `total_score` (مثلاً `total_score = min(total_score, 58)`) بحيث يكون التصنيف الأقصى `"Moderate Fit"` (`توافق متوسط — يتطلب ترخيصاً إلزامياً`) بدلاً من `"Strong Fit"`.
- **اختبار التحقق**:
  - التحقق من أن غياب ترخيص إلزامي (`SOCPA` أو `NEBOSH`) يضع `total_score < 60` ويمنع ظهور `"Strong Fit"`.

---

### `REM-111` [P2 Medium]: إصلاح الرابط الاحتياطي والدمج واستخراج المهارات في `backfill_from_job_archive` وتوحيد التغذية في `web_app.py`
- **المشكلة (`AUD-112`)**: فشل `canonical_url("archive://...")`، عدم إعادة استخراج المهارات عند الترحيل، واستدعاء `record_jobs` على `raw_results` قبل التوحيد في `web_app.py`.
- **التعديل المطلوب**:
  1. في `market_insights.py:331`: استخدام رابط احتياطي يقبله `canonical_url` مثل `f"https://archive.local.invalid/{portal}/{job_id}"`.
  2. في `market_insights.py:356`: دمج `extract_skills(description)` مع `skills_list` دائماً (`skills_list = sorted(set(skills_list) | set(extract_skills(description)))`).
  3. في `web_app.py:2533`: استدعاء `_market_corpus().record_jobs(standardized, ...)` على القائمة الموحدة `standardized`.
- **اختبار التحقق**:
  - اختبار ترحيل وظيفة أرشيف بدون `url` خارجي، والتأكد من إثراء المهارات من الوصف.

---

### `REM-112` [P2 Medium]: منع تسرب `ai_enrichment` عند تبديل السيرة وتصحيح وثائق التنفيذ (`tickets/CI-103.md` و`DEVIATIONS.md`)
- **المشكلة (`AUD-109`, `AUD-113`)**: تسرب `ai_enrichment` بين السير الذاتية، وتضارب قيمة `recency` الافتراضية، ووجود ادعاءات غير صحيحة عن `cv_library.sqlite3` في `tickets/CI-103.md`.
- **التعديل المطلوب**:
  1. في `web_app.py:961-981`: تصفير `experience_entries`, `structured_projects`, `structured_certifications`, `skill_counts`, `extraction_quality`, `ai_enrichment` عند تطبيق سيرة جديدة إذا كانت غائبة في `parsed`.
  2. توحيد قيمة `recency` عند غياب التواريخ (`0.80`) وحدود السنوات (`<= 2` لـ `1.0` و`<= 5` لـ `0.75`) في `career_engine.py:55, 79-83` وفق المواصفة `04-Feature-Specifications.md:35-37, 74`.
  3. تحديث `docs/career-intelligence-implementation/tickets/CI-103.md` و`DEVIATIONS.md` و`KNOWN_ISSUES.md` لتطابق الكود الفعلي بنسبة 100%.
- **اختبار التحقق**:
  - اختبار تبديل السيرة من `cv1` إلى `cv2` والتحقق من عدم تسرب `ai_enrichment`، ومراجعة مطابقة الوثائق للكود.


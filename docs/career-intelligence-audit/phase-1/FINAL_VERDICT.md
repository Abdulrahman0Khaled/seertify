# القرار الهندسي النهائي وبوابة العبور للمرحلة الثانية — Phase 1 Final Verdict

- **تاريخ القرار**: 2026-10-17
- **المرحلة المدققة**: Phase 1 — Data & Profile Foundations (`CI-101` إلى `CI-105`)
- **المدقق المستقل**: Principal Software Architect, Senior Code Auditor, AI Systems Evaluator & QA Lead

---

## 1. القرار الرسمي (Official Gate Decision)

$$\boxed{\textbf{FINAL VERDICT: DO NOT PROCEED TO PHASE 2 — REMEDIATION REQUIRED}}$$

- **حالة المرحلة الأولى**: **`FAIL (Conditional Hold Pending Remediation REM-101..REM-112)`**
- **هل يُسمح ببدء المرحلة الثانية (`CI-201` إلى `CI-205`) في الحالة الراهنة؟**
  **لا.** يُمنع البدء في تنفيذ المرحلة الثانية قبل إغلاق مهام المعالجة المحددة في [`REMEDIATION_TASKS.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-audit/phase-1/REMEDIATION_TASKS.md) والتحقق منها باختبارات آلية.

---

## 2. المبررات المعمارية والهندسية لمنع الانتقال الفوري للمرحلة الثانية

تعتمد المرحلة الثانية (`Phase 2: Core Engines & Studio` — التذاكر `CI-201` إلى `CI-205`) اعتماداً بنيوياً مباشراً على مخرجات المرحلة الأولى. والانتقال للمرحلة الثانية مع بقاء العيوب المكتشفة سيؤدي إلى **انتشار الأخطاء وتراكمها (Cascading Failures)** في جميع المحركات اللاحقة:

1. **تأثير `AUD-103` و`AUD-110` على محرك الفجوات السباعي (`CI-201`) واستوديو الاستجواب (`CI-203`)**:
   - يعتمد محرك الفجوات السباعي (`G1–G7`) على `career_graph["skill_matrix"]` لتصنيف المهارات إلى `G1 (Confirmed Strength)` مقابل `G2 (Declared Skill Lacking Evidence)`، ويعتمد على `UNIFIED_SKILL_TAXONOMY` (`learnability`) للتمييز بين `G5 (Learnable Skill)` و`G7 (Deep Experiential Gap)`.
   - بما أن `build_career_graph` حالياً يصنف **جميع** مهارات السير الذاتية العربية كـ `declared_only` (`AUD-103`)، وبما أن `UNIFIED_SKILL_TAXONOMY` غائب تماماً عن `market_taxonomy.py` (`AUD-110`)، فإن بناء `CI-201` و`CI-203` فوق هذا الأساس سينتج تشخيصات فجوات واستجوابات خاطئة كلياً للمستخدمين العرب.
2. **تأثير `AUD-101` و`AUD-104` و`AUD-105` على محرك المسارات المهنية (`CI-202`) وخارطة الطريق (`CI-205`)**:
   - يعتمد محرك المسارات المهنية (`CI-202`) على `ROLE_FAMILIES_CATALOG` لاقتراح المسارات الأربعة (Vertical, Lateral, Bridge, Pivot) وعلى `MarketCorpus.report()` لحساب الشهادات المطلوبة في كل مسار.
   - حالياً يضم `ROLE_FAMILIES_CATALOG` تسع عائلات فقط ويشير في `adjacent_families` إلى عائلات غير موجودة أصلاً (`AUD-105`)، كما أن `MarketCorpus.report()` ملوث بـ 66 إيجابية كاذبة لشهادة `STEP` (`AUD-101`) و13 شهادة مكررة مرتين (`AUD-104`).
3. **تأثير `AUD-102` على دقة المطابقة والتكامل (`CI-103` / `CI-104`)**:
   - وجود عدم تطابق في أسماء المفاتيح بين الوحدة المنتجة (`career_engine.py` تنتج `skill_matrix`) والوحدة المستهلكة (`web_app.py` تقرأ `skills`) وتحويل قواميس الشهادات إلى نصوص `str(dict)` يثبت ضرورة فرض اختبارات تكامل صارمة قبل توسيع النظام.
4. **تأثير `AUD-107` على استوديو السيرة الذاتية (`CI-105` / `CI-203`)**:
   - اعتبار السنوات الميلادية (`2022`, `2023`, `2024`) مقاييس أثر كمي في `QUANTIFIED_METRICS` يجعل السير الضعيفة تحصل على `25/25` في `outcomes` ويفرغ قائمة `lines_needing_evidence` التي يعتمد عليها استوديو السيرة لتوليد أسئلة الاستجواب (`Gap-to-Bullet Elicitation`).

---

## 3. شروط بوابة القبول الإلزامية للانتقال إلى المرحلة الثانية (Mandatory Gate Criteria for Phase 2)

يُسمح بفتح المرحلة الثانية (`Phase 2`) فور استيفاء الشروط السبعة التالية وإثباتها بالاختبارات:

| # | شرط البوابة الإلزامي (Gate Condition) | المهام المرتبطة | معيار التحقق القابل للقياس |
| :-: | :--- | :---: | :--- |
| **1** | **تصفير الإيجابيات الكاذبة لشهادة `STEP` وإزالة ازدواجية الشهادات** | `REM-101`, `REM-104` | انخفاض مطابقات `STEP` في الكوربس من `68` إلى الوظائف الفعلية فقط (`2`)، وتساوي `len(market_insights._CERT_PATTERNS) == len(CERTIFICATIONS_CATALOG) == 52`. |
| **2** | **إصلاح التكامل بين `career_graph` و`evaluate_job_match` وتطبيق سقف البوابة الإلزامية** | `REM-102`, `REM-110` | قراءة `skill_matrix` واستخراج `cgc["name"]` بدون `str(dict)`، وألا تتجاوز درجة المطابقة `59` عند غياب ترخيص إلزامي (`hard_gate`). |
| **3** | **نجاح إثبات المهارات العربية بنسبة 100% في `build_career_graph`** | `REM-103` | حصول المهارات المذكورة بالعربية في نقاط الخبرة على `verified_impact` أو `verified_experience` و`recency = 1.0`، وعدم اعتبار `"3 years"` أثراً كمياً. |
| **4** | **استكمال 18 عائلة وظيفية وتصنيف المهارات الموحد (`UNIFIED_SKILL_TAXONOMY`)** | `REM-105`, `REM-109` | `len(ROLE_FAMILIES_CATALOG) >= 18`، صلاحية جميع مفاتيح `adjacent_families`، دقة `resolve_role_family` على `"IT"`, `"AI"`, `"BI"`، وتوفر `UNIFIED_SKILL_TAXONOMY` مع `learnability`. |
| **5** | **تحقيق دقة `>= 95%` لمصنف النفي السياقي على مجموعة الاختبارات العدائية** | `REM-106` | اجتياز `>= 18 / 19` حالة في اختبار الجمل المركبة (`ولكن`, `though`, `(optional)`, القوائم النقطية `> 4` أسطر). |
| **6** | **إصلاح `QUANTIFIED_METRICS` ودمج `assess_extraction_quality()` في `resume_evaluation`** | `REM-107`, `REM-108` | عدم احتساب السنوات (`2020..2026`) كمقاييس أثر كمي، واستدعاء `assess_extraction_quality()` فعلياً في التقييم. |
| **7** | **تنظيف تسرب حالة السيرة وتصحيح وثائق التنفيذ وإعادة بناء الكوربس** | `REM-111`, `REM-112` | عدم تسرب `ai_enrichment` عند تبديل السيرة، وتطابق `tickets/CI-101.md..CI-105.md` و`DEVIATIONS.md` مع الكود الفعلي بنسبة 100%. |


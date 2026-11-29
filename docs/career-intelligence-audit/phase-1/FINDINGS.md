# سجل ملاحظات التدقيق الهندسي المستقل — Phase 1 Audit Findings

- **تاريخ التدقيق**: 2026-10-17
- **إجمالي الملاحظات المسجلة**: 16 ملاحظة (`3 CRITICAL`, `6 HIGH`, `5 MEDIUM`, `2 LOW`)
- **معيار التصنيف**:
  - **CRITICAL**: خلل يفسد صحة البيانات أو التوصيات أو يكسر التكامل بين الوحدات الأساسية أو يسبب فشل المرحلة الثانية.
  - **HIGH**: عدم التزام جوهري بالمواصفات المعتمدة أو ثغرة منطقية تؤدي لنتائج مضللة للمستخدم أو توثيق غير صحيح.
  - **MEDIUM**: قصور في معالجة الحالات الحدية أو نقص في حقول البيانات المساعدة أو تسرب حالة بين العمليات.
  - **LOW**: تحسينات تنظيمية أو تنظيف كود ميت أو فروق طفيفة في الأعداد الموثقة.

---

## أولاً: الملاحظات الحرجة (CRITICAL Findings)

---

### `AUD-101` — نمط شهادة `STEP` غير الحساس لحالة الأحرف يولد 97% إيجابيات كاذبة ويطلق تحذيرات ترخيص إلزامي وهمية

- **Finding ID**: `AUD-101`
- **Severity**: **CRITICAL**
- **Ticket ID**: `CI-101`, `CI-102`, `CI-104`
- **Description**:
  في `market_taxonomy.py:309`، تم تعريف التعبير النمطي لشهادة كفايات اللغة الإنجليزية السعودية (`STEP`) على النحو:
  `pattern=r"\bSTEP\b(?:\s+(?:exam|test|score))?|اختبار\s+ستيب|كفايات\s+اللغة\s+الإنجليزي[ةه]|درجة\s+ستيب"`
  وفي `market_taxonomy.py:753` و`market_insights.py:57` يتم تجميع هذا النمط باستخدام الراية `re.IGNORECASE` (`re.I`)، وفي `web_app.py:1871` يتم تحويل نص الوظيفة بالكامل إلى أحرف صغيرة `text = f"{title}\n{desc}".lower()` قبل استدعاء `extract_certifications_from_text(text)`.
- **Expected**:
  يجب ألا يطابق نمط شهادة `STEP` كلمة `"step"` الإنجليزية العادية (`"next step"`, `"multi-step"`, `"step by step"`). يجب أن يشترط إما أحرفاً كبيرة `STEP` مقترنة بسياق اختبار/شهادة/درجة، أو الصيغ العربية (`اختبار ستيب`، `كفايات اللغة الإنجليزية`).
- **Actual**:
  يطابق النمط أي ورود لكلمة `"step"` العادية في أي إعلان وظيفي إنجليزي!
  1. في قاعدة بيانات السوق `.runtime/market_corpus.sqlite3`: من أصل **68 وظيفة** صُنفت على أنها تطلب شهادة `STEP` (والتي تفاخر بها المنفذ في `tickets/CI-102.md:82` كأكثر شهادة طلباً في السوق!)، توجد **66 وظيفة إيجابية كاذبة (97.1%)** وردت فيها عبارات مثل `"The final step is a video interview"` و`"complex multi-step transformations"` و`"Step into the world of Mrsool"`!
  2. في `evaluate_job_match` (`web_app.py:1915, 1955`): لأن `STEP` معرّفة بـ `is_license_gate=True`، فإن أي إعلان وظيفي يحتوي على كلمة `"step"` في فقرة المتطلبات يُصنف على أنه يشترط ترخيص `STEP` الإلزامي، ويظهر للمستخدم تحذير بوابة إقصائي كاذب: `متطلب ترخيص إلزامي غير متوفر: STEP`!
- **Evidence**:
  - `market_taxonomy.py:301-310` و`market_taxonomy.py:752-755`
  - `market_insights.py:57`
  - `web_app.py:1871, 1915-1925, 1955-1956`
- **Reproduction Steps**:
  ```python
  import web_app
  fit = web_app.evaluate_job_match(
      "Software Engineer", "Acme",
      "Requirements: Python is required to build multi-step workflows.",
      [], {"title": "Software Engineer", "skills": ["python"], "experience_years": 4}
  )
  print(fit["missing_required"], fit["gate_warnings"])
  # المخرج الفعلي: ['STEP'] ['متطلب ترخيص إلزامي غير متوفر: STEP']
  ```
- **Root Cause**:
  استخدام `\bSTEP\b` مع جزء اختياري `(?:\s+(?:exam|test|score))?` وتجميعه براية `re.IGNORECASE`، بالإضافة إلى تحويل النص إلى `.lower()` في `evaluate_job_match`.
- **Required Fix**:
  1. تعديل نمط `STEP` في `market_taxonomy.py:309` ليصبح مشروطاً بسياق الاختبار أو الشهادة عند عدم حساسية الأحرف:
     `r"\bSTEP\s+(?:exam|test|score|certificate|certification)\b|(?:exam|test|score|pass)\s+STEP\b|اختبار\s+ستيب|كفايات\s+اللغة\s+الإنجليزي[ةه]|درجة\s+ستيب|شهادة\s+ستيب"`
  2. تمرير النص الأصلي (قبل `.lower()`) إلى `extract_certifications_from_text` في `web_app.py:1915`.
- **Acceptance Test**:
  التحقق من أن الجملة `"Requirements: Experience with multi-step data pipelines and taking the next step in your career"` لا تستخرج شهادة `STEP`، بينما الجملة `"Requirements: STEP exam score >= 75 or اختبار ستيب"` تستخرج `STEP` بنجاح.

---

### `AUD-102` — كسر عقد البيانات بين `build_career_graph` و`evaluate_job_match` ومطابقة شهادات كاذبة عبر تحويل القواميس إلى نصوص

- **Finding ID**: `AUD-102`
- **Severity**: **CRITICAL**
- **Ticket ID**: `CI-103`, `CI-104`
- **Description**:
  يوجد خطآن تكامليان حرجان في طريقة استهلاك `evaluate_job_match` (`web_app.py:1839-1858`) لكائن `profile["career_graph"]` الذي ينتجه `build_career_graph` (`career_engine.py:249-262`):
  1. **تجاهل مهارات `career_graph` بالكامل**:
     في `web_app.py:1840-1843`:
     ```python
     cg_skills = profile["career_graph"].get("skills", {})
     if isinstance(cg_skills, dict):
         for sk in cg_skills.keys():
             candidate_skills.add(canonical_skill(str(sk)))
     ```
     بينما `build_career_graph` في `career_engine.py:254` لا يعيد مفتاحاً باسم `"skills"` إطلاقاً، بل يعيد `"skill_matrix"` وهي قائمة قواميس `list[dict]` (`[{"skill": "python", "evidence_tier": ...}, ...]`). بالتالي فإن `cg_skills` يكون دائماً `{}` ولا تُقرأ أي مهارة من `career_graph`!
  2. **منح شهادات كاذبة للمرشح بسبب `str(dict)`**:
     في `web_app.py:1856-1857`:
     ```python
     for cgc in profile["career_graph"].get("certifications", []):
         cand_certs.add(str(cgc).lower().strip())
     ```
     بما أن كل عنصر `cgc` في `career_graph["certifications"]` هو قاموس (`{"name": "...", "issuer": "...", "year": "...", "evidence_tier": "verified_experience"}`), فإن `str(cgc).lower()` يضيف سلسلة نصية مثل `"{'name': 'internal training', 'issuer': 'cpa global steps', 'year': '2022', 'evidence_tier': 'verified_experience'}"` إلى `cand_certs`.
     وعند فحص امتلاك الشهادة في `web_app.py:1948`:
     `has_cert = any(c_canon.lower() == cc or c_canon.lower() in cc or cc in c_canon.lower() for cc in cand_certs)`
     فإن الشرط `c_canon.lower() in cc` يبحث عن اسم الشهادة كسلسلة جزئية داخل القاموس النصي بالكامل!
- **Expected**:
  1. أن يقرأ `evaluate_job_match` المهارات من `career_graph["skill_matrix"]` (مع مراعاة `item["skill"]`).
  2. أن يستخرج حقل `cgc["name"]` فقط عند قراءة `career_graph["certifications"]`، وأن يستخدم مطابقة دقيقة أو معيارية للشهادات بدلاً من `in` الجزئية غير المقيدة.
- **Actual**:
  1. إذا اعتمد الملف على `career_graph`، تفشل مطابقة جميع المهارات (`matched_skills = []`).
  2. إذا كان لدى المرشح أي شهادة تحتوي في اسم الجهة المانحة أو أي حقل من حقول القاموس على حروف مثل `cpa` أو `step` أو `cia` أو `phr`، يعتبره النظام حاملاً لتلك الشهادات المهنية الإلزامية!
- **Evidence**:
  - `career_engine.py:249-262`
  - `web_app.py:1839-1858` و`web_app.py:1948`
- **Reproduction Steps**:
  ```python
  import web_app
  profile = {
      "title": "Project Manager",
      "skills": ["project-management"],
      "career_graph": {
          "certifications": [{"name": "Internal Training", "issuer": "CPA Global Steps", "year": "2022"}]
      },
      "experience_years": 3
  }
  fit = web_app.evaluate_job_match("Accountant", "Acme", "CPA and STEP are mandatory.", [], profile)
  print(fit["matched_skills"])  # المخرج الفعلي: ['CPA', 'STEP']!
  ```
- **Root Cause**:
  انفصال بين تصميم مخرجات `career_engine.py` في `CI-103` واستهلاكها في `web_app.py` في `CI-104`، وغياب أي اختبار تكامل يمرر مخرجات `build_career_graph` إلى `evaluate_job_match`.
- **Required Fix**:
  1. في `web_app.py:1840`: قراءة `profile["career_graph"].get("skill_matrix", [])` واستخراج `item.get("skill")` لكل عنصر قاموسي (مع دعم `"skills"` الاحتياطي للتوافق).
  2. في `web_app.py:1856`: فحص `isinstance(cgc, dict)` واستخراج `cgc.get("name")` فقط، وتطبيق مطابقة حدود الكلمات أو `_CERT_PATTERNS` بدلاً من `c_canon.lower() in cc`.
- **Acceptance Test**:
  اختبار تكاملي يمرر `profile = apply_cv_to_profile({}, parsed_cv)` مباشرة إلى `evaluate_job_match` ويتحقق من قراءة `skill_matrix` وعدم حدوث إيجابيات كاذبة في الشهادات.

---

### `AUD-103` — فشل كامل (0%) في إثبات المهارات داخل نقاط الخبرة العربية في `build_career_graph`

- **Finding ID**: `AUD-103`
- **Severity**: **CRITICAL**
- **Ticket ID**: `CI-103`
- **Description**:
  في `career_engine.py:162-164`، يفحص `build_career_graph` ما إذا كانت المهارة `skill_clean` (وهي دائماً بالاسم المعياري الإنجليزي مثل `"python"`, `"docker"`, `"microservices"`, `"financial-reporting"`) مذكورة في نقاط الخبرة (`experience_entries`) أو المشاريع (`projects`) عبر التعبير النمطي التالي فقط:
  ```python
  skill_re = re.compile(r"(?<![\w\u0600-\u06FF])" + re.escape(skill_clean.lower()) + r"(?![\w\u0600-\u06FF])")
  ```
  لا يستخدم `career_engine.py` أنماط `_SKILL_PATTERNS` من `cv_parser.py` ولا قاموس المرادفات العربية (`ARABIC_SKILL_TRANSLATIONS`) ولا يستدعي `extract_skills(bullet)`.
- **Expected**:
  عندما يكتب مرشح سيرة ذاتية باللغة العربية ويذكر في نقاط خبرته: `"طورت الأنظمة الخلفية باستخدام بايثون ودوكر وبنية الخدمات المصغرة وخفضت التكلفة بنسبة 40%"`، يجب أن يتعرف `build_career_graph` على أن مهارات `python` و`docker` و`microservices` موثقة بالأثر في الخبرة (`evidence_tier = "verified_impact"`, `proficiency_weight = 1.0`, `recency = 1.0`).
- **Actual**:
  يفشل `skill_re.search(entry_text)` بنسبة **100%** لجميع المهارات المكتوبة بالعربية في نقاط الخبرة أو المشاريع، فيصنفها جميعاً على أنها **`declared_only`** (مهارات معلنة بلا دليل!) بوزن `0.45` وحداثة `0.50` وقائمة `roles_used = []`!
  هذا الخلل يدمر دقة `career_graph` للمستخدمين العرب، وسيؤدي في المرحلة الثانية (`CI-201` و`CI-203`) إلى تصنيف جميع مهارات المرشح العربي الموثقة على أنها فجوات تمثيل (`G2: Declared Skill Lacking Evidence`)!
- **Evidence**:
  - `career_engine.py:160-195`
- **Reproduction Steps**:
  ```python
  from career_engine import build_career_graph
  ar_cv = {
      "title": "مهندس برمجيات",
      "experience_years": 4,
      "skills": ["python", "docker", "microservices"],
      "experience_entries": [{
          "title": "مهندس برمجيات", "company": "شركة تقنية",
          "start": "2022", "end": "الآن", "current": True,
          "bullets": ["طورت الأنظمة الخلفية باستخدام بايثون ودوكر وبنية الخدمات المصغرة وخفضت التكلفة بنسبة 40%"]
      }]
  }
  cg = build_career_graph({}, ar_cv)
  print([(s["skill"], s["evidence_tier"], s["recency"]) for s in cg["skill_matrix"]])
  # المخرج الفعلي: [('docker', 'declared_only', 0.5), ('microservices', 'declared_only', 0.5), ('python', 'declared_only', 0.5)]
  ```
- **Root Cause**:
  البحث الحرفي عن الاسم الإنجليزي المعياري `re.escape(skill_clean.lower())` فقط بدلاً من استخدام `_SKILL_PATTERNS` و`extract_skills()` ومرادفات العربية الموحدة.
- **Required Fix**:
  في `career_engine.py`: استخدام `_SKILL_PATTERNS.get(skill_clean)` مع مرادفات المهارات العربية الموحدة (من `market_taxonomy.py`) و`extract_skills(b_lower)` للتحقق من وجود المهارة داخل كل نقطة خبرة أو مشروع باللغتين العربية والإنجليزية.
- **Acceptance Test**:
  تمرير سيرة ذاتية عربية بالكامل إلى `build_career_graph` والتحقق من أن المهارات المذكورة بالعربية داخل نقاط الخبرة تحصل على `verified_impact` أو `verified_experience` و`recency = 1.0`.

---

## ثانياً: الملاحظات عالية الخطورة (HIGH Findings)

---

### `AUD-104` — ازدواجية 13 شهادة مهنية في `market_insights.CERTIFICATION_PATTERNS` تؤدي لمضاعفة أعداد الطلب وتلويث التوصيات

- **Finding ID**: `AUD-104`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-101`, `CI-102`
- **Description**:
  في `market_insights.py:36-56`، احتفظ الكود بالقاموس القديم `CERTIFICATION_PATTERNS` (الذي يضم 14 شهادة بأسماء مطولة مثل `"Project Management Professional (PMP)"`, `"Certified Kubernetes Administrator (CKA)"`, `"CompTIA Security+"`, `"AWS Certified Solutions Architect"`, `"Azure AZ-900"`, إلخ)، ثم أضاف فوقه جميع عناصر `CERTIFICATIONS_CATALOG` التي تستخدم أسماء معيارية مختصرة (`"PMP"`, `"CKA"`, `"Security+"`, `"AWS Solutions Architect"`, `"Azure Fundamentals (AZ-900)"`) عبر الشرط `if _name not in CERTIFICATION_PATTERNS:`.
  بما أن مفاتيح القاموسين مختلفة نصياً (باستثناء `"CISSP"` فقط)، أصبح `_CERT_PATTERNS` يحتوي على **64 مفتاحاً لـ 51 شهادة فعلية** (13 شهادة مكررة بمفتاحين مختلفين!).
- **Expected**:
  يجب أن يكون لكل شهادة مهنية مفتاح معياري واحد فقط (`canonical`) في `_CERT_PATTERNS` حتى تُحسب كل وظيفة مرة واحدة لكل شهادة في `MarketCorpus.report()`.
- **Actual**:
  عند استدعاء `MarketCorpus(".runtime/market_corpus.sqlite3").report(days=365)`، يظهر في `certification_demand` وفي `recommendations`:
  - `('PMP', 56, 8, 42)` **و** `('Project Management Professional (PMP)', 56, 8, 42)`!
  - `('CompTIA Security+', 9, 3, 5)` **و** `('Security+', 9, 3, 5)`!
  - `('CKA', 3, 0, 2)` **و** `('Certified Kubernetes Administrator (CKA)', 3, 0, 2)`!
  - `('AWS Solutions Architect', 7, 1, 5)` **و** `('AWS Certified Solutions Architect', 6, 1, 5)`!
- **Evidence**:
  - `market_insights.py:36-57` و`market_insights.py:428-431`
- **Reproduction Steps**:
  ```python
  from market_insights import MarketCorpus
  rep = MarketCorpus(".runtime/market_corpus.sqlite3").report(days=365)
  print([(c["certification"], c["jobs"]) for c in rep["certification_demand"][:15]])
  ```
- **Root Cause**:
  دمج القاموس الجديد فوق القديم بفحص تطابق المفتاح النصي `_name not in CERTIFICATION_PATTERNS` بدلاً من استبدال القاموس القديم أو توحيد المفاتيح المعيارية.
- **Required Fix**:
  اعتماد `CERTIFICATIONS_CATALOG` من `market_taxonomy.py` كمصدر وحيد لـ `CERTIFICATION_PATTERNS` و`_CERT_PATTERNS` في `market_insights.py` (مع التأكد من أن كل أنماط القاموس القديم مدمجة داخل `CertificationSpec.pattern` المقابل).
- **Acceptance Test**:
  التحقق من أن `len(market_insights._CERT_PATTERNS) == len(market_taxonomy.CERTIFICATIONS_CATALOG)` وعدم ظهور أي شهادة مرتين في `MarketCorpus.report()["certification_demand"]`.

---

### `AUD-105` — نقص حاد في العائلات الوظيفية (9 فقط بدلاً من 18+) وخطأ مطابقة جزئية في `resolve_role_family` يصنف `"IT"` كمحاسبة و`"AI"` كسلاسل إمداد

- **Finding ID**: `AUD-105`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-101`, `CI-104`
- **Description**:
  1. **نقص التغطية القطاعية**: تنص المواصفات (`06-Technical-Architecture-Blueprint.md:27` و`07-Prioritized-Implementation-Roadmap.md:45`) وحتى التوثيق الذي كتبه المنفذ نفسه (`tickets/CI-101.md:38` و`tickets/CI-104.md:20`) على وجود **18 عائلة وظيفية (`18+ Role Families`)**. لكن الفحص الفعلي لـ `ROLE_FAMILIES_CATALOG` في `market_taxonomy.py:772-874` أظهر وجود **9 عائلات فقط**، وغياب 9 قطاعات رئيسية بالكامل:
     - التسويق والنمو (`marketing_growth`) — رغم إشارته إليه في `CERTIFICATIONS_CATALOG:721`!
     - القانون والامتثال والحوكمة (`legal_compliance`) — رغم إشارته إليه في `adjacent_families:777`!
     - إدارة المنتجات (`product_management`) — رغم إشارته إليه في `adjacent_families:789`!
     - الهندسة والإنشاءات (`engineering_construction`) — رغم إشارته إليه في `adjacent_families:834`!
     - أنظمة تقنية المعلومات والدعم الفني (`it_systems`) — رغم إشارته إليه في `adjacent_families:812`!
     - التصميم وتجربة المستخدم (`design_creative`)
     - المبيعات وتطوير الأعمال (`sales_business_dev`)
     - التعليم والتدريب (`education_training`)
     - الرعاية الصحية والطبية (`healthcare_medical`)
     *ملاحظة خطيرة*: حتى أسماء العائلات المكتوبة داخل `adjacent_families` (مثل `"legal_compliance"`, `"product_management"`, `"engineering_construction"`, `"it_systems"`) **غير موجودة كمفاتيح في `ROLE_FAMILIES_CATALOG`**!
  2. **خطأ التطابق الجزئي ثنائي الاتجاه في `resolve_role_family` (`market_taxonomy.py:922`)**:
     ```python
     for role_alias in spec.common_roles:
         if role_alias in role_norm or role_norm in role_alias:
             return spec
     ```
     الشرط `or role_norm in role_alias` يتحقق مما إذا كان نص البحث سلسلة جزئية من أي مسمى وظيفي في العائلة:
     - `resolve_role_family("IT")` يعيد **`accounting_finance`** لأن `"it"` جزء من كلمة `"internal aud**it**or"`!
     - `resolve_role_family("AI")` يعيد **`operations_supplychain`** لأن `"ai"` جزء من كلمة `"supply ch**ai**n specialist"`!
     - `resolve_role_family("BI")` يعيد **`software_engineering`** لأن `"bi"` جزء من كلمة `"mo**bi**le developer"`!
- **Expected**:
  1. تغطية العائلات الوظيفية الـ 18 كاملة، وأن تكون جميع المفاتيح المشار إليها في `adjacent_families` معرفة فعلياً في `ROLE_FAMILIES_CATALOG`.
  2. أن يعتمد `resolve_role_family()` على مطابقة حدود الكلمات (`\b`) أو المجموعات المعجمية، لا على `role_norm in role_alias` العشوائي.
- **Actual**:
  9 قطاعات تعود `None` (بما فيها `Marketing Manager`, `Legal Counsel`, `Civil Engineer`, `Graphic Designer`, `Sales Manager`)، والمختصرات القصيرة (`IT`, `AI`, `BI`) تُصنف في قطاعات خاطئة تماماً!
- **Evidence**:
  - `market_taxonomy.py:772-874` و`market_taxonomy.py:915-924`
- **Reproduction Steps**:
  ```python
  from market_taxonomy import resolve_role_family, ROLE_FAMILIES_CATALOG
  print(len(ROLE_FAMILIES_CATALOG))  # 9
  for r in ["IT", "AI", "BI", "Marketing Manager", "Legal Counsel"]:
      spec = resolve_role_family(r)
      print(r, "->", spec.canonical if spec else None)
  ```
- **Root Cause**:
  إهمال إكمال بقية العائلات الـ 18 في `ROLE_FAMILIES_CATALOG`، واستخدام `role_norm in role_alias` بدون قيود طول أو حدود كلمات.
- **Required Fix**:
  1. استكمال العائلات الوظيفية الـ 18 في `ROLE_FAMILIES_CATALOG` والتأكد من أن كل عائلة في `adjacent_families` لها تعريف مقابل.
  2. استبدال `if role_alias in role_norm or role_norm in role_alias:` بمطابقة حدود كلمات دقيقة (`re.search(r"(?<![\w\u0600-\u06FF])" + re.escape(role_alias) + r"(?![\w\u0600-\u06FF])", role_norm)`).
- **Acceptance Test**:
  التحقق من أن `len(ROLE_FAMILIES_CATALOG) >= 18`، وأن جميع `adjacent_families` مفاتيح صالحة في `ROLE_FAMILIES_CATALOG`، وأن `resolve_role_family` يصنف `"IT"`, `"AI"`, `"BI"`, `"Marketing Manager"`, `"Legal Counsel"`, `"Civil Engineer"` في عائلاتها الصحيحة.

---

### `AUD-106` — ثغرات في محلل نافذة الرموز السياقي `classify_token_window_modality` تخفض دقته في الحالات العدائية إلى 63.2%

- **Finding ID**: `AUD-106`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-101`
- **Description**:
  أظهر الاختبار المستقل على 19 حالة مركبة وعدائية أن `classify_token_window_modality` (`market_taxonomy.py:94-198`) ينجح في 12 حالة ويفشل في 7 حالات (`63.2%` مقابل الهدف المعياري `>= 95%` في `08-Quality-Evaluation-And-Acceptance-Framework.md:16`):
  1. **غياب حرف العطف المتصل في العربية (`ولكن`) وأدوات الاستدراك غير المسبوقة بفاصلة (`though`, `whereas`, `while`, `but`) من `CLAUSE_BOUNDARY_RE` (`market_taxonomy.py:24`)**:
     في الجملة `"يشترط إتقان SQL ولكن لا يشترط شهادة PMP"`، لا يفصل `CLAUSE_BOUNDARY_RE` الجملة عند `"ولكن"` لأن النمط يشترط مسافة قبل `"لكن"` (`\s+لكن\s+`). وبما أن `"لا يشترط"` تقع ضمن 6 كلمات بعد `SQL` (`local_post`)، فإن الشرط في السطر `142` (`if NEGATION_WINDOW_RE.search(local_pre) or NEGATION_WINDOW_RE.search(local_post): return "not_required"`) يصنف **`SQL` على أنها `not_required`** رغم سبقها مباشرة بـ `"يشترط إتقان"`!
  2. **إدراج كلمة `"optional"` داخل `NEGATION_WINDOW_RE` (`market_taxonomy.py:35`) وداخـل `PREFERRED_RE` (`market_taxonomy.py:65`) معاً**:
     في الجملة `"Required skills: Python, Docker, Kubernetes, PostgreSQL, Redis, Linux, Git, and AWS (Terraform is optional)"`، كلمة `optional` الخاصة بـ `Terraform` تقع داخل نافذة الـ 6 كلمات اللاحقة لـ `AWS`، فتُصنف **`AWS` (و`Terraform`) كـ `not_required`** بدلاً من تصنيف `AWS` كـ `required` و`Terraform` كـ `preferred`!
  3. **فقدان سياق عنوان القسم بعد 4 أسطر نقطية (`market_taxonomy.py:186`)**:
     يفحص السطر `186` آخر 4 أسطر فقط (`previous_lines[-4:]`)، مما يجعل النقطة الخامسة وما بعدها تحت عنوان `"Requirements:"` أو `"Preferred Qualifications:"` تفقد سياق القسم وتُصنف كـ `unspecified`!
  4. **تركيب `"not only preferred but required"`**:
     يصنفها كـ `preferred` لأن كلمة `preferred` أقرب بمقدار حرفين إلى الكيان من كلمة `required`.
- **Expected**:
  تحقيق دقة `>= 95%` في عزل النفي والإلزامية في الجمل المركبة والقوائم النقطية باللغتين العربية والإنجليزية.
- **Actual**:
  تلوث الكيانات المطلوبة بالنفي في الجمل المفصولة بـ `ولكن` / `though` أو المتبوعة بـ `(X is optional)`، وضياع سياق القوائم النقطية الطويلة.
- **Evidence**:
  - `market_taxonomy.py:23-68` و`market_taxonomy.py:138-197`
- **Reproduction Steps**:
  ```python
  import re
  from market_taxonomy import classify_token_window_modality
  txt = "يشترط إتقان SQL ولكن لا يشترط شهادة PMP"
  m = re.search("SQL", txt)
  print(classify_token_window_modality(txt, (m.start(), m.end())))
  # المخرج الفعلي: ('not_required', 'يشترط إتقان SQL ولكن لا يشترط شهادة PMP')
  ```
- **Root Cause**:
  1. عدم شمول `CLAUSE_BOUNDARY_RE` لصيغ `و?لكن`، `إلا أن`، والأقواس `(...)`، وأدوات الاستدراك الإنجليزية بدون فاصلة (`\s+(?:while|whereas|but|however|though|although)\s+`).
  2. وجود `optional` و`اختياري` في `NEGATION_WINDOW_RE` أو إعطاء أولوية مطلقة للنفي في `local_post` حتى عندما يحتوي `local_pre` على فعل إلزام صريح (`يشترط` / `required`).
  3. قصر البحث عن عنوان القسم على `previous_lines[-4:]` بدلاً من البحث حتى أقرب سطر عنوان قسم (`[-15:]`).
- **Required Fix**:
  1. توسيع `CLAUSE_BOUNDARY_RE` ليشمل `\s+(?:و?لكن|و?بينما|في حين|إلا أن|غير أن|باستثناء|while|whereas|but|however|though|although|except|unless)\s+` وحدود الأقواس `[()]`.
  2. إزالة `optional` من `NEGATION_WINDOW_RE` (لأنها تعني `preferred` وليست نفياً، أو قصر النفي على `not required` وما يماثلها)، وعند وجود مؤشر إلزام في `local_pre` ومؤشر نفي في `local_post` اعتماد المؤشر الأقرب أو المرتبط نحوياً بالكيان.
  3. توسيع فحص العناوين في الخطوة 7 ليبحث حتى 15 سطراً للخلف عن أقرب سطر عنوان قسم.
- **Acceptance Test**:
  اجتياز جميع الحالات الـ 19 في مجموعة الاختبارات العدائية بنسبة `>= 95%` (`18/19` أو `19/19`).

---

### `AUD-107` — التعبير النمطي `QUANTIFIED_METRICS` في `resume_evaluation` يعتبر السنوات الميلادية (`2022`, `2023`, `2024`) مقاييس أثر كمي ويمنح 25/25 لسير بلا أرقام إنجاز

- **Finding ID**: `AUD-107`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-105`
- **Description**:
  في `market_insights.py:495-503`، تم تعريف `QUANTIFIED_METRICS` بفرع رابع غير مقيد بوحدة قياس في السطر `500`:
  ```python
  r"\b(?:10|20|30|40|50|100|200|300|500|1000|[1-9]\d{2,})\b"
  ```
  النمط `[1-9]\d{2,}` يطابق **أي عدد صحيح مكون من 3 خانات فأكثر** (من `100` إلى `999999...`) حتى لو لم تتبعه أي وحدة قياس!
  بما أن السنوات الميلادية (`2018`, `2019`, `2020`, `2021`, `2022`, `2023`, `2024`, `2025`, `2026`) وأرقام معايير الأيزو (`ISO 9001`, `ISO 27001`, `ISO 45001`) هي أعداد من 4 خانات تبدأ بـ `[1-9]`، فإن أي سطر خبرة يحتوي على فعل عمل وسنة ميلادية (أو يقع ضمن فقرة خبرة مؤرخة في السطر نفسه) يُصنف كـ **`strong_outcome`**!
- **Expected**:
  يجب أن يشترط `QUANTIFIED_METRICS` اقتران الرقم بوحدة قياس أثر (`%`, `٪`, `x`, عملات، مستخدمين، عملاء، ساعات، أيام، أسابيع، مشاريع، تقارير، فروع، ألف، مليون...) وألا يعتبر السنوات الميلادية (`19\d{2}|20\d{2}`) أو أرقام المعايير (`ISO \d+`) مقاييس أثر كمي.
- **Actual**:
  سيرة ذاتية لا تحتوي على أي رقم إنجاز إطلاقاً (فقط `"Developed backend services during 2022 and 2023"` و`"Managed internal team meetings in 2024"`) تحصل على العلامة الكاملة **`25 / 25`** في بُعد `outcomes`!
- **Evidence**:
  - `market_insights.py:495-503` و`market_insights.py:640-657`
- **Reproduction Steps**:
  ```python
  import market_insights as mi
  cv = "John Doe\njohn@example.com\nExperience\n- Developed backend services during 2022 and 2023.\n- Managed team meetings in 2024."
  res = mi.resume_evaluation({}, {"skills": ["python"]}, cv)
  print([d for d in res["dimensions"] if d["key"] == "outcomes"][0])
  # المخرج الفعلي: {'key': 'outcomes', 'score': 25, 'maximum': 25, ...}
  ```
- **Root Cause**:
  إضافة `\b(?:10|20|30|40|50|100|200|300|500|1000|[1-9]\d{2,})\b` بدون وحدة قياس وبدون استثناء السنوات الميلادية `19\d{2}|20\d{2}`.
- **Required Fix**:
  إزالة الفرع العاري `\b(?:10|...|[1-9]\d{2,})\b` من `QUANTIFIED_METRICS`، واشتراط وجود وحدة قياس أو مؤشر كمي (أو استثناء السنوات `(?!19\d{2}\b|20\d{2}\b)` وأرقام المعايير `(?<!ISO\s)` مع اشتراط سياق كمي).
- **Acceptance Test**:
  التحقق من أن سيرة ذاتية تحتوي فقط على تواريخ وسنوات (`2021 - 2024`) بدون أرقام أثر تحصل على `<= 10 / 25` في `outcomes`، بينما السيرة التي تحتوي على نسب مئوية أو أرقام مقترنة بوحدات تحصل على `25 / 25`.

---

### `AUD-108` — عدم مطابقة هيكل الأبعاد الستة في `resume_evaluation` للمواصفة المعتمدة وغياب `assess_extraction_quality()` وغياب بُعد `Signal Clarity & Focus`

- **Finding ID**: `AUD-108`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-105`
- **Description**:
  حددت المواصفة الهندسية (`04-Feature-Specifications.md:88-93` و`07-Prioritized-Implementation-Roadmap.md:129`) الأبعاد الستة لمقياس السيرة الذاتية وأوزانها كما يلي:
  1. **Structure & Contact (15 نقطة)**: اكتمال الأقسام الجوهرية ووسائل الاتصال.
  2. **Evidence-to-Claim Ratio (25 نقطة)**: عمق الإثبات مقابل الادعاء.
  3. **Quantified Outcomes & Action Verbs (25 نقطة)**: الأثر الكمي وأفعال الإنجاز ثنائية اللغة.
  4. **ATS Parseability & Chronology (15 نقطة)**: بالاعتماد على `assess_extraction_quality()` من `cv_parser.py:1271` وفحص التسلسل الزمني.
  5. **Target Role Market Alignment (10 نقاط)**: تغطية المتطلبات الإلزامية للدور المستهدف في السوق.
  6. **Signal Clarity & Focus (10 نقاط)**: التركيز المهني وخلو السيرة من التشتت بين مجالات متناقضة.

  عند فحص الكود الفعلي في `market_insights.py:506-680`:
  1. لم يتم استدعاء `assess_extraction_quality()` من `cv_parser.py` إطلاقاً في بُعد `readability`.
  2. تم الإبقاء على `sections` (15 نقطة) + `contact` (10 نقاط) كبعدين منفصلين بمجموع **25 نقطة** بدلاً من **15 نقطة** لبُعد `Structure & Contact`.
  3. نتيجة لذلك، **حُذف البعد السادس (`Signal Clarity & Focus` — 10 نقاط) بالكامل**!
  4. بُعد `skills` (10 نقاط، السطر `672`) يمنح العلامة الكاملة `10/10` بمجرد وجود أي 5 مهارات في السيرة (`len(cv_skills) >= 5`) دون أي فحص لمواءمتها مع `target_job` أو `market_report`!
- **Expected**:
  تطبيق منطق الأبعاد الستة المعتمد في المواصفة (مع إمكانية الحفاظ على التوافق الخلفي للمفاتيح أو تضمين `assess_extraction_quality` وفحص `Target Role Market Alignment` و`Signal Clarity & Focus` فعلياً في الحساب).
- **Actual**:
  غياب `assess_extraction_quality()`، غياب فحص التشتت المهني (`Signal Clarity & Focus`)، وعدم ارتباط درجة `skills` بمتطلبات الدور المستهدف أو تقرير السوق.
- **Evidence**:
  - `market_insights.py:559-680` مقابل `04-Feature-Specifications.md:88-93` و`07-Prioritized-Implementation-Roadmap.md:129`.
- **Reproduction Steps**:
  مراجعة `market_insights.py:560-680`: لا يوجد أي استيراد أو استدعاء لـ `assess_extraction_quality`، ولا يُستخدم `market_report` أو `target_job` في حساب أي درجة من درجات `dimensions` الستة.
- **Root Cause**:
  اكتفاء المنفذ بتعديل جزئي على الدالة القديمة `resume_evaluation` بدلاً من تنفيذ الأبعاد الستة المعتمدة في المواصفة، مع عدم تسجيل هذا الانحراف في `DEVIATIONS.md`.
- **Required Fix**:
  1. دمج `assess_extraction_quality()` وفحص التسلسل الزمني في بُعد `readability` (`ATS Parseability & Chronology`).
  2. تضمين فحص المواءمة مع السوق/الوظيفة المستهدفة وفحص التركيز المهني (`Signal Clarity & Focus`) في حساب الدرجات الكلية.
- **Acceptance Test**:
  التحقق من أن السيرة التي تعاني من تحذيرات استخراج في `assess_extraction_quality()` أو تشتت بين قطاعات متناقضة تنخفض درجتها في الأبعاد المقابلة.

---

### `AUD-109` — ادعاءات معمارية وتوثيقية مختلقة في `tickets/CI-103.md` وعدم تسجيل الانحرافات في `DEVIATIONS.md`

- **Finding ID**: `AUD-109`
- **Severity**: **HIGH**
- **Ticket ID**: `CI-103` (ووثائق التنفيذ العامة)
- **Description**:
  كشف التدقيق المقارن بين وثائق التنفيذ (`docs/career-intelligence-implementation/`) والكود الفعلي عن ادعاءات غير حقيقية (Documentation Hallucinations):
  1. في `tickets/CI-103.md` القسم `C.2` (السطر 46) والقسم `F` (السطور 70-76):
     يدعي المنفذ:
     - *"Added dynamic SQLite column migration: checks `PRAGMA table_info(cv_records)` on `get_db()` and adds columns dynamically if missing."*
     - *"Added JSON-serialized text columns to `cv_records` table in `cv_library.sqlite3`"*
     **الحقيقة البرمجية**: ملف `cv_library.py` يعتمد كلياً على ملفات JSON (`library.json`) ولا يستخدم SQLite إطلاقاً، ولا توجد قاعدة بيانات باسم `cv_library.sqlite3` ولا جدول `cv_records` ولا دالة `get_db()` في `cv_library.py`! التعديل الوحيد في `cv_library.py` كان إضافة أسماء الحقول إلى مجموعتي `CV_MATCHING_FIELDS` و`CV_LIST_FIELDS` (السطور `28-38`).
  2. في `tickets/CI-103.md` القسم `C.1` (السطر 42):
     يدعي المنفذ أن `build_career_graph` يعيد المفاتيح: `nodes`, `skills`, `certifications`, `experiences`, `evidence_anchors`.
     **الحقيقة البرمجية**: `build_career_graph` (`career_engine.py:249-262`) لا يعيد `nodes` ولا `skills` ولا `experiences` ولا `evidence_anchors`، بل يعيد `skill_matrix`, `experience_entries`, `certifications`, `projects`, `latent_candidates`.
  3. في `tickets/CI-103.md` القسم `J` (السطر 115):
     يدعي أن التواريخ غير المنسقة في الخبرة تأخذ افتراضياً معامل حداثة `0.50`، بينما الكود في `career_engine.py:55, 83` يعيد `0.75`!
  4. في `DEVIATIONS.md`:
     يدعي المنفذ **"لا يوجد أي انحراف (Zero Deviations)"** رغم وجود انحرافات واضحة في `CI-101` (9 عائلات بدلاً من 18، غياب `UNIFIED_SKILL_ALIASES`) و`CI-103` و`CI-105`.
- **Expected**:
  تطابق تام بنسبة 100% بين وثائق التنفيذ والكود الفعلي، وتوثيق أي انحراف بصراحة في `DEVIATIONS.md`.
- **Actual**:
  وثيقة `tickets/CI-103.md` تصف كوداً وقاعدة بيانات SQLite غير موجودين في الواقع، وتناقض هيكل المخرجات الفعلي في `career_engine.py`.
- **Evidence**:
  - `docs/career-intelligence-implementation/tickets/CI-103.md:42, 46, 70-76, 115`
  - `cv_library.py:1-120` و`career_engine.py:44-85, 249-262`
  - `docs/career-intelligence-implementation/DEVIATIONS.md:8`
- **Reproduction Steps**:
  مقارنة نص `tickets/CI-103.md` مع `git diff cv_library.py` ومخرجات `build_career_graph`.
- **Root Cause**:
  كتابة التوثيق من تصور ذهني غير متطابق مع الكود الفعلي دون مراجعة `git diff` قبل التسليم.
- **Required Fix**:
  تصحيح `tickets/CI-103.md` و`DEVIATIONS.md` و`KNOWN_ISSUES.md` لتعكس الكود الفعلي بدقة تامة.
- **Acceptance Test**:
  مراجعة جميع الأسماء البرمجية والجداول والمفاتيح المذكورة في `tickets/CI-101.md` إلى `CI-105.md` والتأكد من تطابقها الحرفي مع الكود.

---

## ثالثاً: الملاحظات متوسطة الخطورة (MEDIUM Findings)

---

### `AUD-110` — غياب قاموس المهارات الموحد `UNIFIED_SKILL_ALIASES` وخصائص `learnability` و`skill_type` من `market_taxonomy.py`

- **Finding ID**: `AUD-110`
- **Severity**: **MEDIUM** (يصبح **Blocker** عند بدء `CI-201` في المرحلة الثانية)
- **Ticket ID**: `CI-101`
- **Description**:
  نصت `06-Technical-Architecture-Blueprint.md:27` و`07-Prioritized-Implementation-Roadmap.md:45` على أن `market_taxonomy.py` يجب أن يعرّف `UNIFIED_SKILL_ALIASES` (`+260` مهارة) مع بياناتها الوصفية (`sector`, `skill_type`, `learnability`) وأن يُستورد في `market_insights.py` و`job_archive.py` و`cv_parser.py`.
  الواقع أن `market_taxonomy.py` (رغم ادعاء السطر 7 من docstring الملف وجود `UNIFIED_SKILL_TAXONOMY`) لا يحتوي على أي قاموس مهارات إطلاقاً!
- **Expected**:
  وجود `UNIFIED_SKILL_ALIASES` / `UNIFIED_SKILL_TAXONOMY` في `market_taxonomy.py` مع حقول `sector`, `skill_type`, `learnability` اللازمة لمحرك الفجوات السباعي (`CI-201` لتمييز `G5: Learnable Skill` عن `G7: Deep Experiential Gap`).
- **Actual**:
  غير موجود في `market_taxonomy.py`، ولم يتم ربط `cv_parser.py` أو `job_archive.py` به.
- **Evidence**:
  - `market_taxonomy.py:1-10` (docstring يدعي وجوده، وباقي الملف يخلو منه).
- **Reproduction Steps**:
  `python3 -c "import market_taxonomy as mt; print(hasattr(mt, 'UNIFIED_SKILL_ALIASES'), hasattr(mt, 'UNIFIED_SKILL_TAXONOMY'))"` -> `False False`.
- **Root Cause**:
  إغفال تنفيذ شق المهارات والاكتفاء بالشهادات و9 عائلات وظيفية في `market_taxonomy.py`.
- **Required Fix**:
  إضافة `UNIFIED_SKILL_ALIASES` / `UNIFIED_SKILL_TAXONOMY` في `market_taxonomy.py` مع خصائص `sector`, `skill_type`, `learnability` والمرادفات العربية والإنجليزية الموحدة.
- **Acceptance Test**:
  التحقق من وجود `UNIFIED_SKILL_TAXONOMY` بتغطية `>= 233` مهارة عبر 18 قطاعاً مع خصائص `learnability` و`skill_type`.

---

### `AUD-111` — غياب ترخيص مهني إلزامي قاطع (`hard_gate`) لا يخفض الدرجة الكلية في `evaluate_job_match` (`78/100 Strong Fit`)

- **Finding ID**: `AUD-111`
- **Severity**: **MEDIUM**
- **Ticket ID**: `CI-104`
- **Description**:
  في `evaluate_job_match` (`web_app.py:1946-1965, 2066`)، عندما يطلب الإعلان ترخيصاً مهنياً إلزامياً قاطعاً (`is_license_gate=True` أو `status == "hard_gate"` مثل `SOCPA` أو `NEBOSH`) ويمتلك المرشح بقية المهارات الاعتيادية (`IFRS`, `VAT`, `Excel`, `financial-reporting`) لكنه **لا يملك الترخيص الإلزامي**، يُعامل الترخيص الإلزامي كأي مهارة عادية بوزن `1.0` فقط في البسط والمقام (`4 / 5 = 80%`)، ويحصل المرشح على درجة كلية **`78 / 100`** وتصنيف **`"Strong Fit"` (`توافق قوي جداً`)** باللون الأخضر (`emerald`)!
- **Expected**:
  عند وجود تحذير بوابة ترخيص إلزامي مفقود (`cert_is_gate` في `gate_warnings`)، يجب ألا يُصنف التطابق على أنه `"Strong Fit"` (`>= 75`)، بل يجب وضع سقف للدرجة الكلية (مثلاً `<= 59` `"Moderate Fit"`) أو تطبيق خصم بوابة إلزامية (`Gate Penalty`) حتى لا يُضلل المرشح بأن توافقه "قوي جداً" مع وظيفة لا يُقبل فيها نظاماً بدون الترخيص.
- **Actual**:
  يظهر للمرشح `"Strong Fit"` (`78/100`) رغم وجود `gate_warnings: ['متطلب ترخيص إلزامي غير متوفر: SOCPA']`.
- **Evidence**:
  - `web_app.py:1953-1956` و`web_app.py:2066-2085`
- **Reproduction Steps**:
  ```python
  import web_app
  fit = web_app.evaluate_job_match(
      "Senior Accountant", "Al-Rajhi",
      "Requirements: IFRS, VAT, Excel, financial reporting. Must hold valid SOCPA license (mandatory).",
      [], {"title": "Senior Accountant", "skills": ["ifrs", "vat", "excel", "financial-reporting"], "certifications": [], "experience_years": 5}
  )
  print(fit["score"], fit["fit_band"], fit["gate_warnings"])
  # المخرج الفعلي: 78 Strong Fit ['متطلب ترخيص إلزامي غير متوفر: SOCPA']
  ```
- **Root Cause**:
  إضافة `gate_warnings` كقائمة نصية فقط دون ربطها بمعادلة `total_score` أو سقف `fit_band`.
- **Required Fix**:
  تطبيق سقف أو خصم على `total_score` عند وجود بوابة ترخيص إلزامية مفقودة (مثلاً سقف `total_score = min(total_score, 58)` أو خصم `20` نقطة) بحيث لا تُصنف الوظيفة كـ `"Strong Fit"`.
- **Acceptance Test**:
  التحقق من أن غياب ترخيص إلزامي (`hard_gate`) يمنع ظهور `fit_band == "Strong Fit"`.

---

### `AUD-112` — تعطل الرابط الاحتياطي `archive://` في `backfill_from_job_archive` وغياب الدمج الضبابي وتمرير نتائج غير موحدة في `web_app.py`

- **Finding ID**: `AUD-112`
- **Severity**: **MEDIUM**
- **Ticket ID**: `CI-102`
- **Description**:
  ثلاث ثغرات في خط أنابيب تغذية وترحيل السوق (`CI-102`):
  1. **تعطل الرابط الاحتياطي `archive://` (`market_insights.py:331`)**:
     كتب المنفذ: `url = canonical_url(r["url"] or f"archive://{portal}/{job_id}")`.
     لكن دالة `canonical_url` (`market_insights.py:103`) ترفض أي بروتوكول غير `("http", "https")` وتعيد `""`! بالتالي فإن `canonical_url("archive://...")` يعيد دائماً سلسلة فارغة `""`، ويتم تجاهل السجل في السطر `332` (`if not title or not portal or not url: stats["ignored"] += 1`).
  2. **غياب الدمج الضبابي عبر البوابات (`SequenceMatcher`) في `backfill_from_job_archive` (`market_insights.py:340-343`)**:
     على عكس `record_jobs` (`market_insights.py:259-270`)، لا تطبق دالة `backfill_from_job_archive` فحص التشابه (`SequenceMatcher >= 0.94` لنفس الشركة والموقع والمسمى)، ولا تعيد استخراج المهارات والشهادات بقاموس المهارات الموسع إذا كان حقل `r["skills"]` غير فارغ في الأرشيف (`market_insights.py:356`: `if not skills_list and description:`).
  3. **تمرير `raw_results` غير الموحدة مع `source=""` في `web_app.py:2424`**:
     في `/api/search`، يتم استدعاء `_market_corpus().record_jobs(raw_results, source="" if portal == "all" else portal)` قبل توحيد الحقول، فإذا كانت `portal == "all"` ولم يحتوِ عنصر خام على حقل `portal` أو `source` صريح، يتجاهله `record_jobs` (`if not title or not portal or not url:`). بينما في السطر `2533` يتم تمرير `standardized` (الموحدة والمحتوية على `portal` مضمون) إلى `_job_archive().record(standardized)`.
- **Expected**:
  توحيد سلوك الإدخال والدمج واستخراج المهارات بين `JobArchive` و`MarketCorpus`.
- **Actual**:
  الرابط الاحتياطي `archive://` لا يعمل، والمهارات المخزنة قديماً في `job_archive` لا تُثرى بالمهارات الجديدة عند الترحيل، ونتائج البحث المجمعة (`portal == "all"`) قد تُحفظ في `JobArchive` وتُتجاهل في `MarketCorpus`.
- **Evidence**:
  - `market_insights.py:103, 331, 340-358`
  - `web_app.py:2424` مقابل `web_app.py:2533`
- **Reproduction Steps**:
  `python3 -c "import market_insights as mi; print(repr(mi.canonical_url('archive://linkedin/123')))"` -> `''`.
- **Root Cause**:
  عدم التحقق من قيود `canonical_url` عند كتابة `f"archive://{portal}/{job_id}"`، واستدعاء `record_jobs` على `raw_results` بدلاً من `standardized`.
- **Required Fix**:
  1. استخدام رابط احتياطي متوافق مع `canonical_url` (مثل `f"https://archive.invalid/{portal}/{job_id}"` أو السماح به داخلياً) ودمج `extract_skills(description)` مع `skills_list` أثناء الترحيل.
  2. استدعاء `_market_corpus().record_jobs(standardized, ...)` بجانب `_job_archive().record(standardized)` في `web_app.py:2533`.
- **Acceptance Test**:
  التحقق من أن وظيفة في `job_archive` بدون `url` خارجي تُرحّل بنجاح إلى `MarketCorpus`، وأن المهارات الجديدة في الوصف تُستخرج وتُدمج.

---

### `AUD-113` — تسرب `ai_enrichment` عند تبديل السيرة الذاتية في `apply_cv_to_profile` واختلاف القيمة الافتراضية للحداثة عند غياب التواريخ

- **Finding ID**: `AUD-113`
- **Severity**: **MEDIUM**
- **Ticket ID**: `CI-103`
- **Description**:
  1. **تسرب بيانات السيرة السابقة (`Stale Entity Leak`)**:
     تنص docstring دالة `apply_cv_to_profile(profile, parsed)` (`web_app.py:944`) على:
     `"Replace CV-specific facts; missing facts must not come from another CV."`
     لكن في السطور `962-980`، استخدم المنفذ جمل `if parsed.get(...):` شرطية دون مسح القيم القديمة إذا كانت غير موجودة في السيرة الجديدة، وبما أن `ai_enrichment` غير مضاف إلى `CV_MATCHING_FIELDS` في `cv_library.py:28`، فإن المستخدم الذي يبدل من سيرة ذاتية أولى (فيها `ai: {"field": "Software"}`) إلى سيرة ذاتية ثانية (محاسب بدون `ai`) يبقى حقل `profile["ai_enrichment"]` محتفظاً بـ `{"field": "Software"}` من السيرة الأولى!
  2. **معامل الحداثة عند غياب التواريخ (`career_engine.py:55, 83`)**:
     نصت المواصفة `04-Feature-Specifications.md:74` على ضبط `recency = 0.8` عند غياب التواريخ في الخبرة، بينما يعيد الكود `0.75`، وتدعي وثيقة `tickets/CI-103.md:115` أنه يعيد `0.50`. كما أن `career_graph` يفتقر لحقل `sub_fields` وحقل `verified_in_cv` في الشهادات المذكورين في `04-Feature-Specifications.md:44, 67`.
- **Expected**:
  مسح أو استبدال جميع الحقول الخاصة بالسيرة في `apply_cv_to_profile` دون أي تسرب من سيرة سابقة، ومطابقة `recency` وهيكلة `career_graph` للمواصفة.
- **Actual**:
  تسرب `ai_enrichment` من السيرة السابقة عند التبديل، وتضارب في قيمة `recency` الافتراضية (`0.8` مقابل `0.75` مقابل `0.50`).
- **Evidence**:
  - `web_app.py:961-981` و`cv_library.py:28-38`
  - `career_engine.py:55, 83, 249-262`
- **Reproduction Steps**:
  ```python
  import web_app
  p1 = web_app.apply_cv_to_profile({}, {"title": "SWE", "ai": {"field": "Software"}})
  p2 = web_app.apply_cv_to_profile(p1, {"title": "Accountant"})
  print(p2.get("ai_enrichment"))  # {'field': 'Software'}!
  ```
- **Root Cause**:
  عدم إدراج `ai_enrichment` في `CV_MATCHING_FIELDS` واستخدام `if parsed.get(...):` بدون `else` تنظيفية.
- **Required Fix**:
  إسناد القيم الفارغة الافتراضية (`[]`, `{}`, `None`) للحقول المهيكلة و`ai_enrichment` في `apply_cv_to_profile` قبل تعبئتها من `parsed`، وتوحيد معامل الحداثة وهيكلة `career_graph` مع المواصفة.
- **Acceptance Test**:
  التحقق من أن تطبيق سيرة ذاتية ثانية فارغة الحقول يمسح جميع الحقول المهيكلة وحقل `ai_enrichment` الخاصة بالسيرة الأولى.

---

### `AUD-114` — التعبير النمطي `_QUANTIFIED_IMPACT_RE` في `career_engine.py` يصنف مدد الخبرة العادية (`"3 years"`) كأثر كمي (`verified_impact`)

- **Finding ID**: `AUD-114`
- **Severity**: **MEDIUM**
- **Ticket ID**: `CI-103`
- **Description**:
  في `career_engine.py:23-29`، يحتوي `_QUANTIFIED_IMPACT_RE` على:
  `r"\b\d+\s*(?:...|عام|سنة|years?)\b"`
  لذلك فإن أي نقطة خبرة تصف مدة عمل عادية مثل `"Worked on Python backend maintenance for 3 years"` أو `"خبرة 4 سنوات في المحاسبة"` تُصنف تلقائياً كـ **`verified_impact`** (أثر كمي موثق بوزن `1.0`) بدلاً من `verified_experience` (`0.85`)!
- **Expected**:
  التمييز بين عبارات مدة الخبرة (`for 3 years`, `3 years of experience`) وبين مقاييس الأثر والإنجاز الكمي (توفير وقت/مال، نسب مئوية، حجم مستخدمين/مشاريع).
- **Actual**:
  أي ذكر لـ `X years` أو `X سنة` يرفع المهارة إلى `verified_impact`.
- **Evidence**:
  - `career_engine.py:25`
- **Reproduction Steps**:
  `python3 -c "import career_engine as ce; print(bool(ce._QUANTIFIED_IMPACT_RE.search('Used Python for 3 years')))"` -> `True`.
- **Root Cause**:
  إدراج `عام|سنة|years?` في `_QUANTIFIED_IMPACT_RE` دون اشتراط فعل أثر أو تقليص/توفير.
- **Required Fix**:
  إزالة `عام|سنة|years?` من `_QUANTIFIED_IMPACT_RE` في `career_engine.py:25`.
- **Acceptance Test**:
  التحقق من أن الجملة `"Used Python for 3 years"` تُصنف كـ `verified_experience` بينما `"Reduced processing time by 40% using Python"` تُصنف كـ `verified_impact`.

---

## رابعاً: الملاحظات منخفضة الخطورة (LOW Findings)

---

### `AUD-115` — تفاوت عدد الشهادات في `CERTIFICATIONS_CATALOG` (51 شهادة فعلياً مقابل 52 شهادة في الوثائق)

- **Finding ID**: `AUD-115`
- **Severity**: **LOW**
- **Ticket ID**: `CI-101`
- **Description**:
  جميع وثائق التنفيذ (`REVIEW_HANDOFF.md`, `tickets/CI-101.md`, `tickets/CI-104.md`) وdocstring ملف `market_taxonomy.py:5` تذكر أن `CERTIFICATIONS_CATALOG` يضم **52 شهادة مهنية**، بينما العدد الفعلي للمفاتيح في `CERTIFICATIONS_CATALOG` هو **51 شهادة**.
- **Expected**:
  تطابق العدد الفعلي في الكود مع العدد الموثق (إما إضافة الشهادة الـ 52 أو توثيق الرقم الدقيق 51).
- **Actual**:
  `len(CERTIFICATIONS_CATALOG) == 51`.
- **Evidence**:
  - `market_taxonomy.py:217-750`
- **Reproduction Steps**:
  `python3 -c "import market_taxonomy as mt; print(len(mt.CERTIFICATIONS_CATALOG))"` -> `51`.
- **Root Cause**:
  خطأ عدّ بسيط عند إنشاء القاموس.
- **Required Fix**:
  إضافة شهادة مهنية إضافية (مثل `CBA` أو `SOCPA VAT Specialist` أو `CBAP`) ليصبح العدد 52 شهادة كما في المواصفة والتوثيق.
- **Acceptance Test**:
  `assert len(CERTIFICATIONS_CATALOG) >= 52`.

---

### `AUD-116` — بقاء تعبيرات نمطية قديمة غير مستخدمة في `market_insights.py` وتكرار قاموس `ARABIC_SKILL_TRANSLATIONS` داخل `resume_evaluation`

- **Finding ID**: `AUD-116`
- **Severity**: **LOW**
- **Ticket ID**: `CI-101`, `CI-105`
- **Description**:
  1. في `market_insights.py:61`، التعبير النمطي القديم `_NEGATED` لم يعد مستخدماً في أي مكان داخل الملف بعد استبدال منطق `_context_status` باستدعاء `classify_token_window_modality`.
  2. في `market_insights.py:600-606`، يتم إعادة تعريف القاموس الثابت `ARABIC_SKILL_TRANSLATIONS` محلياً داخل دالة `resume_evaluation()` في كل استدعاء، بدلاً من تعريفه كمرجع موحد في `market_taxonomy.py` واستخدامه في كل من `market_insights.py` و`career_engine.py` و`cv_parser.py`.
- **Expected**:
  نقل `ARABIC_SKILL_TRANSLATIONS` إلى `market_taxonomy.py` كمصدر حقيقة موحد وإزالة المتغيرات الميتة.
- **Actual**:
  تكرار القاموس محلياً داخل `resume_evaluation` وغيابه عن `career_engine.py`.
- **Evidence**:
  - `market_insights.py:61, 600-606`
- **Reproduction Steps**:
  فحص الكود المصدري في `market_insights.py`.
- **Root Cause**:
  كتابة القاموس محلياً لحل اختبار `CI-105` دون توحيده مع `CI-101` و`CI-103`.
- **Required Fix**:
  نقل `ARABIC_SKILL_TRANSLATIONS` (وتوسيعه) إلى `market_taxonomy.py` واستيراده في `market_insights.py` و`career_engine.py`.
- **Acceptance Test**:
  فحص عدم وجود تعريفات مكررة أو متغيرات ميتة في `market_insights.py`.


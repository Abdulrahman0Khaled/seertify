# الخريطة المعمارية الحالية والمستهدفة (System Architecture Map)

توضح هذه الوثيقة البنية المعمارية الحالية لمنصة البحث عن الوظائف والتطوير المهني، وتحدد نقاط التكامل والاختناقات، ثم ترسم الخريطة المعمارية المستهدفة لمنظومة الذكاء المهني الموحدة (**Unified Career Intelligence System**).

---

## 1. جرد المكونات البرمجية الحالية (Current Component Inventory)

| الملف / المكون | الحجم (الأسطر) | المسؤولية الحالية | التخزين الدائم (Persistence) |
| :--- | :---: | :--- | :--- |
| [`web_app.py`](file:///home/ubuntu/ai-job-search/web_app.py) | 7,044 | تطبيق Flask الرئيسي: المسارات البرمجية (السطور 1–3004) + واجهة المستخدم المدمجة HTML/CSS/JS (السطور 3005–7044) | ملفات JSON للمستخدمين في `.runtime/users/<uid>/profile.json` + الجلسات |
| [`ai_service.py`](file:///home/ubuntu/ai-job-search/ai_service.py) | 1,182 | بوابة الذكاء الاصطناعي الموحدة (Gemini `gemini-3.8-flash` + OpenRouter `deepseek/deepseek-v4.1-flash`)، التحقق من JSON Schemas، إدارة الميزانية اليومية (`$0.10/day`)، التخزين المؤقت، وإخفاء الهوية (`redact_pii`) | `.runtime/ai_usage.sqlite3` (الميزانية، السجلات، الكاش) |
| [`cv_parser.py`](file:///home/ubuntu/ai-job-search/cv_parser.py) | 1,466 | استخراج النصوص (PDF, DOCX, TXT, MD, LaTeX)، تقسيم الأقسام، استخراج المهارات (`SKILL_ALIASES`: ~233 مهارة)، استخراج الخبرات المهيكلة، الشهادات، المشاريع، وفحص جودة الاستخراج | لا يوجد (يعيد قاموس `parsed` في الذاكرة) |
| [`cv_library.py`](file:///home/ubuntu/ai-job-search/cv_library.py) | 319 | إدارة مكتبة السير الذاتية للمستخدم (حتى 20 سيرة ذاتية)، تفعيل السيرة النشطة، وتحديد حقول المطابقة (`CV_MATCHING_FIELDS`) | `.runtime/users/<uid>/cvs/index.json` + ملفات السير |
| [`cv_drafts.py`](file:///home/ubuntu/ai-job-search/cv_drafts.py) | 413 | إدارة مسودات السير الذاتية المخصصة للوظائف، سجل المراجعات (حتى 50 مراجعة)، والتصدير إلى DOCX أحادي العمود أو Markdown | `.runtime/cv_drafts.sqlite3` |
| [`cv_evidence.py`](file:///home/ubuntu/ai-job-search/cv_evidence.py) | 61 | تقطيع السيرة الذاتية والملف الشخصي إلى مقتطفات مرقمة (`ev-1` إلى `ev-40`) لإلزام نماذج الذكاء الاصطناعي بالإسناد النصي | لا يوجد (يحسب عند الطلب) |
| [`market_insights.py`](file:///home/ubuntu/ai-job-search/market_insights.py) | 434 | كلاس `MarketCorpus` لتخزين الوظائف وتصنيف المتطلبات (`required`/`preferred`/`not_required`) + دالة `resume_evaluation` للتقييم المحلي للسيرة | `.runtime/market_corpus.sqlite3` (`347` وظيفة حالياً) |
| [`job_archive.py`](file:///home/ubuntu/ai-job-search/job_archive.py) | 271 | كلاس `JobArchive` لأرشفة الوظائف واستخراج المهارات والشهادات (37 شهادة) والدرجات العلمية وسنوات الخبرة | `job_archive.sqlite3` (`2,984` وظيفة حالياً) |
| [`ops/market_sweep.py`](file:///home/ubuntu/ai-job-search/ops/market_sweep.py) | 267 | أداة CLI للمسح المجدول عبر 18 قطاعاً مهنياً + استعلامات المستخدمين النشطة وتغذية `JobArchive` | يكتب في `job_archive.sqlite3` |
| [`personalization.py`](file:///home/ubuntu/ai-job-search/personalization.py) | 240 | كلاس `PreferenceStore` لتسجيل سلوك المستخدم (`search`, `view`, `bookmark`, `apply`, `dismiss`) وحساب التفضيلات المتناقصة زمنياً | `.runtime/preferences.sqlite3` |
| [`tracker_store.py`](file:///home/ubuntu/ai-job-search/tracker_store.py) | 134 | كلاس `TrackerStore` لإدارة لوحة Kanban لتتبع طلبات التوظيف (`saved`, `applied`, `interview`, `offer`, `rejected`) | `.runtime/tracker.sqlite3` |
| [`salary_lookup.py`](file:///home/ubuntu/ai-job-search/salary_lookup.py) | 455 | تقدير الرواتب ومقارنة العروض مع تكلفة المعيشة وحاسبة GOSI | بيانات مرجعية مدمجة + APIs خارجية |
| [`.claude/skills/upskill/SKILL.md`](file:///home/ubuntu/ai-job-search/.claude/skills/upskill/SKILL.md) | 263 | منهجية CLI لتحليل فجوات المهارات وبناء خطة تعلم ومشاريع وشهادات | ملفات Markdown محلية (غير متصلة بالويب) |

---

## 2. مخطط تدفق البيانات الحالي والاختناقات البنيوية (Current Data Flow & Bottlenecks)

```mermaid
flowchart TD
    subgraph User_Input ["مدخلات المرشح (Candidate Input)"]
        PDF["ملف السيرة الذاتية (PDF/DOCX)"] --> CVP["cv_parser.py\n(يستخرج: skills, experience_entries,\ncertifications, projects, quality)"]
        CVP --> AI_ENRICH["_ai_enrich_cv()\n(يستخرج: field, tools, strengths)"]
        AI_ENRICH --> CVLIB["cv_library.py\n(يحفظ JSON الكامل في cvs/)"]
        CVLIB -. "⚠️ اختناق F-01: يحذف experience_entries\nو certifications و projects المهيكلة!" .-> PROFILE["profile.json / _candidate_context()\n(قائمة skills مسطحة + نص خام مقطوع)"]
    end

    subgraph Market_Ingestion ["تغذية بيانات السوق (Split-Brain Market Data)"]
        SWEEP["ops/market_sweep.py\n(مسح 18 قطاعاً)"] --> JARCH[("job_archive.sqlite3\n2,984 وظيفة | 37 شهادة\nبدون تصنيف required/preferred")]
        SEARCH["بحث المستخدم في الويب\n(/api/search)"] --> MCORP[(".runtime/market_corpus.sqlite3\n347 وظيفة فقط | 14 شهادة تقنية\nمع تصنيف سياقي به خلل نفي")]
        SEARCH -. "يكتب فقط [:limit]" .-> JARCH
    end

    subgraph Web_Features ["ميزات التطوير المهني في الواجهة"]
        MCORP --> M_API["/api/market/insights\n(نبض السوق - يقرأ من 347 وظيفة فقط!)"]
        MCORP --> A_API["/api/cv/assess\n(تقييم سطحي + مقارنة بـ 347 وظيفة)"]
        PROFILE --> A_API
        PROFILE --> R_API["/api/cv/review\n(مراجعة AI معزولة عن المسودات)"]
        PROFILE --> C_API["/api/career-insights\n(⚠️ اختناق F-04: معزول تماماً عن السوق\nوعن الوظائف المستهدفة ومؤقت غير محفوظ)"]
        TRACK["tracker.sqlite3\n(نتائج التقديم)"] -. "⚠️ اختناق F-09: غير متصل\nبتشخيص السيرة أو الفجوات" .-> C_API
    end
```

---

## 3. البنية المعمارية المستهدفة لمنظومة الذكاء المهني (Target Career Intelligence Architecture)

ترتكز البنية المستهدفة على **توحيد مصادر الحقيقة** وربط **المحركات الثلاثة (The Career Intelligence Triad)** بدون كسر توافقية التطبيق الحالي:

```mermaid
flowchart TD
    subgraph Layer1_Candidate ["1. محرك الهوية والأدلة المهنية (Candidate Evidence Graph)"]
        CV_IN["ملف السيرة + إجابات الاستجواب التفاعلي"] --> PARSER_V2["Enhanced CV Parser + Evidence Builder"]
        PARSER_V2 --> C_GRAPH[("Structured Career Profile\n- Skills (Proficiency, Recency, Evidence IDs)\n- Structured Roles & Chronology\n- Verified Certifications & Education\n- Portfolio Projects & Quantified Outcomes")]
    end

    subgraph Layer2_Market ["2. محرك ذكاء السوق الموحد (Unified Market Intelligence Engine)"]
        PORTALS["بوابات التوظيف (8 Portals) + market_sweep.py"] --> UNIFIED_DB[("Unified Market Store\n(دمج JobArchive + MarketCorpus)\n- 3,000+ Jobs & Growing\n- 50+ Multi-Sector Cert Taxonomy\n- Token-Window Clause Classifier (Required/Preferred/Negated)\n- Role Families & Seniority Bands")]
    end

    subgraph Layer3_Deterministic ["3. طبقة الحساب الحتمي والتصنيف (Deterministic Intelligence Engine)"]
        C_GRAPH --> GAP_ENG["Career Gap & Readiness Engine\n(7-Category Gap Taxonomy + Impact×Demand×Effort)"]
        UNIFIED_DB --> GAP_ENG
        C_GRAPH --> PATH_ENG["Career Pathway & Mobility Graph\n(Current-Fit / Adjacent Pivot / Vertical / Bridge Roles)"]
        UNIFIED_DB --> PATH_ENG
        TRACK_DB[("TrackerStore + PreferenceStore\n(Application Outcomes)")] --> DIAG_ENG["Outcome Feedback & Conversion Diagnostics"]
        GAP_ENG --> DIAG_ENG
    end

    subgraph Layer4_AI ["4. طبقة الذكاء الاصطناعي المسندة (Grounded LLM Reasoning Layer)"]
        GAP_ENG --> AI_TASKS["ai_service.py (Schema-Validated & Evidence-Grounded)\n1. Interactive CV Elicitation & Tailoring\n2. Grounded Career Roadmap Generator (30/60/90d)\n3. Multi-Turn Career Advisor (BoundedConversation)"]
        PATH_ENG --> AI_TASKS
    end

    subgraph Layer5_UX ["5. واجهة المستخدم الموحدة (Career Intelligence Hub UX)"]
        AI_TASKS --> HUB["تبويب 'مساري المهني' (Career Intelligence Hub)\n- لوحة الجاهزية المهنية ومحاكي الأدوار\n- خريطة الفجوات وموصي الشهادات والمشاريع\n- المسارات المهنية التفاعلية\n- خارطة الطريق التفاعلية المستمرة + المستشار الذكي"]
    end
```

---

## 4. مبادئ التكامل وعدم الكسر (Non-Breaking Integration Principles)

1. **التوافقية الخلفية لملف `profile.json`**: الحفاظ على الحقول الحالية (`skills`, `experience`, `education`, `projects`) كما هي لضمان عمل `/api/search` و`evaluate_job_match` دون انقطاع، مع إضافة كائن فرعي مهيكل `career_graph` داخل ملف المستخدم (أو في جدول SQLite مخصص) يحفظ الهيكلة الغنية (`experience_entries`, `certifications`, `skill_evidence`, `elicited_facts`).
2. **توحيد قاعدة بيانات السوق تدريجياً**: جعل `MarketCorpus` و`JobArchive` يشتركان في خط أنابيب استخراج موحد (`market_taxonomy.py`) مع تغذية مزدوجة فورية في `ops/market_sweep.py` و`web_app.py`، وتنفيذ مهمة ترحيل (Backfill Migration) لنقل الـ `2,984` وظيفة الموجودة في `job_archive.sqlite3` إلى `MarketCorpus` فوراً.
3. **الحساب الحتمي أولاً ثم الذكاء الاصطناعي (Deterministic-First, LLM-Second)**: كل النسب المئوية، أوزان الفجوات، تكرار المهارات في السوق، وتصنيف الشهادات تُحسب برمجياً (`Python/SQLite`) بتكلفة `$0.00` وبزمن استجابة `< 50ms`، ثم يُمرر الملخص المهيكل فقط إلى `ai_service.py` لصياغة التوصيات المخصصة وتوفير ميزانية الـ `$0.10/day`.


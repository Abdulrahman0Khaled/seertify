# 06 — المخطط الهندسي والمعماري التقني (Technical Architecture Blueprint)

- **الوثيقة**: `06-Technical-Architecture-Blueprint.md`
- **تاريخ التحديث**: `2026-10-17`
- **النطاق**: المرحلة 5 (Data Models, Taxonomy Layer, Deterministic vs LLM Matrix, API Specifications, Persistence & Security).

---

## 1. توحيد طبقة التصنيف المهني وقاعدة بيانات السوق (`market_taxonomy.py` & Unified Market Store)

### 1.1 حل مشكلة الانفصام بين `job_archive.py` و`market_insights.py`
بدلاً من وجود قاموسين منفصلين للشهادات وثلاثة قواميس للمهارات عبر المستودع، يتم إنشاء وحدة قياسية خفيفة وموحدة **`market_taxonomy.py`** تكون المصدر الوحيد للحقيقة (`Single Source of Truth`) لكل من:
1. **قاموس المهارات الموحد (`UNIFIED_SKILL_ALIASES`: +260 مهارة)**:
   - يدمج `SKILL_ALIASES` من `cv_parser.py:72-338` مع المهارات المهنية الإضافية في `job_archive.py`، مع تصنيف كل مهارة إلى **قطاع (`sector`)** و**نوع (`skill_type`: `technical_tool`, `domain_competency`, `governance_compliance`, `leadership_soft`)** و**قابلية التعلم السريع (`learnability`: `fast_tool`, `project_based`, `experiential`)**.
2. **قاموس الشهادات والتراخيص المهنية الشامل (`UNIFIED_CERTIFICATIONS`: 52 شهادة)**:
   - يدمج الـ 37 شهادة في `job_archive.py:39-63` مع الـ 14 شهادة في `market_insights.py:31-46` ويضيف التراخيص السعودية والعالمية الناقصة، مع بيانات وصفية غنية لكل شهادة:
     ```python
     "SOCPA": {
         "canonical": "SOCPA",
         "title_ar": "زمالة الهيئة السعودية للمراجعين والمحاسبين",
         "sectors": ["accounting", "finance"],
         "is_license_gate": True,
         "min_years_exp": 0,
         "prep_weeks_estimate": 16,
         "pattern": re.compile(r"\bsocpa\b|زمالة\s+الهيئة\s+السعودية\s+للمراجعين", re.I),
     },
     "STEP": {
         "canonical": "STEP",
         "title_ar": "اختبار كفايات اللغة الإنجليزية (قياس)",
         "sectors": ["general", "government", "graduate", "education"],
         "is_license_gate": True,
         "min_years_exp": 0,
         "prep_weeks_estimate": 4,
         "pattern": re.compile(r"\bstep\s+(?:test|exam|score)\b|اختبار\s+ستيب|كفايات\s+اللغة\s+الإنجليزي[ةه]", re.I),
     }
     ```
3. **قاموس العائلات الوظيفية والجسور المهنية (`ROLE_FAMILIES_AND_BRIDGES`)**:
   - يربط المسميات الوظيفية بالعائلات الـ 18 الموجودة في `ops/market_sweep.py:35-60`، ويحدد لكل عائلة:
     - **الأدوار المجاورة (`adjacent_families`)** والمهارات الجسرية الفاصلة بينها.
     - **سلم الأقدمية (`seniority_levels`: `entry`, `mid`, `senior`, `lead`, `executive`)** والكلمات الدالة عليها بالعربية والإنجليزية.

### 1.2 إصلاح محلل السياق والنفي (`Token-Window Negation & Modality Classifier`)
لمعالجة الخلل البرمجي المؤكد في `market_insights.py:169-175` (`F-03`)، يتم استبدال فحص الجملة الكاملة بخوارزمية نافذة رموز محلية (`_token_window_modality(clause, match_span)`):
- عند العثور على مهارة أو شهادة في موقع `(start, end)` داخل الفقرة:
  1. نقسم الجملة عند الفواصل وعلامات الترقيم وحروف العطف الاستدراكية (`but`, `however`, `except`, `while`, `إلا أن`, `لكن`, `باستثناء`).
  2. نفحص نافذة من `5` كلمات قبل و`5` كلمات بعد موقع المهارة `(start, end)`.
  3. إذا وجدت أداة نفي (`not required`, `no need for`, `optional`, `غير مشروط`, `لا يشترط`) في النافذة المباشرة للمهارة فقط، تُصنّف تلك المهارة وحدها كـ `not_required` دون تلويث المهارات الأخرى في نفس السطر.
  4. نميز بين 4 درجات إلزامية:
     - `hard_gate`: وجود عبارات شرط إقصائي (`must hold valid license`, `mandatory certification`, `شرط أساسي لا يقبل الطلب بدونه`, `ترخيص ساري`).
     - `required`: (`required`, `must have`, `essential`, `يشترط`, `مطلوب`).
     - `preferred`: (`preferred`, `nice to have`, `plus`, `bonus`, `يفضل`, `ميزة إضافية`).
     - `not_required`: منفي صراحةً في نافذته المحلية.

### 1.3 إصلاح التحديث التراكمي وترحيل الـ `2,984` وظيفة (`Corpus Sync & Backfill`)
- في `market_insights.py:293-297`: عند تحديث وظيفة موجودة بنفس `job_key` وكان الوصف الجديد كاملاً، يتم إعادة حساب `skills_json` و`requirements_json` من الوصف الأحدث بدلاً من الاتحاد اللانهائي (`Monotonic Union`).
- إضافة دالة `sync_archive_to_market_corpus(archive_db_path, corpus_db_path)` ترحّل جميع الوظائف في `job_archive.sqlite3` (`2,984` وظيفة) إلى `.runtime/market_corpus.sqlite3`، وتعديل `ops/market_sweep.py` ليغذي القاعدتين معاً في كل مسح.

---

## 2. مخطط قواعد البيانات والجداول الجديدة (`Database & Persistence Schema`)

نلتزم بمبدأ **البساطة التشغيلية (SQLite مع WAL Mode)** المتبع في المنصة، دون إدخال قواعد بيانات خارجية معقدة.

### 2.1 توسيع ملف المستخدم `profile.json` ومكتبة السير (`Backward-Compatible Profile Schema`)
تُحفظ الحقول الحالية كما هي (`skills`, `experience`, `education`, `projects`, `summary`, `languages`, `preferred_locations`, `target_roles`) ويُضاف الحقل المهيكل `career_graph` في `apply_cv_to_profile()` و`_candidate_context()`:

```python
# الإضافة في web_app.py -> _candidate_context() و apply_cv_to_profile()
profile["certifications"] = parsed.get("certifications", [])
profile["experience_entries"] = parsed.get("experience_entries", [])
profile["structured_projects"] = parsed.get("projects", [])
profile["skill_counts"] = parsed.get("skill_counts", {})
profile["extraction_quality"] = parsed.get("extraction_quality", {})
profile["career_graph"] = build_career_graph(profile, parsed)
```

### 2.2 قاعدة بيانات التطوير المهني وخارطة الطريق (`.runtime/career_intelligence.sqlite3`)
تُنشأ قاعدة بيانات SQLite خفيفة ومخصصة (`career_roadmap.py`) تحتوي على 4 جداول معزولة بمعرّف المستخدم `user_id`:

```sql
-- 1. جدول خرائط الطريق المهنية النشطة والمؤرشفة (30/60/90-Day Roadmaps)
CREATE TABLE IF NOT EXISTS career_roadmaps (
    roadmap_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    target_role TEXT NOT NULL,
    pathway_type TEXT NOT NULL, -- 'current_fit' | 'adjacent_pivot' | 'vertical_upgrade' | 'bridge_role'
    target_location TEXT DEFAULT 'SA',
    baseline_readiness INTEGER NOT NULL,
    current_readiness INTEGER NOT NULL,
    market_sample_size INTEGER NOT NULL,
    summary_json TEXT NOT NULL,
    status TEXT DEFAULT 'active', -- 'active' | 'archived'
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_roadmaps_user ON career_roadmaps(user_id, status);

-- 2. جدول المهام والمراحل داخل خارطة الطريق (Milestones & Tasks)
CREATE TABLE IF NOT EXISTS roadmap_milestones (
    milestone_id TEXT PRIMARY KEY,
    roadmap_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    horizon TEXT NOT NULL, -- 'd1_14_quick_wins' | 'd15_45_skill_project' | 'd46_90_cert_scale'
    category TEXT NOT NULL, -- 'cv_edit' | 'skill_learn' | 'portfolio_project' | 'certification' | 'application_target'
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    target_skill_or_cert TEXT DEFAULT '',
    market_impact_note TEXT DEFAULT '',
    estimated_hours INTEGER DEFAULT 4,
    status TEXT DEFAULT 'todo', -- 'todo' | 'in_progress' | 'completed' | 'skipped'
    completion_evidence TEXT DEFAULT '', -- ما كتبه المستخدم عند إتمام المشروع أو التعديل
    completed_at TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    FOREIGN KEY(roadmap_id) REFERENCES career_roadmaps(roadmap_id)
);
CREATE INDEX IF NOT EXISTS idx_milestones_roadmap ON roadmap_milestones(roadmap_id, horizon);

-- 3. جدول الحقائق المستخرجة من جلسات استجواب السيرة الذاتية (Elicited CV Facts)
CREATE TABLE IF NOT EXISTS elicited_cv_facts (
    fact_id TEXT PRIMARY KEY, -- e.g. 'ev-user-1'
    user_id TEXT NOT NULL,
    cv_id TEXT DEFAULT '',
    related_skill TEXT NOT NULL,
    related_role TEXT DEFAULT '',
    question_asked TEXT NOT NULL,
    user_answer TEXT NOT NULL,
    synthesized_bullet TEXT NOT NULL,
    applied_to_profile INTEGER DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_elicited_user ON elicited_cv_facts(user_id);

-- 4. جدول جلسات المستشار المهني الحواري (Bounded Advisor Sessions)
CREATE TABLE IF NOT EXISTS advisor_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    target_role TEXT DEFAULT '',
    messages_json TEXT NOT NULL, -- محكومة بسقف BoundedConversation (max 12 messages)
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_advisor_user ON advisor_sessions(user_id, updated_at);
```

---

## 3. مصفوفة توزيع المسؤوليات: الحساب الحتمي مقابل الذكاء الاصطناعي (`Deterministic vs LLM Matrix`)

لحماية سقف الميزانية اليومية (`$0.10/day`) وضمان سرعة استجابة فورية ومنع الهلوسة، يفصل النظام بصرامة بين ما يحسبه الكود (`career_engine.py`) وما يصوغه النموذج اللغوي (`ai_service.py`):

| الوظيفة / الميزة | المحرك الحتمي (`Python / SQLite` — تكلفة `$0.00`، زمن `< 50ms`) | طبقة الذكاء الاصطناعي (`ai_service.py` — اختيارية ومسندة) |
| :--- | :--- | :--- |
| **بناء الرسم البياني المهني (`Career Graph`)** | استخراج المهارات، الخبرات، الشهادات، حساب `evidence_tier` و`recency` وربط `ev-ids`. | `_ai_enrich_cv`: استنتاج المجال الفرعي ونقاط القوة العامة عند رفع سيرة جديدة فقط (مخزنة في الكاش). |
| **تقييم السيرة السداسي (`6D CV Rubric`)** | حساب الدرجات الـ 6 (100 نقطة)، فحص الأفعال الكمية بالعربية والإنجليزية، نسبة الإثبات، وتوافق ATS. | `review_cv`: تقديم مقترحات إعادة صياغة نصية مسندة إلى `ev-ids`. |
| **تشخيص الفجوات السباعي (`G1–G7`)** | **حتمي 100%**: تقاطع مهارات المرشح مع `MarketCorpus`، تصنيف الفجوات الـ 7، وحساب معادلة الأولوية $P(g, R)$. | لا يُستخدم LLM في حساب الفجوات أو النسب المئوية إطلاقاً لمنع تضارب الأرقام. |
| **استكشاف المسارات المهنية الأربعة** | **حتمي 100%**: حساب تقاطع المهارات مع عائلات الوظائف، تحديد الأدوار الحالية والمجاورة والعمودية والجسرية، وجلب الرواتب من `salary_lookup.py`. | توليد شرح مخصص من جملتين لماذا يناسب هذا المسار خلفية المرشح (عند الطلب). |
| **توصيات الشهادات والمشاريع** | **حتمي 100%**: حساب نسب طلب الشهادات في السوق، فحص شروط الخبرة المسبقة، وتصنيف `Gate` مقابل `Project Preferred`. | اقتراح فكرة مشروع تطبيقي مخصصة (`Capstone Brief`) تناسب مجال المرشح. |
| **استجواب السيرة (`Gap-to-Bullet`)** | تحديد المهارات المعلنة بلا دليل (`G2`) أو نقاط الخبرة الضعيفة (`G3`) وتوليد قالب السؤال. | تحويل إجابة المستخدم الخام إلى سطر إنجاز احترافي (`synthesize_cv_bullet`) مسند لـ `ev-user-*`. |
| **خارطة الطريق 30/60/90 يوماً** | بناء الهيكل الأساسي للمهام وتحديث نسبة الجاهزية فوراً عند إكمال أي مهمة. | إثراء وصف المهام الأسبوعية بنصائح تنفيذية مخصصة عند إنشاء الخارطة أول مرة. |
| **المستشار المهني الحواري** | تجميع وحقن السياق المهيكل (Profile + Market + Gaps + Tracker) والتحقق من صحة الإسناد. | `BoundedConversation`: توليد الإجابة الحوارية المهيكلة مع `citations` و`suggested_actions`. |

---

## 4. توصيف المسارات البرمجية الجديدة والمحدثة (`API Endpoints Specification`)

جميع المسارات تحترم نظام الجلسات وعزل المستخدمين (`_uid()`) وتطبق الحماية من `CSRF` ومحددات السرعة (`Rate Limiting`) وحماية ميزانية الذكاء الاصطناعي:

| المسار (Endpoint) | الطريقة | الوصف والمدخلات والمخرجات |
| :--- | :---: | :--- |
| `/api/career/hub` | `GET` | **المسار الشامل للوحة "مساري المهني"** (حتمي 100% وسريع): يستقبل `?role=...&location=SA` ويعيد في استجابة واحدة: `career_graph`, `readiness_score`, `gaps_by_category` (`G1–G7`), `pathways` (الأربعة), `cert_recommendations`, `active_roadmap`, و`tracker_diagnostics`. |
| `/api/career/simulate-role` | `POST` | **محاكي الجاهزية الفوري (`"Am I Ready for X?"`)**: يستقبل `{"target_role": "...", "location": "..."}` ويعيد حكم الجاهزية الفوري، البوابات الإلزامية، وأسرع 3 خطوات لرفع الجاهزية. |
| `/api/cv/elicit-questions` | `POST` | **توليد أسئلة الاستجواب لسد فجوات السيرة**: يستقبل `{"target_role": "..."}` ويعيد أهم 3–5 أسئلة محددة لتحويل مهارات `G2/G3/G4` إلى نقاط إنجاز موثقة. |
| `/api/cv/elicit-answer` | `POST` | **حفظ إجابة الاستجواب وتوليد سطر الإنجاز**: يستقبل `{"skill": "...", "role_context": "...", "user_answer": "..."}`، يسجل `ev-user-N` في `elicited_cv_facts`، ويستدعي `ai_service` لصياغة السطر المحسّن وإضافته لمسودة السيرة والملف المهني. |
| `/api/career/roadmap` | `GET` / `POST` | استرجاع خارطة الطريق النشطة (`GET`) أو توليد/حفظ خارطة طريق 30/60/90 يوماً جديدة للدور والمسار المختار (`POST`). |
| `/api/career/roadmap/milestone` | `PATCH` | تحديث حالة مهمة في خارطة الطريق (`{"milestone_id": "...", "status": "completed", "completion_evidence": "..."}`) مع إعادة حساب `current_readiness` وتحديث `career_graph` تلقائياً. |
| `/api/career/advisor/chat` | `POST` | **المستشار المهني الحواري**: يستقبل `{"session_id": "...", "message": "...", "target_role": "..."}`، يحقن السياق المهيكل في `BoundedConversation`، ويعيد الإجابة المسندة مع `citations` و`suggested_actions`. |
| `/api/career/reframe-experience` | `POST` | **مترجم الخبرات القابلة للنقل (`Transferable Skill Reframer`)**: يستقبل الدور السابق والدور المستهدف ويعيد جدول إعادة تأطير الخبرات مسنداً إلى `ev-ids`. |

---

## 5. مخططات JSON الجديدة في `ai_service.py` (`New AI Task Schemas`)

تُضاف 3 مخططات صارمة (`additionalProperties: False`) إلى `TASK_SCHEMAS` في `ai_service.py`:

### 5.1 تحديث `SCHEMA_CAREER_INSIGHT` (أو `SCHEMA_ROADMAP_ENRICH`)
يرتقي من القوائم النصية الست البسيطة إلى مخطط مهيكل يرتبط بالأفق الزمني (`d1_14`, `d15_45`, `d46_90`) ويلزم النموذج بذكر `evidence_ids` و`market_rationale`.

### 5.2 مخطط `SCHEMA_CV_ELICIT_SYNTHESIS` (`synthesize_cv_bullet`)
```python
SCHEMA_CV_ELICIT_SYNTHESIS = _obj(
    {
        "synthesized_bullet_ar": SHORT,
        "synthesized_bullet_en": SHORT,
        "evidence_ids": _arr(TINY, max_items=4),
        "skills_demonstrated": _arr(TINY, max_items=5),
        "improvement_note": SHORT,
    },
    required=["synthesized_bullet_ar", "synthesized_bullet_en", "evidence_ids", "skills_demonstrated"],
)
```

### 5.3 مخطط `SCHEMA_CAREER_ADVISOR_REPLY` (`career_advisor_chat`)
```python
SCHEMA_CAREER_ADVISOR_REPLY = _obj(
    {
        "answer": LONG,
        "evidence_ids": _arr(TINY, max_items=8),
        "market_facts_used": _arr(SHORT, max_items=5),
        "confidence": {"type": "string", "enum": ["high", "medium", "low_sample"]},
        "suggested_actions": _arr(
            _obj(
                {
                    "action_type": {
                        "type": "string",
                        "enum": ["add_milestone", "elicit_skill", "switch_pathway", "tailor_cv", "search_jobs"],
                    },
                    "label": SHORT,
                    "payload": SHORT,
                },
                required=["action_type", "label", "payload"],
            ),
            max_items=4,
        ),
    },
    required=["answer", "evidence_ids", "market_facts_used", "confidence", "suggested_actions"],
)
```

---

## 6. الخصوصية، العزل، والأمان (`Privacy, Multi-User Isolation & Anti-Hallucination Controls`)

1. **عزل كامل لبيانات المستخدمين (`Strict Per-User Isolation`)**:
   - جميع الجداول الجديدة في `career_intelligence.sqlite3` مفهرسة ومقيدة بـ `user_id = _uid()` تماماً كما في `cv_drafts.py` و`tracker_store.py`.
2. **إخفاء بيانات الهوية الشخصية قبل إرسال أي نص للذكاء الاصطناعي (`PII Redaction`)**:
   - تمر جميع المدخلات (بما فيها إجابات المستخدم في الاستجواب التفاعلي ورسائل المستشار المهني) عبر `redact_pii()` (`ai_service.py:139-165`) لحذف أرقام الهواتف، الإيميلات، وأرقام الهوية الوطنية/الإقامة قبل مغادرة الخادم.
3. **فلتر التحقق من الإسناد (`Post-LLM Entailment & Evidence Filter`)**:
   - كما يفعل `_strip_invalid_evidence()` حالياً في `web_app.py:1322`، يتم التحقق برمجياً من كل `ev-id` يعيده المستشار المهني أو مولد نقاط السيرة، وحذف أي ادعاء يشير إلى `ev-id` غير موجود في سياق المرشح.


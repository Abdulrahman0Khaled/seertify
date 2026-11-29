# الفهرس المرجعي الشامل: التحليل الاستراتيجي وإعادة تصميم منظومة التطوير المهني الذكية
**(Master Index — Career Intelligence System Redesign)**

مرحباً بك في الحزمة الهندسية والاستراتيجية الكاملة لإعادة تصميم منظومة التطوير المهني الذكية في منصة **AI Job Search**.
تم إعداد هذه الحزمة وفق بروتوكول المراحل الست وبوضع **القراءة فقط (`READ-ONLY`)** على كافة الملفات التشغيلية، مع إسناد كل حقيقة ومشكلة وقرار بأرقام الأسطر الدقيقة في الكود المصدري وإحصاءات قواعد البيانات الحية.

---

## 1. ملفات نقاط الحفظ المرجعية (Persistent Checkpoints)

| الملف | الغرض والمحتوى الرئيسي |
| :--- | :--- |
| [`STATE.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/STATE.md) | حالة التقدم عبر المراحل الست (Phase 1 إلى Phase 6) وملخص المخرجات المنجزة. |
| [`FINDINGS.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/FINDINGS.md) | **سجل الأدلة البرمجية والبيانية المؤكدة (`F-01` إلى `F-09`)**: إحصاءات `job_archive.sqlite3` (`2,984` وظيفة) مقابل `market_corpus.sqlite3` (`347` وظيفة)، ضياع هيكلة السيرة، خلل النفي، وعزلة الرؤى المهنية. |
| [`ARCHITECTURE.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/ARCHITECTURE.md) | جرد المكونات البرمجية الحالية، مخطط الاختناقات، والخريطة المعمارية المستهدفة للطبقات الخمس. |
| [`DECISIONS.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/DECISIONS.md) | سجل القرارات المعمارية الحاسمة (`DEC-01` إلى `DEC-05`) مع البدائل المستبعدة والمقايضات الهندسية. |
| [`OPEN_QUESTIONS.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/OPEN_QUESTIONS.md) | الأسئلة الاستراتيجية الخمسة (`OQ-01` إلى `OQ-05`) لمالك المنتج مع التوصيات الافتراضية الجاهزة. |
| [`ROADMAP.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/ROADMAP.md) | الملخص السريع للمراحل التنفيذية الأربع وجدول التذاكر الهندسية الـ 19 (`CI-101` إلى `CI-404`). |

---

## 2. الوثائق الاستراتيجية والهندسية التسع (Core Engineering & Strategy Suite)

| # | الوثيقة | المحتوى التفصيلي |
| :-: | :--- | :--- |
| **01** | [`01-Current-State-Assessment.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/01-Current-State-Assessment.md) | **تقييم الوضع الراهن والتدقيق المعماري**: فحص تفصيلي لـ `web_app.py`, `ai_service.py`, `cv_parser.py`, `cv_library.py`, `cv_drafts.py`, `market_insights.py`, `job_archive.py`, `tracker_store.py`, `.claude/skills/upskill/SKILL.md`، وتحليل كمي لأعلى المهارات والشهادات في قاعدة البيانات الحية. |
| **02** | [`02-Problem-And-Opportunity-Analysis.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/02-Problem-And-Opportunity-Analysis.md) | **تحليل المشكلات والفرص وشرائح المستخدمين**: الإجابة التشخيصية على الأسئلة العشرة الجوهرية للباحث عن عمل، كشف 6 مشكلات خفية غير مصرح بها، وتحليل الاحتياجات التخصصية لـ 7 شرائح مستخدمين (من الخريج الجديد إلى المنتقل مهنياً والباحث عن القيادة). |
| **03** | [`03-Career-Intelligence-Vision.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/03-Career-Intelligence-Vision.md) | **الرؤية الاستراتيجية لمنظومة الذكاء المهني**: النموذج المفاهيمي الثلاثي (**المرشح + السوق الحي + الهدف والمسار**) والمبادئ الدستورية السبعة الحاكمة للمنظومة (الفصل بين الحقيقة والاستنتاج، الإسناد المزدوج، أولوية التدخل الأقل تكلفة، والشمولية القطاعية). |
| **04** | [`04-Feature-Specifications.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/04-Feature-Specifications.md) | **التوصيف الهندسي والوظيفي للمزايا (الوحدات A إلى H)**:<br>• **A**: `Career Profile Intelligence` (`Structured Career Graph`)<br>• **B**: `Intelligent CV Studio` (المقياس السداسي ثنائي اللغة، الاستجواب التفاعلي `Gap-to-Bullet`, النسخ المتعددة، وعارض الفروقات)<br>• **C**: `Career Gap Intelligence` (التصنيف السباعي `G1–G7` ومعادلة الأولويات)<br>• **D**: `Career Pathway Engine` (المسارات الأربعة: الحالي، المجاور، العمودي، الجسري)<br>• **E**: `Evidence-Backed Cert & Project Recommender` (52 شهادة ومصفوفة قرار شهادة مقابل مشروع)<br>• **F**: `Personal Career Roadmap` (خارطة 30/60/90 يوماً تفاعلية محفوظة)<br>• **G**: `Grounded AI Career Advisor` (مستشار حواري عبر `BoundedConversation`)<br>• **H**: **4 ابتكارات إضافية** (حلقة تشخيص الرفض في `TrackerStore`، محاكي الجاهزية الفوري، مترجم الخبرات القابلة للنقل، وكاشف تشبع الشهادات). |
| **05** | [`05-UX-And-User-Journey-Blueprint.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/05-UX-And-User-Journey-Blueprint.md) | **مخطط تجربة المستخدم وهندسة المعلومات**: تصميم تبويب **"مساري المهني" (`content-career`)** الموحد، إعادة تنظيم `content-profile`، تدفقات التفاعل، وتصميم حالات الواجهة السبع (بما فيها حالة المبتدئ وحالة العمل بدون مفتاح AI). |
| **06** | [`06-Technical-Architecture-Blueprint.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/06-Technical-Architecture-Blueprint.md) | **المخطط المعماري التقني**: تصميم `market_taxonomy.py`، محلل نافذة الرموز السياقي، مخططات SQLite لقاعدة `.runtime/career_intelligence.sqlite3`، مصفوفة الحساب الحتمي مقابل LLM، توصيف مسارات الـ API الـ 8، ومخططات JSON Schemas الجديدة في `ai_service.py`. |
| **07** | [`07-Prioritized-Implementation-Roadmap.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/07-Prioritized-Implementation-Roadmap.md) | **مصفوفة الأولويات وخارطة الطريق التنفيذية**: التقييم عبر المعايير العشرة وتفصيل **19 تذكرة هندسية (`CI-101` إلى `CI-404`)** مكتملة الحقول (`Current State`, `Proposed Change`, `Technical Approach`, `Dependencies`, `Acceptance Criteria`, `Verification Method`). |
| **08** | [`08-Quality-Evaluation-And-Acceptance-Framework.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/08-Quality-Evaluation-And-Acceptance-Framework.md) | **إطار قياس الجودة ومصفوفة التتبع الشاملة**: مؤشرات الأداء الثمانية (KPIs) مع خطوط الأساس والأهداف، ضوابط منع الهلوسة الأربعة، و**مصفوفة التتبع الكاملة (`Traceability Matrix`)** من المشكلة إلى اختبار القبول. |
| **09** | [`09-Executive-Decision-Brief.md`](file:///home/ubuntu/ai-job-search/docs/career-intelligence-planning/09-Executive-Decision-Brief.md) | **مذكرة القرار التنفيذي**: الملخص التنفيذي، نمذجة استهلاك التوكنز والتكلفة المالية ضمن سقف `$0.10/day` (وفر ~86%)، سجل المخاطر، وقائمة التحقق للبدء في التنفيذ. |


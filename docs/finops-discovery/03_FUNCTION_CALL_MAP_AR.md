# خريطة استدعاءات الوظائف ومهام AI

**الأساس:** `design/FUNCTIONS.md` (135 مساراً) + قراءة الكود في 2026-11-18.

## E01 — المطابقة

135 مساراً مولّداً من `@app.route` في 9 ملفات (web_app 66، studio 25، resume 19، observability 8، features 6، render 6، io 3، signup 1، email 1). لا مسارات مخفية إضافية.
**Workers/مهام داخلية خارج الخريطة:** `market-sweep.service`، `user-job-digest.service`، `system_watchdog`، `zero-cost-sync` — لا مسارات لها لكنها تستهلك.

## E02 — الأعمال الوظيفية الفعلية

135 مساراً ← **≈ 64 عملاً وظيفياً** بعد دمج GET/POST/PUT لنفس المورد (مثال: `/api/studio/resumes/<id>` بأربع طرق = عمل واحد).

## E03 — مسارات AI (22 نقطة → 14 مهمة)

| # | المسار | المهمة | سقف الإخراج | كاش | تكلفة |
|---|---|---|---:|---|---:|
| 1 | `/api/evaluate` | `evaluate` | 3200 | نعم 24h | $0.016/دفعة (حتى 6 وظائف) |
| 2 | `/api/search` (ترتيب) | `evaluate` × 3 دفعات | 3200×3 | لكل مستخدم | **$0.048** |
| 3 | `/api/search/refine` | `refine_search` | 700 | نعم | $0.006 |
| 4 | `/api/generate-cover-letter` | `cover_letter` | 1800 | نعم | $0.011 |
| 5 | `/api/interview` | `interview` | 2800 | نعم | $0.014 |
| 6 | `/api/jobs/compare` | `compare_jobs` | 3200 | نعم | $0.016 |
| 7 | `/api/career-insights` | `career_insight` | 1600 | نعم | $0.010 |
| 8 | `/api/career/roadmap/generate` | `career_insight` | 1600 | نعم | $0.010 |
| 9 | `/api/career/advisor/chat` | `career_advisor_chat` | 1800 | لا (حوار) | $0.011 |
| 10 | `/api/career/reframe-experience` | `review_cv` | 1800 | نعم | $0.011 |
| 11 | `/api/cv/review` | `review_cv` | 1800 | نعم | $0.011 |
| 12 | `/api/cv/drafts` | `tailor_cv` | 2800 | نعم | $0.014 |
| 13 | `/api/cv/drafts/from-recommendations` | `tailor_cv` | 2800 | نعم | $0.014 |
| 14 | `/api/resumes/<id>/tailor` | `tailor_cv` | 2800 | نعم | $0.014 |
| 15 | `/api/resumes/<id>/analyze` | `review_cv` | 1800 | نعم | $0.011 |
| 16 | `/api/resumes/<id>/suggest` | `review_cv` | 1800 | نعم | $0.011 |
| 17 | `/api/studio/.../agent` | `studio_agent` | 2400 | نعم | $0.013 |
| 18 | `/api/studio/.../suggest` | `review_cv` | 1800 | نعم | $0.011 |
| 19 | `/api/studio/compare` | `compare_jobs` | 3200 | نعم | $0.016 |
| 20 | `/api/studio/builder/extract` | `extract_cv` | 1500 | نعم | $0.009 |
| 21 | `/api/studio/import` · `/api/resumes/import` | OCR | 8000 | 1h | حتى $0.072 |
| 22 | `/api/search` (خطة) | `search_plan` | 650 | نعم | $0.006 |

## E04 — `/api/resumes/<id>/suggestions/<id>`

**لا يستدعي نموذجاً.** قرار تطبيق/رفض اقتراح = كتابة حالة فقط (`resume_routes.py`).

## E05 — تكرار المحتوى بين المهام

`review_cv` يخدم 5 مسارات مختلفة (cv/review, resumes/analyze, resumes/suggest, career/reframe, studio/suggest) بنفس المهمة — الكاش يمنع إعادة الحساب فقط إذا تطابق المفتاح (سياق + وظيفة + لغة).

## E06 — خطة البحث

**نعم، تبدأ بنموذج في كل استعلام** (`service.search_plan`)، ثم تتبعها **3 نداءات تقييم تلقائية**. لا FTS5/BM25 ولا كاش استعلامات على مستوى المنصة. هذا يُضاعف الكلفة 9 أضعاف مقابل فائدة ترتيب محلية.

## E07 — وظائف «مجانية» مكلفة فعلياً

| الوظيفة | تكلّف فعلياً |
|---|---|
| `/api/search` | نموذج ×4 (خطة + 3 تقييم) |
| `/api/cv/assess` | صفر (محلي) ✓ |
| استيراد PDF نصي | CPU فقط ✓ |
| استيراد PDF مصوّر | OCR مدفوع/محصّص |
| `/api/jobs/detail` | شبكة فقط ✓ |

## E08 — fan-out وإعادة التقييم

- `_ai_rank_results(top=6, batch=2)` → 3 نداءات **عند تفعيل الترتيب فقط**.
  **تصحيح لاحق (مراجعة Codex):** الاستدعاء مشروط بـ`ai_rank is True` (`web_app.py:2875`)، فهو
  **ليس افتراضياً**. المسار الافتراضي: تخطيط واحد ($0.006) + كاش 24 ساعة. المسار المكلف
  ($0.048+) يحدث فقط لمن يضغط الترتيب الذكي.
- لا إعادة تقييم عند فتح بطاقة (التقييم يُطلب صراحة عبر `/api/evaluate`).
- `/api/evaluate` يقبل حتى 6 وظائف في نداء واحد.

## E09 — الحد الأقصى النظري لطلب واحد

`evaluate`: إدخال 32k توكن + إخراج 3200 = **$0.036**. مع إعادة محاولة واحدة = $0.072. لدفعة بحث من 6 وظائف في 3 نداءات، السقف النظري **$0.108**.

## E10 — ما يمكن تحويله إلى محلي دون خسارة

`search_plan` (كلمات مفتاحية + مرادفات) → قواعد + FTS5. `review_cv` لقواعد بنيوية (طول/أفعال/تغطية) → محلي. `evaluate` **لا** — يحتاج فهماً دلالياً.

## E11 — تجاوز Guard

`zero-cost-guard` يحمي **OCR فقط** (`SAFE_LIMITS = {"document_ocr": 4500}`). كل نداءات Gemini/OpenRouter تمر عبر `global_ai_budget` (حجز قبل النداء) وليست عبر Guard. أي سكربت يستدعي `ai_service` مباشرة يحصل على الحماية، أما أي استدعاء HTTP يدوي بمفتاح البيئة فيتجاوزها.

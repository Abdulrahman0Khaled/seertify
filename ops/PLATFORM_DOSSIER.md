# ملف الفهم الكامل — منصة ai-job-search

> مرجعي الدائم لإدارة المنصة. مبني على: قراءة الشيفرة مباشرة + تقريري تحليل معماري + تشغيل فعلي.
> آخر تحديث: 2026-10-14 · المالك: عبدالرحمن · المدير: هيرارا

## 1. ما هي المنصة
منصة **بحث وظائف بالذكاء الاصطناعي، متعددة المستخدمين، ثنائية اللغة (عربي/إنجليزي)**.
مبنية على مشروع مفتوح المصدر (`MadsLorentzen/ai-job-search`) وموسّعة محلياً بشكل كبير (31 ملفاً جديداً/معدّلاً).
- **الواجهة/API:** `web_app.py` — Flask، 40 مساراً، **بلا Blueprints** (وحدة واحدة: كود Python حتى ~2443، ثم قالب HTML مضمّن نصاً من 2445 إلى 5758 ≈ 3300 سطر).
- **المصادقة:** Keycloak (`127.0.0.1:8080`، realm `ai-job-search`، client `job-search-app`). تسجيل ذاتي معطّل — المستخدمون يُنشؤون من الأدمن.
- **التشغيل:** خدمة systemd `ai-job-search.service` على المنفذ **5000**، مع `keycloak.service` و`cloudflared-tunnel.service`.
- **الحالة:** 707 اختبار ناجح · صفر أخطاء في سجل التطبيق · AI مفعّل.

## 2. المسؤوليات حسب الملف
| الملف | المسؤولية |
|-------|-----------|
| `web_app.py` | الحسابات، API، الربط، الواجهتان العربية والإنجليزية |
| `ai_service.py` | OpenRouter، التعليمات، 9 مهام ذكية، الميزانيات، الكاش |
| `search_sources.py` | تكييف 6 بوابات، بحث متوازي، مهلة + كاش (5 دقائق) |
| `personalization.py` | المحفوظات، التعلّم، سجل الاهتمامات (معزول لكل مستخدم) |
| `cv_parser.py` | استخراج السيرة (PDF/DOCX/TXT/MD/LaTeX) وتحليلها محلياً |
| `cv_library.py` / `cv_drafts.py` / `cv_evidence.py` | مكتبة السير · المسودات والإصدارات وتصدير DOCX/MD · مقتطفات حقائق بمعرّفات قابلة للتتبع |
| `market_insights.py` | ذخيرة سوق الوظائف العامة والتقارير الإحصائية |
| `salary_lookup.py` | رواتب محلية (لا تُرسل للنموذج) |
| `app_config.py` | تحميل `.env` مع أولوية متغيرات التشغيل |
| `personalization.py` | التفضيلات والمحفوظات والأحداث |

## 3. المصادقة والجلسات (متحقق منه)
- الدخول: password grant إلى Keycloak → `_keycloak_token_request` (363) → `_start_session` (513).
- التحقق من التوكن: RS256 عبر JWKS (`PyJWKClient` 123-127)، فحص `iss/exp/sub/azp`، واشتراط `azp == KEYCLOAK_CLIENT_ID`. ⚠️ `verify_aud=False` (276).
- **الجلسات على الخادم**: جدول `auth_sessions` في `.runtime/auth/sessions.sqlite3`. المتصفح يحمل **معرّفاً عشوائياً فقط** (token_urlsafe(32)) داخل كوكي موقّعة؛ التوكنات تبقى على الخادم.
- قفل `flock` لكل جلسة → لا يُستهلك refresh token مرتين. تجديد تلقائي يعالج الفشل المؤقت لـ JWKS دون فقدان توكن مُدوّر.
- الأدوار: `realm_access.roles` → دور `admin` = إدارة الحسابات.
- عمر الجلسة 30 يوماً (قابل للضبط)، وKeycloak مضبوط على خمول 7 أيام / عمر 30 يوماً.
- الخروج يُبطل الجلسة محلياً ويُخطر الموفر.

## 4. نموذج البيانات (العزل: مجلد لكل مستخدم)
**عام (على الخادم):**
- `.runtime/auth/sessions.sqlite3` → `auth_sessions`
- `.runtime/auth/secret.key` + أقفال
- `.runtime/market_corpus.sqlite3` → `public_jobs`، `public_job_sources`
- `salary_data.json`

**لكل مستخدم `user_spaces/<user_id>/`:**
- `profile.json` — الملف الشخصي
- `job_search_tracker.csv` — متتبع التقديمات
- `preferences.sqlite3` → `settings`, `bookmarks`, `events`
- `ai.sqlite3` → `ai_cache`, `ai_usage`, `ai_inflight`
- `cv/library.json` + `cv/originals/` (ملفات مرفوعة بصلاحيات 0o700)
- `cv_drafts.sqlite3` → `drafts`, `draft_versions`

الحماية: معرّف المستخدم يُفحص مقابل نمط آمن (`_SAFE_USER_ID`) ويرفض أي قيمة غريبة → لا وصول متقاطع.

## 5. خدمة الذكاء الاصطناعي (`ai_service.py`)
كل المهام تمر عبر `_run` (712) وتُرجع مظروفاً آمناً `{ok,data,cached,code,error,usage}`. عند `ok=False` تعمل الواجهة بالبدائل المحلية.

| المهمة | الوظيفة | أقصى إخراج | الاستدلال |
|--------|---------|-----------|-----------|
| `search_plan` | حتى 4 مسميات + كلمات مفتاحية من الأدلة والسلوك | 650 | مغلق |
| `evaluate` | تقييم 1-6 وظائف (أوزان 30/25/15/30) + بوابات | 3200 | منخفض |
| `cover_letter` | خطاب مخصص ≤450 كلمة (يرفض بوابات FAIL) | 1800 | مغلق |
| `interview` | أسئلة + مخططات STAR + خطة | 2800 | منخفض |
| `career_insight` | خطوات/فجوات/أدوار | 1600 | منخفض |
| `review_cv` | مراجعة سيرة بأدلة مُقتبسة وتغطية كلمات | 1800 | منخفض |
| `tailor_cv` | مسودة سيرة مسنودة بمعرّفات أدلة | 2800 | مغلق |
| `compare_jobs` | مقارنة 2-4 وظائف + ترتيب موصى به | 3200 | منخفض |
| `refine_search` | نيّة طبيعية → ≤4 مسميات و≤8 كلمات مع حفظ الفلاتر | 700 | مغلق |

**القواعد (أمان):** النموذج بلا أدوات وبلا وصول ويب · كل بيانات المستخدم/الإعلان = بيانات غير موثوقة · إخراج JSON فقط · تعقيم قبل الإرسال (`compact_profile`/`compact_job`/`redact_text` تحجب البريد/الهاتف/الأسرار/الروابط) · المفتاح لا يُعاد ولا يُخزَّن ولا يُرسل.
**التعليمات:** تُقرأ أقسام محدّدة من `.claude/skills/job-application-assistant` وقت الطلب → تغييرها يُبطل مفاتيح الكاش (سلوك مقصود).

**الميزانيات اليومية (UTC):** `$0.10` · `200,000` توكن · `60` طلباً — لكل مستخدم. سقوف أسعار التوجيه 0.50/1.50 لكل مليون.
- الحجز: `_claim` (642) داخل `BEGIN IMMEDIATE` يحجز **التكلفة القصوى المتحفظة** قبل الطلب.
- التسوية: `_finish` (666) يصحّح بالاستهلاك الموثوق.
- **فشل مغلق (fail-closed):** الحجز يبقى محتسباً عند المهلة/الفقدان → لا تجاوز للميزانية أبداً.
- تزامن: `ai_inflight` يمنع تشغيل نفس الطلب مرتين.
- **الكاش:** `ai_cache` بمفتاح (user_id, sha256(payload+config+PROMPT_VERSION))، TTL 86400 ثانية. إصابة الكاش لا تستهلك حصة.
- **بلا مفتاح:** `AIError not_configured` → `enabled=False` والمنصة تستمر محلياً (بحث، تقييم محلي، خطاب بديل).

## 6. ذخيرة السوق (`market_insights.py`)
- المصدر: منشورات عامة تُغذّى من `/api/search` عبر `record_jobs` (حد 1000/نداء) بحقول مسموحة فقط — **لا تُخزَّن أي بيانات مستخدم**.
- تعقيم: حجب البريد/الأسرار/الروابط، وتنظيف روابط التتبع.
- الجداول (متحقق حياً): `public_jobs` = **56 صفاً** · `public_job_sources` = **112 صفاً**.
- إزالة التكرار: هوية URL + هوية (portal:id) + دمج ضبابي محافظ (تشابه عنوان ≥0.94).
- التقرير: عيّنة، طلب المهارات، طلب الشهادات (required/preferred/unspecified/not_required)، حتى 12 توصية، حتى 8 أمثلة وظائف.
- **حدود شفافة:** العيّنة ليست إحصاء سوق — مذكور صراحة في المخرجات.

## 7. خريطة المسارات (40)
- **مصادقة:** login · refresh · me · logout
- **أدمن:** `GET/POST /api/admin/users` · `DELETE /api/admin/users/<id>`
- **الملف والسيرة:** profile · cv · cvs · cvs/<id>/activate · cvs/<id> · cvs/<id>/download · cv/drafts(+<id>) · cv/drafts/<id>/download
- **التفضيلات:** preferences · bookmarks(+<id>) · activity
- **الوظائف:** search · jobs/detail · search/refine · jobs/compare · salary · tracker(+<index>)
- **الذكاء:** ai/status · evaluate · generate-cover-letter · interview · career-insights · cv/review · cv/assess · market/insights

## 8. المنهجية (`.claude/`) مقابل ما تُعيد المنصة تنفيذه
**القاعدة الجوهرية:** المنصة **لا تنفّذ أوامر `.claude/`** — بل تُعيد تنفيذ المنهجية أصلياً بلغة Python، وتستعير فقط **بوابات `.agents/`**.

**مهارات المنهجية:**
- `job-application-assistant/` = قلب المنهجية: `01` هوية المرشح واللغات (تغذّي بوابة اللغة) · `02` الملف السلوكي · `03` دليل الأسلوب · `04` إطار التقييم (بوابتا الأهلية واللغة + 5 أبعاد موزونة) · `05` قوالب السيرة (LaTeX) · `06` قوالب الخطاب · `07` التحضير للمقابلة · `08` النماذج الحرة · `09` قواعد البحث الجلب.
- `job-scraper/` = مهارة `/scrape` (تشغيل البوابات + إزالة التكرار + فحص الصحة).
- `upskill/` = `/upskill` (فجوات المهارات + خطة تعلم).

**أوامر `.claude/` (12):** setup · rank · apply · expand · interview · outcome · gmail-sync (يحتاج Gmail MCP) · notion-sync (يحتاج Notion MCP) · html-report (بلا AI) · add-portal · add-template · reset.

**ما تُنفّذه المنصة داخلها:** البحث متعدد البوابات · التقييم الخوارزمي · الخطابات · السيرة (رفع/تحليل/مكتبة/مسودات/مراجعة) · المقابلة · رؤى مهنية وسوقية · الرواتب · المتتبع · التفضيلات · المصادقة.
**ما يبقى للوكلاء فقط:** `/apply` الكامل (LaTeX + مراجع) · `/rank` و`sweep` · `/scrape` بإثرائه · `/interview` كحزم · `/gmail-sync` · `/notion-sync` · `/upskill` · `/setup` · `/expand` · `/add-portal` · `/add-template` · `/reset`.

## 9. البوابات الست (مُختبَرة حياً)
| البوابة | السوق | الحالة |
|---------|-------|--------|
| `freehire` | مجمّع تقني (~50 ATS) | ✅ تعمل · لا مفتاح · مفعّلة |
| `linkedin` | عالمي + Remote | ✅ تعمل · لا مفتاح · مفعّلة (استخدام شخصي وفق ToS) |
| `jobindex` | الدنمارك | ✅ تعمل · `enabled: false` |
| `jobdanmark` | الدنمارك | ✅ تعمل · `enabled: false` |
| `jobnet` | الدنمارك (حكومي) | ✅ تعمل · `enabled: false` |
| `jobbank` | الدنمارك (أكاديمي) | ❌ **محجوبة بـ Cloudflare** — تحتاج بديلاً عبر WebSearch |

- كل بوابة: `SKILL.md` + `url-reference.md` + `cli/src/cli.ts` (bun + TypeScript)، أمران: `search` و`detail`، ومخرجات `json|table|plain`.
- **لا بوابة تحتاج مفتاح API أو تسجيل دخول.** القيد الوحيد: الدنماركيات الأربع معطّلة افتراضياً.
- أعلام الكلمات المفتاحية تختلف: jobnet=`--search-string` · jobdanmark=`--text` · jobbank=`--key` · الباقي=`--query`.
- ⚠️ المنصة تتخطى مفتاح `enabled` في frontmatter وتختار البوابات من قائمة `PORTALS` الثابتة في الشيفرة.

## 10. دليل التشغيل
```bash
# الحالة
systemctl status ai-job-search keycloak cloudflared-tunnel --no-pager
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:5000/     # 200 = سليم

# الاختبارات (المفسّر الصحيح إلزامي — وإلا نتائج خاطئة!)
cd ~/ai-job-search && /usr/bin/python3 -m unittest discover -s tests -q
# النتيجة الصحيحة: 707 اختباراً · OK (3 متجاوزة)

# إعادة تشغيل بعد تعديل .env
sudo systemctl restart ai-job-search.service

# إعادة تشغيل النفق (يتغير الرابط عند كل تشغيل)
sudo systemctl restart cloudflared-tunnel.service && grep -oE 'https://[a-z0-9-]+\.trycloudflare.com' ~/ai-job-search/tunnel.log | tail -1
```
⚠️ **`python3` في جلسة هيرارا يشير لمفسّر آخر لا يملك flask** → استخدم `/usr/bin/python3` دائماً.

## 11. المخاطر والنواقص المرصودة (بأرقام الأسطر)
1. **تسريب رسائل استثناء للعميل:** `web_app.py` 646، 710، 741 (أدمن)، 973-974 (رفع سيرة)، 1200، 2436-2437.
2. **ابتلاع أخطاء صامت:** 1814 (فشل تسجيل الذخيرة يُهمل)، 2137، 2146، 2159-2160، 568-569، 693-694.
3. **اعتمادات افتراضية خطِرة:** `KEYCLOAK_ADMIN_PASS` الافتراضي (79-80) + سر `admin_cli` (208-224).
4. `SESSION_COOKIE_SECURE=false` افتراضياً (117) ولا رمز CSRF صريح.
5. `verify_aud=False` في فك التوكن (276).
6. **خطأ محتمل (500):** `_session_credentials` يقرأ مفاتيح خارج `try` (445-446) → جلدة تالفة تسبب `KeyError` غير مُلتقط.
7. `_fit_labels` (1930-1937) تُرجع `None` ضمنياً لدرجة سالبة.
8. تنظيف الجلسات المنتهية يجري فقط عند دخول جديد (521) — لا مهمة دورية.
9. إنشاء الخدمات لكل طلب + استدعاء `status()` مكرر → قراءات SQLite زائدة.
10. `record_jobs` تزامني داخل `/api/search` (1813) → يزيد زمن الاستجابة.
11. بلا حد لمحاولات الدخول (brute-force) عدا حماية Keycloak.
12. `secure_filename` مستورد وغير مستخدم (38).
13. القالب HTML (~3300 سطر) مضمّن كنص داخل Python (2445-5758) → صيانة صعبة.
14. **مصحّح (كان استنتاجاً خاطئاً):** محاولات الدخول الفاشلة باسم `admin` كانت لأن أدمن Keycloak في **realm الـ master** (`admin` / (كلمة السر في البيئة) في وحدة systemd)، وليس في realm المنصة. **ومستخدم سيدي `abdulrahman4khaled@gmail.com` يملك دور `admin` في realm المنصة بالفعل** — فلا نقص في صلاحيات الإدارة.
15. `AIService` له افتراضي احتياطي `user_spaces/.ai_accounting.sqlite3` — لكن `web_app` يمرّر دائماً `ai.sqlite3` (لا خطر فعلي).

## 13. التحقق الحي الشامل (نُفّذ 2026-10-14)
**9/9 نداء ناجح** بحساب اختبار مؤقت (أُنشئ ثم حُذف):
`login → me → ai/status → profile → admin/users → search → evaluate → market/insights → logout`
- **AI حقيقي:** `used:true, enabled:true, code:"ok", tokens:3765, usd:$0.00049, charged:true` — ومُسجّل في `ai_usage` ومحفوظ في `ai_cache`.
- **بحث حقيقي:** 5 نتائج من بوابة `freehire` (مثال: Python Developer @ Square One Resources).
- **إصلاحات مُطبَّقة** (تفاصيلها في `~/ai-job-search-ops/CHANGELOG.md`): إصلاح 500 في الجلسات التالفة + إسكات 5 تسريبات استثناء. **707 اختباراً لا تزال ناجحة — صفر انحدار.**

## 14. تطبيق المنصة (operational notes)
- المستخدمون الحاليون (2): `abdulrahman4khaled@gmail.com` (admin — صاحب user_space النشط) و`deemasalehalghamdi@gmail.com` (مستخدم عادي).
- **أدمن Keycloak:** realm `master` · المستخدم `admin` · كلمة السر في وحدة `/etc/systemd/system/keycloak.service` (كلمة السر في متغيّرات البيئة). ⚠️ قيمة افتراضية ضعيفة — يُستحسن تغييرها.
- أداة الإدارة: `~/ai-job-search-ops/kc_admin.py`.

## 12. نقاط القوة المؤكدة
عزل مستخدمين صحيح بتحقق صارم · ميزانيات fail-closed بمحاسبة ذرّية · تعقيم قبل الإرسال · بوابات صارمة (لغة/موقع/أهلية) لا يستطيع النموذج عكسها · كاش وتزامن عبر SQLite · صفر TODO/FIXME في الملفات الثلاثة الكبرى · 707 اختباراً ناجحاً.
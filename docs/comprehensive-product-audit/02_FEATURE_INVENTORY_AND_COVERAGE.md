# جرد الميزات والتغطية

الحالة INCOMPLETE. وحدة العد مجموعة قدرة وظيفية وليست زرًا. PASS_SCOPED=نجاح الشروط المذكورة فقط؛ PARTIAL=نطاق منفذ مع فروع أو صحة مخرجات غير مكتملة؛ FAIL=خلل مثبت في السيناريو؛ NOT_TESTED=لا رحلة تنفيذ مستقلة ولو وُجدت اختبارات وحدات.

| ID | الميزة | الحالة | ما أُثبت وما لم يُثبت | المكونات | الأدلة داخل evidence |
|---|---|---|---|---|---|
| F01 | المصادقة والجلسات | PARTIAL | 401 تحقق؛ Keycloak وتجديد وانتهاء الجلسة غير منفذة | web_app.py:login_required | api-results.json |
| F02 | البحث بالكلمات والمصادر | PARTIAL | رحلة حقيقية؛ الاستحواذ الخارجي اصطناعي | web_app.py:api_search; search_sources.py | browser-recovery.json |
| F03 | تصفية المواقع | PASS_SCOPED | API وواجهة الرياض يستبعدان جدة | web_app.py:check_job_matches_locations | api-results.json; browser-recovery.json |
| F04 | نمط العمل والأقدمية وكل المرشحات | NOT_TESTED | تغطية وحدات مساندة؛ لم تنفذ رحلة مستقلة لكل فلتر | web_app.py:api_search | unit-tests.log |
| F05 | ترتيب البحث العام والمخصص | PARTIAL | ترتيب الدرجة يتجاوز ترتيب التاريخ؛ قرار المنتج مطلوب | web_app.py:api_search | api-results.json |
| F06 | إزالة تكرار نتائج البحث | PASS_SCOPED | 4 عناصر مصدر تعود 3 هويات | personalization.py:job_identity | api-results.json |
| F07 | معالجة الإعلان المنتهي | FAIL | deadline في 2020 لا يمنع عرضه | web_app.py:api_search | api-results.json |
| F08 | تفاصيل الوظيفة | PARTIAL | الواجهة تعرض النص؛ جلب المصدر الخارجي اصطناعي | web_app.py:api_job_detail | browser-recovery.json |
| F09 | فتح إعلان أصلي والتقديم الخارجي | NOT_TESTED | روابط example.test لا تثبت وجود إعلان حي أو قبول طلب | web_app.py:safeExternalUrl | dom-inventory.json |
| F10 | المحفوظات | PASS_SCOPED | إضافة وإزالة وعدم تكرار وإعادة تحميل وعزل مستخدمين | personalization.py:PreferenceStore | browser-recovery.json; api-results.json |
| F11 | تتبع الطلبات CRUD | PASS_SCOPED | إنشاء وإعادة تحميل وتغيير حالة وحذف | tracker_store.py; web_app.py:api_tracker_* | browser-recovery.json |
| F12 | منع إرسال الطلب مرتين | FAIL | dblclick يسجل صفين مع تأخير 800ms | web_app.py:submitNewTracker | double-submit.json |
| F13 | صحة حالات التتبع والإحصاءات | FAIL | حالة غير معروفة محفوظة ومحسوبة rejected | web_app.py:api_tracker_get; tracker_store.py:_changes | api-results.json |
| F14 | تعارض تعديل التتبع | PASS_SCOPED | If-Match قديم يرجع 409 دون الكتابة | tracker_store.py:_check_revision | api-results.json; unit-tests.log |
| F15 | بحث وفرز وتصفية جدول التتبع | NOT_TESTED | لا رحلة مستقلة لكل خيار | web_app.py:filterTrackerTable | dom-inventory.json |
| F16 | حفظ الملف الشخصي | PASS_SCOPED | حفظ ثم إعادة تحميل؛ إخفاق 503 يبقي المدخل المحلي | web_app.py:api_profile | browser-results.json; browser-recovery.json |
| F17 | مكتبة السير واختيار النشطة | PARTIAL | GET فارغ واختبارات خلفية؛ لا رحلة متعددة الملفات مكتملة | cv_library.py | api-results.json; unit-tests.log |
| F18 | رفع CV واستخراج البيانات | PARTIAL | اختبارات خلفية؛ لا إثبات جديد لرحلة المكتبة بكل صيغها | cv_parser.py; resume_ingestion.py | unit-tests.log |
| F19 | مطابقة الوظيفة محليًا | PARTIAL | درجة وتفسير و confidence محلي؛ ليست معايرة بشرية | web_app.py:api_evaluate | api-results.json |
| F20 | خطاب التقديم بالذكاء الاصطناعي | PARTIAL | مسار عدم التهيئة فقط؛ لا جودة توليد حية | ai_service.py | api-results.json |
| F21 | مراجعة السيرة بالذكاء الاصطناعي | PARTIAL | fallback بلا توليد؛ اختبارات fixtures مساندة | ai_service.py; cv_drafts.py | api-results.json; unit-tests.log |
| F22 | مركز المسار المهني | PARTIAL | الصفحة و hub يرجعان بيانات؛ لم تصدق التوصيات بشريًا | career_engine.py; web_app.py:api_career_hub | api-results.json; browser-results.json |
| F23 | التحليل المهني /career-insights | FAIL | HTTP500 و NameError مثبت | web_app.py:api_career_insights | career-traceback.txt |
| F24 | خارطة التطور والمراحل | PARTIAL | GET يولد/يعيد خطة؛ لا رحلة تعديل كاملة | career_roadmap.py | api-results.json |
| F25 | محاكاة دور وإعادة صياغة خبرة | NOT_TESTED | لا رحلة كاملة؛ قد تستدعي مزودًا | web_app.py:api_career_simulate_role | route-map.json |
| F26 | المستشار المهني الحواري | NOT_TESTED | لا نداء مدفوع مصرح لهذه الجولة | web_app.py:api_career_advisor_chat | route-map.json |
| F27 | قبول التوصيات وخطط المهارات | NOT_TESTED | لا رحلة قبول ثم حفظ واسترجاع جديدة | recommendation_choices.py; career_roadmap.py | route-map.json |
| F28 | استعلام الرواتب | PARTIAL | بحث معروف ومجهول يعمل؛ المصدر غير موثق في المنتج | salary_lookup.py; salary_data.json | browser-results.json; api-results.json |
| F29 | إنشاء سيرة من الملف الشخصي | FAIL | خبرة وتعليم ومشاريع نصية محفوظة تُحذف من الناتج | resume_model.py:from_profile | profile-mapping.json |
| F30 | بناء السيرة بأسئلة متدرجة | PARTIAL | إنشاء أول مستند نجح؛ بقية فروع الأسئلة لم تستوف جميعًا | studio_builder.py | studio-rerun.log |
| F31 | تحرير نص عربي وتنسيقه وحفظه | PASS_SCOPED | تحرير عربي و marks وعنوان و autosave في رحلة Chromium | static/visual-studio; studio_store.py | studio-rerun.log |
| F32 | تحريك وحجم وأعمدة وعناصر وصفحات | PARTIAL | نجحت خطوات التصميم؛ الطباعة المتقدمة لاحقًا توقفت | studio_model.py; studio_layout.py | studio-rerun.log |
| F33 | تراجع وإعادة وقوالب وتاريخ | PASS_SCOPED | خطوات undo/redo/history وحفظ نص القالب نجحت قبل التوقف | studio_store.py | studio-rerun.log |
| F34 | استيراد PDF و DOCX ومراجعة المصدر | PARTIAL | نص قابل للتحرير و PDF selection ؛ مطابقة كل التصميمات غير مثبتة | studio_documents.py; studio_processing.py | studio-rerun.log; studio/pdf-selection.png |
| F35 | استيراد PNG عبر OCR محلي | PARTIAL | منفردًا 201 خلال 4.4s ؛ السلسلة الطويلة تتوقف مرتين بعد 30s | studio_processing.py; studio_io_routes.py | png-journey.json; studio-rerun.log |
| F36 | تصدير PDF و Word و HTML و JSON و PNG | PASS_SCOPED | 5 صيغ؛ PDF مرئي؛ Word فُتح وعُدل وحُفظ وأعيد فتحه في Writer | studio_documents.py | document-operations.json; word-edit-verification.json |
| F37 | مساعد تحرير السيرة وقبول مقترحاته | PARTIAL | أوامر محلية حتمية نجحت؛ التخطيط اللغوي الحي غير منفذ | studio_agent.py | studio-rerun.log |
| F38 | الإدارة والحسابات ومحرك AI | PARTIAL | منع المستخدم العادي 403 فقط؛ إدارة فعلية غير مختبرة | web_app.py:admin_* | api-results.json |
| F39 | عزل بيانات المستخدمين | PASS_SCOPED | محفوظات وتتبع بين هويتين واختبارات وثائق؛ ليس تدقيق اختراق شامل | web_app.py:get_user_workspace; resume_store.py | api-results.json; unit-tests.log |
| F40 | إمكانية الوصول والاستجابة | PARTIAL | 70 حالة تخطيط؛ أخطاء ARIA و labels ؛ لا شهادة امتثال | static/ui/orbit-pages.js; web_app.py | browser-results.json |
| F41 | فشل الشبكة والاستعادة | PARTIAL | 503 لحفظ الملف؛ لم تختبر كل حالات انقطاع/إغلاق/جلسة | web_app.py:saveProfile | browser-recovery.json |
| F42 | المراقبة ولوحة العمليات | PARTIAL | مسار التسجيل قيس وأظهر كلفة؛ لوحة المالك لم تختبر | web_observability.py; observability.py | tracker-profile.txt |
| F43 | مسودات موجهة ومقارنة وظائف ونسخ | NOT_TESTED | اختبارات خلفية فقط؛ لا رحلة بصرية جديدة مكتملة | cv_drafts.py; studio_comparison.py | unit-tests.log; route-map.json |
| F44 | موصلات مصادر الوظائف التسعة | NOT_TESTED | المصادر الحية لم تستدع؛ الاستحواذ اصطناعي لمنع أثر خارجي | search_sources.py; portal_http.py | scripts/audit_server.py |
| F45 | العربية والإنجليزية والوضعان | PARTIAL | عرض 7 أقسام في 5 عروض ولغتين؛ axe للوضعين بالعربية | web_app.py:applyLanguage; static/ui | browser-results.json |

## خريطة النظام وتدفق البيانات

Chromium → واجهة Flask الأساسية وطبقات Horizon وAfaq وOrbit. يوجد الاستوديو المنظم في /resume-studio والبصري في /resume-studio/visual. تمر الطلبات عبر login_required إلى مساحة المستخدم ثم ملفات JSON وCSV وقواعد SQLite. يستخدم جلب الوظائف محولات Python وCLI وBun؛ تمر النتائج بالتطبيع والمطابقة ثم السوق والأرشيف.

تسجل المراقبة الطلب والرد بالتزامن. تشترك ميزات AI في AIService وميزانيته. تنفذ معالجة المستندات في subprocesses محدودة المهلة والموارد؛ يتضمن التصدير تحقق محتوى. يدير StudioStore وResumeStore الإصدارات والوثائق الخاصة بكل مستخدم.

الأدوار: مستخدم، وadmin، وowner. استبدلت هوية الاختبار Keycloak؛ أثبتت 401 و403 بوابة التفويض بعد تحديد الهوية، ولم تثبت المصادقة الفعلية أو إدارة الجلسات. تعتمد بعض إجراءات الإدارة Keycloak خارجيًا ولم تنفذ.

يحوي route-map.json مناهج ودوال 116 قاعدة و110 أنماط مسار. ويحوي dom-inventory.json عناصر التحكم والحوارات والموارد. الجرد لا يمنح عنصرًا PASS. كل إجراء لم تغطه نتيجة صريحة يبقى غير مختبر؛ لا تعدد الوثائق نجاحًا لكل زر بمجرد اكتشافه.

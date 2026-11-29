"""Render audit findings from preserved measurements; no application changes."""
from pathlib import Path
import json,statistics,hashlib,datetime
root=Path(__file__).resolve().parents[3];out=root/'docs/comprehensive-product-audit';e=out/'evidence'
def read(n):return json.loads((e/n).read_text())
def write(n,s):(out/n).write_text(s.strip()+'\n',encoding='utf-8')
def table(headers,rows):return '| '+' | '.join(headers)+' |\n|'+'|'.join('---' for _ in headers)+'|\n'+'\n'.join('| '+' | '.join(str(v).replace('\n',' ') for v in row)+' |' for row in rows)
features=[
('المصادقة والجلسات','PARTIAL','401 تحقق؛ Keycloak وتجديد وانتهاء الجلسة غير منفذة','web_app.py:login_required','api-results.json'),
('البحث بالكلمات والمصادر','PARTIAL','رحلة حقيقية؛ الاستحواذ الخارجي اصطناعي','web_app.py:api_search; search_sources.py','browser-recovery.json'),
('تصفية المواقع','PASS_SCOPED','API وواجهة الرياض يستبعدان جدة','web_app.py:check_job_matches_locations','api-results.json; browser-recovery.json'),
('نمط العمل والأقدمية وكل المرشحات','NOT_TESTED','تغطية وحدات مساندة؛ لم تنفذ رحلة مستقلة لكل فلتر','web_app.py:api_search','unit-tests.log'),
('ترتيب البحث العام والمخصص','PARTIAL','ترتيب الدرجة يتجاوز ترتيب التاريخ؛ قرار المنتج مطلوب','web_app.py:api_search','api-results.json'),
('إزالة تكرار نتائج البحث','PASS_SCOPED','4 عناصر مصدر تعود 3 هويات','personalization.py:job_identity','api-results.json'),
('معالجة الإعلان المنتهي','FAIL','deadline في 2020 لا يمنع عرضه','web_app.py:api_search','api-results.json'),
('تفاصيل الوظيفة','PARTIAL','الواجهة تعرض النص؛ جلب المصدر الخارجي اصطناعي','web_app.py:api_job_detail','browser-recovery.json'),
('فتح إعلان أصلي والتقديم الخارجي','NOT_TESTED','روابط example.test لا تثبت وجود إعلان حي أو قبول طلب','web_app.py:safeExternalUrl','dom-inventory.json'),
('المحفوظات','PASS_SCOPED','إضافة وإزالة وعدم تكرار وإعادة تحميل وعزل مستخدمين','personalization.py:PreferenceStore','browser-recovery.json; api-results.json'),
('تتبع الطلبات CRUD','PASS_SCOPED','إنشاء وإعادة تحميل وتغيير حالة وحذف','tracker_store.py; web_app.py:api_tracker_*','browser-recovery.json'),
('منع إرسال الطلب مرتين','FAIL','dblclick يسجل صفين مع تأخير 800ms','web_app.py:submitNewTracker','double-submit.json'),
('صحة حالات التتبع والإحصاءات','FAIL','حالة غير معروفة محفوظة ومحسوبة rejected','web_app.py:api_tracker_get; tracker_store.py:_changes','api-results.json'),
('تعارض تعديل التتبع','PASS_SCOPED','If-Match قديم يرجع409 دون الكتابة','tracker_store.py:_check_revision','api-results.json; unit-tests.log'),
('بحث وفرز وتصفية جدول التتبع','NOT_TESTED','لا رحلة مستقلة لكل خيار','web_app.py:filterTrackerTable','dom-inventory.json'),
('حفظ الملف الشخصي','PASS_SCOPED','حفظ ثم إعادة تحميل؛ إخفاق503 يبقي المدخل المحلي','web_app.py:api_profile','browser-results.json; browser-recovery.json'),
('مكتبة السير واختيار النشطة','PARTIAL','GET فارغ واختبارات خلفية؛ لا رحلة متعددة الملفات مكتملة','cv_library.py','api-results.json; unit-tests.log'),
('رفع CV واستخراج البيانات','PARTIAL','اختبارات خلفية؛ لا إثبات جديد لرحلة المكتبة بكل صيغها','cv_parser.py; resume_ingestion.py','unit-tests.log'),
('مطابقة الوظيفة محليًا','PARTIAL','درجة وتفسير وconfidence محلي؛ ليست معايرة بشرية','web_app.py:api_evaluate','api-results.json'),
('خطاب التقديم بالذكاء الاصطناعي','PARTIAL','مسار عدم التهيئة فقط؛ لا جودة توليد حية','ai_service.py','api-results.json'),
('مراجعة السيرة بالذكاء الاصطناعي','PARTIAL','fallback بلا توليد؛ اختبارات fixtures مساندة','ai_service.py; cv_drafts.py','api-results.json; unit-tests.log'),
('مركز المسار المهني','PARTIAL','الصفحة وhub يرجعان بيانات؛ لم تصدق التوصيات بشريًا','career_engine.py; web_app.py:api_career_hub','api-results.json; browser-results.json'),
('التحليل المهني /career-insights','FAIL','HTTP500 وNameError مثبت','web_app.py:api_career_insights','career-traceback.txt'),
('خارطة التطور والمراحل','PARTIAL','GET يولد/يعيد خطة؛ لا رحلة تعديل كاملة','career_roadmap.py','api-results.json'),
('محاكاة دور وإعادة صياغة خبرة','NOT_TESTED','لا رحلة كاملة؛ قد تستدعي مزودًا','web_app.py:api_career_simulate_role','route-map.json'),
('المستشار المهني الحواري','NOT_TESTED','لا نداء مدفوع مصرح لهذه الجولة','web_app.py:api_career_advisor_chat','route-map.json'),
('قبول التوصيات وخطط المهارات','NOT_TESTED','لا رحلة قبول ثم حفظ واسترجاع جديدة','recommendation_choices.py; career_roadmap.py','route-map.json'),
('استعلام الرواتب','PARTIAL','بحث معروف ومجهول يعمل؛ المصدر غير موثق في المنتج','salary_lookup.py; salary_data.json','browser-results.json; api-results.json'),
('إنشاء سيرة من الملف الشخصي','FAIL','خبرة وتعليم ومشاريع نصية محفوظة تُحذف من الناتج','resume_model.py:from_profile','profile-mapping.json'),
('بناء السيرة بأسئلة متدرجة','PARTIAL','إنشاء أول مستند نجح؛ بقية فروع الأسئلة لم تستوف جميعًا','studio_builder.py','studio-rerun.log'),
('تحرير نص عربي وتنسيقه وحفظه','PASS_SCOPED','تحرير عربي وmarks وعنوان وautosave في رحلة Chromium','static/visual-studio; studio_store.py','studio-rerun.log'),
('تحريك وحجم وأعمدة وعناصر وصفحات','PARTIAL','نجحت خطوات التصميم؛ الطباعة المتقدمة لاحقًا توقفت','studio_model.py; studio_layout.py','studio-rerun.log'),
('تراجع وإعادة وقوالب وتاريخ','PASS_SCOPED','خطوات undo/redo/history وحفظ نص القالب نجحت قبل التوقف','studio_store.py','studio-rerun.log'),
('استيراد PDF وDOCX ومراجعة المصدر','PARTIAL','نص قابل للتحرير وPDF selection؛ مطابقة كل التصميمات غير مثبتة','studio_documents.py; studio_processing.py','studio-rerun.log; studio/pdf-selection.png'),
('استيراد PNG عبر OCR محلي','PARTIAL','منفردًا201 خلال4.4s؛ السلسلة الطويلة تتوقف مرتين بعد30s','studio_processing.py; studio_io_routes.py','png-journey.json; studio-rerun.log'),
('تصدير PDF وWord وHTML وJSON وPNG','PASS_SCOPED','5صيغ؛ PDF مرئي؛ Word فُتح وعُدل وحُفظ وأعيد فتحه في Writer','studio_documents.py','document-operations.json; word-edit-verification.json'),
('مساعد تحرير السيرة وقبول مقترحاته','PARTIAL','أوامر محلية حتمية نجحت؛ التخطيط اللغوي الحي غير منفذ','studio_agent.py','studio-rerun.log'),
('الإدارة والحسابات ومحرك AI','PARTIAL','منع المستخدم العادي403 فقط؛ إدارة فعلية غير مختبرة','web_app.py:admin_*','api-results.json'),
('عزل بيانات المستخدمين','PASS_SCOPED','محفوظات وتتبع بين هويتين واختبارات وثائق؛ ليس تدقيق اختراق شامل','web_app.py:get_user_workspace; resume_store.py','api-results.json; unit-tests.log'),
('إمكانية الوصول والاستجابة','PARTIAL','70حالة تخطيط؛ أخطاءARIA وlabels؛ لا شهادة امتثال','static/ui/orbit-pages.js; web_app.py','browser-results.json'),
('فشل الشبكة والاستعادة','PARTIAL','503 لحفظ الملف؛ لم تختبر كل حالات انقطاع/إغلاق/جلسة','web_app.py:saveProfile','browser-recovery.json'),
('المراقبة ولوحة العمليات','PARTIAL','مسار التسجيل قيس وأظهر كلفة؛ لوحة المالك لم تختبر','web_observability.py; observability.py','tracker-profile.txt'),
('مسودات موجهة ومقارنة وظائف ونسخ','NOT_TESTED','اختبارات خلفية فقط؛ لا رحلة بصرية جديدة مكتملة','cv_drafts.py; studio_comparison.py','unit-tests.log; route-map.json'),
('موصلات مصادر الوظائف التسعة','NOT_TESTED','المصادر الحية لم تستدع؛ الاستحواذ اصطناعي لمنع أثر خارجي','search_sources.py; portal_http.py','scripts/audit_server.py'),
('العربية والإنجليزية والوضعان','PARTIAL','عرض7أقسام في5عروض ولغتين؛ axe للوضعين بالعربية','web_app.py:applyLanguage; static/ui','browser-results.json'),
]
counts={s:sum(f[1]==s for f in features) for s in ['PASS_SCOPED','PARTIAL','FAIL','NOT_TESTED']}
(out/'feature-coverage.json').write_text(json.dumps({'definition':'45 product capability groups, not 499 independently tested controls','counts':counts,'features':[dict(id=f'F{i:02}',name=f[0],status=f[1],scope=f[2],components=f[3],evidence=f[4]) for i,f in enumerate(features,1)]},ensure_ascii=False,indent=2))
issues=[]
def issue(id,title,kind,priority,feature,steps,actual,expected,cause,files,evidence,acceptance,confidence='عالٍ',classification='Confirmed Bug',unproven='لم يثبت وجود سبب إضافي.'):
 issues.append(dict(id=id,title=title,type=kind,priority=priority,feature=feature,steps=steps,actual=actual,expected=expected,root_cause=cause,files=files,evidence=evidence,acceptance=acceptance,confidence=confidence,classification=classification,unproven=unproven))
issue('AUDIT-001','التحليل المهني يفشل قبل استدعاء AI','Functional / Reliability','P1','F23','احفظ ملفًا اصطناعيًا ثم POST /api/career-insights بـ{} مع هوية اختبار.','HTTP500؛ NameError عند web_app.py:2886.','تحليل محلي أو خطأ خدمة مفهوم؛ لا تعطل بسبب اسم دالة.','استدعاء _tracker_store مع أنها غير معرفة؛ hasattr لا يحمي تقييم وسيطها.','web_app.py:api_career_insights','career-traceback.txt; api-results.json','ملف بلا CV وآخر معه وتتبّع فارغ/معبأ يعيد نتيجة سليمة؛ غياب المزود لا يسبب500.')
issue('AUDIT-002','تحويل الملف إلى سيرة يفقد الخبرة والتعليم والمشاريع النصية','Functional','P1','F29','POST /api/profile بحقول experience وeducation وprojects النصية في profile-mapping.json؛ GET للملف؛ POST /api/resumes بـfrom_profile:true؛ GET /api/studio/builder/profile.','الحقول محفوظة؛ work=[] وeducation=[] وprojects=[] في المستند وbuilder. شوهد غياب الخبرة في PDF وWord أيضًا.','حفظ المعلومات في مستند قابل للمراجعة أو إظهار ما لم يحول؛ لا إسقاط صامت.','واجهة الملف تقبل النصوص، وfrom_profile ينشئ هذه الأقسام فقط عندما تكون القيم list.','resume_model.py:from_profile; resume_routes.py:collection; studio_routes.py:builder_profile','profile-mapping.json; audit-export-view.png; writer-rendered-view.png','نصوص عربية وإنجليزية محفوظة تظهر أو تُعرض بوضوح للمراجعة في الوثيقة وتصديرها؛ لا اختلاق هيكل خبرة غير مؤكد.')
issue('AUDIT-003','اهتزاز التخطيط أثناء التحميل','Performance / UX','P1','F40/F45','شغّل performance_audit.cjs دون اختبارات ثقيلة بالتوازي؛3 تحميلات لكل حالة.','CLS الوسيط نحو0.39 سطح المكتب و0.338 هاتف محاكى؛ انتقال #content-search نحو499px في عينة أولية.','تخطيط ثابت؛ ميزانية قبول مقترحة CLS<=0.1 في السيناريو نفسه.','LayoutShift sources تثبت تغير هندسة heading وcontent-search. التعديل المتأخر للـhero/النص/الخطوط مرشح؛ لم يعزل تسلسل CSS/JS سببيًا.','static/ui/orbit-pages.js; static/ui/afaq-design.js; static/ui/afaq-design.css; web_app.py:HTML_TEMPLATE','performance-quiet.json; performance-routing-cache-disabled.json; perf-desktop-cold.png','إعادة قياس بارد/دافئ/هاتف مع shift sources؛ حجز المساحة قبل أول رسم؛3 عينات مستقرة على الأقل.','عالٍ للعرض؛ متوسط للسبب النهائي','Performance Bottleneck','لا يُنسب لملف CSS واحد دون trace تفصيلي وتعطيل تجريبي معزول.')
issue('AUDIT-004','الضغط المزدوج ينشئ طلبين','Reliability / UX','P2','F12','افتح إضافة طلب؛ املأ الشركة والدور؛ أخّر POST محليًا800ms؛ dblclick على إضافة.','POSTان وصفان متطابقان؛ duplicates=2.','إجراء مستخدم واحد لا ينشئ صفين بسبب الانتظار.','submitNewTracker لا يضبط in-flight ولا يعطل الزر؛ POST لا يملك مفتاح idempotency.','web_app.py:submitNewTracker; api_tracker_add; tracker_store.py:add','double-submit.json; double-submit.png','ضغط مزدوج وإعادة إرسال بالمعرف نفسه ينتجان طلبًا واحدًا؛ يبقى التكرار المتعمد ممكنًا بإجراء واضح.')
issue('AUDIT-005','البحث يعرض إعلانًا منتهيًا معلوم الموعد','Functional / UX','P2','F07','المصدر الاصطناعي يعيد expired بتاريخ2020 وdeadline2020-02-01؛ ابحث من freehire في الرياض.','الوظيفة تظهر في API والبحث وتقبل الحفظ؛ لم يستبعدها التطبيع.','استبعاد المنتهي أو وسم واضح ومنع عرضه كفرصة حديثة.','api_search ينقل deadline كما هو ولا يطبّق سياسة انتهاء قبل الإرجاع.','web_app.py:api_search','api-results.json; browser-recovery.json; scripts/audit_server.py','حدود موعد الأمس/اليوم والمفقود والمناطق الزمنية ومصادر متعددة؛ سياسة انتهاء معلنة.')
issue('AUDIT-006','حالات تتبع غير معروفة تُحفظ وتُحسب مرفوضة','Functional','P2','F13','POST /api/tracker بحالة unrecognised ثم GET /api/tracker.','صف محفوظ بالحالة غير المعروفة؛ stats.rejected يزداد.','رفض قيمة غير مدعومة أو تطبيع موثق؛ لا تحويل معنوي صامت إلى رفض.','TrackerStore._changes يتحقق من النوع والطول فقط؛ api_tracker_get يضع كل else في rejected.','tracker_store.py:_changes; web_app.py:api_tracker_get','api-results.json; diagnostic-checks.json','كل الحالات القانونية والlegacy موثقة؛ unknown يعيد400 دون حفظ أو يذهب unknown bucket صريح.')
issue('AUDIT-007','المراقبة تضيف كلفة كبيرة للطلبات البسيطة','Performance','P2','F42','cProfile لعشر GET /api/tracker بعد التسخين في diagnostics.py.','1.203s إجمالي مبرفل؛0.960s في20 event و0.750s ضمن scrub؛ ليست مددًا قابلة للجمع لأنها متداخلة.','أن يبقى التسجيل متناسبًا مع طلب قراءة صغير؛ لا يكرر عملًا كبيرًا لكل سلسلة.','scrub يكرر المرور على os.environ لكل قيمة نصية؛ تسلسل event/encoded/_write_line متزامن؛ SQLite commits مرئية في profile.','observability.py:scrub,event,_write_line; web_observability.py:start_trace,finish_trace','tracker-profile.txt; tracker-profile.pstats; bounded-concurrency-quiet.json','قياس قبل/بعد بنفس البيانات؛ الحفاظ على تنقيح الأسرار والتشخيص؛ حد p95 محلي متفق عليه قبل الحل.','عالٍ في البيئة المعزولة','Performance Bottleneck','حجم الأثر في الإنتاج ومساهمة القرص والشبكة الخارجية غير مقاسة؛ لا تعطل المراقبة كإصلاح.')
issue('AUDIT-008','التنقل يحتفظ بـtablist بعد إزالة أدوار tab','Accessibility','P2','F40','افتح أي قسم ثم axe WCAG A/AA على DOM الفعلي.','aria-required-children على #mainTabs في14 حالة؛ قاعدة واحدة مشتركة وليست14عيبًا مستقلاً.','إما تنقل دلالي كامل أو تبويبات متسقة الأدوار ولوحة المفاتيح.','orbit-pages.js:sync يزيل role وaria-selected من الأبناء ولا يزيل tablist من الحاوية.','static/ui/orbit-pages.js:sync; web_app.py:#mainTabs','browser-results.json; dom-inventory.json','axe لهذه القاعدة يمر؛ تدقيق لوحة المفاتيح والقارئ بالعربية والإنجليزية بعد اختيار نموذج التنقل.')
issue('AUDIT-009','ستة حقول ملف شخصي بلا أسماء وصول مرتبطة','Accessibility / UX','P2','F16/F40','افتح profile وشغّل axe؛ افحص accessible name للحقول الستة.','label violations لـprofName,profTitle,profEmail,profPhone,profExp,profSummary في الوضعين.','لكل حقل اسم برمجي مرتبط بالملصق الظاهر.','label مجاور بلا for=id ولا احتواء للمدخل ولا بديل تسمية.','web_app.py:#profileForm','browser-results.json','تسمية الحقول الستة؛ audit لجميع الحوارات أيضًا؛ فحص قارئ بشري لا يزال مطلوبًا.')
issue('AUDIT-010','تفاصيل أخطاء التصحيح تُستبدل برسالة عامة','UX / Reliability','P2','F04/F13/F41','أرسل portal غير معروف أو If-Match قديمًا؛ قارن الرسالة المعرّفة في endpoint بالرد الفعلي.','رد المستخدم العام يخفي تفسير الخطأ؛ يبقى code في بعض الحالات لتتعامل معه الواجهة.','رسالة آمنة تخبر المستخدم ما الذي يعدله أو يعيد تحميله دون تسريب تفاصيل داخلية.','finish_trace يستبدل payload.error لغير المالك حتى في أخطاء تحقق أعمال آمنة.','web_observability.py:finish_trace; web_app.py:api_search','api-results.json','400/409/415 تحمل تفسيرًا آمنًا وإجراء تعافٍ؛ أخطاء المزود والstack تبقى خاصة. لا يعد بقاء code وحده كافيًا.')
issue('AUDIT-011','الرواتب تعرض مؤشرات دون مصدر يمكن فحصه في المنتج','UX / Functional quality','P2','F28','ابحث Microsoft؛ قارن واجهة/API مع metadata في salary_data.json.','تظهر134.0 و320موظفًا؛ matches لا ينقل metadata ولا رابط المصدر أو تاريخ جمعه أو حدود العينة.','تسمية المؤشر وحدوده ومصدر قابل للتحقق؛ لا اعتباره راتبًا نقديًا.','البيانات مرجع محلي؛ metadata اسم عام Benchmark Market Statistics 2026؛ endpoint والواجهة لا يعرضان provenance.','salary_data.json; salary_lookup.py; web_app.py:api_salary,lookupSalary','browser-results.json; api-results.json','مصدر وتاريخ ووحدة وتعريف عينة وحدود الاستخدام؛ إن كانت بيانات مثال تعرض كذلك ولا توصف بإحصاء موثوق.','عالٍ لغياب التوثيق؛ غير مثبت لصحة الأرقام','Improvement Opportunity','لم يثبت أن الأرقام خاطئة أو مختلقة؛ لم تُجر مطابقة مع مصدر خارجي.')
issue('AUDIT-012','الفرز النهائي يتجاوز منطق البحث العام حسب التاريخ','Functional / UX','P2','F05','POST /api/search بـcv_tailored:false وpersonalized:false والمصدر ذي dates2020/2026.','تعود [current,expired,latest] بدل ترتيب التاريخ؛ الصف الأحدث منخفض الدرجة يأتي أخيرًا.','عقد ترتيب واضح في المنتج؛ إن كان العام زمنيًا يجب الحفاظ عليه.','فرز شرطي حسب date يُستبدل لاحقًا unconditional standardized.sort(rank_score,fit_score).','web_app.py:api_search','api-results.json','قرار موثق: ترتيب زمني أم بالملاءمة؛ اختبار صريح لكلا الوضعين يطابق التسمية.','عالٍ للسلوك؛ متوسط لمخالفة وعد المنتج','UX Friction','لا تعرض الواجهة وعدًا صريحًا بالأحدث في كل حالة؛ لا يصنف تغيير الترتيب regression بلا baseline.')
issue('AUDIT-013','رحلة الاستوديو الطويلة تتوقف عند PNG رغم نجاحها منفردة','Reliability','P2','F35','نفذ browser_visual_resume_studio.cjs ثم النسخة التشخيصية؛ يصل إلى PNG بعد PDF وDOCX.','مرتان importDialog يظل ظاهرًا بعد30s؛ زر معطل. الرحلة المنفردة201 خلال3276ms وإتمام4417ms.','اكتمال الرحلة المركبة أو تقدم/خطأ واستعادة واضحين.','السبب النهائي غير مثبت؛ نجاح المعالج المباشر والمنفرد يستبعد حكم عدم دعم PNG عمومًا.','static/visual-studio; studio_io_routes.py; studio_processing.py','studio-browser.log; studio-rerun.log; studio/failure.png; png-journey.json','إعادة السلسلة منفردة بمراقبة زمن كل طلب/worker ومدة90s؛ حفظ trace قبل إغلاق fixture؛ حسم انتظار أم فشل.','عالٍ لإعادة التوقف؛ منخفض للسبب','Testing Gap','تزامنت محاولتا السلسلة مع أعمال تدقيق أخرى؛ ضغط الموارد أو مهلة الاختبار أو حالة تراكمية مرشحة فقط.')
issue('AUDIT-014','ادعاء AAA الشامل لا تثبته الأرقام أو نطاق الفحص السابق','Documentation / Accessibility','P2','F40/F45','قارن5.8:1 و6.4:1 و6.6:1 مع حجم/وزن النص وSC1.4.6؛ راجع fixtures الاختبارات.','التقرير يصنف صفوفًا AAA دون تمييز حجم النص؛ فحوصاته لا تغطي جميع الوظائف وAAA لا يثبت بالتباين وحده.','ادعاء محدود بالمعيار والعناصر والحالات المقاسة؛ لا شهادة عامة.','خلط AA معAAA وتعميم فحص اصطناعي على كل المنتج؛ AAA للنص العادي7:1 وللكبير4.5:1.','tests/browser_horizon.cjs; tests/browser_accessibility.cjs; التقرير الخارجي','previous-report.md; prior-test-scope.md; browser-results.json','جدول لكل عنصر وحجمه ووزنه والخلفية المركبة والحالات؛ فصل automated/manual وAA/AAA.','عالٍ','Confirmed Bug')
issue('AUDIT-015','تكافؤ النسخة الحية ونسخة الاختبار غير مثبت','Reliability','P2','كل الميزات','قارن وقت تشغيل الخدمة وmtime والحالة غير الملتزمة والبصمات.','الخدمة بدأت2026-10-20؛ بعض الملفات عُدلت بعدها؛ لا build manifest يثبت البايثون المحمل. GET حي وحيد200.','ربط كل نتيجة ببصمة البناء المنشور ومكونات الخادم والواجهة.','عملية Python طويلة العمر مع ملفات مصدر/static متغيرة؛ غياب دليل تطابق نشر في هذه الجولة.','web_app.py; systemd ai-job-search.service','baseline.json; live-readonly.json','بيان بناء وبصمات عملية منشورة وsmoke لحساب اختبار؛ لا إعادة تشغيل الخدمة أثناء التدقيق.','عالٍ لفجوة الإثبات؛ ليس إثبات اختلاف المحتوى','Testing Gap')
issue('AUDIT-016','قبول مزود الذكاء الاصطناعي الحي غير مكتمل','AI / Functional','P1','F20/F21/F26/F37','راجع تقارير closure السابقة واختبر مسارات عدم التهيئة فقط في هذه الجولة.','السجل السابق يذكر رفض400؛ هذه الجولة لم تستدع نماذج مدفوعة ولم تثبت جودة التوليد.','رحلة توليد عربية/إنجليزية صحيحة مرتبطة بالأدلة، ضمن سقف تكلفة مصرح.','Testing gap؛ لا يجوز استنتاج عطل المزود الحالي من سجل تاريخي فقط.','ai_service.py; docs/ai-resume-studio/KNOWN_LIMITATIONS.md','ai-prior-limitations.txt; api-results.json','اختبار اصطناعي محدود مصرح لاحقًا؛ نتيجة صحيحة وحفظ واسترجاع وusage accounting؛ لا مزيد من استدعاءات في هذه الجولة.','عالٍ لغياب الاختبار؛ الحالة الحية غير معلومة','Testing Gap')
(e/'issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2))
# Performance tables are exact recorded sample summaries, never production capacity.
perf=read('performance-quiet.json');load=read('bounded-concurrency-quiet.json');doc=read('document-operations.json');ops=read('operation-latencies.json') if (e/'operation-latencies.json').exists() else []
perfrows=[]
for name in ['desktop-cold','desktop-warm','mobile-simulated']:
 rs=[r for r in perf if r['scenario']==name]
 perfrows.append([name,len(rs),round(statistics.median(r['ttfb_ms'] for r in rs)),round(statistics.median(r['fcp_ms'] for r in rs)),round(statistics.median(r['perf']['lcp'] for r in rs)),round(statistics.median(r['ready_ms'] for r in rs)),round(statistics.median(r['perf']['cls'] for r in rs),3)])
slow=[]
for n in ['desktop-cold','desktop-warm','mobile-simulated']:
 rs=[r for r in perf if r['scenario']==n];slow.append((f'ظهور مساحة الحساب {n}',statistics.median(r['ready_ms'] for r in rs),'تحميل+bootstrap؛ networkidle وختم اسم المستخدم؛3عينات','متوسط؛ ليس تفاعل مستخدم بشري'))
for r in doc:
 if r.get('format'):slow.append((f"تصدير {r['format']}",r['ms'],'worker معزول + معالجة وتحقق محتوى؛عينة واحدة هادئة','متوسط للموضع؛ لم يؤخذ CPU profile للworker'))
pg=read('png-journey.json');slow.append(('استيراد PNG حتى العرض',pg['total_ms'],'OCR محلي+إنشاء مستند+عرض؛عينة واحدة','عالٍ للزمن؛ تفصيل المعالج غير مبرفل'))
for name in dict.fromkeys(r['path'] for r in ops):slow.append((name,statistics.median(r['ms'] for r in ops if r['path']==name),'API محلي؛3عينات؛ مصدر البحث اصطناعي','عالٍ للعينة فقط'))
slow=sorted(slow,key=lambda r:r[1],reverse=True)[:10]
slowtable=table(['العملية','ms','موضع الزمن/النطاق','الثقة'],[(a,round(b),c,d) for a,b,c,d in slow])
summary=f'''# التقييم التنفيذي المستقل — 23 أكتوبر 2026

**الحالة العامة: INCOMPLETE. توجد عيوب مؤكدة تمنع اعتماد جودة المنتج اعتمادًا شاملًا.** اكتمل فحص مستقل محلي قابل للمراجعة، ولم تتحقق شروط إغلاق التدقيق الكلي. لم يعدّل كود التطبيق أو يعاد تشغيل/نشر الخدمة.

| الجانب | التقييم المستقل |
|---|---|
| الوظائف | حفظ وتتبع وتصدير أساسي يعمل ضمن العينات؛ التحليل المهني500 وتحويل الملف يسقط محتوى مهمًا |
| الأداء | التخزين المؤقت مفيد؛ CLS مرتفع، وكلفة مراقبة متزامنة مثبتة؛ سرعة المصادر وAI الحية غير مقاسة |
| تجربة المستخدم | رحلات ناجحة على Chromium والهاتف المحاكى؛ تكرار الإرسال ورسائل أخطاء عامة وبيانات راتب غير موثقة |
| التصميم والوصول | لا تجاوز أفقي في70حالة؛ مخالفاتARIA وتسميات؛ لا إثباتAAA أو امتثال شامل |
| الاستقرار | حماية409 للتتبع وعزل عينتين جيدان؛ إرسال مزدوج مثبت وفجوة PNG المتسلسلة قائمة |

اكتُشفت **{len(features)} مجموعة قدرات منتج**، و**110 أنماط مسار/116 قاعدة Flask**، و499 عنصر تحكم في3مداخل و18حوارًا في جردDOM. هذه أعداد جرد وليست اختبارات مستقلة مكتملة لكل عنصر. الحالات: **{counts['PASS_SCOPED']} PASS_SCOPED، {counts['PARTIAL']} PARTIAL، {counts['FAIL']} FAIL، {counts['NOT_TESTED']} NOT_TESTED**؛ شمل تنفيذًا جزئيًا أو كاملًا {45-counts['NOT_TESTED']} مجموعة. PASS_SCOPED نجاح النطاق المكتوب فقط، وليس اكتمال كل فروع الميزة في الإنتاج.

نجح **206اختبارات خلفية** مختارة. لم تُعد حزمة1,132 كاملة، ولم نكرر ادعاء نجاحها. رحلات الاستعادة المصححة الأربع نجحت؛ النجاح يشمل بقاء البيانات بعد إعادة التحميل وفحص النتيجة. اختبار الاستوديو السابق توقف مرتين بعد خطوات ناجحة؛ لا يصح وصفه بأنه25/25 في هذه الجولة.

أهم النتائج: AUDIT-001 التحليل المهني؛002 فقد محتوى السيرة؛003 CLS؛004 إرسال مزدوج؛005 وظائف منتهية؛006 حالات التتبع؛007 كلفة التسجيل؛008 و009 الوصول؛010 تفسير الأخطاء. الرواتب والفرز العام وفراغ اختبارAI لها سجلات منفصلة. لا يوجد P0 مثبت.

## أبطأ عشر عمليات مقاسة ضمن العينة

{slowtable}

هذه ليست أبطأ عشر عمليات في الإنتاج. لا أزمنة حقيقية لمصادر الوظائف أو توليدAI؛ قياسات التصدير الهادئة تختلف كثيرًا عن قياسات التزامن الأولى المحفوظة للمقارنة. راجع04للـTTFB/FCP/LCP والحدود.

## النواقص المانعة للإغلاق

قبولAI الحي وجودته، Keycloak الفعلي وتجديد/انتهاء الجلسة، إدارة الحسابات والإعدادات الحقيقية، المصادر الحية وصحة روابط الإعلان، كل فروع رفع ومكتبةCV، الرحلات اللاحقة لتوقف الاستوديو، حسم PNG المتسلسل، الأجهزة الفعلية وFirefox/WebKit، قارئ شاشة بشري، حمل إنتاجي ممثل، ومطابقة البناء المنشور. لم تُنفذ أي مكالمةAI مدفوعة؛ لم يضغط على الإنتاج.

التقرير **جاهز لتخطيط إصلاح العيوب المثبتة** في09و12. لا يصلح كشهادة قبول منتج أو إعلان إنجاز جميع المراحل. فهرس الأدلة11يسمح بتكرار الفحص دون بدء التحقيق من الصفر.
'''
write('01_EXECUTIVE_SUMMARY.md',summary)
write('02_FEATURE_INVENTORY_AND_COVERAGE.md',f'''# جرد الميزات والتغطية

الحالة INCOMPLETE. وحدة العد مجموعة قدرة وظيفية وليست زرًا. PASS_SCOPED=نجاح الشروط المذكورة فقط؛ PARTIAL=نطاق منفذ مع فروع أو صحة مخرجات غير مكتملة؛ FAIL=خلل مثبت في السيناريو؛ NOT_TESTED=لا رحلة تنفيذ مستقلة ولو وُجدت اختبارات وحدات.

{table(['ID','الميزة','الحالة','ما أُثبت وما لم يُثبت','المكونات','الأدلة داخلevidence'],[(f'F{i:02}',*f) for i,f in enumerate(features,1)])}

## خريطة النظام وتدفق البيانات

Chromium → واجهة Flask الأساسية (HTML_TEMPLATE) وطبقات Horizon/Afaq/Orbit؛ الاستوديو المنظم في /resume-studio والبصري في /resume-studio/visual. الطلبات تمر عبر login_required ثم مساحة المستخدم المنفصلة ثم JSON/CSV/SQLite. تستدعي مصادر البحث محولات Python/CLI/Bun؛ تمر النتائج عبر التطبيع والمطابقة ثم الأرشيف والسوق. المراقبة تسجل request/response بالتزامن. الذكاء الاصطناعي مشترك عبرAIService مع سياسة ميزانية ومخرجات اختيارية. معالجة المستندات تستخدم subprocesses محدودة55s ومواضع بيانات خاصة بكل مستخدم، والتصدير يتضمن فحص المحتوى. التنسيق المحفوظ يدار بإصدارات فيStudioStore/ResumeStore.

الأدوار المكتشفة: مستخدم، admin، owner. هوية الاختبار تستبدل Keycloak؛ اختبارات403/401 تثبت بوابة التفويض بعد تحديد الهوية ولا تثبت المصادقة الفعلية أو منع سرقة جلسة. بعض وظائف الإدارة تعتمد Keycloak خارجيًا ولم تستدع.

route-map.json يحوي116قاعدة/110أنماط بمناهجها ودوالها، وdom-inventory.json يحوي499عنصر تحكم و18حوارًا عبر3مداخل. لم تُمنح هذه العناصر حالة PASS بالجرد. الموارد والسكريبتات محفوظة فيجردDOM؛ الوظائف التي لا تغطيها الصفوف صراحةً تقع ضمن NOT_TESTED، لا نجاح مفترض.
''')
write('03_FUNCTIONAL_TEST_RESULTS.md',f'''# نتائج الوظائف والرحلات

## ظروف التنفيذ

بيانات example.test اصطناعية؛ قواعد مؤقتة؛ هوية اختبار؛AI_ENABLED=false ومفاتيح المزود فارغة. run_searches وrun_detail يستبدلان حدود المصدر الخارجي فقط؛ endpoint البحث والتطبيع والمطابقة والحفظ والواجهة حقيقية. لا يعد البحث نجاحًا لمصدر حي.

الملف browser-results.json يحفظ المحاولة الأولية، بما فيها أخطاء محددات الاختبار ومهل الانتظار. browser-recovery-initial.json يحفظ تصحيحًا أوليًا؛ browser-recovery.json هو إعادة التحقق المصححة. لا تُحوّل أخطاء #trackerBody أو #roleDropdownTrigger غير الصحيحين إلى عيوب منتج. لا تستخدم مدة المحاولة الخاطئة لقياس إنجاز المستخدم.

{table(['الرحلة المصححة','الحالة','المدةms','الإثبات'],[(j['name'],j['status'],j['ms'],str(j.get('details',''))[:350]) for j in read('browser-recovery.json')['journeys']])}

المدد تشمل انتظارnetworkidle وإعادة تحميل وأدوات التحقق، وليست قياس رضا أو إنجاز بشري. لا يعطي الاختبار المصحح عداد نقرات موثوقًا؛ الحقلsteps في المحاولة الأولى تقديري ولا يعتمد KPI. لا نعلنTask Completion Rate لجميع المنتج؛ 4/4 للرحلات المصححة المحددة فقط، ونجاح منفصل لحفظ الملف والراتب.

## اختبارات API والنتيجة

api-results.json: إضافة محفوظة مرتين تنتج هوية واحدة؛ مستخدمbob لا يرى بياناتalice؛ الإزالة تستمر. التتبع يحتفظ بالفاصلة والسطر العربي، ويقبل تغييرالحالة ثم يرفض التعديل بالمراجعة القديمة409؛ طلبbob فارغ. حالةunrecognised تكشف خلل الإحصاء. الإداري لغير المخول403؛ مسارات بيانات غير مصادق401. الطلبان /api/studio/documents في المحاولة الأولى404 لأن المسار غير موجود أصلًا، ولا يحسبان كاختبار مصادقة أوCSRF؛ تصحيح الدفاع فيdiagnostic-checks.json يستخدم /api/studio/builder/drafts ويرجع403 عبر أصل خارجي.

المصدر يكرر العنصرcurrent؛ يعود3عناصر من4في البحث العام و2في الرياض. المنتهي2020يبقى ظاهرًا. APIالتحليل المهني500 له traceback مستقل. تحويل الملف ثبت عبر GETالملف وPOSTالوثيقة وGETbuilder؛ ثلاث حقول مهمة محفوظة لا تنتقل للناتج.

## الاستوديو والتصدير

نجحت خطوات التحرير العربي والتنسيق والعنوان والتصميم/تحريك/حجم/أعمدة وفاصل ومقترحات حتمية وundo/redo والقوالب والتاريخ والتصدير بخمس صيغ. نجح استيرادPDF بطبقة اختيار وDOCX في المحاولتين؛ توقفت السلسلة عندPNG. لا نجاح مفترض للخطوات التالية (صورة مضمّنة، اختيارPDFعربي، livepagination في نهاية السكربت).

png-journey.json: PNGمنفردة201 ووجودMorgan في العناصر القابلة للتحرير، وإعادة تحميل عنوان المستند؛ لم يثبت هذا وحده مطابقة بصرية دقيقة لكل صورة. Word فُتح فيWriter وعُدّل وأُعيد حفظه وفتحه وتصييره. فُحصت صورPDF/Writer بصريًا: صفحة واحدة، الاسم وPython والمهارات والعلامة التحريرية واضحة؛ يتغير الهامش/المسافات بين الصيغ. missing experience سبق أن فقدت عندتحويل الملف وليست فشل ترميزDOCX. MicrosoftWord نفسه غير مختبر.

206اختبارات مختارة نجحت؛ القائمة والأمر فيREADMEوالسجل unit-tests.log. هذا لا يعادل نجاحالحزمةالأصلية كاملة أو كل رحلات المنتج.
''')
write('04_PERFORMANCE_REPORT.md',f'''# تقرير الأداء

الحالة PARTIAL. Chromium headless على مضيف الخدمة؛ اختبار loopback منفصل عن منفذ5000، لا جهاز هاتف فعلي ولا قياس مستخدمين ميداني. الأداء الحي اقتصر GETواحد للصفحة الرئيسية:200 ونحو189ms TTFB و418582byte. لا حمل إنتاجي.

## قياسات التصفح النهائية

{table(['الحالة','n','TTFBms وسيط','FCPms وسيط','LCPمرصودms وسيط','جاهزية اسم الحسابms وسيط','CLSمرصود وسيط'],perfrows)}

هاتف محاكى390×844، CPU×4، latency100ms، تنزيل200000B/s ورفع100000B/s؛ سطح المكتب1440×1000.3عينات لكل حالة. cold يمسحHTTPcache؛ warm تمهيد ثم إعادة تنقل دون مسح. موارد warm المنقولة نحو3–4KB مقابل387KB للبارد، لذا ثبت أثرcache. HTTPSخارجي محجوب عبرCDP، ولا نداءمزود. قياسnetworkidle ينتظر500ms سكونًا، ولا يعني اكتمالعمل كل ميزة. LCPالمذكور آخر مدخل مرصود قبل التفاعل؛ CLSمجموعshifts المرصودة بلا مدخل حديث، وليس حاسبةsession-window ميدانية معتمدة، لكن هناك shiftمنفرد يتجاوز0.23.

المحاولةperformance-routing-cache-disabled.json استخدمت Playwrightrouting الذي يعطلHTTPcache؛ وُثقت ولم تُستخدم لإثباتcache. browser-results.json وdocument-operations-concurrent.json قياسات أولية تحت أعمال تدقيق أخرى، لا baselineنهائي. التباين بينها وبين القياس الهادئ دليل على ضرورة ضبط الموارد، وليس regressionمثبتًا.

## العمليات

{slowtable}

document-operations.json يحدد format والبايتات ونتيجةفحص النص. كل صيغة عينةهادئةواحدة؛ لاp95موثوق. operation-latencies.json يقيس3طلبات للمسارات البسيطة؛ البحث اصطناعيالمصدر، فلا يقيسسرعةالبوابات. png-journey.json يقيس أول ردAPI وإتمام العرض بصورةمنفردة.

## التزامن المحدود

40قراءةtracker صغيرة،4عملاء، بيئةWerkzeug threadedمؤقتة، بعد التسخين، بلا اختباراتمتصفح/وحدات مقصودةبالتوازي. p50={load['p50_ms']:.1f}ms؛p95={load['p95_ms']:.1f}ms؛p99={load['p99_ms']:.1f}ms؛{load['rps']:.2f}طلب/s؛أخطاء={load['errors']}/40. p99هوأقصىعينةتقريبًا؛n=40لايقدرذيلالإنتاج. الجولةالأولىالمتزامنةمعالتدقيقp95≈1098msمحفوظةبعزل واضح. لايجوزتحويلهذهالنتيجةلسعةتشغيلية.

## أسباب البطء وحدود التشخيص

cProfile:1.203s لعشرقراءات،0.960sفيevents،0.750sفيscrub(متداخلة). التنقيحيمرعلىمتغيراتالبيئةلكلstring،والتسجيلوالـSQLiteمتزامنان. هذهعنقزجاجةمثبتةمحليًا؛لا تعطّل التنقيح أومراقبةالأخطاء لمعالجتها. LongTasks وScriptDuration وLayoutDuration وTaskDuration ومواردالشبكةمرفقةلكلعينة. ارتفاعCLSيرتبطبهندسةhero/content-search؛لا عزلسيبي نهائيلملفواحد.

INPميداني،hydrationcostمستقل،traceكاملالـDevTools،CPUprofileلكلworker،queryplansلتدفقاتضخمة،queuewaitوsaturationوCPU/RSSخلالحملممثل: **INCOMPLETE**. interactionEventsعيناتEventTimingوليستINPميدانيًا. التطبيقليسSSR/Reactبحيثيصحافتراضhydrationتقليدي؛هناكتهيئةDOMوسكربتاتمتأخرةينبغيقياسهابالـtrace. لا نستخرج أسبابًامؤكدةمنغيابالقياس.
''')
write('05_USER_EXPERIENCE_AUDIT.md',f'''# مراجعة تجربة المستخدم

مراجعة خبير واختبارات مؤتمتة، بلا مشاركين بشريين؛ لا درجاترضا أو نجاحبشري. الرحلاتالمصححةالأربعفي03لهاوقتأتمتةيشملالانتظاروالإعادة،لاوقتتفاعلواقعي. لميسجلعدادنقراتمدققلجميعالرحلات؛ **INCOMPLETE** لهذاالمطلب.

الأكثرأثرًا: إسقاطخبرةالمستخدمالمكتوبةعندإنشاءسيرة؛التحليلالمهنيالمعطل؛تحركالمحتوىبعدالظهور؛إرسالنفسالطلبمرتين؛عرضإعلانمنتهٍ؛إخفاءسببالخطأوراءنصعام. هذهعيوب/احتكاكاتمحددةوليستانطباعًاعامجماليًا.

نجحبقاءالملفبعدالحفظوالإعادة،ونجحfeedbackلفشل503معاحتفاظالحقولبالنص. الحفظالمزدوجللوظيفةلايضاعفالمحفوظة. التتبعيوضحالتعارضبعد409عبرcodeخاص،لكنطبقةالرسالةالعامةتقللتفسيرأخطاءأخرى. الواجهةلهاصفحاتمتعددةبتنسيقAfaq/OrbitإلىجانبHorizon؛تقييمالتقريرالسابقوحدهلايصفكلالطبقاتالحالية.

### الهاتف

رحلة390×844إضافةطلبوإعادةتحميلنجحت؛الصفالمحفوظوالنصالعربيظاهرانفيmobile-tracker-row.png. لاoverflowأفقيبالجذرلـ70حالة(7أقسام×5عروض×لغتين). ذلكلايثبتراحةلوحةالمفاتيحالحقيقيةأوكلفروعالمحررعلىالهاتف. لمتنفذتحريرسيرةكامل/استيراد/تصديرعلىجهازفعلي؛فروعالاستوديواللاحقةلتوقفالسلسلةغيرمكتملة.

### احتكاك يحتاج قرار منتج

- الحسابالجديديحملlocation=Remote / Worldwideافتراضيًا،والفلترالجغرافيقديطبقهاوالاختيارالمرئيخالٍ. البحثالأوليالمختبريعادصفرًا؛تحديدRiyadhصراحةًأعاد2. هذاليسدليلًاانعداموظائف،ويحتاجعرضالفلاترالفعالةحتىلوأُخذتمنالملف.
- البحثالعاميعادترتيبهبالملاءمةحتىبعدالترتيبالزمني؛يحتاجتسمية/تحكممتسقينقبلحكمالخطأالعقدي.
- بطاقةالراتبتعرضمؤشرًاوعينةدونمصدرقابلللمراجعة. لايصحتقديمهكراتبنقديأوصحةماليةمثبتة.
- PNGالمتسلسلتنتظرأكثرمن30sبزرمعطل؛هلتكملبعد55sأمتحفظنتيجةغيرمعروضةلميحسم. نحتاجتقدمًازمنيًاوحالةخطأ/إعادةمحاولةمفهومةبناءًعلىtrace.

### اتجاهات تحسّن إنجاز المهمة

حفظالمحتوىقبلتغييرتمثيله؛إظهارالتحذيرعلىأيقسملايُحوّل؛منعتكرارالإرسال؛إرساءمساحةheroقبلالرسم؛تفسيرأخطاءالتحققوالتعارض؛عرضمصدرالمؤشر؛عرضملخصالفلاترالفعالة. هذهاتجاهاتإصلاحوليسإعادةتصميممنفذة. تقاسبعدالإصلاحبنفسرحلةحفظ/إعادةعرضومحتوىمتوقع،ومعهامراجعةبشريةعندالتوفر.
''')
write('06_DESIGN_AND_ACCESSIBILITY.md','''# التصميم وإمكانية الوصول

**لا شهادة امتثال AA/AAA.** شغّل axe على الواجهة الحقيقية معCSSمحلي في7أقسام×Light/Dark=14حالة بالعربية. المخالفات16rule-occurrences: قاعدةARIAالمشتركةفي14حالة،وقاعدةlabelفيحالتَيprofile تشمل6حقول. هذايعني مشكلتينجذريتينمنالنتائجالآلية، لا16أو26عيبًامستقلاً.

aria-required-children: #mainTabs يبقىrole=tablist؛orbit-pages.js:syncيزيلrole=tab منالأبناء. label:profName/profTitle/profEmail/profPhone/profExp/profSummary بلااسمبرمجيمرتبط. فحصالحوارالمحموليثبتfocusأوليوinertوEscapeفيالعينةفقط؛لايثبتكلالحواراتأوقارئشاشة.

لميرصدaxeمخالفاتcolor-contrast فيالحالاتالمفحوصة، لكنهترك4عناصرincompleteفيقسمsearchلكلوضع؛لايعادلذلك0مخالفاتعلىكلالنصوصوالقوائموالحالات. القيمcomputedمنالمتصفروتفصيلanyللعقدالمخالفةمرفقةفيbrowser-results.json. نحتاجقياسكلعنصرغيرمحسوموحالاتhover/focus/disabledوالحواروبطاقاتمعبأةكلها. لمتعدنسبكلصفبالتقريرالسابقحسابًايدويًامستقلاً؛**INCOMPLETE**.

معيار[W3C1.4.3AA](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) يطلب4.5:1للنصالعاديو3:1للكبير. [1.4.6AAA](https://www.w3.org/WAI/WCAG22/Understanding/contrast-enhanced.html) يطلب7:1للعاديو4.5:1للكبير. لذلك5.8/6.4/6.6ليستAAAلنصعادي؛التصنيفيتطلبحجمًاووزنًاوخلفيةمركبة،ولا يثبتالتباينبقيةمعاييرAAA.

الجردالحالييشملطبقاتHorizon/Afaq/Orbitوالاستوديوالبصري؛لايمكنإسنادكلالحالاتإلىتعديلHorizonواحد. لاoverflowفي70حالة(320/390/768/1440/1920×لغتين×7أقسام). لميفحص1024فيهذهالجولةولاالإدارةالمصادقعليها؛لمتعدكلحالةالمظهرلكلtheme×language×width. أرفقتلقطاتLight/DarkوالهاتفوالـPDF/Wordوفُحصتالعينةالمصدرةبصريًا؛هذهليستمراجعةكلصفحةلكلأبعادها.

ادعاءاتالتقريرالسابق:حزمةHorizonتستبدلsearchوadminفيالمتصفح؛حزمةaccessibilityتستبدلAPIsكلهاوتستخرجHTMLبلاالسياقالتشغيليالكامل. فحصحقيقيChromiumلايلغيكونالبياناتاصطناعية. لايثبتذلكعملإدارةالمستخدمينأوجلبالبوابات. التقريرالحاليلايثبتregressionتاريخيًالأنهلايملكبناءمضبوطًاقديماًللمقارنة.
''')
write('07_AI_FEATURES_EVALUATION.md','''# تقييم ميزات الذكاء الاصطناعي

الحالة **INCOMPLETE** للقبول الحي وجودة اللغة. لم تُنفذ مكالماتAIمدفوعة، ولمتُستخدمبياناتمستخدمحقيقية. testsيحجبمفاتيحالمزودوالإشعارات؛fixtureيعطلالمزودويمنعالخروجلشبكاتخارجيةمنPython.

المتاحالمثبت: endpointالمطابقةيعيددرجةمحليةمعconfidenceومعلوماتتفسيربدونمزود؛لايقاسصدقهابتطابقHTTP200. توجدبياناتfixtureبـPython/SQLمقابلJava ومواعيدخبرة؛لكنلامراجعبشريولاgoldensetمستقلواسع،لذلكلاادعاءمعايرةدقةالمطابقة. searchrefineوCVreviewوcoverletterتعيدحالةعدمتهيئةبدلوهمتوليدحي؛بعضها200معok=false،لذلكلاتحسبنجاحعملية.

أوامرالمساعدالبصريالمحلية(أكثررسمية،قبول/رفض)نجحتفيجزءالسلسلة؛هذايثبتأوامرحتميةمحددةفقط،لاسلامةفهمأسئلةعربيةحرةأوإعادةكتابةمزودحقيقية. 206وحداتتتضمنعقودمزوّدومحاكاةوجمعأدلة،ولايمكنتحويلهاإلىنتيجةجودةLLMحي.

التحليلالمهني500بسببNameErrorمحليقبلالنداء؛لايجوزتحميلالمزودسببه. تحويلالملفيسقطنصوصالخبرة/التعليم/المشاريعقبلأيمعالجةAI؛تقويةpromptلاتعالجخطأتمثيلالبيانات.

ملفai-prior-limitations.txtنسخةمنKNOWN_LIMITATIONSالسابق؛يوثقرفض400لمحاولتينسابقَتينوسقفًامستنفدًاآنذاك. لمتعادهذهالنداءاتولانثبتأنالحالةالحاليةنفسها. الموديلاتالمذكورةبالإعداداتلمتتحققكتالوجيًا؛التدقيقهنايفحصسلوكالمنتجالمتاحولايوصيباختيارموديل.

اختبارالقبولاللاحق:سيراصطناعيةعربية/إنجليزيةوثلاثوظائفمحددة؛درجاتبأدلةقابلةللتتبع؛معلوماتناقصةوهلوسةمتعمدةبـfixtures؛حقائقمحميةقبل/بعدالصياغة؛حفظونقاشوقبولصريحمسبقلمقترحAI؛استرجاعبعدreload؛فشلمزودومهلةواستهلاكbudget. التنفيذالحيوفقطيحتاجتفويضًاوسقفًاماليًامحددًالمرحلةلاحقة،وليساستنتاجًاوصرفًافيالتدقيقالحالي.
''')
write('08_RELIABILITY_AND_EDGE_CASES.md','''# الاستقرار والحالات الاستثنائية

| الحالة | النتيجة | الدليل |
|---|---|---|
| محفوظة مكررة | هوية واحدة؛إزالةتستمر | api-results/browser-recovery |
| تتبع بتعديل stale |409والصفلايستبدل | api-results/unit-tests |
| مستخدم آخر | محفوظاتوتتبعفارغان | api-results |
| بدونهوية |401فيالمساراتالمختبرة | api-results |
| إدارةمنمستخدمعادي |403 | api-results |
| أصلخارجيعلىstudio |403فيbuilderdrafts | diagnostic-checks |
| أصلخارجيعلىprofile/tracker |يقبلالطلبتحتfixtureهويةاصطناعية | api-results/diagnostic-checks؛ليسإثباتCSRFمعجلسةحقيقية |
| حفظprofileيرجع503 |feedbackمرئيوالنصيبقىمحليًا | browser-recovery |
| ضغطإضافةمرتين |فشل؛صفان | double-submit |
| حالةتتبعغيرمعروفة |فشل؛تصنيفrejected | api-results |
| PNGمنفردة |201وعناصرقابلةللتحرير | png-journey |
| PNGبعدسلسلةطويلة |توقفمرتينبعد30s؛غيرمحسوم | studio-rerun |
| ملفمنظم/معالجةورد |نجاحالعينةالمصدرة؛لاWordفعلي | word-edit-verification |

اختباراتالوحداتالمختارةتغطيCSVفاسدًالايمحى،كتابةذرية،تعارضمراجعاتوملفاتمنفصلة،وحدودالمستنداتومنعحقائقغيرمعروفة. النتيجة206OKمعأدلتها؛لايعنيذلكتنفيذكلحالةبمتصفح.

**غيرمكتمل:** فصلإنترنتفعليأثناءعملياتAI،انتهاء/تجديدجلسةKeycloak،إعادةتحميلمنتصفكلرفعوتوليد،تعطيلقاعدةبياناتوالاستعادة،بياناتضخمةوحملحقيقي،تعديلنفسprofileمنجلستين،تداخلتبويباتوسيرنشطة،كلأنواعالملفاتالفاسدةبواجهةالمكتبة،فشلOCRخارجيحي. لايفسرغيابالاختباركنجاح.

ملاحظاتأمان:المصادقةالحقيقيةاستبدلتفقطفيfixture؛لايُنشرهذاالخادمالذييسمحX-Audit-User. الاستماعلـ127.0.0.1وقواعدهالمؤقتةمقصودللتدقيق. اختلافدفاعOriginبينعائلاتAPIيحتاجتحققجلسةواقعيةوSameSite/CORSوترويساتقبلتصنيفثغرةاستغلال؛لمندّعوجودتسريببسببه. حساباتإدارةحقيقيةلمتُنشأولمتُحذف.
''')
# Full per-issue structure required for planning.
register=['# سجل المشكلات والأسباب الجذرية','كل سجل يفرق بين عرض مثبت وسبب مرجح. تكرارحالةيعنيهذهالبيئةفقط؛لا معدلانتشارإنتاجي.']
for x in issues:
 register.append(f'''## {x['id']} — {x['title']}

- التصنيف: {x['classification']}؛النوع:{x['type']}؛الأولوية:**{x['priority']}**؛الثقة:{x['confidence']}.
- الميزة/السيناريو: {x['feature']}.
- خطوات إعادة الإنتاج: {x['steps']}
- المتوقع: {x['expected']}
- الفعلي/القياس: {x['actual']}
- التكرار: قابلللتكراربمدخلاتالدليلالمرفق؛راجعالعيناتوالتوقفاتالمذكورة؛لاإحصاءإنتاجي.
- التأثيرعلىالمستخدم: {x['title']}؛يتأثرإكمالالهدفوثقةالمستخدمبالمخرجاتضمنالميزةالمذكورة.
- السببالمثبت/حدوده: {x['root_cause']}
- فرضياتغيرمثبتة: {x['unproven']}
- الملفاتوالدوال: `{x['files']}`.
- الأدلة: {x['evidence']} (داخلevidence/إلاإذاحددغيرذلك).
- اتجاهالإصلاح(غيرمنفذ): {x['expected']}
- قبولالإصلاح: {x['acceptance']}
''')
write('09_ROOT_CAUSE_REGISTER.md','\n\n'.join(register))
write('10_PRIORITIZED_FINDINGS.md',f'''# النتائج حسب الأولوية

{table(['ID','الأولوية','التصنيف','الأثر','الثقة'],[(x['id'],x['priority'],x['classification'],x['title'],x['confidence']) for x in sorted(issues,key=lambda x:x['priority'])])}

P1للتحليلالمعطل،فقدالمحتوى،ثباتالتخطيط؛وملفقبولAIالحيهوعائققبولغيرمختبروليسعطلاًحيًامثبتًا. P2لعيوببقيةالنطاقواحتكاكهوفجواته. لاP0مثبت،ولاادعاءأمانإنتاجي.

أعلىعشرةأموروظيفية/UXذاتأثرأوقرارضروري:001،002،004،005،006،010،011،012،008،009. فرقالتصنيفأساسي:الرواتبفرصةتحسينموثوقية/مصدروليسإثباتأرقامخاطئة؛الفرزاحتكاكيحتاجعقدمنتج؛ARIAوالتسمياتعيوبوصولمؤكدة. الأداء003و007وفجوات013و015و016لهاجدولهاالخاصولاتُخفىخلفهذهالقائمة.

ابدأبـ001و002؛عالج004و006معاختباراتناتجصحيحوعدمكتابةمكررة؛احسمسياسة005و012؛قللكلفة007دونإزالةالتنقيح؛ثبت003بالـtrace؛صحح008و009؛حسن010وprovenance011. أغلق013بالرصدقبلوصفةإصلاح. افتحقبولAIوالمصادقةوالمصادرالحيةفيمرحلةتحققلاحقةذاتحدودمحددة.
''')
write('12_IMPLEMENTATION_PLANNING_HANDOFF.md','''# تسليم مرحلة التخطيط والإصلاح

## قرار التسليم

**جاهز لتخطيط عيوب مثبتة؛ غير جاهز لشهادة قبول شامل.** لمينفذأيتعديلتشغيليأوإصلاحكود. لا تبدأبإعادةتصميمعامة؛الأولويةلصحةالمحتوىوالرحلاتوالاستجابة. راجع09للمدخلاتوالأسبابوالقبول،وfeature-coverage.jsonللفروعغيرالمختبرة.

## مجموعات العمل المقترحة

1. صحةالمخرجات:001تعريفوحقنمصدرملخصالتتبعبدوناستدعاءاسمغيرمعرف؛002حفظالنصغيرالمهيكلأوعرضمراجعةتحويلبشفافية. لايختلقالمحولخبراتمهيكلةولايتخلصمنحقائقمستخدم.
2. اتساقالكتابة:004واجهةin-flightمعidempotencyمحددلإنشاءالتتبع؛006قاموسحالاتوتعاملlegacyمعروف. أبقحمايةIf-Matchالحالية.
3. جودةالبحث:005سياسةdeadlineوالتوقيت؛012قرارمنتجحولالفرز؛عرضالفلاترالفعالةللمستخدمالجديد. اختبارمصادرواقعيةمعسجلبياناتصلاحيةوروابط.
4. الأداء:007تجميع/تخزينقائمةتنقيحالأسراربحدودآمنةوتقليلالتكرارمعاختبارعدمالتسريب؛003traceلترتيبالـCSS/DOMوالخطوطوحجزالمساحة. لا تعطلالمراقبةولاالتنقيحلتحسينرقم.
5. الوصولوالتعافي:008اختيارتنقلدلاليكاملأوتبويباتكاملة؛009تسميةكلالحقول؛010عرضرسالةتحققآمنةبجانبالـcode؛011بياناتمصدرالمؤشرونطاقه.
6. فجواتالتحقق:013سلسلةاستيرادبطلبات/workertracesومهلة90sفيبيئةهادئة؛015ربطالبناءببصماتقبلالمقارنة؛016قبولمزودباستخدامبياناتاصطناعيةضمنميزانيةمصرحبهالاحقًا.

## شروط التسليم إلى التنفيذ

لكلمجموعةمالكواختبارقبولمن09ونطاقملفات،ومقياسبقاءالمحتوىبعدreloadوالتصديرحيثينطبق. لا يكفيوجودملفDOCXأوHTTP200. انقلأدلةقبل/بعدإلىمجلدإصلاحمستقلولاتستبدلالأدلةالأصلية. قارنالأداءفيظروفموحدة،معتمييزالدافئوالباردوالمحاكاةعنالأجهزةالحقيقية.

## مصفوفة الإغلاق المتبقية

- الحساباتالحقيقية:اختبارKeycloakوتجديد/انتهاءجلسةوصلاحياتمديروownerودورةCRUDلمستخدممصطنع.
- البحث:البواباتالتسعالحيةوصفحةثانيةومرشحاتوترتيبوصلاحيةإعلانورابطتقديمفعلي.
- AI:جودةتوليدعربي/إنجليزي،تفسيرمستند،تدقيقحقائقومهلوبقاياالحفظ؛بحدتكلفةواضحلاحقًا.
- المكتبةوالاستوديو:CVمتعددةوتغييرالنشط؛الفروعبعدPNG؛صورمضمنةواختيارPDFعربيوبقاءالمحتوىبينالقوالبوالطباعةوالعودةلتحريرالصيغالمصدرة؛حسمWordفيMicrosoftWordإنكانشرطقبول.
- UXوالوصول:عدادخطواتفعليومراجعةبشريةورضاوقارئشاشةوأجهزةحقيقيةومصفوفةكاملةللوضعواللغةوالعرضوالحوارات.
- الأداءوالاعتمادية:tracesكاملةوتشخيصقاعدةبياناتوداتاواقعيةوqueuewaitوRSS/CPUوp95/p99ذاتبينةكافيةفيstagingمعزول؛لاأحمالكبيرةعلىالإنتاج.

## إعادة الفحص

READMEيوضحالبيئةوالأوامروحدودها. Pythonالاختبارالملائمالحالي.runtime/resume-venv/bin/python؛Chromium/usr/local/bin/chromium؛Playwrightفي/tmp/ai-job-ui-browser/node_modules؛axeفي/tmp/ai-job-a11y/node_modules. المساراتالخارجيةللمكتباتقدلاتوجدفيجهازمختلف؛لمتُضفكاعتمادإنتاج. سجلالـgitالأولييوجدbaseline.json؛المستودعكانغيرنظيفقبلالتدقيق،ولا يجوزإسنادتعديلاتهالسابقةلهذهالجولة.
''')
# Sources are retained to make the comparison independent of brain paths.
previous=Path('/home/ubuntu/.gemini/antigravity/brain/1143bde5-7501-46b5-8080-ff95e22931e5/contrast_system_rollout.md')
(e/'previous-report.md').write_text(previous.read_text())
(e/'ai-prior-limitations.txt').write_text((root/'docs/ai-resume-studio/KNOWN_LIMITATIONS.md').read_text())
(e/'prior-test-scope.md').write_text('''# مراجعة نطاق الفحص السابق

tests/browser_horizon.cjs: fixture mobile_ui_server؛route.fulfill لـ/api/search و/api/admin/users؛فتح7تبويباتبـswitchTab؛ادعاءالحفظلهAPIحقيقيفيfixture،بينمانتائجالمصدرمصطنعة؛يكتبصورًاقديمةفلمتُشغلالنسخةالأصليةخلالهذاالتدقيق.

tests/browser_accessibility.cjs: استخراجHTML_TEMPLATEبـAST؛خادمNode؛route.fulfillلكل/api؛BROWSER_REAL_STYLESاختياري؛فحوصfocusومفاتيحومظهرمفيدةولاليستمصادقة/بحث/إدارةحية. طبقةOrbitتغيرالأدواربعدهاعلىالواجهةالحقيقية.

tests/browser_visual_resume_studio.cjs: خادمFlaskمعزولوهويّةمستبدلةوAIمعطل؛نتيجتهالجديدةتوقفعندPNGبعدخطواتناجحة،ولايصحإعادةنتيجة25/25التاريخيةلهذهالجولة.
''')
write('README.md','''# تدقيق مستقل لجودة المنتج

التاريخ23أكتوبر2026، UTC+3للعرض؛بصماتالتنفيذتحفظUTCصراحة. **INCOMPLETE** للتدقيقالشامل؛ابدأ01ثم09و12. الأدلةاصطناعيةمحليةوليسفيهاملفاتمستخدمحقيقيةأومفاتيح. التغييراتمستنداتوأدواتتدقيقفقط؛لاpatchللتطبيقولاrestartأونشر.

## إعادة التنفيذ المعزول

منجذرالمستودع:

```bash
.runtime/resume-venv/bin/python docs/comprehensive-product-audit/scripts/audit_server.py
```

انسخعنوانloopbackالمطبوع؛مررهبدلBASEللأوامرالتاليةبترتيبمتسلسل،وأوقفالخادمبعدالانتهاء. لا تشغلهعلى0.0.0.0؛هويتهصناعية.

```bash
.runtime/resume-venv/bin/python docs/comprehensive-product-audit/scripts/api_audit.py BASE
node docs/comprehensive-product-audit/scripts/browser_audit.cjs BASE
node docs/comprehensive-product-audit/scripts/browser_recovery.cjs BASE
node docs/comprehensive-product-audit/scripts/performance_audit.cjs BASE
.runtime/resume-venv/bin/python docs/comprehensive-product-audit/scripts/profile_mapping_audit.py BASE
.runtime/resume-venv/bin/python docs/comprehensive-product-audit/scripts/document_audit.py BASE
node docs/comprehensive-product-audit/scripts/png_journey.cjs BASE
node docs/comprehensive-product-audit/scripts/resilience_audit.cjs BASE
.runtime/resume-venv/bin/python docs/comprehensive-product-audit/scripts/quiet_load.py BASE
/usr/bin/python3 docs/comprehensive-product-audit/scripts/word_audit.py
```

بعضالسكربتاتيستبدلملفاتنتيجته؛انسخevidenceإلىمجلدجديدقبلإعادةالفحص. browser_audit.cjsيحفظالمحاولةالأصليةبأخطائهاالمعروفة؛browser_recovery.cjsهوتصحيحرُحلالبحثوالتتبع. studio_browser_diagnostic.cjsنسخةتشخيصيةمنالاختبارالموجود،تبنيملفاتاصطناعيةبالمجلدوتستخدممنفذ5137وخادمًاخاصًا؛لايحتاجBASE. png_journeyيعتمدعلىsynthetic.pngالناتجالمحفوظ. pathsلـPlaywright/axeوالخطوطمنالبيئةالحاليةوليستحزمةتثبيتportable.

الاختباراتالخلفيةالمختارة:

```bash
.runtime/resume-venv/bin/python -m unittest tests.test_web_tracker tests.test_tracker_store tests.test_web_ai_workflows tests.test_web_cv_market_endpoints tests.test_web_intelligence tests.test_search_source_integration tests.test_salary_lookup tests.test_studio_builder tests.test_studio_editor tests.test_studio_documents tests.test_studio_processing tests.test_studio_closure
```

النتيجة206OKفيunit-tests.log. tests/__init__.pyيعزلcredentials/telemetry/notificationsوقواعدالبيانات. لا تشغلscriptsالتيتحتويLIVE_AI=trueأوdiagnosticsتشغيليةخارجالنطاق. الاختباراتالمحفوظةوالمتصفحتحتاجاعتمادياتالبيئةالمذكورةفي12. لايوجدرابطgitcommitجديدلأنالمستودعكانمليئًابتعديلاتسابقة.
''')
write('11_EVIDENCE_INDEX.md','''# فهرس الأدلة

كلالأدلةداخلevidence/؛المدخلاتاصطناعية. manifest.jsonيوثقSHA256والحجم. scripts/يحفظأدواتالتكرار،وbaseline.jsonحالةgitوبصماتالملفاتوالخدمةقبلالاختبارات.

| الدليل | ما يثبته وحدوده |
|---|---|
| route-map.json / dom-inventory.json | المسارات/المناهج/الدوالو499تحكمًاو18حوارًا؛جردلااختباراتقبول |
| api-results.json | محتوىالردودوالحالاتوالتوقيت؛مصادرخارجيةاصطناعية |
| browser-results.json | المحاولةالأولىوالقياساتالتمهيديةو14axeو70layout؛يتضمنتعثرأداة |
| browser-recovery-initial.json / browser-recovery.json | حفظالمحاولةغيرالمكتملةثم4رحلاتمصححةمكتملة؛فشل503مصطنع |
| profile-mapping.json | نصوصمحفوظةتتحولإلىأقسامفارغة؛إثباتنتيجةوليسstatusفقط |
| career-traceback.txt | NameErrorمحليوخطه |
| double-submit.json/png | نداءانصفانلنقرمزدوجبشبكةمتأخرةمصطنعة |
| diagnostics.log / diagnostic-checks.json | معالجةمباشرةPNGودفاعOriginفيالمسارالصحيح |
| tracker-profile.txt / .pstats | cProfileعشرقراءات؛أزمنةمتداخلة |
| performance-quiet.json/log |9عيناتنهائيةوCDP/LongTasks/shift-sources/resources؛cacheفعلي |
| performance-routing-cache-disabled.json | محاولةسابقةلاتثبتcache؛ليستأرقامالجدولالنهائي |
| bounded-concurrency.json / -quiet.json | جولةمتزامنةمعالتدقيقمقابل40قراءةهادئة4عملاء؛لاسعةإنتاجية |
| document-operations-concurrent.json / document-operations.json | أزمنةأوليةومنفردةهادئة؛formatمضاففيالنهائية |
| operation-latencies.json |3عيناتلمساراتبسيطة؛بحثمصطنعالمصدر |
| studio-browser.log / studio-rerun.log | السلسلةتوقفتعندPNG؛لاتحويحكمpassedنهائي |
| studio/failure.png / failure-body.txt | الاستيرادالمتسلسلعند30sبزرمعطل؛لاتحسمسببالانتظار |
| studio/browser-export.* | ملفاتحقيقيةمنالمتصفحفيخطواتنجحتقبلالتوقف |
| png-journey.json/png | رحلةPNGمنفردة201،نصMorganوعناصرقابلةللتحرير،4.4s |
| audit-export.* |5صيغأنتجتمنAPIحقيقيبنسخةمستندمحددة |
| word-edit-verification.json / audit-export-edited.docx / writer-rendered.pdf | فتحوتعديلوحفظوفتحWriterفعلي،MicrosoftWordغيرمختبر |
| audit-export-view.png / writer-rendered-view.png | عينتانمرئيتانفُحصتا؛قدتختلفهندسةWordعنPDF |
| unit-tests.log |206اختباراتOK؛ليست1,132الجميع |
| previous-report.md / prior-test-scope.md | نسخةتقريرالإيجنتالآخرومراجعةحدودفحوصه |
| ai-prior-limitations.txt | سجلتاريخيليسرأيفحصالـAIالحالي |
| live-readonly.json |GETحيواحدوبصمةHTML؛لاتثبتنسخةPythonالمحملة |

ملفاتfailure-*.pngتضمأخطاعمحدداتالاختبارالأولي؛لاتفسروحدهاكعيوبمنتج. سجلاتword-audit.logقدتحتويفشلإقلاعUNOالأول؛النجاحالمثبتمنword-audit-final.log/word-edit-verification.jsonبعداستخدامsoffice.bin. أدلةالنتائجالأوليةلمتُمحَلاستبدالفشلبنجاحغيرموثق.
''')
manifest={str(p.relative_to(out)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in out.rglob('*') if p.is_file() and p.name!='manifest.json' and 'writer-profile' not in p.parts}
(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print(json.dumps({'features':len(features),'counts':counts,'issues':len(issues),'reports':len(list(out.glob('[0-9][0-9]_*.md'))),'evidence_entries':len(manifest)},ensure_ascii=False))

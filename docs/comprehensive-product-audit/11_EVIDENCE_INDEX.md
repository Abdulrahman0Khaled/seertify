# فهرس الأدلة

الأدلة داخل evidence، والسكربتات داخل scripts. يتضمن manifest.json الحجم وSHA256 للملفات. البيانات اصطناعية؛ لا توجد ملفات مستخدمين حقيقية أو مفاتيح ضمن الأدلة.

| الدليل | دلالته وحدوده |
|---|---|
| baseline.json | حالة git وبصمات الملفات ووقت تشغيل الخدمة قبل الاختبارات |
| route-map.json وdom-inventory.json | جرد المسارات والأفعال وعناصر التحكم والحوارات؛ ليس اختبار قبول |
| api-results.json | محتوى ردود API وحالاتها وتوقيتها، بمصادر خارجية اصطناعية |
| browser-results.json | المحاولة الأولى و14 فحص axe و70 حالة تخطيط؛ يتضمن تعثر أداة |
| browser-recovery-initial.json | محاولة تصحيح أولية محفوظة |
| browser-recovery.json | أربع رحلات مصححة مكتملة، ومنها فشل 503 المصطنع |
| profile-mapping.json | النصوص المحفوظة مقابل أقسام السيرة الفارغة |
| career-traceback.txt | NameError وموضعه في المصدر |
| double-submit.json وpng | طلبان وصفان لنقر مزدوج مع تأخير مصطنع |
| diagnostic-checks.json | رفض Origin في مسار studio فعلي؛ وقبول حالات تتبع غير معروفة |
| png-import.json | نجاح المعالج المباشر للصورة الاصطناعية |
| tracker-profile.txt وpstats | cProfile لعشر قراءات؛ الأزمنة متداخلة |
| performance-quiet.json وlog | تسع عينات نهائية وموارد وCDP وLong Tasks ومصادر التحرك |
| performance-routing-cache-disabled.json | محاولة لا تصلح لإثبات HTTP cache |
| bounded-concurrency.json و-quiet.json | جولتان منفصلتان؛ لا تثبتان سعة الإنتاج |
| document-operations-concurrent.json وdocument-operations.json | توقيت التصدير أثناء أعمال أخرى ثم منفردًا؛ الصيغة في النهائية |
| operation-latencies.json | ثلاث عينات لكل مسار بسيط؛ البحث اصطناعي المصدر |
| studio-browser.log وstudio-rerun.log | خطوات ناجحة ثم توقف PNG؛ لا توجد نتيجة passed كاملة |
| studio/failure.png وfailure-body.txt | حوار الاستيراد بعد 30 ثانية؛ لا يحددان سبب الانتظار |
| studio/browser-export.* | ملفات فعلية صدرت من المتصفح قبل توقف الرحلة |
| png-journey.json وpng | رحلة مستقلة ناجحة واسترجاع عنوان المستند |
| audit-export.* | خمس صيغ من API حقيقي؛ يتحقق JSON من النسخة والصيغة |
| word-edit-verification.json وaudit-export-edited.docx وwriter-rendered.pdf | فتح وتعديل وحفظ وإعادة فتح في Writer؛ لا Microsoft Word |
| audit-export-view.png وwriter-rendered-view.png | صور ملفات فحصت بصريًا |
| unit-tests.log | 206 اختبارات OK؛ ليست الحزمة السابقة كاملة |
| previous-report.md وprior-test-scope.md | تقرير الإيجنت الآخر وحدود اختباره |
| ai-prior-limitations.txt | حالة تاريخية لم يعاد اختبارها حيًا |
| live-readonly.json | GET حي واحد؛ لا يثبت نسخة Python المحملة |
| issues.json | سجلات المشكلات القابلة للمعالجة آليًا |

تضم failure-*.png أخطاء محددات الاختبار الأولى؛ لا تعد وحدها دليل عيب منتج. يحفظ word-audit.log إخفاق إقلاع UNO الأول، بينما يثبت word-edit-verification.json النجاح بعد تشغيل soffice.bin مباشرة. احتفظ التقرير بنتائج المحاولات ولم يستبدل فشلًا بعبارة نجاح بلا تفسير.

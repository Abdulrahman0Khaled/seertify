# نتائج اختبارات الانحدار

## ناجح

- `python3 -m unittest discover -s tests -p 'test_*.py'` — **1,180 اختبارًا، ناجح؛ 3 متخطاة؛ 109.9 ثانية**. ظهرت تحذيرات `ResourceWarning` لملفات JSONL وتحذير `fork()` داخل عملية متعددة الخيوط؛ لم تفشل الاختبارات.
- `python3 -m unittest tests.test_audit_remediation_regressions tests.test_resume_model_store tests.test_observability tests.test_web_ai_workflows` — **65 اختبارًا ناجحًا**.
- `python3 -m unittest tests.test_gemini_interactions_contract` — **15 اختبارًا ناجحًا**، دون الاتصال بمزود.
- `NODE_PATH=/tmp/ai-job-ui-browser/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/local/bin/chromium BROWSER_REAL_STYLES=1 node tests/browser_accessibility.cjs` — ناجح في العربية والإنجليزية عند 320/390/768/1024/1360/1920px مع CSS الفعلي؛ يشمل روابط التنقل القابلة للوصول، الحوارات، inert، أسماء الحقول ومنع إغلاق تسجيل الدخول.
- `RESUME_BROWSER_PYTHON="$PWD/.runtime/resume-venv/bin/python" node tests/browser_visual_resume_studio.cjs` — رحلة الاستوديو الطويلة نجحت مرة كاملة في تشغيل سابق ضمن هذه الجولة، باستخدام fixtures مؤقتة.

## تعثرات يجب أن تبقى ظاهرة

- `tests/browser_orbit_pages.cjs`: فشل تشغيل أول عند الرجوع من صفحة profile بسبب استعادة اختيار البوابة (عاد `all` بدل `bayt`). تشغيل ثان اجتاز حفظ الفلاتر والتنقل المباشر والصلاحيات والمقاسات حتى 1440px، ثم توقف عند انتظار `.document-element` بعد إنشاء مستند في محرر السيرة. لم تُحذف النتيجتان من سجل الجولة؛ رحلة التنقل الأساسية اجتازت التشغيل الثاني، لكن اختبار المحرر الطرفي متذبذب وغير محسوم.
- قبل توحيد اختبار الوصول، كان الاختبار يتوقع `tablist` وأسهم ARIA، بينما منتج Orbit يحول العناصر إلى روابط ضمن `navigation`. حدث الاختلاف في توقع الاختبار لا في العنصر النهائي؛ حُدث الاختبار ليتحقق من الروابط. اختبار الوصول المعدل ناجح.
- `pytest` غير مثبت في بيئة العمل؛ استُخدم `unittest`، بما فيه discovery الكامل.

لم تُنفذ اختبارات AI الحية أو تغييرات الإنتاج، ولم تُستخدم مفاتيح أو بيانات شخصية. وثّق عدم اكتمال هذه الفروع في [الفجوات المتبقية](REMAINING_GAPS.md).

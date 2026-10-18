/* Contextual explanations shared by static and dynamically rendered workspace controls. */
(() => {
  'use strict';
  const entries = [];
  const add = (key, selectors, ar, en) => entries.push({key, selectors, text: [ar, en]});
  add('search', '#tab-search', 'ابحث في مصادر الوظائف. اختر المسميات والمواقع أو استخدم «اكتشف وظائف لي» اعتماداً على ملفك.', 'Search job sources. Choose roles and locations, or discover jobs using your profile.');
  add('evaluator', '#tab-evaluator', 'قارن متطلبات إعلان واحد بسيرتك المختارة؛ تظهر نقاط القوة والفجوات وما يحتاج التحقق.', 'Compare one posting with your selected CV, including strengths, gaps and requirements to check.');
  add('bookmarks', '#tab-bookmarks', 'وظائف احتفظت بها للرجوع إليها. حفظ الوظيفة لا يعني التقديم عليها.', 'Jobs kept for later. Saving a job does not submit an application.');
  add('tracker', '#tab-tracker', 'سجّل طلباتك وحدّث حالتها من مسودة إلى تقديم أو مقابلة أو عرض. السجل لا يرسل طلبات للشركات.', 'Record applications and update their progress. This tracker does not submit applications to employers.');
  add('salary', '#tab-salary', 'قارن مؤشرات الرواتب المرجعية للشركات؛ المؤشر ليس راتباً أو عرضاً وظيفياً مضموناً.', 'Compare reference company salary indices. An index is not a salary amount or guaranteed offer.');
  add('career', '#tab-career', 'افهم جاهزيتك للدور المستهدف، ووثّق خبرتك، ونظّم تطوير المهارات في خطة قابلة للمتابعة.', 'Understand readiness for your target role, document experience and follow a development plan.');
  add('profile', '#tab-profile', 'أضف سيرك واختر السيرة المستخدمة في البحث والتحليل. احفظ أي تعديل تجريه على الملف.', 'Manage your CVs and choose the one used for search and analysis. Save changes to your profile.');
  add('admin', '#tab-admin', 'إدارة الحسابات وإعدادات النموذج المتاحة للمسؤول فقط.', 'Account management and model settings available to administrators.');
  add('portal', '#searchPortal', 'المصدر الذي تُجمع منه النتائج. اختيار جميع المصادر يوسّع التغطية وقد يستغرق وقتاً أطول.', 'Choose the source of search results. All sources provide wider coverage and may take longer.');
  add('roles', '#rolesDropdownTrigger,#roleSearchInput,#rolesHelp', 'اختر حتى أربعة مسميات. يمكنك كتابة مسمى جديد أو عدة مسميات تفصلها فاصلة، ثم إضافتها بزر الإضافة أو Enter.', 'Choose up to four roles. Type custom roles separated by commas, then add them with the Add button or Enter.');
  add('roleChoice', '.role-checkbox', 'حدّد المسمى لإضافته فوراً. أزل التحديد لحذفه؛ يمكنك اختيار حتى أربعة مسميات.', 'Check to add this role immediately; uncheck to remove it. Choose up to four roles.');
  add('addRole', '#addCustomRoleBtn', 'أضف النص المكتوب إلى مسميات البحث. لا يبدأ البحث حتى تضغط زر البحث.', 'Add the typed text to selected roles. Searching starts when you select a search action.');
  add('clearRoles', '#clearRolesBtn', 'امسح مسميات البحث المختارة فقط. تبقى بقية المرشحات كما هي.', 'Clear selected search roles while keeping your other filters.');
  add('locations', '#locationDropdownTrigger,#locationSearchInput', 'اختر حتى أربعة مواقع، أو اكتب موقعاً وأضفه. يمكنك الجمع بين مدينة وخيار العمل عن بُعد.', 'Choose up to four locations, or type and add one. You can combine a city with Remote.');
  add('locationChoice', '.location-checkbox,[onclick^="quickToggleLocation("]', 'أضف الموقع أو أزله مباشرة من نطاق البحث. لا يتغير موقع ملفك الشخصي.', 'Add or remove this search location immediately, without changing your profile location.');
  add('customLocation', '#addCustomLocationBtn', 'أضف اسم المدينة أو الدولة الذي كتبته إلى المواقع المختارة.', 'Add the city or country you typed to the selected locations.');
  add('clearLocations', '#clearLocationsBtn', 'امسح مواقع البحث المختارة فقط، دون تغيير المسميات.', 'Clear selected search locations without changing roles.');
  add('selectionDone', '#rolesDoneBtn,[onclick="closeLocationDropdown(true)"]', 'أغلق القائمة؛ اختياراتك أُضيفت فور تحديدها. يمكنك أيضاً الضغط خارج القائمة أو Escape.', 'Close the picker. Selections apply immediately; clicking outside or pressing Escape also closes it.');
  add('advanced', '#advancedSearch > summary', 'خيارات إضافية لنمط العمل والجهة والمستوى والحد الأدنى للتوافق وعدد النتائج. يمكنك البحث دون فتحها.', 'Optional work mode, employer, seniority, match threshold and result count filters. You can search without opening them.');
  add('remote', '#searchRemote', 'حدّد الحضور في المكتب أو العمل الهجين أو عن بُعد. قد لا تعلن بعض المصادر نمط العمل بوضوح.', 'Filter for office, hybrid or remote work. Some sources do not clearly specify work arrangements.');
  add('company', '#searchCompany', 'اسم جهة محددة لتضييق البحث. اتركه فارغاً للبحث لدى جميع الجهات. Enter يبدأ البحث.', 'Limit your search to a particular employer, or leave blank for all employers. Enter starts the search.');
  add('seniority', '#searchSeniority', 'المستوى المطلوب في الوظيفة، وليس عدد سنوات خبرتك وحده. اتركه دون تحديد لتوسيع النتائج.', 'Filter by job seniority, which is broader than years alone. Leave unset to widen your search.');
  add('minScore', '#searchMinScore', 'يخفي النتائج التي يقل توافقها الأولي عن الحد المحدد. التوافق تقدير من المعلومات المتاحة وليس احتمال قبول.', 'Hide results below this preliminary match threshold. Matching is based on available information, not acceptance probability.');
  add('limit', '#searchLimit', 'عدد النتائج المطلوب جمعها؛ قد يعرض المصدر نتائج أقل بحسب توافر الإعلانات.', 'Requested result count. Sources may return fewer matching postings.');
  add('cvContext', '.cv-context-select,#cvFilename', 'السيرة المختارة تُستخدم في البحث والتقييم والمسودات. تبديلها لا يحذف بقية السير، لكنه يغيّر سياق التحليل.', 'This CV is used for search, assessment and drafts. Switching keeps your other CVs and changes the analysis context.');
  add('general', '#searchGeneralBtn,[name="searchModeOption"][value="general"]', 'اجمع وظائف وفق المسميات والمرشحات دون ترتيب شخصي يعتمد على سيرتك.', 'Find jobs using your roles and filters without personalized CV-based ranking.');
  add('tailored', '#searchTailoredBtn,[name="searchModeOption"][value="tailored"]', 'ابحث ورتّب النتائج بحسب توافق أولي مع السيرة المختارة أو الملف المحفوظ. لا يرسل طلبات توظيف.', 'Search and rank results by preliminary match to your selected CV or saved profile. No applications are submitted.');
  add('matchLocation', '#matchLocationPref', 'عند التخصيص، استفد من تفضيلات موقع العمل المحفوظة في ملفك مع المرشحات المختارة.', 'Use your saved location preferences alongside selected filters when personalizing results.');
  add('cvFilters', '[onclick="quickApplyCVParams()"],[onclick="applyCVSearchKeywords()"]', 'املأ معايير البحث من السيرة المختارة. راجع المواقع والمسميات قبل بدء البحث.', 'Fill search criteria from the selected CV. Review roles and locations before searching.');
  add('quickSearch', '[onclick^="setQuery("]', 'ابدأ بحثاً فورياً بهذا المسمى والموقع المكتوب على الزر. سيستبدل المسميات والمواقع الحالية.', 'Immediately search for the role and location shown on this button, replacing current role and location selections.');
  add('discover', '#discoverForMeBtn', 'ابدأ البحث مباشرة اعتماداً على ملفك وتفضيلاتك، دون الحاجة إلى كتابة مسمى.', 'Start searching using your profile and preferences without typing a role.');
  add('intent', '#searchIntent', 'اشرح نوع العمل الذي تريده؛ يساعد ذلك في اقتراح مسميات أدق. لا تضف معلومات لا تريد مشاركتها مع مزود التحليل.', 'Describe the work you want to improve role suggestions. Avoid details you do not want to share with the AI provider.');
  add('refine', '#refineSearchBtn', 'اطلب اقتراح مسميات من النموذج بناءً على ملفك وما كتبته. راجع الاقتراحات قبل استخدامها؛ قد يُحتسب طلب ذكاء اصطناعي.', 'Ask the model for better role titles based on your profile and intent. Review before using them; this may consume an AI request.');
  add('applyRefined', '#useRefinedRolesBtn', 'استخدم المسميات المقترحة وابدأ البحث مباشرة. تبقى المواقع وبقية المرشحات كما اخترتها.', 'Use the suggested roles and search immediately, keeping locations and other filters.');
  add('marketPanel', '#marketInsightsPanel > summary', 'حلّل المهارات والشهادات المذكورة في الإعلانات المحفوظة. النتائج تصف عينة المنصة لا سوق العمل بأكمله.', 'Analyze skills and certifications in stored postings. Results describe the platform sample, not the whole job market.');
  add('marketRoles', '#marketPositions', 'المسميات التي تريد قياس متطلباتها في العينة. حتى أربعة، مفصولة بفواصل أو أسطر.', 'Roles whose requirements you want to analyze. Up to four, separated by commas or new lines.');
  add('marketLocations', '#marketLocations', 'حدّد مواقع العينة المراد تحليلها؛ اتركها فارغة إذا لم ترد تقييد العينة بموقع.', 'Limit the posting sample by location, or leave blank to analyze all matching locations.');
  add('marketPeriod', '#marketDays', 'الفترة التي رصدت خلالها المنصة الإعلانات؛ لا تعني أن جميع الإعلانات ما زالت مفتوحة.', 'How recently the platform observed postings. This does not guarantee that all postings are still open.');
  add('marketCopy', '[onclick="useSearchMarketFilters()"]', 'انسخ مسميات ومواقع البحث الحالية ثم احسب تحليل العينة مباشرة، دون طلب نموذج لغوي.', 'Copy current search roles and locations, then calculate the sample analysis immediately without an AI request.');
  add('marketLocal', '#marketRefreshBtn', 'احسب الطلب والفجوات من الإعلانات المحفوظة محلياً. إن كانت العينة فارغة، ابحث عن وظائف أولاً.', 'Calculate demand and gaps from stored postings locally. Search for jobs first if the sample is empty.');
  add('marketAI', '#marketAIInsightsBtn', 'اطلب من النموذج خطة تطوير مستندة إلى العينة الحالية. هذا طلب ذكي وقد يستهلك من الميزانية.', 'Ask the model for a development plan based on the current sample. This may consume AI budget.');
  add('bookmarkFilter', '#bookmarkSearch', 'صفِّ الوظائف المحفوظة فور الكتابة؛ لا ينفذ بحثاً جديداً في المصادر.', 'Filter saved jobs as you type, without making a new portal search.');
  add('fit', '.h-fit,#evalScoreNumber,#careerReadinessScore', 'التوافق أو الجاهزية تقدير من المعلومات المسجلة والمتطلبات المتاحة. لا يمثل احتمال القبول ولا يغني عن مراجعة الإعلان.', 'Match or readiness is an estimate based on recorded information and available requirements, not acceptance probability. Review the posting.');
  add('fitReasons', '.h-score-details > summary', 'اعرض سبب الدرجة ونقاط القوة والفجوات. التحليل الذكي والمطابقة الأولية قد يستخدمان معلومات وأساليب مختلفة.', 'Show strengths, gaps and the basis of this score. AI evaluation and initial matching may use different information and methods.');
  add('cloud', '.h-cloud', 'كلمات بارزة من وصف الإعلان، وليست تقييماً لك. اضغط لإيقاف الحركة أو تشغيلها.', 'Prominent words from the posting, not a candidate assessment. Click to pause or resume the animation.');
  add('jobDetail', '[onclick^="viewJobDetail("]', 'افتح وصف الوظيفة داخل المنصة. قد يُجلب الوصف الكامل عند الحاجة؛ فتح التفاصيل وحده لا يطلب تقييماً ذكياً.', 'Open the posting inside the platform. Full details may be fetched if needed; opening alone does not request AI evaluation.');
  add('evaluateDirect', '[onclick^="evaluateFromCard("],[onclick^="evaluateSelectedJob("],[onclick="evaluateFromModal()"]', 'ابدأ تقييم هذه الوظيفة مباشرة بالسيرة المختارة. يُجلب الوصف عند الحاجة؛ التحليل الذكي قد يُحتسب من الميزانية إذا كان مفعّلاً.', 'Evaluate this job immediately using your selected CV, fetching details if needed. Enabled AI analysis may consume budget.');
  add('tailorJob', '[onclick^="tailorFromSearch("],[onclick^="tailorCVForComparison("]', 'انتقل إلى إنشاء مسودة سيرة لهذه الوظيفة؛ راجع السيرة المستهدفة ثم اضغط إنشاء المسودة لإرسال طلب التحليل.', 'Prepare a CV draft for this job. Review the selected CV, then choose Generate draft to request AI assistance.');
  add('bookmarkAction', '[onclick^="toggleBookmark("],[onclick^="toggleBookmarkFromList("],#modalBookmarkBtn', 'احتفظ بالوظيفة للرجوع إليها أو أزلها من المحفوظات. لا يسجل ذلك تقديم طلب.', 'Save or unsave this job for later. This does not record an application.');
  add('trackAction', '[onclick^="trackFromSearch("],[onclick="saveCurrentToTracker()"]', 'أضف مسودة إلى سجل المتابعة. غيّر حالتها إلى «تم التقديم» بعد إرسال الطلب فعلياً إلى الجهة.', 'Add a draft to your tracker. Mark it Applied after actually submitting to the employer.');
  add('applyJob', '.h-apply', 'افتح الإعلان لدى المصدر في تبويب جديد لإكمال التقديم هناك. المنصة لا ترسل الطلب بالنيابة عنك.', 'Open the original posting in a new tab to apply there. The platform does not submit on your behalf.');
  add('dismiss', '[onclick^="dismissJob("]', 'أخفِ هذه الفرصة من النتائج الحالية وسجّل أنها غير مناسبة ضمن نشاطك إذا كان التخصيص مفعّلاً.', 'Dismiss this result and record your preference when activity-based personalization is enabled.');
  add('compareSelect', '[onchange^="toggleComparisonJob("]', 'أضف الوظيفة للمقارنة أو أزلها. اختر وظيفتين على الأقل، ثم اضغط مقارنة.', 'Add or remove this job from comparison. Select at least two jobs, then choose Compare.');
  add('compare', '#compareJobsBtn', 'اطلب مقارنة الوظائف المختارة مع سيرتك وأولوياتك. يلزم اختيار وظيفتين على الأقل؛ قد يستهلك طلباً ذكياً.', 'Compare selected jobs with your CV and priorities. Select at least two; this may consume an AI request.');
  add('comparePriorities', '#comparisonPriorities', 'اكتب ما يهمك في المقارنة، مثل التعلم أو نمط العمل. هذا تفضيل ولا يضيف مهارات إلى سيرتك.', 'Describe priorities such as learning or work mode. These preferences do not add skills to your CV.');
  add('clearComparison', '[onclick="clearComparison()"]', 'امسح اختيار المقارنة فقط. لا يحذف الوظائف أو سيرتك.', 'Clear comparison selections without deleting jobs or your CV.');
  add('evalTitle', '#evalJobTitle', 'مسمى الوظيفة التي تريد تقييمها. يُملأ تلقائياً عند التقييم من بطاقة وظيفة.', 'The role being evaluated; filled automatically when evaluating from a job card.');
  add('evalCompany', '#evalCompany', 'الجهة صاحبة الإعلان. الاسم وحده لا يكفي لإثبات أي معلومة عن ثقافة الشركة أو شروطها.', 'The posting employer. A company name alone does not establish its culture or requirements.');
  add('evalDescription', '#evalJobDesc', 'الصق الوصف والمتطلبات الفعلية. الوصف الكامل يعطي تقييماً أوضح من المسمى وحده. Ctrl+Enter أو ⌘+Enter يبدأ التقييم.', 'Paste actual requirements and description. Full text improves evaluation. Ctrl+Enter or ⌘+Enter starts analysis.');
  add('semantic', '#semanticAnalysis', 'عند التفعيل، اطلب قراءة سياقية من النموذج إن كان متاحاً. عند التعطيل، استخدم التقدير المحلي. الطلب الذكي قد يستهلك الميزانية.', 'Enable contextual model analysis when available, or disable for a local estimate. AI requests may consume budget.');
  add('evalRun', '#evalBtn', 'قيّم المعلومات الحالية مرة واحدة؛ تظهر النتيجة ومصدر التحليل والقيود. عدّل النص ثم أعد التقييم عند الحاجة.', 'Evaluate the current information once, showing the result, method and limitations. Edit and rerun when needed.');
  add('techScore', '#evalTechScore', 'مدى توافق المهارات التقنية أو التخصصية المسجلة مع متطلبات الإعلان. الشرطة تعني أن الدرجة غير متاحة.', 'Alignment of recorded technical or professional skills with the posting. A dash means no score is available.');
  add('experienceScore', '#evalExpScore', 'مدى صلة خبرتك بطبيعة العمل ومتطلباته؛ نقص المعلومات قد يمنع حساب الدرجة.', 'How your experience relates to the work and its requirements. Missing evidence may prevent scoring.');
  add('careerScore', '#evalCareerScore', 'مدى اتساق الوظيفة مع خبرتك وأهدافك المهنية المسجلة، وليس ضماناً لنجاح المسار.', 'How the job aligns with recorded experience and career goals, not a guarantee of success.');
  add('method', '#evaluationMethod,#cvReviewMethod,#cvDraftMethod,#marketInsightsMethod,#careerInsightsMethod', 'يوضح إن كانت النتيجة من نموذج ذكي أو حساب محلي، وأي قيود أو بديل استخدم عند تعذر التحليل.', 'Shows whether the result came from AI or local calculation, and any limitations or fallback used.');
  add('cover', '#coverLetterBtn', 'أنشئ مسودة خطاب لهذه الوظيفة بعد تقييمها. راجع الحقائق والنص قبل الإرسال؛ هذا طلب ذكاء اصطناعي عند توفره.', 'Draft a cover letter after evaluating the job. Check facts and wording before sending; this uses AI when available.');
  add('interview', '#interviewBtn', 'اقترح أسئلة وإجابات تحضيرية مرتبطة بالوظيفة وخبرتك. لا تفترض أن الأسئلة ستُطرح حرفياً.', 'Generate practice questions and answers related to this job and your experience; actual interview questions may differ.');
  add('coverText', '#coverLetterText', 'عدّل مسودة الخطاب هنا ثم انسخها. تعديل النص لا يرسل طلباً جديداً إلى النموذج.', 'Edit the cover letter here, then copy it. Editing does not make a new AI request.');
  add('copyCover', '[onclick="copyCoverLetter()"]', 'انسخ النص الحالي، بما فيه تعديلاتك، إلى الحافظة لتلصقه في طلبك.', 'Copy the current text, including your edits, to paste into your application.');
  add('trackerSearch', '#trackerSearchInput', 'صفِّ سجل الطلبات بالاسم أو الوظيفة أثناء الكتابة؛ لا يحذف أي سجل.', 'Filter tracked applications as you type without deleting records.');
  add('trackerStatus', '#trackerStatusFilter', 'اعرض الطلبات بحالة محددة فقط. هذا مرشح عرض ولا يغيّر حالة أي طلب.', 'Show applications with a selected status. Filtering does not change application status.');
  add('trackerChange', '[onchange^="updateAppStatus("]', 'يُحفظ تغيير الحالة مباشرة. مسودة: لم تقدّم بعد؛ تم التقديم: أرسلت الطلب؛ مقابلة، عرض، توظيف أو رفض حسب ما حدث فعلياً.', 'Status changes save immediately. Draft means not yet submitted; Applied means sent. Record interviews, offers, hires or rejection as they happen.');
  add('newTrack', '[onclick="openAddTrackerModal()"]', 'أضف شركة ووظيفة وحالة في سجل المتابعة، حتى لو وجدت الإعلان خارج المنصة.', 'Track an employer, role and status, including postings found outside this platform.');
  add('trackCompany', '#addTrackCompany', 'اسم الجهة التي ستتابع طلبك لديها.', 'Employer for the application you want to track.');
  add('trackRole', '#addTrackRole', 'المسمى كما ورد في الإعلان لتمييز الطلبات لدى الجهة نفسها.', 'The posting job title, to distinguish applications to the same employer.');
  add('trackState', '#addTrackStatus', 'اختر مسودة إذا لم ترسل الطلب بعد. استخدم تم التقديم فقط بعد الإرسال الفعلي.', 'Choose Draft until you actually submit, then choose Applied.');
  add('trackRating', '#addTrackFit', 'تقديرك الشخصي لملاءمة الوظيفة، وليس درجة اختبار أو نتيجة قبول.', 'Your personal fit rating, not an assessment score or hiring outcome.');
  add('trackSource', '#addTrackSource', 'رابط الإعلان الأصلي للرجوع إلى متطلباته لاحقاً.', 'Original posting URL so you can revisit its requirements.');
  add('trackNotes', '#addTrackNotes', 'دوّن موعد المقابلة أو رد الجهة أو الخطوة التالية. تساعد الملاحظات الدقيقة على فهم تقدم الطلب.', 'Record interview dates, employer feedback or next steps to track progress accurately.');
  add('trackDelete', '[onclick^="deleteTrackerApp("]', 'احذف سجل المتابعة بعد تأكيد الحذف؛ لا يسحب ذلك طلباً أرسلته إلى الشركة.', 'Delete this tracker record after confirmation. It does not withdraw an application from the employer.');
  add('salarySearch', '#salarySearchInput,[onclick="lookupSalary()"]', 'اكتب اسم شركة ثم Enter أو بحث. النتائج من البيانات المرجعية المتاحة، وقد لا تغطي كل الشركات أو الدول.', 'Enter an employer and press Enter or Search. Available reference data may not cover every employer or country.');
  add('salaryIndex', '#salaryResultBox', 'المؤشر 100 هو المتوسط المرجعي؛ 120 أعلى منه بـ20% و80 أقل بـ20%. لا يمكن تحويله وحده إلى مبلغ راتب.', '100 is the reference average; 120 is 20% above and 80 is 20% below. An index alone cannot determine a salary amount.');
  add('readinessRefresh', '[onclick="refreshCareerHub()"]', 'أعد الحساب باستخدام معلوماتك المحفوظة. احفظ تعديلات ملفك أولاً؛ التحديث لا يجمع إعلانات جديدة.', 'Recalculate using saved information. Save profile edits first; refreshing does not collect new postings.');
  add('simRole', '#simRoleInput,[onclick="runRoleSimulation()"],[data-simulate-role],[data-advisor-action="simulate_role"]', 'اكتب وظيفة ثم Enter أو محاكاة لرؤية جاهزيتك وخطواتك التالية. لا يتغير هدفك المهني المحفوظ.', 'Enter a role and press Enter or Simulate to see readiness and next steps, without changing your saved target.');
  add('reframe', '#reframeBtn', 'اعرض صياغة تربط خبرتك الحالية بالوظيفة المستهدفة. قارنها بالأصل؛ الصياغة لا تضيف خبرة جديدة.', 'See wording that connects existing experience to the target job. Compare with the original; reframing does not add experience.');
  add('roadmap', '[onclick="generateFreshRoadmap()"]', 'أنشئ خطة نشطة محدثة بناءً على فجواتك الحالية. راجع تقدم الخطة الحالية قبل استبدالها.', 'Generate an updated active roadmap from current gaps. Review existing progress before replacing it.');
  add('milestone', '[onclick^="toggleMilestoneStatus("]', 'سجّل إكمال المهمة أو أعدها لقائمة العمل. بعض المهام تحتاج توثيق إنجاز أو مشروع قبل احتساب أثرها.', 'Mark the task complete or reopen it. Some tasks require achievement or project evidence before affecting readiness.');
  add('advisor', '#advisorInput,[onclick="sendAdvisorMessage()"]', 'اسأل سؤالاً محدداً عن مسارك؛ Enter يرسله. شارة الرد توضح إن كان من النموذج أو إرشاداً محلياً.', 'Ask a focused career question; Enter sends it. The response badge distinguishes AI from local guidance.');
  add('evidence', '[onclick^="openElicitationModal("],#elicitAnswerInput', 'صف الموقف والمهمة وما فعلته والنتيجة. اذكر ما تستطيع إثباته فقط؛ لا تختلق أرقاماً لتحسين الدرجة.', 'Describe the situation, task, action and result. Use only facts you can support; never invent numbers to improve a score.');
  add('evidenceSave', '#elicitSubmitBtn', 'راجع وصف إنجازك ثم احفظه وفق النموذج. قد يحدّث ذلك الأدلة المستخدمة في تحليل سيرتك.', 'Review and save the achievement using this form. This may update evidence used to analyze your CV.');
  add('pathDraft', '[onclick="createNewPathDraft()"]', 'أنشئ مسودة سيرة مستقلة للدور المستهدف؛ راجع محتواها وإسناد الادعاءات قبل اعتمادها.', 'Create a separate draft CV for the target role. Review its content and supporting evidence before using it.');
  add('personalize', '#personalizationEnabled', 'استخدم نشاط مشاهدة الوظائف وحفظها والتقديم لتحسين التفضيلات. النشاط لا يُعدّ دليلاً على مهاراتك.', 'Use job views, saves and application activity to improve preferences. Activity is not evidence of skills.');
  add('forget', '[onclick="resetPersonalizationHistory()"]', 'امسح نشاط التخصيص المحفوظ بعد التأكيد. هذا يختلف عن حذف سيرتك أو سجلات طلباتك.', 'Clear saved personalization activity after confirmation, separately from CVs or application records.');
  add('renameCV', '#renameCVBtn,#renameCVName,#renameCVRoles', 'غيّر اسم السيرة ومسمياتها المستهدفة لتنظيم مكتبتك؛ لا يعدّل نص الملف الأصلي.', 'Rename the CV and its target roles to organize your library, without editing the original file text.');
  add('originalCV', '#downloadOriginalCVBtn', 'نزّل الملف الأصلي للسيرة المختارة كما رُفع. المسودات المعدلة لها أزرار تنزيل مستقلة.', 'Download the selected CV as originally uploaded. Edited drafts have separate download actions.');
  add('deleteCV', '[onclick="deleteUserCV()"]', 'احذف السيرة المحددة بعد التأكيد. تحقق من اختيار الملف الصحيح قبل المتابعة.', 'Delete the selected CV after confirmation. Check that you selected the intended file.');
  add('uploadName', '#cvUploadName', 'اسم يساعدك على تمييز هذه السيرة، مثل «تحليل بيانات»؛ اختياري.', 'An optional name to distinguish this CV, such as Data Analytics.');
  add('uploadRoles', '#cvUploadRoles', 'حتى أربعة مسميات تربطها بهذه السيرة، مفصولة بفواصل أو أسطر. يفيد ذلك عند التبديل بين المسارات.', 'Up to four roles associated with this CV, separated by commas or new lines, to distinguish career paths.');
  add('activateCV', '#cvActivateUpload', 'استخدم الملف الجديد فور نجاح رفعه في البحث والتحليل. أزل التحديد للاحتفاظ بالسيرة النشطة الحالية.', 'Use the new file for search and analysis after upload. Uncheck to retain the currently active CV.');
  add('cvFile', '#cvFileInput', 'اختر PDF أو DOCX أو TXT أو MD أو TEX حتى 5 ميغابايت. اختيار الملف وحده لا يرفعه؛ اضغط رفع بعد المراجعة.', 'Choose PDF, DOCX, TXT, MD or TEX up to 5 MB. Selecting a file does not upload it; review and choose Upload.');
  add('upload', '#cvUploadBtn', 'ارفع الملف المختار واستخرج معلوماته. كل رفع يضيف سيرة إلى المكتبة دون استبدال الملفات السابقة.', 'Upload the selected file and extract its information. Each upload adds a CV without replacing previous files.');
  add('searchCV', '[onclick="searchFromUploadedCV()"]', 'ابدأ بحثاً مخصصاً من مسميات السيرة المختارة مباشرة، مع الاحتفاظ بمواقع البحث ومرشحاته.', 'Immediately search using selected CV roles, keeping existing locations and search filters.');
  add('cvUseJob', '#cvUseSelectedJob', 'خصّص المراجعة أو المسودة للوظيفة المحددة في تبويب التقييم. أزل التحديد لمراجعة عامة.', 'Tailor review or drafting to the job selected in the evaluator. Uncheck for a general review.');
  add('reviewCV', '#reviewCVBtn', 'اطلب ملاحظات من النموذج على السيرة المختارة. المراجعة لا تغيّر الملف الأصلي وقد تستهلك ميزانية التحليل.', 'Request AI feedback on the selected CV. Review does not alter the original file and may consume AI budget.');
  add('generateCV', '#generateCVBtn', 'أنشئ مسودة قابلة للتحرير من حقائق السيرة المختارة، للوظيفة المحددة إن فُعّل التخصيص. راجعها قبل استخدامها.', 'Generate an editable draft from selected CV facts, tailored to the selected job when enabled. Review before use.');
  add('assessCV', '#assessCVBtn', 'افحص اكتمال المعلومات ووضوح النص محلياً دون نموذج. ليس ضمان قبول أو محاكاة كاملة لأنظمة الفرز.', 'Check information completeness and text clarity locally, without AI. This does not predict acceptance or fully simulate ATS systems.');
  add('draftSelect', '#cvDraftSelect,[onclick="loadCVDrafts()"]', 'اختر مسودة محفوظة مرتبطة بسيرتك، أو حدّث القائمة. فتحها لا ينشئ طلب نموذج جديداً.', 'Choose a saved draft for your CV, or refresh the list. Opening drafts does not request AI generation.');
  add('draftEdit', '#cvDraftEditor', 'عدّل النص مباشرة ثم احفظه. التعديل والحفظ لا يستدعيان نموذجاً جديداً، والأصل يبقى مستقلاً.', 'Edit text directly, then save. Editing and saving do not request AI; the original CV remains separate.');
  add('draftSave', '#saveCVDraftBtn', 'احفظ تعديلات المسودة الحالية للعودة إليها لاحقاً.', 'Save current draft edits so you can return to them later.');
  add('docx', '#downloadCVDocxBtn', 'نزّل المسودة بصيغة Word قابلة للتحرير. تُحفظ تعديلاتك أولاً عند الحاجة.', 'Download an editable Word document. Unsaved edits are saved first when needed.');
  add('markdown', '#downloadCVMarkdownBtn', 'نزّل نص المسودة بصيغة Markdown، المناسبة للتحرير والنقل بين الأدوات.', 'Download the draft as Markdown text for editing and moving between tools.');
  add('draftDelete', '#deleteCVDraftBtn', 'احذف المسودة وتعديلاتها بعد التأكيد؛ تبقى السيرة الأصلية محفوظة.', 'Delete this draft and its edits after confirmation; the original CV remains saved.');
  add('name', '#profName', 'اسمك كما تريد ظهوره في ملفك ووثائقك؛ احفظ الملف بعد التعديل.', 'Your name as it should appear in your profile and documents. Save after editing.');
  add('headline', '#profTitle', 'مسمى يصف تخصصك الحالي. قد يختلف عن المسميات الوظيفية التي تريد التقديم عليها.', 'A title describing your current profession, which may differ from roles you want to apply for.');
  add('targetRoles', '#profTargetRoles', 'المسميات التي تستهدفها، مفصولة بفواصل أو أسطر. يعتمد مسارك المهني على الهدف المسجل.', 'Target roles separated by commas or new lines. Career planning uses your recorded target.');
  add('desiredLocations', '#profDesiredLocations', 'المدن أو الدول أو العمل عن بُعد التي تفضّلها، مفصولة بفواصل أو أسطر.', 'Preferred cities, countries or remote work, separated by commas or new lines.');
  add('languages', '#profLanguages', 'اكتب اللغة ومستواك الحقيقي، مثل «العربية: لغة أم» و«الإنجليزية: مهني». تُستخدم لمراجعة متطلبات الوظائف.', 'List each language and your actual level, such as Arabic: native or English: professional, to check role requirements.');
  add('email', '#profEmail', 'بريد التواصل الذي تريد إدراجه في وثائق التقديم. تأكد من صحته قبل الحفظ.', 'Contact email to use in application documents. Check it before saving.');
  add('phone', '#profPhone', 'رقم التواصل مع رمز الدولة لتسهيل الاتصال بك.', 'Contact phone number including country code.');
  add('years', '#profExp', 'عدد سنوات خبرتك المهنية الفعلية؛ لا تكرّر احتساب فترات عمل متزامنة.', 'Actual years of professional experience. Avoid double-counting overlapping roles.');
  add('skills', '#profSkills', 'مهارات تمتلكها بالفعل، مفصولة بفواصل أو أسطر. ادعم أهمها بأمثلة في الخبرة أو المشاريع.', 'Skills you actually have, separated by commas or new lines. Support key skills with experience or project examples.');
  add('summary', '#profSummary', 'ملخص قصير لتخصصك وخبرتك والقيمة التي تقدمها، دون مبالغة أو مؤهلات غير مثبتة.', 'A short summary of your profession, experience and contribution, without inflated or unsupported claims.');
  add('experience', '#profExperience', 'اذكر الوظيفة والجهة والفترة وما أنجزته. استخدم نتائج تستطيع إثباتها؛ التفاصيل تساعد على الإسناد.', 'Record role, employer, dates and achievements. Use results you can support; detail improves grounding.');
  add('projects', '#profProjects', 'اذكر ما بنيته أو حللته، ودورك والأدوات والنتيجة ورابط العمل إن توفر.', 'Describe what you built or analyzed, your contribution, tools, outcome and a link when available.');
  add('achievements', '#profAchievements', 'نتائج مهنية موثقة؛ اذكر السياق والأثر، وأضف الأرقام فقط إذا كانت صحيحة.', 'Supported professional results with context and impact. Include metrics only when accurate.');
  add('certs', '#profCertifications', 'أسماء الشهادات التي حصلت عليها فعلياً، مع الجهة والتاريخ عند الإمكان؛ ميّز الدراسة الجارية عن الشهادة المكتملة.', 'Certifications actually earned, with issuer and date when possible. Distinguish ongoing study from completed credentials.');
  add('saveProfile', '#profileForm button[type="submit"]', 'احفظ تعديلات الملف لتستخدمها التحليلات التالية. الكتابة في الحقول وحدها لا تحفظها.', 'Save profile edits for subsequent analysis. Typing alone does not save changes.');
  add('careerPlan', '#careerInsightsBtn', 'اطلب خطة تطوير من النموذج اعتماداً على ملفك المحفوظ. احفظ تعديلاتك أولاً؛ قد يستهلك الطلب من ميزانية التحليل.', 'Request an AI development plan based on your saved profile. Save edits first; this may consume AI budget.');
  add('provider', '#headerAISwitcherBtn,#btnSwitchGemini,#btnSwitchOpenrouter', 'اختر مزود الذكاء الاصطناعي المتاح لحسابك. المزود يؤثر في زمن الرد والتكلفة؛ لا يغيّر سيرك أو طلباتك.', 'Choose an AI provider available to your account. It affects response time and cost, without changing CVs or applications.');
  add('aiStatus', '#aiStatusBadge', 'حالة توفر خدمة الذكاء الاصطناعي. بعض الميزات تستمر محلياً إذا كانت الخدمة غير متاحة.', 'AI service availability. Some features still work locally when AI is unavailable.');
  add('loginEmail', '#loginEmail', 'البريد المسجل لحسابك في المنصة.', 'The email registered for your platform account.');
  add('loginPassword', '#loginPassword', 'كلمة مرور حسابك. لا تضعها في حقول الوصف أو الأسئلة المهنية.', 'Your account password. Do not put it in descriptions or career questions.');
  add('login', '#loginSubmitBtn', 'سجّل الدخول للوصول إلى سيرك وطلباتك الخاصة.', 'Sign in to access your private CVs and application records.');
  add('newUser', '[onclick="openCreateUserModal()"],#newFirstName,#newLastName,#newEmail,#newPassword', 'إنشاء حساب جديد بصلاحية المسؤول. أدخل بيانات المستخدم وراجعها قبل إنشاء الحساب.', 'Create an account as an administrator. Enter and review the new user details before creating it.');
  add('logout', '[onclick="handleLogout()"]', 'أنه جلسة الدخول على هذا الجهاز. تبقى بيانات حسابك المحفوظة للزيارة القادمة.', 'End this device session. Saved account data remains available for your next visit.');
  add('language', '#langToggle', 'بدّل لغة الواجهة بين العربية والإنجليزية؛ لا يترجم ملفات سيرتك الأصلية.', 'Switch the interface between Arabic and English, without translating original CV files.');
  add('theme', '[onclick="toggleDarkMode()"]', 'بدّل بين المظهر الفاتح والداكن. يُحفظ اختيارك على هذا المتصفح.', 'Switch light and dark appearance. Your choice is saved in this browser.');

  add('removeRole', '[onclick^="removeSearchRole("]', 'أزل هذا المسمى فقط من اختيار البحث.', 'Remove only this role from your search selection.');
  add('removeLocation', '[onclick^="removeLocation("]', 'أزل هذا الموقع فقط من اختيار البحث.', 'Remove only this location from your search selection.');
  add('removeCompare', '[onclick^="removeComparisonJob("]', 'أزل الوظيفة من المقارنة؛ تبقى في نتائج البحث والمحفوظات.', 'Remove the job from comparison while keeping search results and saved jobs.');
  add('suggestedRole', '[onclick^="addSuggestedRole("],[onclick^="prepareSearchRoles("]', 'املأ البحث بهذا المسمى المقترح، ثم راجع مرشحاتك وابحث. الاقتراح لا يغيّر خبرتك أو مهاراتك المسجلة.', 'Fill search with this suggested role, then review filters and search. Suggestions do not change recorded experience or skills.');
  add('gapSearch', '[onclick^="planSearchForGap("],[onclick^="searchWithKeyword("]', 'استخدم هذا المصطلح لتجهيز بحث ذي صلة. لا يعني ذلك أنك تمتلك المهارة، ولا يضيفها إلى سيرتك.', 'Use this term to prepare a relevant search. This does not claim you have the skill or add it to your CV.');
  add('comparisonEvaluate', '[onclick^="populateEvaluator("]', 'انقل هذه الوظيفة إلى نموذج التقييم لمراجعة النص ثم بدء التحليل.', 'Open this job in the evaluator so you can review the text and request analysis.');
  add('draftDiff', '[onclick^="viewDraftDiff("]', 'اعرض الفرق بين المسودة والمصدر ونتيجة فحص الادعاءات. راجع أي تعديل غير مدعوم قبل الاعتماد.', 'Review draft changes and claim checks. Check any unsupported changes before using the draft.');
  add('deleteUser', '[onclick^="deleteKeycloakUser("]', 'حذف حساب مستخدم بصلاحية المسؤول؛ راجع الحساب المطلوب ورسالة التأكيد قبل التنفيذ.', 'Delete an account as an administrator. Check the intended account and confirmation before proceeding.');
  add('trackerStats', '#statTotal,#statDrafted,#statActive,#statInterview,#statOffer,#statHired', 'ملخص لطلباتك المسجلة حسب الحالة. عدد المسودات لا يعني أن الطلبات أُرسلت، والحالات تعتمد على تحديثاتك.', 'A summary of recorded application statuses. Drafts have not been submitted; statuses depend on your updates.');
  add('careerSource', '#careerProfileSummary', 'يوضح مصدر متطلبات الوظيفة: إعلانات محفوظة أو مرجع للتخصص. المرجع التصنيفي لا يثبت توافر شواغر حالية.', 'Shows whether requirements came from stored postings or a role reference. A taxonomy reference does not establish live vacancies.');
  add('certificateAdvice', '#careerCertRecommendationsList', 'الشهادات المقترحة تعالج متطلبات محتملة للدور. تحقّق من الشروط الرسمية لدى الجهة المانحة قبل التسجيل.', 'Suggested certifications address potential role requirements. Check official issuer eligibility before enrolling.');
  add('projectAdvice', '#careerProjectRecommendationsList', 'المشروع دليل عملي على مهارة؛ الوقت المقترح تقديري. ركّز على مخرج واضح تستطيع عرضه وشرح دورك فيه.', 'A project demonstrates skill in practice. Time estimates are indicative; focus on an output you can show and explain.');
  add('saturation', '#careerSaturationAlert', 'تنبيه لموازنة الشهادات مع التطبيق العملي المسجل. أضف مشاريعك غير المسجلة قبل استنتاج أنك تحتاج تدريباً جديداً.', 'A reminder to balance certifications with recorded practical work. Add unrecorded projects before concluding that you need more training.');
  add('outcomes', '#careerOutcomeAlert', 'أنماط من حالات الطلبات وملاحظاتها، وليست إثباتاً لسبب الرفض. راجع رد الجهة إن توفر.', 'Patterns in application statuses and notes, not proof of rejection causes. Review employer feedback when available.');
  add('advisorStatus', '#advisorStatusBadge', '«رد ذكي» من النموذج؛ «إرشاد محلي» بديل مبني على قواعد وبيانات محفوظة. كلمة «جاهز» تعني أن حقل السؤال متاح.', 'AI reply comes from the model; local guidance uses rules and saved data. Ready means you can ask a question.');
  add('fitBand', '#careerFitBand,#evalFitBandBadge', 'وصف مختصر لمستوى التوافق أو الجاهزية، وليس قراراً من جهة التوظيف.', 'A short description of fit or readiness, not an employer decision.');
  add('close', '[onclick="closeModal()"],[onclick="closeAddTrackerModal()"],[onclick="closeCreateUserModal()"],[onclick^="hideDialog("]', 'أغلق النافذة للعودة إلى الصفحة. احفظ التعديلات أولاً إذا كنت تريد الاحتفاظ بها.', 'Close this window and return to the page. Save edits first if you want to keep them.');
  add('refinePanel', 'summary[data-i18n="refineTitle"]', 'اطلب من النموذج مسميات أقرب لخبرتك وما تريد العمل فيه، ثم راجعها وابدأ البحث.', 'Ask the model for roles related to your experience and intent, then review and search.');
  add('profileEvidence', 'summary[data-i18n="profileEvidence"]', 'أضف حقائق خبرتك ومشاريعك وإنجازاتك لدعم الصياغة والتقييم. لا يلزم تكرار ما استُخرج بالفعل من السيرة.', 'Add experience, project and achievement facts for grounding. You do not need to repeat facts already extracted from your CV.');
  add('careerGuide', 'summary[data-i18n="careerGuideDetails"]', 'افتح دليل أدوات المسار المهني ومعاني نتائجها وحدودها.', 'Open the career tool guide for result definitions and limitations.');
  add('advisorQuestion', '[data-advisor-action="question"]', 'أرسل هذا السؤال إلى المستشار كمتابعة للمحادثة. قد يستخدم النموذج إذا كان متاحاً.', 'Send this follow-up question to the advisor. This may use the model when available.');
  add('advisorRoadmap', '[data-advisor-action="view_roadmap"]', 'انتقل إلى خطة التطوير الحالية دون إنشاء خطة جديدة.', 'Go to the current roadmap without generating a new one.');
  add('advisorGap', '[data-advisor-action="view_gap"]', 'انتقل إلى قائمة الفجوات لمراجعة الأولوية والأدلة المطلوبة.', 'Go to the gap list to review priorities and required evidence.');
  add('recommendationSupport', '[data-help-topic="recommendationSupport"]', 'قوة الاستناد داخل العينة فقط: عدد الإعلانات بعد إزالة التكرار والجهات والمسميات والاقتباسات. إعلان واحد لا يكفي لاعتبار التوصية طلباً متكرراً.', 'Support within this sample only: deduplicated postings, employers, titles and quotations. One posting does not establish recurring demand.');
  add('recommendationDraft', '[data-help-topic="recommendationDraft"]', 'أنشئ مسودة جديدة من خبرتك المثبتة وفق المتطلبات المتكررة. تُعاد قراءة العينة على الخادم، ولا تتحول متطلبات السوق إلى مهارات تمتلكها. هذا طلب ذكاء اصطناعي.', 'Create a new draft from confirmed experience around recurring requirements. The server recomputes sample support; market requirements never become candidate skills. This is an AI request.');
  add('recommendationEvidence', '[data-help-topic="recommendationEvidence"]', 'وثّق خبرة فعلية بهذه المهارة قبل إعادة توليد السيرة. إذا لم تمارسها بعد، ابدأ بتعلم أو مشروع ثم سجّل ما أنجزته بالفعل.', 'Document actual experience before regenerating. If you have not used this skill, learn or build a project first, then record real achievements.');
  add('acceptRecommendation', '[data-help-topic="acceptRecommendation"]', 'احفظ هذه التوصية في نافذة المقبولة لاستخدامها كأولوية عند تطوير سيرتك أو توليد نسخة جديدة. القبول لا يثبت امتلاك المهارة.', 'Save this recommendation to your collection as a future review or drafting priority. Acceptance does not confirm a skill.');
  add('rejectRecommendation', '[data-help-topic="rejectRecommendation"]', 'احفظ رفض هذه التوصية واستبعدها من أولويات توليد سيرة السوق. يمكنك التراجع من نافذة التوصيات؛ متطلبات الوظيفة الإلزامية تظل ظاهرة.', 'Save rejection and exclude this item from market CV priorities. Undo it in the collection; mandatory job requirements remain visible.');
  add('acceptedRecommendations', '[data-help-topic="acceptedRecommendations"]', 'افتح جميع التوصيات المقبولة المحفوظة في حسابك، مع السيرة والمصدر، والمرفوضة للتراجع عنها. التوليد يستخدم المقبولة للسيرة الحالية.', 'Open all accepted account recommendations with their CV and source, plus rejected items for undo. Generation uses the current CV’s accepted choices.');
  const byKey = new Map(entries.map(entry => [entry.key, entry]));
  let tooltip, descriptions, toggle, hint, current = null, showTimer, hideTimer, mode = false;
  let interaction = matchMedia('(hover: none)').matches ? 'touch' : 'keyboard';
  const arabic = () => document.documentElement.lang !== 'en';
  const text = entry => entry.text[arabic() ? 0 : 1];
  const helpTarget = node => node instanceof Element ? node.closest('[data-help-key]') : null;
  function annotate(root = document) {
    for (const entry of entries) {
      const targets = [...root.querySelectorAll(entry.selectors)];
      if (root instanceof Element && root.matches(entry.selectors)) targets.push(root);
      for (const target of targets) {
        if (target.dataset.helpKey) continue;
        target.dataset.helpKey = entry.key;
        if (target.hasAttribute('title') && !target.matches('.h-cloud')) {
          target.dataset.originalTitle = target.getAttribute('title');
          target.removeAttribute('title');
        }
        const ids = new Set((target.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
        ids.add(`workspace-help-${entry.key}`);
        target.setAttribute('aria-describedby', [...ids].join(' '));
        for (const label of target.labels || []) {
          if (!label.dataset.helpKey) label.dataset.helpKey = entry.key;
        }
        // Static indicators become keyboard reachable without changing controls or tab navigation.
        if (!target.matches('button,input,select,textarea,a,summary') && !target.querySelector('button,input,select,textarea,a,summary')) target.tabIndex = 0;
      }
    }
  }
  function place() {
    if (!current?.isConnected || current.closest('[inert]') || !current.getClientRects().length) { hide(); return; }
    const rect = current.getBoundingClientRect(), gap = 10;
    if (rect.bottom < 0 || rect.top > innerHeight || rect.right < 0 || rect.left > innerWidth) { hide(); return; }
    tooltip.style.maxWidth = `${Math.min(360, innerWidth - 24)}px`;
    const size = tooltip.getBoundingClientRect();
    const left = Math.max(12, Math.min(rect.left + (rect.width - size.width) / 2, innerWidth - size.width - 12));
    const below = rect.bottom + gap;
    const above = rect.top - size.height - gap;
    const preferAbove = current.matches('input,select,textarea');
    const top = preferAbove && above >= 12 ? above : below + size.height <= innerHeight - 12 ? below : above >= 12 ? above : Math.max(12, Math.min(below, innerHeight - size.height - 12));
    tooltip.style.left = `${left}px`; tooltip.style.top = `${top}px`;
  }
  function show(target) {
    clearTimeout(showTimer); clearTimeout(hideTimer);
    const entry = byKey.get(target?.dataset.helpKey);
    if (!entry || target.closest('[inert]')) return;
    current = target;
    (target.closest('[role="dialog"]') || document.body).append(tooltip);
    tooltip.inert = false;
    tooltip.textContent = text(entry); tooltip.dir = arabic() ? 'rtl' : 'ltr';
    tooltip.hidden = false; place();
  }
  function hide() {
    clearTimeout(showTimer); clearTimeout(hideTimer);
    if (tooltip) tooltip.hidden = true;
    current = null;
  }
  function updateLanguage() {
    for (const entry of entries) descriptions.querySelector(`#workspace-help-${entry.key}`).textContent = text(entry);
    toggle.textContent = arabic() ? (mode ? 'إنهاء الشرح' : 'شرح العناصر ؟') : (mode ? 'Exit help' : 'Explain controls ?');
    toggle.setAttribute('aria-label', arabic() ? 'وضع شرح العناصر: اضغط عنصراً لعرض شرحه دون تنفيذه' : 'Help mode: tap a control to explain it without running it');
    hint.textContent = arabic() ? (mode ? 'وضع الشرح مفعّل: اضغط أي عنصر لمعرفة وظيفته، ثم أنهِ الشرح للمتابعة.' : 'مرّر المؤشر أو انتقل بلوحة المفاتيح لقراءة الشرح. على الهاتف اضغط «شرح العناصر».') : (mode ? 'Help mode is on: tap a control to learn about it. Exit help to continue.' : 'Hover or focus a control for help. On mobile, use Explain controls.');
    if (current) show(current);
  }
  function setMode(enabled) { mode = enabled; toggle.setAttribute('aria-pressed', String(mode)); document.body.classList.toggle('workspace-help-mode', mode); hide(); updateLanguage(); }
  document.addEventListener('DOMContentLoaded', () => {
    descriptions = document.createElement('div'); descriptions.hidden = true; descriptions.dataset.workspaceHelp = '';
    for (const entry of entries) { const span = document.createElement('span'); span.id = `workspace-help-${entry.key}`; descriptions.append(span); }
    document.body.append(descriptions);
    tooltip = document.createElement('div'); tooltip.id = 'workspaceTooltip'; tooltip.className = 'workspace-tooltip'; tooltip.setAttribute('role', 'tooltip'); tooltip.hidden = true;
    document.body.append(tooltip);
    const tools = document.createElement('div'); tools.className = 'workspace-help-tools'; tools.dataset.workspaceHelp = '';
    toggle = document.createElement('button'); toggle.type = 'button'; toggle.id = 'workspaceHelpToggle'; toggle.setAttribute('aria-pressed', 'false'); toggle.onclick = () => setMode(!mode);
    hint = document.createElement('p'); hint.id = 'workspaceHelpHint'; hint.setAttribute('role', 'status');
    tools.append(toggle, hint); document.querySelector('.horizon-heading-copy').append(tools);
    annotate(); updateLanguage();
    new MutationObserver(updateLanguage).observe(document.documentElement, {attributes: true, attributeFilter: ['lang']});
    // Only inspect newly inserted application subtrees; tooltip writes cannot trigger a rescan loop.
    const pending = new Set(); let frame;
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) if (node instanceof Element && !node.closest('[data-workspace-help],.workspace-tooltip')) pending.add(node);
      if (pending.size && !frame) frame = requestAnimationFrame(() => { frame = null; for (const node of pending) if (node.isConnected) annotate(node); pending.clear(); });
      if (current && !current.isConnected) hide();
    }).observe(document.body, {childList: true, subtree: true});
    document.addEventListener('pointerover', event => {
      if (mode || event.pointerType === 'touch' || tooltip.contains(event.target)) return;
      const target = helpTarget(event.target);
      if (!target || target === current) return;
      clearTimeout(showTimer); clearTimeout(hideTimer); showTimer = setTimeout(() => show(target), 320);
    });
    document.addEventListener('pointerout', event => {
      if (mode) return;
      const target = helpTarget(event.target);
      if (!target || target.contains(event.relatedTarget) || tooltip.contains(event.relatedTarget) || helpTarget(event.relatedTarget)?.dataset.helpKey === target.dataset.helpKey) return;
      if (current?.contains(document.activeElement)) return;
      clearTimeout(showTimer); hideTimer = setTimeout(hide, 140);
    });
    tooltip.addEventListener('pointerenter', () => clearTimeout(hideTimer));
    tooltip.addEventListener('pointerleave', () => { if (!mode && !current?.contains(document.activeElement)) hideTimer = setTimeout(hide, 140); });
    document.addEventListener('focusin', event => { const target = helpTarget(event.target); if (target && interaction === 'keyboard') show(target); else hide(); });
    document.addEventListener('input', hide);
    document.addEventListener('focusout', event => { if (!tooltip.contains(event.relatedTarget)) hide(); });
    document.addEventListener('pointerdown', event => {
      interaction = event.pointerType === 'touch' ? 'touch' : 'pointer';
      if (interaction === 'touch' && !mode) hide();
      if (mode && helpTarget(event.target)) event.preventDefault();
      else if (!tooltip.contains(event.target) && !helpTarget(event.target)) hide();
    }, true);
    document.addEventListener('click', event => {
      if (!mode) return;
      const target = helpTarget(event.target) || (event.target.closest('label')?.control);
      if (!target?.dataset.helpKey) return;
      event.preventDefault(); event.stopImmediatePropagation(); show(target);
    }, true);
    document.addEventListener('keydown', event => {
      interaction = 'keyboard';
      if (event.key === 'Escape') { if (mode) setMode(false); else hide(); }
      if (mode && ['Enter', ' '].includes(event.key) && helpTarget(event.target)) { event.preventDefault(); event.stopImmediatePropagation(); show(helpTarget(event.target)); }
    }, true);
    window.addEventListener('resize', hide);
    document.addEventListener('scroll', event => {
      if (tooltip.contains(event.target)) return;
      if (current && (mode || current.contains(document.activeElement))) place();
      else hide();
    }, true);
    window.WorkspaceHelp = {refresh: annotate, close: hide};
  });
})();

# Hermes — الدليل الشامل لقدرات السيرفر وموارد Oracle Cloud المجانية

> **نسخة مرجعية للحساب والبنية الحالية** | تاريخ الجرد: 16 نوفمبر 2026 | المنطقة: جدة، السعودية (`me-jeddah-1`)  
> **الهدف:** تشغيل Hermes على مدار الساعة والاستفادة القصوى من OCI دون رسوم إضافية، مع مراقبة الاستحقاقات وإيقاف الاستخدام قبل تجاوز السقوف المحلية.

## 1. الملخص التنفيذي

تمت ترقية حساب Oracle Cloud من Free Tier إلى Pay As You Go (PAYG)، ثم ترقية سيرفر Hermes من 1 OCPU و6GB RAM إلى **4 OCPU و24GB RAM**، مع الاحتفاظ بقرص 200GB. أثبت فحص Linux بعد إعادة التشغيل نجاح الترقية وعودة نظام الحماية والمزامنة المالية. كما تم تجهيز قاعدة Oracle Autonomous AI Database مجانية، وقاعدة MySQL مجانية مع طلب إنشاء HeatWave، وتخزين Object Storage خاص، وVault مع مفتاح تشفير برمجي، ونسخة احتياطية قيد الإنشاء عند آخر تحقق منها.

أصبح Hermes يستضيف نظام **Zero-Cost Guard** الذي يقرأ تقارير OCI ويحد استخدام ثماني وظائف AI ضمن تجربة محدودة. تم التحقق فعليًا من OCR بالإنجليزية والعربية. بقية الوظائف مفعلة محليًا لكن لم يطلب صاحب الحساب إجراء اختبارات حية لها حاليًا.

| العنصر | القدرة أو الحالة |
|---|---|
| الحوسبة العامة | 4 OCPU ARM64، 24GB RAM، تشغيل 24/7 |
| قرص النظام | 200GB Balanced، مستخدم 35GiB بحسب Linux |
| قواعد البيانات | Oracle 26ai، MySQL.Free، HeatWave مفعّل وقيد الإنشاء في آخر صورة |
| التخزين السحابي | Bucket خاص من فئة Standard، مساحة مجانية معلنة منفصلة عن قرص السيرفر |
| حماية البيانات | Boot Volume Backup، Vault عادي، Software AES key |
| الذكاء الاصطناعي | 8 وظائف محلية مفعلة، OCR عربي وإنجليزي مثبت عمليًا |
| الحماية المالية | Budget + عدادات SQLite + سقوف محلية + إيقاف طارئ + تقرير دوري |
| تكلفة Hermes المتوقعة | €0.00 للحوسبة والقرص ضمن الاستحقاقات المؤكدة الحالية |
| آخر تكلفة مسجلة | 0.00 في تقرير يغطي 1 نوفمبر إلى بداية 16 نوفمبر UTC؛ لا يمثل الفاتورة النهائية بعد الترقية |

### مفتاح قراءة هذا الدليل

- **مؤكد:** ظاهر في لقطات الحساب أو نتائج أوامر Hermes أو اختبارات ناجحة.
- **استحقاق معلن:** موجود في وثائق Oracle العامة، وليس بالضرورة رصيدًا متبقيًا أو خدمة مفعلة في هذا الحساب.
- **مفعّل محليًا:** يسمح النظام المحلي بالطلب ضمن سقفه؛ لا يثبت توفر الخدمة أو نجاحها فعليًا في OCI.
- **غير محقق:** لا توجد نتيجة لاحقة تثبت اكتمال الإنشاء أو الاتصال أو مقدار الاستهلاك الحقيقي.
- الأرقام الاحترازية في Zero-Cost Guard ليست أرصدة مالية ولا قياسات فعلية صادرة من Oracle.

## 2. الحساب والاشتراك والتسعير

| الخاصية | القيمة |
|---|---|
| نوع الحساب | PAYG / Individual account؛ الترقية مؤكدة من رسالة Oracle |
| الاشتراك | Universal Credits، Active، Infrastructure |
| عملة الاشتراك | EUR (اليورو) |
| تاريخ بداية الاشتراك المعروض | 13 سبتمبر 2026 |
| تاريخ النهاية | غير محدد في صفحة Details |
| Total commitment value | €250.00 كما يظهر في صفحة الاشتراك |
| Billing schedule | لا توجد عناصر معروضة |
| تنظيم الموارد | Root Compartment الحالي فقط؛ لم ننشئ Compartment إضافيًا |
| Region | Saudi Arabia West (Jeddah)، `me-jeddah-1` |
| Home Region | لم تُعرض صفحة تعريف Tenancy التي تؤكدها صراحةً؛ توفر الموارد المجانية في جدة مؤشر داعم |
| Identity Domain | Default، Free، Active |

**مهم:** مبلغ €250 الظاهر لا يثبت وجود دين مستحق أو رصيد متبقٍ قابل للصرف. لا توجد دفعات مجدولة في الصورة، لكن تفسير المبلغ وحالة أي رصيد تجريبي قديم يتطلب الرجوع إلى تفاصيل الفوترة/الدعم. لا يُستخدم هذا المبلغ في حساب المجانية أو سقف الإنفاق.

### 2.1 شرائح Ampere A1 الفعلية المثبتة في Rate Card الخاص بالحساب

| SKU | المورد | الشريحة المجانية | السعر بعد تجاوزها |
|---|---|---:|---:|
| `B93297` | Standard A1 CPU | أول 3,000 OCPU-hours | €0.0093 لكل OCPU-hour |
| `B93298` | Standard A1 Memory | أول 18,000 GB-hours | €0.0014 لكل GB-hour |
| `B91445` | Block Volume - Free | قرص مؤهل ضمن 200GB الإجمالية | السعر الزائد ليس مثبتًا من Rate Card في الجرد |

الشرائح الأولى للمعالج والذاكرة سعرها **€0.00** حسب صور Rate Card. كما تعرض حاسبة Oracle الرسمية مع `Include free tier` وخصم 200GB تخزينًا أن تكوين 4/24/200 لمدة 744 ساعة يساوي SAR 0.00.

ظهرت سابقًا وثائق عامة تذكر 1,500 OCPU-hours و9,000 GB-hours للحسابات المجانية. لا نعتمد على هذا الحد الأدنى لتقدير حسابنا الحالي؛ لدينا Rate Card خاص بالحساب يؤكد الشريحتين الأكبر، وقائمة الأسعار العامة تذكرهما لحسابات PAYG. الأهلية المستقبلية ليست تعهدًا بتثبيت الأسعار للأبد.

### 2.2 الاستهلاك الشهري عند تشغيل Hermes الجديد بلا توقف

| طول الشهر | ساعات التشغيل | CPU المستهلك | CPU المتبقي | RAM المستهلك | RAM المتبقي |
|---|---:|---:|---:|---:|---:|
| 28 يومًا | 672 | 2,688 | 312 | 16,128 | 1,872 |
| 29 يومًا | 696 | 2,784 | 216 | 16,704 | 1,296 |
| 30 يومًا | 720 | 2,880 | 120 | 17,280 | 720 |
| 31 يومًا | 744 | 2,976 | 24 | 17,856 | 144 |

الحساب: `OCPU × ساعات التشغيل` و`GB RAM × ساعات التشغيل`. في أطول شهر يتم استخدام 99.2% من كل من استحقاقي المعالج والذاكرة. **لا حاجة لإطفاء السيرفر دوريًا.**

- الاستحقاق مشترك بين موارد Ampere A1 المؤهلة في الـTenancy، بما فيها VM وBare Metal وContainer Instances حسب Oracle. لا تضف أي مورد A1 جديدًا على افتراض أن له رصيدًا مجانيًا مستقلًا.
- 4 OCPU و24GB هما أقصى التكوينات بالأعداد الكاملة المناسبة لتشغيل 744 ساعة وفق الشرائح المؤكدة. الحاسبة أعطت تكلفة عند زيادة أي من القيم.
- تكلفة التجاوز التقريبية للحوسبة باليورو: `max(0, إجمالي OCPU-hours - 3000) × 0.0093 + max(0, إجمالي GB-hours - 18000) × 0.0014`. هذه الصيغة لا تشمل الضرائب أو موارد أخرى.
- مثال: 5 OCPU و24GB لمدة 31 يومًا يتجاوز المعالج وحده بـ720 ساعة، أي €6.696 تقريبًا قبل أي رسوم أخرى. 4 OCPU و25GB تتجاوز الذاكرة بـ600 GB-hours، أي €0.84 تقريبًا.
- نوفمبر 2026 شهر الترقية في منتصفه؛ المتوقع أن يكون استهلاكه أقل من شهر كامل على المواصفات الجديدة، لكن لا يوجد تقرير نهائي يغطي الفترة بعد الترقية.

## 3. سيرفر Hermes — المواصفات والقدرات

### 3.1 مواصفات البنية التحتية

| الخاصية | القيمة الفعلية/المثبتة |
|---|---|
| Hostname | `hermes` |
| Shape | `VM.Standard.A1.Flex` |
| المعمارية | `aarch64` / ARM64 |
| المعالج | Ampere Altra، 3.0 GHz بحسب واجهة Shape |
| OCPU / vCPU | 4 / 4 على A1، نتيجة `nproc = 4` |
| الذاكرة المخصصة | 24GB؛ Linux يعرض نحو 23GiB |
| RAM المستخدمة لحظة الفحص | 3.0GiB |
| RAM المتاحة لحظة الفحص | 20GiB |
| Free RAM لحظة الفحص | 18GiB؛ مختلفة عن available |
| Buff/cache | 2.8GiB |
| Swap | غير موجود (0B) |
| القرص | 200GB Boot Volume؛ `/dev/sda1` يعرض 193G |
| مساحة القرص المستخدمة | 35G |
| مساحة القرص المتاحة | 159G |
| نسبة الاستخدام | 18% |
| نظام التشغيل | Canonical Ubuntu 24.04 Minimal ARM64 |
| صورة OCI | `Canonical-Ubuntu-24.04-Minimal-aarch64-2026.08.25-0` |
| Python الأساسي | 3.12.3 |
| Docker / Compose | غير مثبتين في آخر فحص |
| Availability Domain | AD-1 في جدة |
| Fault Domain | FAULT-DOMAIN-2 قبل الترقية؛ لم نطلب تغييره |
| حالة السيرفر | Running؛ تم التحقق بالاتصال بعد الترقية |
| GPU | لا يوجد GPU مخصص في هذا الـShape |
| عنوان الوصول | Public IP كان Assigned؛ لم نعد التحقق من العنوان بعد الترقية |

هذه القيم لقطات لحظية وليست حدودًا ثابتة للاستهلاك الداخلي. اختلاف GB وGiB والمساحة المحجوزة للنظام يفسر اختلاف أرقام Linux عن القيم المخصصة في Oracle.

### 3.2 الفرق قبل وبعد الترقية

| العنصر | قبل | بعد |
|---|---:|---:|
| OCPU | 1 | 4 |
| RAM مخصصة | 6GB | 24GB |
| RAM متاحة في فحصين مختلفين | نحو 1GiB | نحو 20GiB |
| حجم القرص | 200GB | 200GB |

القدرة المخصصة للمعالج والذاكرة أصبحت أربعة أضعاف، لكن سرعة كل برنامج الفعلية تعتمد على التوازي وطبيعة الحمل، ولا يُفترض أن كل برنامج أصبح أسرع أربع مرات. كما قد تكون بعض البرامج توقفت أثناء إعادة التشغيل ولم تعد تلقائيًا، ولذلك لا تُعزى كل زيادة الذاكرة المتاحة إلى الترقية وحدها.

### 3.3 استخدامات السيرفر الممكنة الآن

- تشغيل خدمات Python وNode.js وواجهات REST وخلفيات التطبيقات وWorkers خفيفة.
- تشغيل Hermes Agent وأدوات MCP ومهام الأتمتة المجدولة، وربطها بـOCI عبر Zero-Cost Guard.
- استضافة بيئات تطوير ARM64، والاتصال عبر SSH وVS Code Remote SSH.
- معالجة المستندات المحلية، OCR محلي، ETL، فهرسة ملفات، استعلامات قواعد البيانات، وتجارب RAG.
- تشغيل PostgreSQL أو Redis أو أدوات محلية عند الحاجة ضمن موارد السيرفر نفسه؛ لا يعني ذلك أن نظائرها المُدارة في OCI مجانية.
- تشغيل نماذج صغيرة أو مضغوطة على CPU، وفق الذاكرة والأداء المتاحين؛ لا يوجد GPU للتدريب الثقيل، ولا يمكن اعتبار RAM بديلًا مباشرًا عن VRAM.
- يمكن تثبيت Docker لاحقًا إن كانت هناك حاجة فعلية واستخدام صور ARM64، لكنه غير مثبت حاليًا ولا يعتمد عليه النظام الموجود.

### 3.4 البرامج التي ظهرت في فحص العمليات قبل الترقية

`hermes`، `agy`، `github-mcp-serv`، `maverick-mcp`، `npm exec gumroa...`، `copilot-runtime`، `java`، `tmux`، `gh` وغيرها. معظمها كان يعمل بحساب `ubuntu`.

لا يوجد جرد خدمات كامل بعد إعادة التشغيل؛ وجود هذه الأسماء في الفحص السابق لا يثبت أنها تعمل الآن. يمكن مراجعتها باستخدام `ps` و`systemctl --user` دون تنفيذ أي خدمة سحابية.

## 4. التخزين المحلي والنسخ الاحتياطية

### 4.1 Boot Volume

| الإعداد | القيمة |
|---|---|
| الاسم | `hermes (Boot Volume)` |
| النوع | Always Free، Available في الصورة |
| الحجم | 200GB |
| الأداء | Balanced — 10 VPU/GB |
| IOPS | 12,000 وفق صفحة القرص |
| Throughput | 96 MB/s وفق صفحة القرص؛ الحاسبة تعرض نحو 93 MiB/s بصيغة أخرى |
| التشفير | Oracle-managed key |
| Performance auto-tune | OFF |
| Detached volume auto-tune | OFF |
| Cross-region replication | OFF |
| Scheduled backup policy | None في آخر صفحة تفاصيل القرص |

حد Block/Boot Volume المجاني الإجمالي 200GB مستهلك بالكامل بقرص Hermes. المساحة المحلية الفارغة 159G ليست رصيد OCI لإنشاء أقراص أخرى. أي قرص جديد أو استعادة نسخة إلى قرص إضافي قد يسبب رسومًا.

### 4.2 النسخة الاحتياطية

| الإعداد | القيمة |
|---|---|
| الاسم | `hermes-backup-01` |
| النوع | Full، Manual |
| المصدر | Boot Volume لـHermes، جدة |
| تاريخ طلب الإنشاء | 16 نوفمبر 2026، 11:40:52 UTC |
| آخر حالة ظاهرة | Creating؛ لا توجد صورة لاحقة تؤكد Available |
| الاحتفاظ | بدون انتهاء محدد؛ حتى الحذف |
| Prevent deletion | OFF |
| Indefinite hold | OFF |
| استحقاق Oracle | حتى 5 نسخ Boot/Block مجتمعة في المنطقة الرئيسية بحسب الوثائق |
| المتبقي النظري | 4 نسخ إذا اكتملت الأولى ولا توجد نسخ أخرى |

هذه النسخة ليست بديلًا عن نسخ قواعد البيانات والتطبيقات المتسقة؛ النسخ أثناء تشغيل النظام قد تكون crash-consistent. لا تعتمد على إمكانية الاستعادة قبل التحقق من اكتمال النسخة. ولا تبدأ استعادة على قرص إضافي دون مراجعة تكلفته. لا تفعّل النسخ عبر المناطق أو جدول نسخ يراكم أكثر من الاستحقاق المجاني.

## 5. قواعد البيانات السحابية

### 5.1 Oracle Autonomous AI Database — `Hermes-Free-DB`

| الإعداد | القيمة |
|---|---|
| Database name | `hermesdb` |
| Workload | Transaction Processing |
| الإصدار | 26ai |
| Instance type | Free |
| Compute / Storage | Included؛ الواجهة تؤكد عدم احتساب رسومهما في Always Free |
| السعة المعلنة | 20GB لكل قاعدة Always Free |
| الاستحقاق العام | قاعدتان؛ واحدة تم طلب إنشائها |
| المتبقي النظري | قاعدة ثانية بسعة 20GB، وفق توفرها في الحساب والمنطقة |
| الحالة المثبتة | Provisioning عند آخر صورة؛ لم نتحقق من Available أو الاتصال |
| Network access | عناوين IP محددة، Access Control List Enabled |
| المصادقة الشبكية | mTLS Required |
| التشفير | Oracle-managed key |
| حساب الإدارة | ADMIN؛ كلمة المرور لا تُدرج في الوثيقة |
| Disaster Recovery | Local/Cross-region غير مفعّل |
| Database Management | Not enabled |
| Data Safe | Not registered |
| Backup | واجهة التفاصيل تعرض retention 60 days ولا نسخ نشطة عند التصوير؛ لا يُستنتج منها توفر استعادة ذاتية في Always Free |

#### قدراتها المحتملة

قاعدة مُدارة تدعم SQL وPL/SQL وتخزين JSON، وميزات Oracle AI Vector Search في الإصدار المؤهل، مع أدوات APEX وDatabase Actions وGraph Studio وOracle Machine Learning وData Transforms وORDS وSpatial Studio. بعض الأدوات ظهرت Enabled في صفحة الإنشاء، لكن لم نختبرها فعليًا. ظهر Data Lake Accelerator كذلك، وظهر MCP Server وAgent-to-Agent Server وMongoDB API وEssbase بحالة Disabled.

يمكن استخدامها في تطبيقات CRUD، كتالوج مستندات، بحث متجهي، Knowledge Graph، تجارب RAG، ولوحات بيانات. أدوات AI أو استدعاءات خدمات خارجية قد تُحاسب منفصلة عن قاعدة البيانات نفسها. ليس كل زر Enabled دليلًا على استحقاق مجاني مستقل لكل ما يستدعيه.

#### القيود والأمان

- تحذير الإنشاء: التوقف التلقائي بعد 7 أيام متتالية من عدم النشاط، وقد تُسترد القاعدة إذا بقيت متوقفة ثلاثة أشهر. لذا لا تعامل Always Free كتخزين دائم بلا صيانة.
- استخدم Wallet وmTLS، وأنشئ مستخدم تطبيق محدود الصلاحيات بدل ADMIN، وتأكد من أن ACL تسمح لعنوان Hermes الصحيح قبل الاتصال.
- لا تضغط Upgrade to paid، ولا تضف DR أو خدمات مدفوعة. تحقق من حدود الجلسات والمعالج والنسخ الاحتياطي في الوثائق الحالية قبل الحمل الإنتاجي.

### 5.2 MySQL HeatWave — `Hermes-MySQL-Free`

| الإعداد | القيمة |
|---|---|
| Template | Always Free |
| Shape | `MySQL.Free` |
| Configuration | `MySQL.Free.Standalone` |
| DB version | 26.10.0 كما في واجهة الحساب |
| ECPU | 1 |
| RAM | 8GiB |
| التخزين | 50GiB |
| أداء التخزين | 3,750 IOPS، 29 MiB/s وفق صفحة الإنشاء |
| الشبكة | يُستخدم VCN/Subnet الحاليان حسب خطة الإعداد؛ تحقق من Connections للتأكيد |
| الاتصال | Private IP، ليس خدمة إنترنت عامة مباشرة |
| High Availability | Disabled |
| Auto storage expansion | Disabled |
| Delete protection | Enabled |
| Crash recovery | Enabled |
| Encryption | Oracle-managed key |
| HeatWave cluster | Enabled، آخر حالة Creating |
| MySQL Studio | أوصينا بتركه OFF؛ لا يوجد تحقق لاحق من تفعيله |
| Backup | استحقاق 50GB مستقل عن تخزين القاعدة؛ وثائق القالب تذكر نسخة تلقائية وإعداد احتفاظ قصير، لم نتحقق من آخر نسخة فعلية |
| PITR / Cross-region copy | لم نفعلهما |

**HeatWave:** الاستحقاق المعلن عقدة واحدة من `HeatWave.Free` بذاكرة 16GiB بحسب وثائق العرض، إضافةً إلى قاعدة MySQL. لا توجد صورة View details لاحقة تثبت شكل العقدة النهائي وحالة Active. هذه الذاكرة مخصصة لمحرك التحليلات، ولا تُضاف إلى ذاكرة Linux الخاصة بـHermes.

#### قدرات MySQL وHeatWave

- قاعدة MySQL مُدارة لدعم التطبيقات، الجداول والعلاقات والفهارس وSQL.
- التحليلات المتسارعة وعمليات HeatWave AutoML عند توفر العقدة وإعداد البيانات.
- إمكانات Lakehouse وGenAI تخضع للميزات المدعومة في العرض والإصدار؛ لا نفترض أن كل ميزات HeatWave المدفوعة مجانية.
- لا نستخدم Vector Stores في HeatWave Always Free قبل التحقق من القيود؛ استخدم Oracle Autonomous AI Vector Search كخيار أول عند الحاجة.
- اربط Hermes بالعنوان الخاص لقاعدة MySQL عبر الشبكة، وافتح 3306 فقط من مصدر محدد عند الحاجة. لم نختبر الاتصال ولا نعرف الـPrivate IP النهائي من الجرد.
- MySQL Studio يوفر SQL وNotebooks وأدوات تحليل، لكنه مؤجل لعدم حسم تكاليف جميع الميزات التابعة له.

## 6. Object Storage — تخزين الملفات

| الخاصية | القيمة |
|---|---|
| Bucket | `hermes-free-storage` |
| Storage tier | Standard |
| Visibility | Private |
| Compartment / Region | Root / جدة |
| تاريخ الإنشاء | 16 نوفمبر 2026، 11:43 UTC |
| الحالة | ظهر في قائمة Buckets؛ الإنشاء مؤكد |
| كمية البيانات الفعلية | غير مقاسة؛ لا توجد قراءة لحجم Bucket أو عدد الملفات |

الإعدادات الموصى بها أثناء الإنشاء: تعطيل Auto-Tiering وVersioning وObject Events وReplication، واستخدام Oracle-managed encryption. الصورة النهائية تثبت Standard وPrivate فقط؛ تحقق من تبويب Details للتأكد من البقية.

### 6.1 الاستحقاق المجاني المعلن للحساب المدفوع

| الفئة | السعة المجانية المعلنة | التوصية |
|---|---:|---|
| Standard | 10GB | نستهدف 9GB كحد محلي عند بناء الحماية |
| Infrequent Access | 10GB | مؤجل؛ رسوم استرجاع وحذف مبكر محتملة |
| Archive | 10GB | مؤجل؛ تحقق من رسوم الاسترجاع ومدة التخزين الدنيا |
| طلبات API | 50,000 شهريًا | 45,000 كحد احترازي مقترح غير مطبق |

تفصل وثائق Always Free بين الحساب المدفوع وحساب Always Free-only؛ تعرض للأول 10GB لكل فئة، بينما تعرض للثاني 20GB إجمالًا. لا نتعامل مع 30GB كسعة Standard واحدة. هذه سعات تخزين مستمرة، وليست 30GB جديدة تتراكم كل شهر. الطلبات تتجدد شهريًا وفق الاستحقاق المنشور.

**لا يوجد حاليًا سقف برمجي للتخزين في Bucket.** إنشاء Bucket خاص لا يفرض حد 9GB ولا يمنع تجاوز 50 ألف طلب. قبل إضافة واجهة رفع الملفات إلى Zero-Cost Guard يلزم احتساب الحجم الفعلي لكل الفئات والإصدارات وMultipart uploads والطلبات، مع مراجعة التسعير والـRate Card الخاص بالحساب.

## 7. Vault وإدارة الهوية والأمان

### 7.1 Vault ومفاتيح التشفير

| المورد | الحالة |
|---|---|
| `hermes-free-vault` | Active، Virtual Private = No |
| `hermes-master-key` (Software) | Enabled، AES |
| `hermes-master-key` (HSM) | Scheduling Deletion في آخر صورة؛ لا نستخدمه |
| Key length | الإعداد الذي أوصينا به 256 bits؛ لا يظهر الطول في الصورة الأخيرة |
| Secrets | لم ننشئ سرًا فعليًا بعد بحسب الجرد |

الاستحقاقات العامة: جميع إصدارات مفاتيح Software المحمية برمجيًا مجانية؛ 20 إصدار HSM مشتركًا في الحساب؛ 150 سرًا من Always Free عبر Vaults؛ حتى 40 إصدارًا لكل سر بحسب القيود المنشورة (حتى 20 فعّالًا و20 في الحذف). عدد أسرار الحساب الفعلي غير مقاس. Vault العادي ليس Virtual Private Vault المدفوع. لا تفعّل Dedicated Key Management أو Vault replication بلا مراجعة تسعير.

يمكن تخزين كلمات مرور التطبيقات ومفاتيح API والأسرار، لكن لا يوجد تكامل Secrets فعلي في Zero-Cost Guard حاليًا. لا ترسل مفاتيح خاصة أو Wallet passwords إلى المحادثة ولا تضعها في Git.

### 7.2 IAM وInstance Principals

| المورد | الاسم / الحالة |
|---|---|
| Dynamic Group | `Hermes-Zero-Cost`؛ أُنشئ بنجاح |
| Matching rule | يطابق Instance OCID الخاص بـHermes وحده بحسب الإعداد المستخدم |
| سياسة القراءة | `Hermes-Zero-Cost-Read`، Active؛ Usage API نجح |
| سياسة المستندات | `Hermes-OCR-Access`؛ AnalyzeDocument نجح فعليًا |
| سياسة Vision وLanguage | `Hermes-AI-Services` هي السياسة المطلوبة؛ لا توجد صورة نهائية تؤكد بياناتها، ولم تُختبر العمليات التابعة لها حيًا |
| Credential method | OCI Instance Principals عبر Instance Metadata |

السياسات التي استخدمناها/وجّهنا بإنشائها:

```text
Allow dynamic-group Hermes-Zero-Cost to read usage-reports in tenancy
Allow dynamic-group Hermes-Zero-Cost to manage ai-service-document-family in tenancy where request.operation = 'AnalyzeDocument'
Allow dynamic-group Hermes-Zero-Cost to use ai-service-vision-analyze-image in tenancy where request.operation = 'AnalyzeImage'
Allow dynamic-group Hermes-Zero-Cost to use ai-service-dominant-language in tenancy where request.operation = 'BatchDetectDominantLanguage'
Allow dynamic-group Hermes-Zero-Cost to use ai-service-language-translation in tenancy where request.operation = 'BatchLanguageTranslation'
```

القراءة والتحليل الفعلي للمستندات مثبتان من الاختبارات. وجود السطور هنا لا يؤكد قبول أو تفعيل جميع سياسات Vision/Language في الحساب. تقييد العملية لا يضع سقفًا عدديًا ولا يقيّد جميع خصائص الطلب؛ مثل AnalyzeDocument التي تدعم ميزات متعددة.

### 7.3 الشبكات والمخاطر

- VCN: `vcn-20260913-1437`، Subnet: `subnet-20260913-1437`، Internet Gateway وRoute Table وSecurity List الافتراضية وDNS Resolver/DHCP موجودة في الجرد الأول.
- UFW وnetfilter-persistent كانا Active؛ nftables service غير نشطة في الفحص. لا تعدل القواعد الأساسية لـOracle بلا حاجة.
- Instance Metadata على `169.254.169.254` عبر HTTP/80 مسموح في القواعد الحالية. نفس الشبكة المحلية الخاصة بخدمات Oracle تؤدي وظائف أخرى؛ لا تحجبها بشكل عشوائي.
- المستخدم `ubuntu` يملك `NOPASSWD: ALL` وفق `sudo -n -l`. معظم الـAgents تعمل تحته.
- اتفقنا على التبسيط: **لا Compartment إضافي ولا مستخدم Linux جديد ولا تعديل sudo أو firewall**. لذلك لا توجد حدود عزل صلبة بين البرامج وZero-Cost Guard؛ أي برنامج قادر على root أو على بيانات اعتماد Instance Principals قد يتجاوز العدادات ويستدعي OCI مباشرة.
- واجهة Guard على loopback فقط، وليست خدمة عامة. لا تفتح 8765 على الإنترنت. لا تعد المصادقة المحلية حاجزًا أمنيًا ضد برامج تعمل بنفس المستخدم، خصوصًا أن صفحة الويب تحمل رمز API.

## 8. خدمات الذكاء الاصطناعي والأرصدة

### 8.1 الاستحقاقات العامة مقابل الاستخدام الحالي

الأرقام العامة التالية مأخوذة من قائمة أسعار Oracle. أما رصيد الحساب المتبقي الحقيقي لكل SKU فلم نقرأ تفاصيل شرائحه من Rate Card حتى الآن، والتقرير المالي المتاح لم يشمل يوم التجارب. لا يُعتبر غياب بند AI دليلًا على صفر استهلاك، ولا تُجمع الشرائح المجانية المشتركة مرتين.

| خدمة / بند فوترة | الشريحة المجانية المنشورة | سقف مستهدف مقترح | سقف النظام الحالي | الحالة |
|---|---:|---:|---:|---|
| Document OCR (صور + PDF) | 5,000 معاملة | 4,500 | 120 مشترك | OCR الصور مثبت؛ PDF غير مختبر |
| Document Extraction (جداول / حقول) | 5,000 معاملة | 4,500 | 120 | الجداول مفعلة محليًا؛ الحقول ليست ضمن الوظائف الحالية |
| Document Properties (تصنيف) | 5,000 معاملة | 4,500 | 120 | مفعّل محليًا |
| Vision Image Analysis | 5,000 معاملة | 4,500 | 120 | مفعّل محليًا لتصنيف الصور |
| Vision OCR | 5,000 معاملة | 4,500 | 120 | مفعّل محليًا |
| Language Pretrained | 5,000 معاملة | 4,500 | 120 | اكتشاف اللغة مفعّل محليًا |
| Language Translation | 1,000 معاملة | 900 | 120 | مفعّل محليًا للعربية والإنجليزية |
| Speech | 5 ساعات تحويل صوت لنص | 4.5 ساعة | غير مطبق | غير مربوط |
| Stored Video Analysis | 1,000 دقيقة معالجة | 900 دقيقة | غير مطبق | غير مربوط |
| Document/Vision/Language custom training | 15 ساعة تدريب بحسب بند الخدمة المعلن | مغلق | غير مطبق | مؤجل |
| Document custom properties/extraction | 5,000 لكل بند منشور | مغلق | غير مطبق | مؤجل |
| Language custom dedicated inference | 15 ساعة وحدة استدلال بحسب البند المنشور | مغلق | غير مطبق | مؤجل |

تصف قائمة الأسعار شرائح مجانية لهذه الخدمات؛ يجري التعامل معها كاستحقاقات دورية بعد التحقق من دورة الفوترة الخاصة بكل SKU وشروط الحساب، وليس كرصيد مضمون أو حد إيقاف توفره Oracle. خصوصًا الميزات المخصصة قد تتطلب خدمات تابعة مدفوعة. لا نفتحها تلقائيًا.

### 8.2 العدادات الفعلية المحلية بعد ترقية Hermes

آخر نتيجة `/api/catalog` المرسلة بعد الترقية بتاريخ 16 نوفمبر 2026:

| العملية | مفتاح API / بند العداد | المحجوز | المتبقي محليًا | مفعّل محليًا |
|---|---|---:|---:|---|
| OCR الصور | `/api/ocr` / `document_ocr` | 104 | 16 | نعم |
| PDF OCR | `pdf_ocr` / `document_ocr` | 104 (نفس العداد) | 16 (مشترك) | نعم |
| Table extraction | `tables` / `document_extraction` | 100 | 20 | نعم |
| Document classification | `classify` / `document_properties` | 100 | 20 | نعم |
| Image classification | `vision` / `vision_image` | 100 | 20 | نعم |
| Vision OCR | `vision_ocr` | 100 | 20 | نعم |
| Language detection | `language` | 100 | 20 | نعم |
| Arabic/English translation | `translation` | 100 | 20 | نعم |

**تفسير الرقم 104:** بدأنا بـ100 وحدة احترازية لتغطية أي استخدام سابق مفترض، ثم حجزت الطلبات التجريبية أربع وحدات إضافية حسب العداد. الاختبار الإنجليزي الأول أعاد خطأ `FEATURE_NOT_SUPPORTED` مع NLD، ثم نجح الاختبار الثاني بتحديد `en`. نجح OCR العربي لاحقًا وفق إفادة صاحب الحساب. لا يمكن استنتاج عدد العمليات التي فوّترتها Oracle من الرقم 104، وقد لا يساوي عدد الطلبات الناجحة.

الـ100 في بقية البنود احتياط تقديري لا يمثل استخدامًا حقيقيًا. الرصيد 16 في OCR يعني 16 وحدة داخل التجربة، لا 4,896 أو 5,000 عملية مجانية متبقية مؤكدة لدى Oracle. وفق سياسة الحجز الحالية، كل PDF يحجز 5 وحدات حتى لو كان صفحة واحدة، لذلك تسمح الـ16 وحدة المتبقية بحد أقصى ثلاث طلبات PDF من هذا النوع إذا لم تُستخدم في OCR الصور.

### 8.3 تفاصيل كل وظيفة والقيود البرمجية الحالية

| الوظيفة | الإدخال المسموح في النسخة الحالية | المخرجات / الملاحظات |
|---|---|---|
| OCR الصور | PNG/JPEG، صورة واحدة، ≤4MiB، حتى 10 ملايين بكسل | نص؛ `en` أو `ar`؛ تم اختبار اللغتين |
| PDF OCR | PDF غير مشفر، 1–5 صفحات، ≤4MiB | نص من الصفحات؛ ليس PDF قابلًا للبحث؛ يحجز 5 وحدات |
| Table extraction | PNG/JPEG أو PDF وفق الحدود أعلاه | نتيجة JSON لجداول؛ نموذج إنجليزي |
| Document classification | PNG/JPEG أو PDF وفق الحدود أعلاه | تصنيف وناتج JSON؛ نموذج إنجليزي |
| Vision Image classification | PNG/JPEG | فئات الصور؛ ليست كل ميزات Vision مثل Object Detection مضافة |
| Vision OCR | PNG/JPEG | نص/استجابة JSON؛ إعداد لغة en/ar لم يُختبر حيًا |
| Language detection | نص UTF-8، ≤1000 byte وكذلك ≤1000 حرف | اكتشاف اللغة؛ يحجز 5 وحدات |
| Translation | نفس قيد النص، لغة مصدر en/ar | ترجمة إلى اللغة الأخرى؛ يحجز 5 وحدات |

الطلبات النصية الحالية قصيرة جدًا للعربية لأن الشرط يقيس bytes أيضًا، لا عدد الأحرف وحده. الحجز بخمس وحدات احترازي، وليس تعريفًا ثابتًا لفوترة Oracle. قد تختلف وحدات الفوترة باختلاف الصفحات والميزات والأحرف والمدة، وقد تستهلك بعض الميزات بنودًا مشتركة أو مرتبطة. يجب مطابقة SKU الفعلي لكل عملية قبل اعتبار السقوف نهائية. الكود يحظر نماذج التدريب الجديدة ويمنع retry تلقائي في استدعاء AI المقصود، ولا يرد الحجز تلقائيًا عند فشل الطلب أو انتهاء المهلة.

### 8.4 الخدمات المؤجلة أو المدفوعة المحتملة

- OCI Generative AI وGenerative AI Agents والنماذج التوليدية: لا توجد شريحة مجانية عامة مؤكدة في جرد حسابنا؛ لا تُشغّلها تحت افتراض أنها مجانية. أسعارها تعتمد على النموذج والوحدات أو الرموز أو وحدات البحث، وقد تتطلب تخزينًا وحوسبة مدفوعة.
- Digital Assistant: لم نفعّله؛ لا نعتبر ظهوره في القائمة استحقاقًا مجانيًا.
- Speech وStored Video Analysis: توجد شرائح معلنة، لكن لا يوجد تكامل أو IAM خاص أو عدادات مدة فعلية. تشمل الخطوة المستقبلية حساب مدة الوسائط قبل الإرسال، ومهام غير متزامنة وObject Storage والطلبات ونقل البيانات. Stream Video Analysis مختلف ولا يفترض أنه ضمن 1000 دقيقة المجانية.
- Data Science Notebook/Jobs، GPU، Dedicated AI clusters، Capacity Reservations: لا تُنشأ بلا مراجعة سعر؛ قد تستدعي حوسبة مدفوعة.
- ميزات AI المرتبطة بقاعدة Oracle أو MySQL أو MySQL Studio ليست تلقائيًا مجانية لمجرد مجانية قاعدة البيانات.

## 9. Zero-Cost Guard — النظام التشغيلي الحالي

### 9.1 المعمارية

```mermaid
flowchart TD
    A[Hermes Agent / التطبيقات / المستخدم] --> B[واجهة محلية 127.0.0.1:8765]
    B --> C[Python Guard + SQLite]
    C --> D{الطلب ضمن سقف التجربة؟}
    D -->|لا| E[رفض الطلب]
    D -->|نعم| F[حجز الوحدات قبل التنفيذ]
    F --> G[OCI Instance Principals]
    G --> H[Oracle AI APIs]
    I[OCI Usage API] --> J[Oracle billing snapshot]
    J --> C
    K[Oracle Budget] --> L[تنبيهات مالية]
```

يعتمد النظام على Python 3.12 وSQLite وOracle OCI SDK وPillow وpypdf، بدون Docker أو قاعدة بيانات محلية ثقيلة. SQLite هي مخزن العدادات الفعلي؛ MySQL وAutonomous Database موارد مستقلة لمشاريع مستقبلية، وليستا مخزن عدادات Guard حاليًا.

### 9.2 ملفات النظام

جميع الملفات الأساسية تحت `/home/ubuntu/zero-cost-guard/`.

| الملف | وظيفته |
|---|---|
| `guard.py` | محرك الحجز الأولي واختبارات محلية |
| `dashboard.py` | واجهة اللوحة الأولى وقاعدة HTTP الأساسية |
| `read_usage.py` | استعلام Usage API بصلاحية القراءة فقط |
| `oracle_snapshot.py` | مزامنة تقرير التكلفة والاستهلاك وحفظه بطريقة ذرية |
| `oracle_usage.json` | آخر لقطة محلية من تقارير Oracle؛ لا تمثل رصدًا لحظيًا |
| `zero_cost.db` | SQLite: جدول `settings` وجدول `usage`، العدادات بحسب الشهر والبند |
| `ocr_engine.py` | التحقق من الصورة والحجز وتنفيذ OCR بواسطة SDK |
| `ocr_portal.py` | واجهة OCR للصور + API + فحص تقرير الفوترة + Kill Switch |
| `hermes_ai_extension.py` | التوسعة الجارية: سبع وظائف إضافية وكتالوج `/api/catalog` |
| `dashboard.before_usage.py` | نسخة من الواجهة قبل ربط تقارير Oracle |
| `.venv/` | بيئة Python المعزولة؛ OCI SDK وPillow 13.0.0 وpypdf 7.1.0 في آخر سجلات التثبيت |
| `api_token` | رمز API محلي؛ لا تنشر قيمته ولا تدرجه في نسخة الجرد |

تم تطبيق إصلاح على نسخة التوسعة الموجودة فعليًا على Hermes لاستعمال `DominantLanguageDocument` بدل `TextDocument` عند اكتشاف اللغة. الملف الأصلي الذي تم إرساله سابقًا لا يحتوي على هذا التصحيح، لذا لا تستبدل النسخة العاملة بالنسخة الأصلية بلا مراجعة. اختبارات SDK السبعة نجحت بعد الإصلاح. كما تم تصحيح ترتيب إعدادات systemd عبر `zz-extension.conf` لأن `portal.conf` كان يغلب `99-extension.conf` في ترتيب التحميل.

### 9.3 التشغيل التلقائي

| الخدمة | المسار / الحالة |
|---|---|
| `zero-cost-guard.service` | Active بعد إعادة تشغيل Hermes؛ User=ubuntu، Restart=on-failure |
| `zero-cost-guard.service.d/portal.conf` | override سابق لتشغيل ocr_portal.py |
| `zero-cost-guard.service.d/zz-extension.conf` | override النهائي لتشغيل hermes_ai_extension.py |
| `zero-cost-sync.service` | خدمة oneshot للقراءة والمزامنة |
| `zero-cost-sync.timer` | Active بعد الترقية؛ إعداد OnBootSec=10min وOnUnitActiveSec=4h |

> حالة Active للمؤقت تثبت تشغيله، لكنها لا تثبت نجاح كل مزامنة لاحقة. افحص آخر سجل خدمة المزامنة عند الحاجة. Guard يعمل تلقائيًا بعد إقلاع السيرفر؛ قد تنقطع الخدمة أثناء صيانة أو إعادة تشغيل.

### 9.4 واجهات النظام

| Method | Endpoint | الوظيفة |
|---|---|---|
| GET | `/` | لوحة التحكم المحلية |
| GET | `/api/status` | حالة OCR الأصلية والسقف الحالي |
| GET | `/api/catalog` | حالة الخدمات السبع الإضافية والعدادات |
| POST | `/api/ocr?language=en` أو `ar` | OCR الصور؛ body ملف خام |
| POST | `/api/extra/{operation}?language=en` أو `ar` | الخدمات الإضافية حسب مفتاح العملية |
| POST | `/api/stop` | الإيقاف الطارئ للطلبات التالية |

عنوان الخدمة: `http://127.0.0.1:8765` على Hermes. للوصول من الكمبيوتر استخدم VS Code Remote SSH → Ports → Forward Port 8765، ثم `http://localhost:8765`. لا تعرض المنفذ على الإنترنت. طلبات POST تتطلب `Authorization: Bearer ...` وملف خام أو نص UTF-8 بحسب العملية؛ لا تستخدم `multipart/form-data` مع الواجهات الحالية.

أمثلة **لا تنفذها لمجرد الاختبار**: الطلبات التالية تستدعي OCI وتستهلك من السقف المحلي إذا نفذت فعليًا.

```bash
cd ~/zero-cost-guard
# OCR — image.png must already exist
curl -X POST 'http://127.0.0.1:8765/api/ocr?language=ar' \
  -H "Authorization: Bearer $(cat api_token)" \
  -H 'Content-Type: application/octet-stream' \
  --data-binary @image.png

# Translation — English to Arabic
curl -X POST 'http://127.0.0.1:8765/api/extra/translation?language=en' \
  -H "Authorization: Bearer $(cat api_token)" \
  -H 'Content-Type: application/octet-stream' \
  --data-binary 'Hello from Hermes.'
```

### 9.5 ما الذي تضمنه الحماية الحالية وما الذي لا تضمنه؟

| ميزة | التطبيق الحالي | حدودها |
|---|---|---|
| حجز الاستهلاك | SQLite transaction قبل استدعاء AI | الحجز تقديري ويغطي الطلبات المارة بالنظام فقط |
| التزامن | BEGIN IMMEDIATE + قفل محلي | لا يُفترض منع تجاوز عبر أدوات OCI الخارجية |
| Kill Switch | `kill_switch=on` يمنع الطلبات الجديدة ويوقف OCR محليًا | لا يلغي طلبًا بدأ ولا يسحب صلاحيات OCI من السيرفر |
| الحجز عند الفشل | لا رد تلقائي للعداد عند الخطأ أو timeout | يستهلك حصة محلية حتى لو لم تحسب Oracle العملية |
| تقرير الفوترة | يرفض الطلب عند غياب التقرير أو عمر اللقطة أكثر من 12 ساعة أو ظهور مبلغ غير صفري في صفوف التقرير | عمر اللقطة ليس عمر أحدث بيانات OCI؛ التقرير قد يستثني يومًا كاملًا أو أكثر |
| حدود الشهر | November 2026 ثابت في `ocr_portal.py` و`hermes_ai_extension.py` | في ديسمبر ستُحظر الطلبات؛ لا يوجد تجديد شهري تلقائي آمن بعد |
| حدود AI | 120 لكل بند، لا إعادة محاولة AI تلقائية | ليست 90% من الرصيد الحقيقي، ولا تتبع كل SKU فرعي محتمل |
| نطاق الحماية | OCR والسبع وظائف في الواجهة المحلية | لا يحمي Compute أو Object Storage أو أي عمليات مباشرة من Console/SDK |
| الهوية | Instance Principals + Dynamic Group | Ubuntu وRoot يستطيعان تجاوزها؛ لم نطبق عزلًا إلزاميًا |

**الحكم الأمني والمالي:** النظام نموذج عملي يعمل، لكنه ليس سقفًا ماليًا صارمًا على الحساب. لا يوجد إيقاف عالمي لحساب PAYG عند €0.00. لا يمكن إعطاء ضمان أن أي عملية خارج Guard أو أي تغيير في التسعير لن يولد رسومًا. لم ننفذ مراقبة موارد الحوسبة أو التخزين على مستوى منع الإنشاء، ولم نضف quotas أو نظام إيقاف سحابي شامل.

## 10. التقارير المالية والاستهلاك الفعلي المسجل

### 10.1 آخر تقرير تمت مشاركته

- الفترة: `2026-11-01T00:00:00+00:00` إلى `2026-11-16T00:00:00+00:00` (نهاية حصرية).
- آخر لقطة في واجهة المستخدم الظاهرة كانت بتاريخ 16 نوفمبر نحو 13:24 UTC؛ نتائج الاستعلام لا تزال تغطي الأيام السابقة فقط.
- خمس فئات/بنود ظاهرة، والتكلفة المسجلة لكل منها 0.00.

| الخدمة | SKU | الكمية في أول تقرير | الوحدة الأصلية | التكلفة |
|---|---|---:|---|---:|
| Compute A1 CPU | B93297 | 360.0 | OCPU Per Hour | 0.00 |
| Compute A1 Memory | B93298 | 2,160.0 | Gigabyte Per Hour | 0.00 |
| Block Volume - Free | B91445 | 96.77419354836 | GB Months | 0.00 |
| Outbound Data Transfer Zone 3 | B93456 | 1.381647675722 | GB Months كما ورد في Usage API | 0.00 |
| Monitoring Service - Retrieval | B90926 | 0.15066 | Million Datapoints | 0.00 |

في لقطة لاحقة ظهر Monitoring Retrieval بقيمة 0.15084 مليون نقطة. لا تُحوّل وحدة نقل البيانات `GB Months` إلى حجم حركة مرور مؤكد دون مطابقة تعريف SKU. وقيمة Block Storage نسبية للفترة، وليست 96GB من ملفات Linux.

360 CPU-hours و2,160 GB-hours يطابقان سيرفر 1 OCPU و6GB يعمل 15 يومًا قبل الترقية. التقرير لا يثبت تكلفة الموارد الجديدة أو تجربة AI أو استهلاك 4/24 بعد 16 نوفمبر. بيانات Oracle قد تتأخر؛ التقارير اليومية المجمعة في الكود تستبعد يوم الاستعلام الجاري.

### 10.2 Budget

| الخاصية | الإعداد |
|---|---|
| الاسم | `Zero-Cost-Guard` |
| Scope | Root compartment |
| Schedule | Monthly |
| Amount | 1 من عملة الحساب (EUR وفق الاشتراك؛ تحقق من إعداد الميزانية) |
| الحالة | Active |
| Alert rule | أوصينا بإنشاء Actual Spend عند 1% (0.01 من العملة)، لم تُعرض صورة قاعدة التنبيه للتحقق من تفعيلها أو استلام البريد |

Budget مجرد تنبيه، وليس حدًا صارمًا؛ يتم تقييم التنبيهات دوريًا (وثائق Oracle تذكر 24 ساعة). تحقق من البريد المستلم، ولا تعتمد على الميزانية وحدها. إن ظهر أي بند تكلفة، أوقف طلبات AI الجديدة من Guard ثم راجع الخدمة والـSKU ومصدر الاستخدام في Oracle؛ لا تعطل موارد حيوية أو تحذف بيانات عشوائيًا.

### 10.3 أين نراجع التسعير؟

- [Oracle Cloud Console](https://cloud.oracle.com/) → Billing & Cost Management → Cost Analysis → Costs by Service، ويمكن تجميع التقرير بحسب SKU.
- Subscription Details → Rate card → ابحث عن SKU ثم Multiple لمراجعة الشريحة الخاصة بالحساب، لا سعر التجزئة فقط.
- [Oracle Cost Estimator](https://www.oracle.com/sa/cloud/costestimator.html) للتقدير قبل إنشاء أي مورد، مع اختيار العملة وفئة الحساب والخصم المجاني الصحيح.
- Governance & Administration → Tenancy Management → Limits, Quotas and Usage: سقف الخدمة التقني لا يساوي السقف المجاني المالي.

## 11. الخدمات المجانية الإضافية التي يمكن النظر فيها

هذه القائمة توسعية وليست جرد موارد مفعلة. الأرقام استحقاقات منشورة عامة؛ افحص المنطقة وRate Card والموارد التابعة قبل التفعيل. لا ننشئ خدمة فقط لأن لها خيارًا مجانيًا.

| الخدمة | الاستحقاق العام أو القدرة | الحالة والقرار |
|---|---|---|
| OCI Functions | 2 مليون invocation + 400,000 GB-seconds شهريًا بحسب قائمة الأسعار | مؤجل؛ انتبه إلى الحوسبة/Registry/Logs وProvisioned Concurrency |
| Monitoring | 500 مليون ingestion datapoints + مليار retrieval datapoints ضمن العرض | يوجد استهلاك retrieval مسجل؛ ضع حدودًا للاستعلامات وجمع المقاييس |
| Notifications | مليون HTTPS notifications و1,000 email notifications شهريًا | يمكن استخدامه للتنبيهات؛ Budget موجود، لم ننشئ Topic مستقلًا |
| Outbound Data Transfer | 10TB شهريًا بحسب عرض Always Free العام | مشترك؛ راجع فئة المنطقة/مسار النقل وSKU، لا تعتبر كل حركة مرور مجانية |
| Logging | شريحة مجانية عامة بحسب خدمة Logging والتسعير | لا يوجد سقف مفعّل؛ تحقق من الحجم والفترة وLogs التابعة للخدمات |
| Bastion | خدمة Bastion نفسها مجانية | لم تُنشأ؛ لا تجعل موارد الوصول الأخرى مجانية تلقائيًا |
| Certificates | 5 CA و150 شهادة بحسب Always Free | مؤجل؛ تحقّق من استخدام المفاتيح والعمليات التابعة |
| AMD Micro | حتى 2 من VM.Standard.E2.1.Micro ضمن العرض العام | مؤجل: لا توجد سعة Block/Boot مجانية متبقية لإنشاء قرص إضافي؛ قد يلزم نقل/إعادة بناء القرص لتوزيع السعة، لا نوصي بذلك الآن |
| Autonomous AI Database ثانية | قاعدة إضافية ضمن حد قاعدتين، 20GB لكل قاعدة | مؤجل إلى حاجة فعلية |
| NoSQL Always Free | 3 جداول، 25GB لكل جدول، وثائق العرض العامة تذكر حتى 133 مليون قراءة وكتابة شهريًا | وثائق NoSQL تحدده في Phoenix فقط؛ غير مفعّل في جدة، لا تنشئ جدولًا مدفوعًا بديلًا |
| Load Balancer / Network Load Balancer | يوجد عرض Always Free لبعض الأنواع والقدرات بحسب وثائق OCI | لم نتحقق من الشكل المؤهل أو الرصيد؛ لا حاجة حاليًا |
| OKE Basic | طبقة إدارة Basic مجانية وفق قائمة الأسعار | العمال والأقراص والشبكات قد تُحاسب؛ A1 مستهلك تقريبًا، لا ننشئ Cluster الآن |
| Data Catalog / Resource Manager | خدمات مفيدة للحوكمة والتجهيز | لم نتحقق من الأهلية التفصيلية أو الموارد التابعة؛ لا نعدها رصيدًا جاهزًا |
| PostgreSQL / OpenSearch / OCI Cache المُدارة | ظهرت في قائمة Databases | غير منشأة؛ لا استحقاق مجاني مؤكد في هذا الجرد |
| Analytics Cloud / Data Flow / Streaming / Connector Hub | ظهرت في قائمة Analytics & AI | غير مفعلة؛ راجع التسعير وشروط المجانية لكل خدمة قبل استخدامها |

لا تستبدل عرض 4/24 المؤكد بـA2/A4/AMD E4 أو GPU باعتبار أنها امتداد مجاني من A1. لا تضف reserved capacity أو Marketplace images ذات ترخيص مدفوع. لا تستخدم مناطق أخرى أو خدمات عبر مناطق قبل التأكد من تكاليفها.

## 12. خطة الاستخدام الأمثل دون زيادة التكلفة

1. أبقِ Hermes على 4 OCPU / 24GB / 200GB، وتجنب أي مورد A1 إضافي أو قرص جديد.
2. تحقق من أن `hermes-backup-01` وصلت Available، وافحص نسخة MySQL وحالة Autonomous وHeatWave دون إجراء اختبارات AI جديدة.
3. استخدم Zero-Cost Guard فقط للوظائف المتاحة، ولا تختبر الخدمات لمجرد الاختبار؛ التزم بالسقوف المحلية الحالية (120 لكل بند).
4. راجع أول تقرير فوترة مكتمل بعد يوم الترقية، وابحث عن SKU Compute وAI وStorage وMySQL/Autonomous، وميّز الاستخدام المجاني عن استهلاك أي رصيد تجريبي.
5. راجع تفعيل تنبيه Budget، واحتفظ بسجل للفوترة والعدادات.
6. في التطوير القادم: أضف كتالوج SKU موثقًا بحسب Rate Card للحساب، ومطابقة دورية للاستهلاك وعدم جمع العدادات المحلية مع التقارير بشكل يكرر الحساب؛ أضف سجل حجوزات منفصلًا بدل عداد إجمالي فقط.
7. أضف تجديدًا شهريًا آمنًا: يبدأ الشهر الجديد محظورًا حتى التحقق من الاستحقاق، وإغلاق الشهر السابق ومراعاة تأخر الفوترة. لا تصفر العدادات تلقائيًا عند تغير التاريخ قبل هذه الضوابط.
8. أضف إدارة Object Storage مع حجز حجم الملفات وطلبات API، ومراقبة Compute/RAM/Volume وإجمالي موارد A1، ثم تكامل Speech/Video إن احتجتهما.
9. ارفع السقوف من 120 إلى السقوف المقترحة فقط بعد التحقق من بنود الفوترة والعمليات المرتبطة. يمكن إبقاء الخدمات غير المستخدمة مغلقة.
10. إن أصبحت الحماية المالية المطلقة مهمة أمام برامج غير موثوقة، راجع عزل المستخدمين وبيانات الاعتماد وIAM quotas؛ التبسيط الحالي لا يمنع Root من التجاوز.

## 13. أوامر فحص آمنة (لا تستدعي AI)

```bash
# Server resources
nproc
free -h
df -h /
uname -m

# Guard and billing timer
systemctl is-active zero-cost-guard
systemctl is-active zero-cost-sync.timer
systemctl show zero-cost-guard -p ExecStart --no-pager
systemctl list-timers zero-cost-sync.timer --no-pager
sudo journalctl -u zero-cost-sync.service -n 30 --no-pager

# Local API status (read only)
curl -fsS http://127.0.0.1:8765/api/status | python3 -m json.tool
curl -fsS http://127.0.0.1:8765/api/catalog | python3 -m json.tool

# Refresh the billing snapshot only (read-only OCI Usage API)
cd ~/zero-cost-guard
.venv/bin/python oracle_snapshot.py
```

إعادة قراءة تقرير الفوترة ليست استدعاء معالجة AI؛ لا تعدّل عدادات AI المحلية. لا تعرض محتوى `api_token` أو مفاتيح التشفير أو Wallet أو بيانات الاعتماد في مخرجات مشتركة.

## 14. سجل ما تم التحقق منه وما بقي غير مؤكد

| الموضوع | درجة التحقق |
|---|---|
| PAYG والحوسبة 4/24 | مؤكد من الحساب وRate Card ومن Linux بعد الترقية |
| Boot Volume 200GB Always Free | مؤكد من صفحة القرص |
| الحاسبة الشهرية SAR 0.00 | مؤكد للتكوين المحدد مع الخصومات، تقدير وليس فاتورة |
| فاتورة ما بعد الترقية | غير متاحة حتى آخر تقرير شاركه صاحب الحساب |
| Budget | موجود؛ قاعدة البريد/العتبة الفعلية تحتاج تحققًا |
| Vault ومفتاح SOFTWARE | مؤكدان Active / Enabled |
| HSM | طلب حذف؛ اكتمال الحذف غير مثبت |
| Object Storage | Bucket موجود Standard/Private؛ حجم الاستخدام غير مقاس |
| Autonomous Database | Free؛ آخر حالة Provisioning، الاتصال غير مختبر |
| MySQL / HeatWave | MySQL.Free مؤكد؛ آخر حالة HeatWave Creating، الاتصال غير مختبر |
| Boot backup | طلب نسخة Full مؤكد؛ آخر حالة Creating |
| OCR | اتصال وتحليل عربي وإنجليزي مثبتان عمليًا |
| سبع وظائف إضافية | التوسعة والكتالوج يعملان، إعداد enabled=true؛ لا اختبارات حية لهذه الوظائف |
| Guard 24/7 | Active بعد الترقية؛ يعتمد على سلامة السيرفر |
| Timer | Active بعد الترقية؛ نجاح كل دورة يحتاج مراجعة journal |
| Full monthly limits | غير مفعلة؛ التجربة 120، تاريخ نوفمبر ثابت |
| الأرصدة المجانية العامة | موثقة من Oracle؛ رصيد AI المتبقي الفعلي لا يزال مجهولًا |
| عزل IAM عن Root / Agents | لم يُنفذ بناءً على خيار التبسيط؛ مخاطرة متبقية |

## 15. المراجع الرسمية

تستند حالة الحساب الفعلية إلى صور Oracle ونتائج Terminal التي قدمها صاحب الحساب بتاريخ الجرد. الروابط التالية توثق الاستحقاقات العامة والآليات، ولا تحل محل Rate Card الخاص بالحساب أو سجلاته. تم التحقق من المصادر العامة في 16 نوفمبر 2026؛ يمكن أن تتغير الأسعار والشروط.

- [Oracle Cloud Price List — Saudi Arabia](https://www.oracle.com/sa/cloud/price-list/) — شرائح A1 المدفوعة وAI وFunctions.
- [Oracle Cloud Price List — Global](https://www.oracle.com/cloud/price-list/) — تفاصيل التسعير العامة ووحدات القياس.
- [OCI Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) — التخزين والنسخ وVault وقواعد البيانات والخدمات العامة.
- [Oracle Cost Estimator](https://www.oracle.com/sa/cloud/costestimator.html) — تقدير التكوين والتكلفة.
- [OCI Budgets](https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/budgetsoverview.htm) — التنبيهات والحدود الناعمة.
- [OCI Service Limits](https://docs.oracle.com/en-us/iaas/Content/General/service-limits/default.htm) — الحدود التقنية حسب الخدمة والحساب.
- [MySQL Always Free DB System](https://docs.oracle.com/en-us/iaas/mysql-database/doc/creating-always-free-db-system.html) — إنشاء النظام المجاني.
- [Creating a MySQL DB System](https://docs.oracle.com/en-us/iaas/mysql-database/doc/creating-db-system.html) — القالب والنسخ الاحتياطية والـHeatWave.
- [Document Understanding Overview](https://docs.oracle.com/en-us/iaas/Content/document-understanding/using/overview.htm) — الوظائف وأنواع المعالجة.
- [Oracle NoSQL Database Cloud Service Features](https://docs.oracle.com/en/cloud/paas/nosql-cloud/dtddt/features-of-oracle-nosql-database-cloud-service.html) — قيود Always Free ومنطقة Phoenix.
- [OCI best practices: Track and manage usage and cost](https://docs.oracle.com/en/solutions/oci-best-practices/track-and-manage-usage-and-cost1.html) — الفرق بين التنبيهات وضوابط الموارد.

---

**الخلاصة:** Hermes يعمل الآن بأربع وحدات OCPU و24GB RAM وقرص 200GB ضمن شرائح اشتراك مؤكدة، ومعه مجموعة موارد مُدارة وخدمات AI قوية. الحوسبة والتخزين الحاليان متوقعان بتكلفة €0 ضمن الاستحقاقات، ولكن الحفاظ على صفر رسوم للحساب كله يتطلب احترام السقوف المشتركة ومتابعة الفوترة وعدم تشغيل خدمات غير محققة. هذه الوثيقة سجل مرجعي لا تمنح صلاحيات ولا تشغّل أو تعدّل موارد سحابية.

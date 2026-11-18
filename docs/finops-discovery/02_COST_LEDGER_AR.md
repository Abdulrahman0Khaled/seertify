# دفتر التكلفة — مقيس مقابل مقدّر

**مصدر OCI:** `~/zero-cost-guard/oracle_usage.json` (Instance Principal → Usage API, READ_ONLY)
**وقت الجلب:** 2026-11-18T18:08:38Z · **النافذة:** 2026-11-01T00:00Z → 2026-11-18T00:00Z · **حالة:** provisional

## C01 — أسطر الاستخدام الفعلية (23 سطراً)

| الخدمة | SKU | الكمية | الوحدة | التكلفة |
|---|---|---:|---|---:|
| Compute | Standard - A1 | 371.0 | OCPU-h | 0.00 EUR |
| Compute | Standard - A1 | 139.06 | OCPU-h | 0.00 EUR |
| Compute | Standard - A1 - Memory | 2,226.0 | GB-h | 0.00 EUR |
| Compute | Standard - A1 - Memory | 834.37 | GB-h | 0.00 EUR |
| Block Storage | Block Volume - Free | 99.73 | GB | 0.00 EUR |
| Block Storage | Block Volume - Free | 9.95 | GB | 0.00 EUR |
| Object Storage | Requests | 0.0007 | — | 0.00 EUR |
| Object Storage | Outbound Data Transfer Zone 3 | 2.57e-06 | GB | 0.00 EUR |
| VCN | Outbound Data Transfer Zone 3 | 1.41 | GB | 0.00 EUR |
| VCN | Outbound Data Transfer Zone 3 | 1.87 | GB | 0.00 EUR |
| Database | ADB Elastic Pool ECPU | 7.90 | ECPU-h | 0.00 EUR |
| Database | ADB Free | 147.76 | h | 0.00 EUR |
| Database | ADB Database ECPU | 1.89 | ECPU-h | 0.00 EUR |
| Database | Exadata Storage - Free | 0.00097 | GB | 0.00 EUR |
| MySQL | HeatWave Capacity - Free | 36.15 | h | 0.00 EUR |
| MySQL | MySQL ECPU - Free | 36.40 | ECPU-h | 0.00 EUR |
| MySQL | Backup Storage - Free | 0.010 | GB | 0.00 EUR |
| MySQL | Storage - Free | 2.45 | GB | 0.00 EUR |
| Telemetry | Monitoring Retrieval | 0.373 | — | 0.00 EUR |
| Telemetry | Monitoring Retrieval | 0.285 | — | 0.00 EUR |
| Doc Understanding | Document Understanding | 0.005 | وحدة | 0.00 EUR |
| Doc Understanding | Document Understanding | 0.002 | وحدة | 0.00 EUR |
| KMS | Key Version Counts | 2.24e-05 | — | 0.00 EUR |

**الإجمالي المقيس: 0.00 EUR.** كل السطور ضمن SKU مجاني أو بكمية صفرية السعر.

## C02 — تصنيف

| النوع | البنود |
|---|---|
| ثابت شهري | Compute (المثيل الدائم)، Block Volume |
| متغير بالاستخدام | Egress، Object Storage Requests، Document Understanding، Monitoring Retrieval |
| لمرة واحدة | لا شيء |
| مشترك/منسوب | Telemetry، KMS |

## C03 — أرصدة وحدود دفع

**غير متاح.** لا توجد قراءة لـ Payment/Credit في Usage API. الـ`€250 commitment` المذكور في جرد سابق **ليس دليلاً على رصيد مجاني**، ولا يجوز بناء قرار عليه.

## C04 — الفرق بين التقدير والاستهلاك الحقيقي للتوكنات

| البند | `FUNCTIONS.md` | الواقع في الكود |
|---|---|---|
| تكلفة البحث | $0.006 (خطة بحث فقط) | **≈$0.048** — لأن `_ai_rank_results` يقيّم 6 وظائف في 3 نداءات (web_app.py:2415) |
| تقييم وظيفة | $0.016 (1–6 وظائف) | صحيح للسقف، لكن السقف يُستهلك لكل دفعة من 2 → 3× |
| باقي المهام | تقديرات من سقوف الإخراج | لم تُقاس فعلياً لغياب عدّاد لكل مهمة |

**الخلاصة:** التقدير يقلّل التكلفة الحقيقية بنحو **8 أضعاف** في مسار البحث.

## C05 — التكلفة لكل مستخدم/ميزة/مهمة

**غير موجود.** `ai_usage` = (user_id, day, tokens, nanousd, calls) — بلا بُعد للمهمة أو المسار. هذه أكبر فجوة قياس.

## C06 — العملات

OCI يفوتير بـEUR (بعض السطور بلا عملة = خلل في استخراج الحقل). Gemini/OpenRouter بـUSD. SAR للعرض فقط. لا يوجد جدول صرف مؤرخ في الكود — أي رقم موحّد سيكون تقديراً.

## C07 — تأخر الفواتير والحجز المسبق

- OCI Usage: يُقرأ كل 4 ساعات، والنافذة تنتهي عند بداية اليوم السابق (D-1) → **تأخر يوم كامل**.
- الحجز المسبق موجود **لنماذج AI فقط** (`global_ai_budget.reserve` + `ai_service._claim`) ويسبق النداء.
- **Guard لا يحجز لخدمات OCI** (OCR يمر عبر zero-cost-guard بوحدات محلية فقط).

## C08 — هل يُقاس كل شيء؟

لا. غير المقيس: retries التي تُكلّف نداءً فاشلاً، مهام الخلفية (`market-sweep`, `user-job-digest`)، أي تجاوز للـGuard (انظر 03).

## C09 — تكلفة الوحدة

| الوحدة | التكلفة | الأساس |
|---|---|---|
| بحث وظيفة ناجح | ≈ $0.048 | 3 نداءات تقييم × $0.016 |
| استيراد سيرة (نصي) | صفر | استخراج محلي |
| OCR لصفحة | ≈ $0.022/استيراد (سقف 32k+8k) | reservation في ai_service:839 |
| تقييم ملاءمة | $0.016 | out 3200 |
| تخصيص سيرة | $0.014 | out 2800 |
| خطاب | $0.011 | out 1800 |
| مقابلة | $0.014 | out 2800 |
| مستخدم نشط يومي | $0.04–$0.14 | حسب عدد مهام AI |

## C10 — حدود متعددة

| الطبقة | القيمة | المصدر |
|---|---|---|
| ميزانية منصة يومية | $5.00 | systemd `60-ai-limits.conf` |
| ميزانية منصة شهرية | $60.00 | نفسه |
| حد مستخدم يومي | $0.50 / 400k توكن / 120 نداء | `.env` |
| سياسة المالك المعلنة | $0.10/يوم و$3/شهر | رسالة المهمة (لم تُطبّق في الكود — الفرق 50×) |

**تنبيه:** الحدود الفعلية في الخدمة ($5/$60) أعلى بكثير من السياسة المطلوبة ($0.10/$3). هذا تعارض يجب حسمه.

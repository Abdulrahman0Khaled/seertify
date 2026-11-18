# جرد الموارد الفعلية

**وقت القياس:** 2026-11-18T18:41Z · المصدر: `/proc`, `free`, `df`, `lscpu`, OCI metadata, systemd

## A01 — المواصفات

| البند | القيمة | الدليل |
|---|---|---|
| المعمارية | `aarch64` (ARM64) | `lscpu` |
| المعالج | Neoverse-N1 · 4 OCPU · 1 thread/core | `lscpu` |
| الذاكرة | 23 GiB (3.7 مستخدم، 19 متاح) | `free -h` |
| Swap | **لا يوجد** | `swapon --show` فارغ |
| القرص | 193 GB · مستخدم 37 GB (20%) · متاح 156 GB | `df -h /` |
| الحِمل | 0.08 / 0.12 / 0.09 — خامل عملياً | `uptime` |
| المثيل | `hermes` · `VM.Standard.A1.Flex` · me-jeddah-1 · AD-1 · FD-2 | OCI IMDS |
| العمر | منذ 2026-09-13 (2 يوم uptime بعد إعادة تشغيل) | `uptime` |

**الخلاصة:** هناك **هامش CPU حقيقي** (حمل < 0.15 على 4 أنوية) و19 GB RAM حرة — أي أن معالجة محلية خفيفة (FTS5، قواعد، تصنيف) ممكنة الآن. لا swap، لذا أي نموذج محلي كبير خطر OOM.

## A02 — المقاييس التاريخية

**غير متاح.** لا توجد قاعدة Metriq/OCI Monitoring مقروءة لنا، ولا سجل Prometheus. المتاح لحظياً فقط (`/proc/loadavg`, `vmstat`). الصلاحية المطلوبة للقراءة فقط: `read metrics` على الـtenancy + قراءة OCI Monitoring namespace.

## A03 — الخدمات المشتركة (31 خدمة قيد التشغيل)

| الخدمة | تخص Seertify؟ | ملاحظة |
|---|---|---|
| `ai-job-search` (Flask) | نعم | التطبيق |
| `keycloak` | نعم (تبعية) | 567 MB RSS |
| `zero-cost-guard` | نعم | حارس التكلفة |
| `ai-job-search-watchdog` + `-alerts` | نعم | مراقبة |
| `cloudflared-seertify` | نعم | نفق الدومين |
| `cloudflared-tunnel` | **لا** | نفق قديم/آخر |
| `getdownly` (Telegram bot) | **لا** | منتج مختلف |
| `n8n` | **لا** | أتمتة عامة (490 MB) |
| `maverick-mcp` | **لا** | MCP (151 MB) |
| `warp-svc` | **لا** | Cloudflare WARP (378 MB) |
| `hermes` (gateway) | **لا** | الوكيل نفسه (947 MB) |
| Keycloak (java) | مشترك | 567 MB |

**الفصل:** لا توجد قياسات لكل خدمة (cgroups)؛ التقدير من RSS: Seertify+Keycloak+Guard ≈ **1.2 GB** من 3.7 المستخدمة. الباقي منتجات أخرى.

## A04 — الاستهلاك والنمو

أعلى العمليات RSS: `hermes` 947MB · `keycloak` 567MB · `n8n` 490MB · `warp-svc` 378MB · `maverick-mcp` 151MB.
أكبر المجلدات: `ai-job-search` 1.8G · `zero-cost-guard` 582M · `maverick-mcp` 333M · `recovery` 160M · `keycloak` 158M.
**journald: 3.4 GB** — أكبر مصدر نمو غير مُدار. لا تدوير مخصص (logrotate يعمل لكن الحد الافتراضي 10% من القرص = 19 GB).

## A05 — المجدولات (12 مؤقتاً)

| المؤقت | التواتر | مشروع |
|---|---|---|
| `zero-cost-sync.timer` | كل 4 ساعات | Guard (يقرأ OCI Usage) |
| `hermes-platform-backup.timer` | يومي 23:30 | Seertify |
| `market-sweep.timer` | يومي 02:07 | Seertify (سوق) |
| `user-job-digest.timer` | يومي 08:00 | Seertify (بريد) |
| `unified-monitoring-agent_config_downloader` | كل 20 دقيقة | OCI |
| `apt-daily`, `dpkg-db-backup`, `logrotate`, `fwupd-refresh`, `motd-news`, `systemd-tmpfiles-clean` | نظام | لا |

**لا توجد إعادة أعمال ظاهرة**؛ لكن `zero-cost-sync` كل 4 ساعات يستهلك حصة قراءة Usage API.

## A06 — الأداء والتزامن

غير متاح تاريخياً. لحظياً: load 0.08، لا OOM في `dmesg` (لم يُفحص بعمق)، لا swap. زمن استجابة Flask غير مسجّل؛ لا metrics endpoint مجمّع.

## A07 — OCR/Embedding محلياً على ARM64

**ممكن نظرياً، غير مقيس.** الذاكرة الحرة 19 GiB تكفي لنموذج embedding صغير (< 1 GB) وOCR خفيف (Tesseract). لا توجد قياسات زمن/دقة. أي benchmark يحتاج موافقة منفصلة (وهو ممنوع في هذه المرحلة).

## A08 — تأثير وكلاء التطوير

`hermes` (947 MB) و`n8n` و`maverick-mcp` تستهلك **~1.8 GB** من RAM وCPU متقطع. لا عزل cgroups. لا توجد محاسبة موارد لكل مشروع.

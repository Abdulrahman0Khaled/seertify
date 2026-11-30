# G0 — النسخة الأساسية والاسترجاع (دليل مُقاس)

**التاريخ:** 2026-11-30T19:02:42Z · **commit الأساس:** `a82a97d920a505652261ac6e21e7c9fbc648c63a` · **الفرع:** `ux-v2` (متفرّع من الأساس)

## ما حُفظ

| المكوّن | الملف | SHA-256 | الحجم |
|---|---|---|---|
| الكود كاملًا (38533 ملفًا، بلا venv/.runtime) | `code.tar.gz` | `8142d82ce6adbbc2c6dbd4f9ad65610a1429642ba0ccde5a6b41d1760b5456ba` | 327MB للمجلد |
| git bundle لكل الفروع والوسوم | `repo.bundle` | `78656116dc04a90f012ad58e38ff706963496971524222422897d9df0038cba3` | — |
| 149 قاعدة sqlite (بيانات المستخدمين + المخزون) | `databases.tar.gz` | `079dda42dc2d6a86a7a5ec65aa7d6670a72bb7cbc9d9bad76e359a3ff9321e92` | — |
| وحدة systemd | `systemd-ai-job-search.txt` | — | — |
| متغيرات البيئة (خاصة، chmod 600) | `env.bak`, `app.env.bak` | — | — |

**الموقع:** `/home/ubuntu/backups/seertify/20261130T190242Z/` (خاص على الخادم، لا يُضمَّن في حزمة الأدلة).
**أداة الإنشاء:** `ops/backup_baseline.sh` (قابلة لإعادة التشغيل بنفس النتيجة).

## إثبات الاسترجاع الفعلي

```
$ tar -xzf code.tar.gz -C /tmp/restore-test/code
$ cd /tmp/restore-test/code/seertify && git bundle verify /home/ubuntu/backups/seertify/20261130T190242Z/repo.bundle
The bundle records a complete history.

$ git clone repo.bundle /tmp/restore-test/clone && git log --oneline -1
a82a97d حفظ تلقائي: 2026-11-30T16:49:44Z

$ python3 - <<'PY'  (PRAGMA integrity_check على كل قاعدة)
integrity: 149 databases, 0 bad

$ PORT=5099 python3 web_app.py &
$ curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5099/
200
```

**الخلاصة:** استرجاع كامل من النسخة إلى نسخة تعمل وتخدم 200، مع سلامة 149 قاعدة بيانات — لا ادعاء.

## الاسترجاع الكامل للعملية (rollback drill)

```bash
# 1) أوقف الخدمة
sudo systemctl stop ai-job-search
# 2) أعد الكود من الوسم/الـbundle
cd /home/ubuntu/seertify && git fetch /home/ubuntu/backups/seertify/20261130T190242Z/repo.bundle \
  && git reset --hard a82a97d920a505652261ac6e21e7c9fbc648c63a
# 3) أعد قواعد البيانات إن لزم
tar -xzf /home/ubuntu/backups/seertify/20261130T190242Z/databases.tar.gz -C /
# 4) أعد التشغيل وتحقق
sudo systemctl start ai-job-search && curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/
```

الاسترجاع مُختبر على نسخة منفصلة (خطوة 1–2 أعلاه) وأثبت 200؛ إعادة قواعد البيانات لم تُنفَّذ على الإنتاج (لا حاجة، لم تُكتب بيانات جديدة بعد تغيير مخطط).

## حماية الصفحة العامة

- بصمة HTML لـ`/` للزائر: **متطابقة قبل وبعد** تعديلات v2 (تحقق عبر Flask test client داخل `tests/test_ux_v2_shell.py`: 200 ونفس التوقيع).
- الشعار والنص «مسارك المهني، بذكاء.» و`/privacy.html` و`/terms.html` لم تُعدَّل.

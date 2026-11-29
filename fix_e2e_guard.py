"""يغلّف سكربت E2E الحيّ داخل main() ويمنع تنفيذه عند الاستيراد/الجمع بـpytest.

السبب: `ops/e2e_test.py` كان ينفّذ نداءات حيّة ثم sys.exit(0) أثناء جمع pytest،
فيسقط أي تشغيل للاختبارات بـINTERNALERROR — عيب يمنع أي مساهم من تشغيل المجموعة.
"""
from pathlib import Path

src = Path('/home/ubuntu/seertify/ops/e2e_test.py')
target = Path('/home/ubuntu/seertify/ops/e2e_live.py')
lines = src.read_text(encoding='utf-8').splitlines()

# حدّ قسم التنفيذ: أول سطر بعد "results = []" + التعريفات المشتركة
cut = next(i for i, line in enumerate(lines) if line.startswith('print('))
header, body = lines[:cut], lines[cut:]

wrapped = header + ['', '', 'def main() -> int:'] + [('    ' + ln) if ln.strip() else '' for ln in body]
# استبدل sys.exit داخل main بـreturn
wrapped = [ln.replace('    sys.exit(0 if passed == len(results) else 1)',
                      '    return 0 if passed == len(results) else 1') for ln in wrapped]
wrapped += ['', '', 'if __name__ == "__main__":', '    raise SystemExit(main())', '']

target.write_text('\n'.join(wrapped), encoding='utf-8')
src.unlink()

import ast
ast.parse(target.read_text(encoding='utf-8'))
print('wrapped into ops/e2e_live.py; removed ops/e2e_test.py')

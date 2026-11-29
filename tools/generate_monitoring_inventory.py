"""Generate the feature/route risk inventory without importing the web app."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitoring_catalog import FEATURES, feature_for


def routes():
    result = []
    for filename in ("web_app.py", "web_observability.py", "resume_routes.py", "studio_routes.py", "studio_io_routes.py"):
        tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute) or not decorator.args:
                    continue
                kind = decorator.func.attr
                if kind not in ("route", "get", "post", "put", "delete", "patch"):
                    continue
                path = ast.literal_eval(decorator.args[0])
                feature = feature_for(path)
                if feature is None:
                    raise ValueError("Unclassified route: " + path)
                methods = next((ast.literal_eval(item.value) for item in decorator.keywords if item.arg == "methods"), None)
                methods = methods or ([kind.upper()] if kind != "route" else ["GET"])
                result.append((path, ", ".join(methods), feature.title, f"{filename}:{node.lineno}"))
    return sorted(result)


def main():
    entries = routes()
    rows = ["# جرد الوظائف ومخاطر التعطل", "",
            "هذا الجرد مولّد من مسارات المنصة والسير الذاتية والمحرر البصري، ومن سجل المخاطر في `monitoring_catalog.py`.",
            f"يشمل {len(entries)} تعريف مسار/طريقة ضمن {len(FEATURES)} عائلة وظيفية، إضافة إلى مراقبة الخدمات والموارد والمهام المجدولة الموضحة في [تصميم التشغيل](SYSTEM_RELIABILITY_AR.md).",
            "", "## الوظائف والمخاطر والتحكم", "",
            "| الوظيفة | متى قد تتعطل؟ | نطاق التأثير | التعامل والتنبيه |", "|---|---|---|---|"]
    for feature in FEATURES.values():
        rows.append(f"| {feature.title} | {feature.risks} | {feature.impact} | {feature.action} |")
    rows.extend(["", "## المسارات الفعلية", "", "كل هذه المسارات تمر بمعالجة الأخطاء المركزية؛ الطلبات غير الصحية تسجّل حادثة ورسالة آمنة للمستخدم. مسارات الصحة لا تسجل طلباً دورياً عادياً حتى لا تملأ السجلات.",
                 "", "| المسار | الطرق | الوظيفة | نقطة التنفيذ |", "|---|---|---|---|"])
    for path, methods, feature, location in entries:
        rows.append(f"| `{path}` | {methods} | {feature} | `{location}` |")
    rows.extend(["", "إعادة التوليد: `python3 tools/generate_monitoring_inventory.py`.",
                 "تتحقق الاختبارات أيضاً من تصنيف كل مسارات Flask المثبتة فعلياً، بما فيها الأصول الثابتة.", ""])
    (ROOT / "docs/SYSTEM_MONITORING_MATRIX_AR.md").write_text("\n".join(rows), encoding="utf-8")
    print(f"Inventory: {len(entries)} route declarations, {len(FEATURES)} feature families")


if __name__ == "__main__":
    main()

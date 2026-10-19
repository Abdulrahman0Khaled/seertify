#!/usr/bin/env python3
"""اختبار حيّ للجلب المباشر من تنقيب عبر البروكسي المحلي المهيأ."""
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

from app_config import load_environment  # noqa: E402
load_environment(ROOT / ".env")

import tanqeeb_search  # noqa: E402

for query in ("محاسب", "مهندس مدني"):
    items, warnings, _ = tanqeeb_search.search([query], limit=10)
    print(f"\n═══ «{query}» → {len(items)} وظيفة ═══")
    for item in items[:6]:
        print(f"  • {item['title'][:58]}")
        print(f"      الشركة: {item['company'][:40] or '—'}")
        print(f"      {item['url'][:96]}")
        if item["description"]:
            print(f"      مقتطف: {item['description'][:90]}")
    if warnings:
        print("  ⚠️", warnings)

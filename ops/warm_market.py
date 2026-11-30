"""تسخين فهرس السوق في عملية منفصلة.

خيط التسخين داخل خدمة الويب كان يستهلك GIL، فينتظر أول طلب حتى ٦٥ ثانية بينما
حسابه الحقيقي ٠٫٠٣ ثانية. التشغيل هنا في عملية مستقلة (ExecStartPost) يعطي نفس
النتيجة بلا مزاحمة على GIL.
"""
import os
import sys

sys.path.insert(0, "/home/ubuntu/seertify")
os.environ.setdefault("MARKET_DB", "/home/ubuntu/seertify/.runtime/market_corpus.sqlite3")

ROLES = (
    "Data Scientist", "Backend Engineer", "Software Engineer", "Data Analyst",
    "Cloud Architect", "DevOps Engineer", "Product Manager", "Security Analyst",
    "AI Engineer", "Machine Learning Engineer",
)


def main() -> int:
    from market_insights import MarketCorpus
    from career_engine import _fetch_market_demand
    from pathlib import Path

    corpus = MarketCorpus(Path(os.environ["MARKET_DB"]))
    warmed = 0
    for role in ROLES:
        try:
            _fetch_market_demand(role, market_corpus=corpus)
            warmed += 1
        except Exception:
            continue
    print(f"warm: {warmed}/{len(ROLES)} roles", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

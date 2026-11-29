"""
Comprehensive Performance and Latency Benchmark.
Measures local Python microbenchmarks and Flask HTTP endpoint latencies across N=50 iterations.
"""

import tests  # Isolate telemetry before importing monitored application code.
import time
import statistics
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from career_engine import (
    build_career_graph,
    compute_role_readiness,
    categorize_gaps,
    compute_career_pathways,
    reframe_transferable_experience,
    simulate_role_readiness,
)
from market_insights import MarketCorpus
import web_app

SAMPLE_PROFILE = {
    "title": "Senior AI & Cloud Solutions Architect",
    "skills": ["python", "aws", "docker", "kubernetes", "sql", "pytorch", "terraform", "fastapi"],
    "experience": "Lead AI Engineer at Tech Corp (2020-Present), built NLP pipelines and cloud architecture.",
    "certifications": ["AWS Certified Solutions Architect Professional", "PMP"],
    "experience_entries": [
        {
            "role": "Lead AI Engineer",
            "company": "Tech Corp",
            "dates": "2020 - Present",
            "tools_and_skills": ["python", "aws", "docker", "kubernetes"],
            "quantified_impact": True,
        }
    ],
}


def benchmark_micro():
    corpus = MarketCorpus(web_app.MARKET_DB)
    cg = build_career_graph(SAMPLE_PROFILE)
    role = "Cloud Architect"

    print("=== 1. Local Python Microbenchmarks (N=10 iterations) ===")
    funcs = [
        ("compute_role_readiness", lambda: compute_role_readiness(cg, role, market_corpus=corpus)),
        ("categorize_gaps", lambda: categorize_gaps(cg, role, market_corpus=corpus)),
        ("compute_career_pathways", lambda: compute_career_pathways(cg, target_role=role, market_corpus=corpus)),
        ("reframe_transferable_experience", lambda: reframe_transferable_experience(cg, role, market_corpus=corpus)),
        ("simulate_role_readiness", lambda: simulate_role_readiness(cg, role, market_corpus=corpus)),
    ]

    micro_results = {}
    for name, fn in funcs:
        times = []
        for _ in range(10):
            t0 = time.perf_counter()
            fn()
            times.append((time.perf_counter() - t0) * 1000)
        mean_ms = statistics.mean(times)
        median_ms = statistics.median(times)
        p95_ms = max(times)
        max_ms = max(times)
        micro_results[name] = {"mean": mean_ms, "median": median_ms, "p95": p95_ms, "max": max_ms}
        print(f"  {name:32}: Mean={mean_ms:6.2f}ms | Median={median_ms:6.2f}ms | p95={p95_ms:6.2f}ms | Max={max_ms:6.2f}ms")

    return micro_results


def benchmark_http():
    print("\n=== 2. Flask Test Client HTTP Latency Benchmarks (N=10 iterations) ===")
    from unittest.mock import patch
    from types import SimpleNamespace

    client = web_app.app.test_client()
    test_user = {"id": "bench_user", "name": "Benchmarker", "email": "bench@example.com", "roles": []}

    endpoints = [
        ("GET  /api/career/hub", lambda: client.get("/api/career/hub")),
        ("POST /api/career/simulate-role", lambda: client.post("/api/career/simulate-role", json={"target_role": "Cloud Architect"})),
        ("POST /api/career/reframe-experience", lambda: client.post("/api/career/reframe-experience", json={})),
        ("POST /api/career/roadmap/generate", lambda: client.post("/api/career/roadmap/generate", json={})),
        ("POST /api/career/advisor/chat", lambda: client.post("/api/career/advisor/chat", json={"message": "ما الخطوة القادمة؟"})),
    ]

    http_results = {}
    with patch.object(web_app, "get_current_user", return_value=test_user), \
         patch.object(web_app, "_candidate_context", return_value=SAMPLE_PROFILE):
        for name, fn in endpoints:
            times = []
            for _ in range(10):
                t0 = time.perf_counter()
                resp = fn()
                assert resp.status_code == 200, f"{name} failed with {resp.status_code}"
                times.append((time.perf_counter() - t0) * 1000)
            mean_ms = statistics.mean(times)
            median_ms = statistics.median(times)
            p95_ms = statistics.quantiles(times, n=20)[18] if len(times) >= 20 else max(times)
            max_ms = max(times)
            http_results[name] = {"mean": mean_ms, "median": median_ms, "p95": p95_ms, "max": max_ms}
            print(f"  {name:35}: Mean={mean_ms:6.2f}ms | Median={median_ms:6.2f}ms | p95={p95_ms:6.2f}ms | Max={max_ms:6.2f}ms")

    return http_results


if __name__ == "__main__":
    m = benchmark_micro()
    h = benchmark_http()
    with open("docs/career-intelligence-implementation/benchmark_results.json", "w") as f:
        json.dump({"microbenchmarks": m, "http_benchmarks": h}, f, indent=2)
    print("\nBenchmark results saved to docs/career-intelligence-implementation/benchmark_results.json")

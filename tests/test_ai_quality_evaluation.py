"""
tests/test_ai_quality_evaluation.py - Autonomous AI Quality & Scoring Validation
Evaluates AI & scoring engines across 8 sectors (Tech, Finance, HR, Law, Marketing, Engineering, Healthcare, Design)
with strong, average, weak, incomplete, and contradictory/stuffing CV profiles in Arabic and English.
"""

import tests  # Isolate telemetry before importing monitored application code.

import re
import unittest
from market_insights import resume_evaluation
from market_taxonomy import (
    classify_token_window_modality,
    resolve_role_family,
    extract_certifications_from_text,
    CERTIFICATIONS_CATALOG
)
from career_engine import (
    build_career_graph,
    categorize_gaps,
    compute_gap_priority,
    compute_role_readiness,
    recommend_certifications_and_projects,
    compute_career_pathways,
    simulate_role_readiness,
    reframe_transferable_experience,
    detect_certificate_saturation
)

class TestAIQualityAndScoring(unittest.TestCase):
    """Rigorous evaluation across 8 sectors and 5 CV profiles."""

    def test_sector_1_accounting_and_finance(self):
        # Mandatory hard gate: SOCPA / CPA for licensed auditor
        text = "مطلوب مدقق حسابات رئيسي. يشترط زمالة الهيئة السعودية للمحاسبين القانونيين SOCPA وخبرة 5 سنوات في IFRS."
        m = re.search(r"\bSOCPA\b", text)
        self.assertIsNotNone(m)
        modality, snippet = classify_token_window_modality(text, (m.start(), m.end()))
        self.assertEqual(modality, "required")

        # Candidate with no SOCPA
        profile = {
            "skills": ["ifrs", "accounting", "excel"],
            "certifications": [],
            "experience_years": 5,
            "career_graph": {"skills": {"ifrs": {"evidence_level": "verified_experience"}}}
        }
        readiness = compute_role_readiness(profile, "Auditor")
        # Statutory gate cap enforced
        self.assertFalse(readiness["gates_passed"])
        self.assertIn("SOCPA", readiness["gate_blockers"])
        self.assertLessEqual(readiness["readiness_score"], 58)
        self.assertEqual(readiness["fit_band"], "gap_bridging_required")

    def test_sector_2_healthcare_administration(self):
        text = "Healthcare Quality Director. Required: CPHQ certification and CBAHI accreditation experience. Desired: Master in Health Admin."
        m_cphq = re.search(r"\bCPHQ\b", text)
        self.assertIsNotNone(m_cphq)
        cphq_mod, _ = classify_token_window_modality(text, (m_cphq.start(), m_cphq.end()))
        self.assertEqual(cphq_mod, "required")

        m_mha = re.search(r"\bMaster in Health Admin\b", text, re.I)
        self.assertIsNotNone(m_mha)
        mha_mod, _ = classify_token_window_modality(text, (m_mha.start(), m_mha.end()))
        self.assertEqual(mha_mod, "preferred")

    def test_sector_3_human_resources(self):
        # Arabic HR profile
        cv_text = """
        عبدالله المطيري
        مدير مواهب وموارد بشرية
        البريد: abdullah@example.com | الجوال: 0551234567
        الخبرة المهنية:
        مدير الموارد البشرية - شركة الرياض للحلول (2021 - 2026)
        - طورت استراتيجية الاستقطاب ورفعت نسبة التوطين من 25% إلى 48% خلال عامين.
        - خفضت معدل دوران الكفاءات بنسبة 35% عبر تطبيق برامج ولاء وظيفي.
        - أتمتت مسار التوظيف باستخدام نظام ATS مما وفر 120 ساعة عمل شهرياً.
        المهارات: إدارة المواهب، نظام العمل السعودي، تقييم الأداء، استقطاب الكفاءات
        الشهادات: محترف موارد بشرية معتمد SHRM-CP
        """
        profile = {"title": "مدير الموارد البشرية", "skills": ["إدارة المواهب", "نظام العمل السعودي"]}
        parsed = {"skills": ["إدارة المواهب", "نظام العمل السعودي"], "experience_years": 5}
        eval_res = resume_evaluation(profile, parsed, cv_text)
        self.assertGreaterEqual(eval_res["score"], 80)
        dim_by_key = {d["key"]: d for d in eval_res["dimensions"]}
        self.assertGreaterEqual(dim_by_key["outcomes"]["score"], 20)
        self.assertGreaterEqual(dim_by_key["evidence"]["score"], 20)
        self.assertFalse(eval_res.get("keyword_stuffing_detected", False))

    def test_sector_4_law_and_compliance(self):
        # Law license hard gate simulation
        candidate = {"skills": ["صياغة العقود", "الاستشارات القانونية"], "certifications": []}
        sim = simulate_role_readiness(candidate, "Legal Advisor")
        self.assertIn("mandatory_gate_passed", sim)
        self.assertIsInstance(sim["readiness_score"], int)

    def test_sector_5_engineering(self):
        family = resolve_role_family("مهندس مدني")
        self.assertIsNotNone(family)
        self.assertEqual(family.canonical, "engineering_construction")

    def test_sector_6_marketing_and_growth(self):
        # Growth Hacker / Digital Marketer
        cv_text = """
        Layla Green
        Growth Marketing Specialist
        layla@example.org | +966500000000
        Experience:
        Digital Marketer at ScaleUp (2023 - 2026)
        - Scaled organic traffic by 180% using technical SEO and automated content pipelines.
        - Generated $450,000 in inbound pipeline with Google Ads ROI of 4.2x.
        Skills: SEO, SEM, Google Analytics, Copywriting, A/B Testing
        """
        profile = {"title": "Growth Marketing Specialist", "skills": ["SEO", "SEM", "Google Analytics"]}
        parsed = {"skills": ["SEO", "SEM", "Google Analytics"], "experience_years": 3}
        eval_res = resume_evaluation(profile, parsed, cv_text)
        self.assertGreaterEqual(eval_res["score"], 80)
        dim_by_key = {d["key"]: d for d in eval_res["dimensions"]}
        self.assertEqual(dim_by_key["contact"]["score"], 10)

    def test_sector_7_product_design_creative(self):
        # UI/UX Designer
        cv_text = """
        Fatima Al-Zahrani
        Senior Product Designer
        fatima@example.com
        Experience:
        Lead UI/UX Designer, FinTech Co (2022 - 2026)
        - Redesigned payment onboarding flow, reducing drop-off rate by 28%.
        - Built comprehensive Design System in Figma adopted across 14 mobile products.
        Skills: Figma, Design Systems, User Research, Wireframing, Usability Testing
        """
        profile = {"title": "Senior Product Designer", "skills": ["Figma", "Design Systems"]}
        parsed = {"skills": ["Figma", "Design Systems"], "experience_years": 4}
        eval_res = resume_evaluation(profile, parsed, cv_text)
        dim_by_key = {d["key"]: d for d in eval_res["dimensions"]}
        self.assertGreaterEqual(dim_by_key["outcomes"]["score"], 15)

    def test_sector_8_technology_contradictory_stuffing_penalty(self):
        # Misleading / Keyword-stuffed CV (25 claimed skills with 0 evidence and 0 outcomes)
        stuffed_cv = """
        John Fraud
        john@example.com
        Skills: Python, Java, C++, Rust, Go, Kubernetes, Docker, AWS, Azure, GCP, Terraform, Spark, Hadoop, Kafka, Redis, PostgreSQL, MongoDB, GraphQL, React, Angular, Vue, Next.js, PyTorch, TensorFlow, Scikit-learn
        Experience:
        IT Guy at Random Place (2025)
        - Helped in office computer work and general support.
        """
        stuffed_skills = [s.strip().lower() for s in "Python, Java, C++, Rust, Go, Kubernetes, Docker, AWS, Azure, GCP, Terraform, Spark, Hadoop, Kafka, Redis, PostgreSQL, MongoDB, GraphQL, React, Angular, Vue, Next.js, PyTorch, TensorFlow, Scikit-learn".split(",")]
        profile = {"title": "Junior IT Support", "skills": stuffed_skills}
        parsed = {"skills": stuffed_skills, "experience_years": 1}
        eval_res = resume_evaluation(profile, parsed, stuffed_cv)
        dim_by_key = {d["key"]: d for d in eval_res["dimensions"]}
        self.assertLessEqual(dim_by_key["evidence"]["score"], 8)
        self.assertGreaterEqual(len(eval_res.get("declared_only_skills", [])), 15)

    def test_weak_and_incomplete_cv(self):
        # Incomplete CV: missing contact, missing outcomes, missing dates
        weak_cv = "I am a programmer. I know some code. Hire me."
        eval_res = resume_evaluation({}, {}, weak_cv)
        self.assertLess(eval_res["score"], 45)
        dim_by_key = {d["key"]: d for d in eval_res["dimensions"]}
        self.assertEqual(dim_by_key["contact"]["score"], 0)
        self.assertEqual(dim_by_key["outcomes"]["score"], 0)

    def test_certificate_saturation_quality_check(self):
        # 6 certifications but 0 projects -> flag saturation
        graph = {
            "certifications": ["Cert A", "Cert B", "Cert C", "Cert D", "Cert E", "Cert F"],
            "projects": [],
            "experience_entries": []
        }
        sat = detect_certificate_saturation(graph)
        self.assertTrue(sat["is_saturated"])
        self.assertEqual(sat["course_count"], 6)
        self.assertEqual(sat["project_count"], 0)

    def test_epistemic_hygiene_reframing(self):
        # Reframe experience must preserve citations and not hallucinate
        graph = {
            "experience_entries": [
                {
                    "evidence_id": "ev-exp-99",
                    "role": "Data Analyst",
                    "company": "Gov Agency",
                    "tools_and_skills": ["SQL", "Analytics"],
                    "quantified_impact": True
                }
            ]
        }
        reframed = reframe_transferable_experience(graph, "Data Engineer")
        self.assertGreaterEqual(len(reframed["reframed_items"]), 1)
        item = reframed["reframed_items"][0]
        self.assertEqual(item["evidence_id"], "ev-exp-99")
        self.assertIn("ev-exp-99", item["reframed_bullet_ar"])
        self.assertIn("ev-exp-99", item["reframed_bullet_en"])

if __name__ == "__main__":
    unittest.main()


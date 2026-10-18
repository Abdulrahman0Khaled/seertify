"""
tests/test_career_intelligence.py - Automated Test Suite for Career Intelligence System

Tests covering CI-101 to CI-404 requirements:
- Unified taxonomy & 52 certifications across sectors
- Token-window modality & negation isolation in English & Arabic
- Market corpus requirement extraction & update logic
- Structured career profile graph & evidence tiers
- Multi-sector matching & 7-category gap analysis
- Deterministic career engine & roadmap persistence
"""

import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from market_insights import (
    _CERT_PATTERNS,
    MarketCorpus,
    _context_status,
    resume_evaluation,
)
from market_taxonomy import (
    CERTIFICATION_COMPILED_PATTERNS,
    CERTIFICATIONS_CATALOG,
    ROLE_FAMILIES_CATALOG,
    classify_token_window_modality,
    extract_certifications_from_text,
    resolve_role_family,
    split_into_semantic_clauses,
)


class TestCI101TaxonomyAndModality(unittest.TestCase):
    """Tests for CI-101: Unified Taxonomy & Token-Window Modality Classifier."""

    def test_acceptance_criterion_1_english_compound_negation(self):
        """
        Acceptance Criteria 1:
        'SQL and Excel are required, while CPA is not required'
        must classify SQL and Excel as 'required' and CPA as 'not_required'.
        """
        text = "SQL and Excel are required, while CPA is not required"
        # Test directly via market_taxonomy
        for skill in ("SQL", "Excel"):
            m = re.search(r"\b" + skill + r"\b", text)
            self.assertIsNotNone(m, f"Skill {skill} not found in test text")
            status, snippet = classify_token_window_modality(text, (m.start(), m.end()))
            self.assertEqual(status, "required", f"Skill {skill} should be required, got {status}")

        m_cpa = re.search(r"\bCPA\b", text)
        self.assertIsNotNone(m_cpa)
        status, snippet = classify_token_window_modality(text, (m_cpa.start(), m_cpa.end()))
        self.assertEqual(status, "not_required", f"CPA should be not_required, got {status}")

        # Test via market_insights._context_status
        for skill in ("SQL", "Excel"):
            m = re.search(r"\b" + skill + r"\b", text)
            status, _ = _context_status(text, m)
            self.assertEqual(status, "required")
        status, _ = _context_status(text, m_cpa)
        self.assertEqual(status, "not_required")

    def test_acceptance_criterion_1_arabic_compound_negation(self):
        """Arabic compound sentence with contrastive conjunction and negation."""
        text = "يشترط إتقان بايثون وSQL، بينما لا يشترط PMP"
        m_py = re.search(r"بايثون", text)
        self.assertIsNotNone(m_py)
        status, _ = classify_token_window_modality(text, (m_py.start(), m_py.end()))
        self.assertEqual(status, "required")

        m_sql = re.search(r"SQL", text)
        self.assertIsNotNone(m_sql)
        status, _ = classify_token_window_modality(text, (m_sql.start(), m_sql.end()))
        self.assertEqual(status, "required")

        m_pmp = re.search(r"PMP", text)
        self.assertIsNotNone(m_pmp)
        status, _ = classify_token_window_modality(text, (m_pmp.start(), m_pmp.end()))
        self.assertEqual(status, "not_required")

    def test_acceptance_criterion_2_certifications_catalog(self):
        """
        Acceptance Criteria 2:
        market_insights._CERT_PATTERNS must recognize Saudi and multi-sector certifications:
        SOCPA, STEP, NEBOSH, CPA, CFA, CMA, SHRM, CIPD in Arabic & English.
        """
        target_certs = ["SOCPA", "STEP", "NEBOSH", "CPA", "CFA", "CMA", "SHRM", "CIPD"]
        for cert in target_certs:
            self.assertIn(cert, _CERT_PATTERNS, f"{cert} must be defined in _CERT_PATTERNS")

        sample_text_en = (
            "Candidates must hold SOCPA fellowship, CPA or ACCA, "
            "have passed the STEP exam with 85+, possess NEBOSH IGC, "
            "and hold either CFA Level 2 or CMA. SHRM-CP or CIPD Level 5 is preferred."
        )
        for cert in target_certs:
            pattern = _CERT_PATTERNS[cert]
            self.assertTrue(pattern.search(sample_text_en), f"Pattern for {cert} failed to match English sample text")

        sample_text_ar = (
            "المتطلبات: زمالة الهيئة السعودية للمراجعين والمحاسبين (سوكبا) أو شهادة محاسب قانوني معتمد (CPA)، "
            "واجتياز اختبار ستيب (كفايات اللغة الإنجليزية)، وشهادة نيبوش للسلامة، وشهادة شيرم للموارد البشرية."
        )
        self.assertTrue(_CERT_PATTERNS["SOCPA"].search(sample_text_ar))
        self.assertTrue(_CERT_PATTERNS["CPA"].search(sample_text_ar))
        self.assertTrue(_CERT_PATTERNS["STEP"].search(sample_text_ar))
        self.assertTrue(_CERT_PATTERNS["NEBOSH"].search(sample_text_ar))
        self.assertTrue(_CERT_PATTERNS["SHRM"].search(sample_text_ar))

    def test_extract_certifications_with_modality(self):
        """Test extract_certifications_from_text returns structured metadata and modality."""
        text = "SOCPA registration is mandatory. PMP is preferred. CFA is not required."
        extracted = extract_certifications_from_text(text)
        by_canon = {e["canonical"]: e for e in extracted}

        self.assertIn("SOCPA", by_canon)
        self.assertEqual(by_canon["SOCPA"]["status"], "hard_gate")
        self.assertTrue(by_canon["SOCPA"]["is_license_gate"])

        self.assertIn("PMP", by_canon)
        self.assertEqual(by_canon["PMP"]["status"], "preferred")

        self.assertIn("CFA", by_canon)
        self.assertEqual(by_canon["CFA"]["status"], "not_required")

    def test_role_families_and_resolution(self):
        """Test resolution of common role queries to their role families."""
        self.assertGreaterEqual(len(ROLE_FAMILIES_CATALOG), 8)
        spec = resolve_role_family("Senior Accountant")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.canonical, "accounting_finance")

        spec_ar = resolve_role_family("مدير مشروع تقني")
        self.assertIsNotNone(spec_ar)
        self.assertEqual(spec_ar.canonical, "project_management")

    def test_market_corpus_record_jobs_update_cleans_skills(self):
        """Test that updating an existing job with a new description updates skills cleanly."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "test_corpus.sqlite3"
            corpus = MarketCorpus(db_path)

            job1 = {
                "id": "job-test-1",
                "portal": "freehire",
                "title": "Software Engineer",
                "company": "Acme Inc",
                "location": "Riyadh, SA",
                "description": "Python, Docker, Kubernetes required.",
                "url": "https://example.com/job1",
            }
            res1 = corpus.record_jobs([job1], fetched_at="2026-10-17T10:00:00Z")
            self.assertEqual(res1["added"], 1)

            with corpus._connect() as conn:
                row = conn.execute("SELECT skills FROM public_jobs WHERE company='Acme Inc'").fetchone()
                self.assertIsNotNone(row)
                skills_v1 = set(json.loads(row["skills"]))
                self.assertIn("python", skills_v1)
                self.assertIn("docker", skills_v1)
                self.assertIn("kubernetes", skills_v1)

            # Update job: new description replaced kubernetes with terraform and has equal or longer length
            job1_update = {
                "id": "job-test-1",
                "portal": "freehire",
                "title": "Software Engineer",
                "company": "Acme Inc",
                "location": "Riyadh, SA",
                "description": "Python, Docker, Terraform are required for this role.",
                "url": "https://example.com/job1",
            }
            res2 = corpus.record_jobs([job1_update], fetched_at="2026-10-17T11:00:00Z")
            self.assertEqual(res2["updated"], 1)

            with corpus._connect() as conn:
                row = conn.execute("SELECT skills FROM public_jobs WHERE company='Acme Inc'").fetchone()
                self.assertIsNotNone(row)
                skills_v2 = set(json.loads(row["skills"]))
                self.assertIn("python", skills_v2)
                self.assertIn("docker", skills_v2)
                self.assertIn("terraform", skills_v2)
                self.assertNotIn("kubernetes", skills_v2)



class TestCI102MarketIngestionAndBackfill(unittest.TestCase):
    """Tests for CI-102: Unify Market Ingestion Pipeline & Backfill MarketCorpus."""

    def test_backfill_from_job_archive(self):
        """Test backfill_from_job_archive populates MarketCorpus correctly."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            arch_path = Path(tmp_dir) / "test_arch.sqlite3"
            corpus_path = Path(tmp_dir) / "test_corpus.sqlite3"

            # Create mock archive
            with sqlite3.connect(arch_path) as conn:
                conn.execute("""
                    CREATE TABLE jobs (
                        job_id TEXT PRIMARY KEY, portal TEXT, title TEXT, company TEXT,
                        location TEXT, country TEXT, city TEXT, description TEXT, url TEXT,
                        posted_date TEXT, deadline TEXT, work_mode TEXT, salary TEXT,
                        skills TEXT, fit_score INTEGER, ai_score INTEGER, first_seen_at TEXT,
                        last_seen_at TEXT, seen_count INTEGER, query_text TEXT, raw TEXT
                    )
                """)
                test_jobs = [
                    ("arch-1", "freehire", "Senior Accountant", "Al Rajhi", "Riyadh, SA", "SA", "Riyadh",
                     "Must hold SOCPA fellowship and CPA. IFRS reporting required.", "https://example.com/arch1",
                     "2026-10-15", "", "onsite", "", '["ifrs", "socpa"]', 80, 85, "2026-10-15T00:00:00Z", "2026-10-16T00:00:00Z", 1, "accounting", ""),
                    ("arch-2", "linkedin", "HSE Engineer", "Aramco", "Dhahran, SA", "SA", "Dhahran",
                     "NEBOSH and OSHA required. Risk assessment expertise.", "https://example.com/arch2",
                     "2026-10-15", "", "onsite", "", '["nebosh", "osha"]', 85, 90, "2026-10-15T00:00:00Z", "2026-10-16T00:00:00Z", 1, "hse", ""),
                ]
                conn.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", test_jobs)

            corpus = MarketCorpus(corpus_path)
            stats = corpus.backfill_from_job_archive(arch_path)
            self.assertEqual(stats["added"], 2)

            with corpus._connect() as conn:
                count = conn.execute("SELECT count(*) FROM public_jobs").fetchone()[0]
                self.assertEqual(count, 2)
                row_socpa = conn.execute("SELECT * FROM public_jobs WHERE title='Senior Accountant'").fetchone()
                self.assertIsNotNone(row_socpa)
                self.assertIn("socpa", json.loads(row_socpa["skills"]))

    def test_live_market_corpus_volume_and_certifications(self):
        """
        Acceptance Criteria for CI-102:
        1. Total jobs in .runtime/market_corpus.sqlite3 >= 2984.
        2. Certifications (STEP, CPA, NEBOSH, SOCPA, PMP) present in corpus.
        """
        corpus = MarketCorpus(".runtime/market_corpus.sqlite3")
        with corpus._connect() as conn:
            count = conn.execute("SELECT count(*) FROM public_jobs").fetchone()[0]
            self.assertGreaterEqual(count, 2984, f"Corpus jobs should be >= 2984, got {count}")

        # Check that top certifications exist across public_jobs descriptions
        with corpus._connect() as conn:
            rows = conn.execute("SELECT description FROM public_jobs").fetchall()
            all_text = " ".join(r["description"] for r in rows if r["description"])
            for cert in ("PMP", "CPA", "NEBOSH", "SOCPA"):
                pattern = _CERT_PATTERNS[cert]
                self.assertTrue(pattern.search(all_text), f"Certification {cert} must be present in market corpus descriptions")

        # Verify STEP pattern precision (REM-101): no false positives on regular English "step"
        step_pattern = _CERT_PATTERNS["STEP"]
        self.assertIsNone(step_pattern.search("The final step is a video interview with our team."))
        self.assertIsNone(step_pattern.search("Complex multi-step workflows require coordination."))
        self.assertIsNotNone(step_pattern.search("يشترط اجتياز اختبار ستيب بدرجة لا تقل عن 80"))
        self.assertIsNotNone(step_pattern.search("Valid STEP exam score is required."))


class TestCI103CareerGraphAndStructuredEntities(unittest.TestCase):
    """Tests for CI-103: Preserve Structured CV Entities & Build career_graph."""

    def test_acceptance_criteria_career_graph_tiers_and_recency(self):
        """
        Acceptance Criteria 1 & 2:
        - Experience in 2023-Present with skills -> evidence_tier='verified_experience', recency=1.0
        - Skills with quantified metric in bullet -> evidence_tier='verified_impact'
        - Skill only declared in Skills section -> evidence_tier='declared_only', recency=0.50
        - Certification 'PMP' preserved in certifications
        """
        from career_engine import build_career_graph
        from web_app import apply_cv_to_profile

        parsed_cv = {
            "title": "Senior Project Manager",
            "experience_years": 5,
            "skills": ["python", "agile", "kubernetes", "photoshop"],
            "certifications": [{"name": "PMP", "issuer": "PMI", "year": "2023"}],
            "experience_entries": [
                {
                    "title": "Project Lead",
                    "company": "Tech Corp",
                    "start": "2023",
                    "end": "Present",
                    "current": True,
                    "bullets": [
                        "Led migration of legacy systems to agile framework",
                        "Automated data pipeline using python, cutting processing time by 45%",
                    ],
                }
            ],
            "projects": [
                {
                    "name": "Cloud DevOps",
                    "description": "Deployed microservices cluster on kubernetes",
                }
            ],
            "skill_counts": {"python": 3, "agile": 2, "kubernetes": 1, "photoshop": 1},
            "extraction_quality": "high",
        }

        profile = apply_cv_to_profile({}, parsed_cv)

        # 1. Verify structured entities are preserved
        self.assertIn("PMP", profile["certifications"])
        self.assertEqual(len(profile["experience_entries"]), 1)
        self.assertEqual(profile["experience_entries"][0]["company"], "Tech Corp")
        self.assertEqual(len(profile["structured_projects"]), 1)

        # 2. Verify career_graph
        cg = profile.get("career_graph")
        self.assertIsNotNone(cg, "career_graph must be generated")
        self.assertEqual(cg["seniority_band"], "mid")
        self.assertEqual(cg["years_experience"], 5)

        by_skill = {item["skill"].lower(): item for item in cg["skill_matrix"]}

        # 'python' has a quantified bullet ('cutting processing time by 45%') -> verified_impact, recency 1.0
        self.assertIn("python", by_skill)
        self.assertEqual(by_skill["python"]["evidence_tier"], "verified_impact")
        self.assertEqual(by_skill["python"]["recency"], 1.0)
        self.assertIn("Project Lead", by_skill["python"]["roles_used"])

        # 'agile' has bullet mention without numbers -> verified_experience, recency 1.0
        self.assertIn("agile", by_skill)
        self.assertEqual(by_skill["agile"]["evidence_tier"], "verified_experience")
        self.assertEqual(by_skill["agile"]["recency"], 1.0)

        # 'kubernetes' has project mention -> verified_experience
        self.assertIn("kubernetes", by_skill)
        self.assertEqual(by_skill["kubernetes"]["evidence_tier"], "verified_experience")

        # 'photoshop' was only declared in skills -> canonical 'adobe-photoshop', declared_only, recency 0.50
        self.assertIn("adobe-photoshop", by_skill)
        self.assertEqual(by_skill["adobe-photoshop"]["evidence_tier"], "declared_only")
        self.assertEqual(by_skill["adobe-photoshop"]["recency"], 0.50)
        self.assertEqual(len(by_skill["adobe-photoshop"]["roles_used"]), 0)



class TestCI104MultiSectorJobMatch(unittest.TestCase):
    """Unit tests for CI-104: De-biased evaluate_job_match across sectors with modality weighting."""

    def test_accounting_job_matching_and_negation_exclusion(self):
        """Test accounting job extracts domain skills, honors modality, and excludes negated skills."""
        title = "Senior Accountant"
        company = "Al-Rajhi Capital"
        desc = (
            "We are looking for a Senior Accountant in Riyadh.\n"
            "Requirements:\n"
            "- Bachelor degree in Accounting or Finance.\n"
            "- Minimum 4 years experience in financial reporting and general ledger.\n"
            "- In-depth knowledge of IFRS standards and VAT regulations is required.\n"
            "- SOCPA certification is required.\n"
            "- Advanced Excel skills are essential.\n"
            "- Power BI experience is preferred.\n"
            "- Python programming is not required.\n"
        )
        profile = {
            "title": "Senior Accountant",
            "skills": ["ifrs", "vat", "accounting", "financial-reporting", "excel"],
            "certifications": ["SOCPA"],
            "experience_years": 5,
            "location": "Riyadh, Saudi Arabia",
        }
        fit = web_app.evaluate_job_match(title, company, desc, [], profile, job_location="Riyadh, Saudi Arabia")

        # 1. Verification of score and fit band
        self.assertIsNotNone(fit["score"])
        self.assertGreaterEqual(fit["score"], 70)
        self.assertIn(fit["fit_band"], ["Strong Fit", "Good Fit"])

        # 2. Negated skill must NEVER appear in missing_skills
        self.assertNotIn("python", fit["missing_skills"])
        self.assertNotIn("python", fit["missing_required"])
        self.assertNotIn("python", fit["missing_preferred"])

        # 3. Matched skills must include accounting skills and SOCPA
        self.assertIn("ifrs", fit["matched_skills"])
        self.assertIn("SOCPA", fit["matched_skills"])
        self.assertIn("excel", fit["matched_skills"])

        # 4. Modality separation: Power BI is preferred
        self.assertIn("power-bi", fit["missing_preferred"])
        self.assertNotIn("power-bi", fit["missing_required"])

        # 5. Gate warnings should be empty (candidate has 5y exp and SOCPA)
        self.assertEqual(len(fit["gate_warnings"]), 0)

    def test_hr_recruitment_job_matching(self):
        """Test HR specialist job matching accurately identifies talent acquisition skills and role family."""
        title = "Talent Acquisition Specialist"
        company = "Bupa Arabia"
        desc = (
            "Requirements:\n"
            "- Experience in full-cycle recruitment and talent acquisition.\n"
            "- Solid knowledge of Saudi labor law and onboarding processes.\n"
            "- CIPD or SHRM certification is preferred."
        )
        profile = {
            "title": "HR Generalist",
            "skills": ["recruitment", "talent-acquisition", "onboarding"],
            "experience_years": 3,
        }
        fit = web_app.evaluate_job_match(title, company, desc, [], profile)
        self.assertIsNotNone(fit["score"])
        self.assertIn("recruitment", fit["matched_skills"])
        self.assertIn("onboarding", fit["matched_skills"])
        # HR Specialist and HR Generalist share hr_recruitment family -> career_score >= 80
        self.assertGreaterEqual(fit["career_score"], 80)
        # SHRM or CIPD in preferred
        self.assertTrue(any(c in fit["missing_preferred"] for c in ["SHRM", "CIPD"]))

    def test_safety_hse_gate_warning_when_license_missing(self):
        """Test HSE safety job triggers gate warning if mandatory NEBOSH/OSHA is missing."""
        title = "Health and Safety Officer"
        company = "Red Sea Global"
        desc = (
            "Requirements:\n"
            "- NEBOSH International General Certificate is strictly mandatory.\n"
            "- Practical risk assessment and incident investigation skills.\n"
            "- Minimum 5 years of experience."
        )
        profile_without_nebosh = {
            "title": "Safety Coordinator",
            "skills": ["risk-assessment"],
            "certifications": [],
            "experience_years": 2,
        }
        fit = web_app.evaluate_job_match(title, company, desc, [], profile_without_nebosh)

        # NEBOSH must be in missing_required and trigger a gate warning
        self.assertIn("NEBOSH", fit["missing_required"])
        self.assertTrue(any("NEBOSH" in w for w in fit["gate_warnings"]))
        # Experience gap warning: required 5y vs candidate 2y (diff 3y)
        self.assertTrue(any("فارق سنوات الخبرة" in w or "خبرة" in w for w in fit["gate_warnings"]))

    def test_marketing_growth_job_matching(self):
        """Test digital marketing matching across modern digital skills."""
        title = "Digital Marketing Specialist"
        company = "HungerStation"
        desc = (
            "Requirements:\n"
            "- Search engine optimization (SEO) and content marketing.\n"
            "- Google Analytics and social media marketing.\n"
            "- Graphic design is not required.\n"
        )
        profile = {
            "title": "Marketing Executive",
            "skills": ["seo", "content-marketing", "social-media-marketing"],
            "experience_years": 3,
        }
        fit = web_app.evaluate_job_match(title, company, desc, [], profile)
        self.assertIn("seo", fit["matched_skills"])
        self.assertIn("content-marketing", fit["matched_skills"])
        # Graphic design was negated -> must not be missing
        self.assertNotIn("graphic-design", fit["missing_skills"])

    def test_legal_compliance_job_matching(self):
        """Test legal and compliance job matching."""
        title = "Corporate Legal Counsel"
        company = "STC"
        desc = (
            "Requirements:\n"
            "- Drafting commercial contracts and corporate governance.\n"
            "- Regulatory compliance and legal advisory.\n"
            "- Litigation is not required."
        )
        profile = {
            "title": "Legal Counsel",
            "skills": ["compliance", "corporate-law", "legal-research"],
            "experience_years": 6,
        }
        fit = web_app.evaluate_job_match(title, company, desc, [], profile)
        self.assertIn("compliance", fit["matched_skills"])
        self.assertNotIn("litigation", fit["missing_skills"])


class TestCI105BilingualResumeEvaluation(unittest.TestCase):
    """Unit tests for CI-105: 6-Dimension Bilingual (AR/EN) Evidence Rubric."""

    def test_arabic_cv_evaluation_fair_and_accurate(self):
        """Test that a 100% Arabic CV receives accurate, fair scores in outcomes and evidence."""
        cv_text_ar = """
محمد الشمري
كبير مهندسي البرمجيات
mohammed@example.com | +966555123456 | الرياض، المملكة العربية السعودية

النبذة المهنية
مهندس برمجيات ذو خبرة 5 سنوات في بناء المنصات السحابية وتطوير الأنظمة عالية التوافر وقواعد البيانات الموزعة.

الخبرات المهنية
كبير مهندسي البرمجيات في شركة الابتكار الرقمي (2022 - الآن)
- طورت معمارية الخدمات المصغرة باستخدام بايثون ودوكر مما أدى إلى خفض زمن استجابة الـ API بنسبة 40% لأكثر من 300 ألف مستخدم نشط.
- أتمتت خطوط النشر السحابي (CI/CD) باستخدام جيت مما قلل أخطاء النشر بنسبة 60% ووفر 15 ساعة عمل أسبوعياً لفريق التطوير.
- أدرت فريقاً هندسياً مكوناً من 6 مطورين لتسليم مشروع التحول الرقمي وقواعد بيانات بوستجريس قبل الموعد بـ 3 أسابيع.

المهارات
بايثون، دوكر، كوبرنيتس، ميكروسيرفس، جيت، بوستجريس

التعليم
بكالوريوس علوم الحاسب، جامعة الملك فهد للبترول والمعادن (2020)
"""
        parsed = {
            "title": "كبير مهندسي البرمجيات",
            "skills": ["python", "docker", "kubernetes", "microservices", "git", "postgresql"],
            "experience_years": 5,
        }
        profile = {
            "title": "كبير مهندسي البرمجيات",
            "skills": parsed["skills"],
            "experience_years": 5,
            "location": "الرياض، المملكة العربية السعودية",
        }
        result = resume_evaluation(profile, parsed, cv_text_ar)

        # 1. Verification of overall score
        self.assertIsNotNone(result["score"])
        self.assertGreaterEqual(result["score"], 85)

        # 2. Dimensions verification
        dim_by_key = {d["key"]: d for d in result["dimensions"]}

        # Outcomes: 3 strong bullets with Arabic action verbs (طورت, أتمتت, أدرت) and metrics (40%, 300 ألف, 60%, 15 ساعة, 6 مطورين, 3 أسابيع)
        self.assertIn("outcomes", dim_by_key)
        self.assertEqual(dim_by_key["outcomes"]["score"], 25)
        self.assertEqual(dim_by_key["outcomes"]["maximum"], 25)

        # Evidence: dated Arabic experience lines and evidenced skills
        self.assertIn("evidence", dim_by_key)
        self.assertGreaterEqual(dim_by_key["evidence"]["score"], 20)

        # Structure & Contact
        self.assertEqual(dim_by_key["contact"]["score"], 10)
        self.assertGreaterEqual(dim_by_key["sections"]["score"], 12)

    def test_keyword_stuffing_penalized_in_evidence_ratio(self):
        """Test that CV stuffing 25+ skills with no experience backing drops Evidence score sharply."""
        stuffed_skills = [
            "python", "docker", "kubernetes", "aws", "azure", "gcp", "react", "vue",
            "angular", "node.js", "rust", "c++", "java", "spring", "ruby", "php",
            "swift", "kotlin", "terraform", "kafka", "graphql", "redis", "mongodb",
            "postgresql", "elasticsearch"
        ]
        cv_text = """
Jane Doe
jane@example.com | Riyadh

Summary
Junior developer looking for opportunities.

Experience
Junior Programmer at Acme (2023 - Present)
- Assisted with writing simple python scripts and minor bug fixes.

Skills
Python, Docker, Kubernetes, AWS, Azure, GCP, React, Vue, Angular, Node.js, Rust, C++, Java, Spring, Ruby, PHP, Swift, Kotlin, Terraform, Kafka, GraphQL, Redis, MongoDB, PostgreSQL, Elasticsearch

Education
Bachelor of Computer Science (2023)
"""
        parsed = {
            "title": "Junior Developer",
            "skills": stuffed_skills,
            "experience_years": 1,
        }
        profile = {
            "title": "Junior Developer",
            "skills": stuffed_skills,
            "experience_years": 1,
        }
        result = resume_evaluation(profile, parsed, cv_text)

        dim_by_key = {d["key"]: d for d in result["dimensions"]}

        # Evidence score must drop heavily (<= 8 out of 25) due to keyword stuffing
        self.assertIn("evidence", dim_by_key)
        self.assertLessEqual(dim_by_key["evidence"]["score"], 8)
        self.assertIn("Evidence-to-Claim", dim_by_key["evidence"]["finding"])

        # Declared only skills list must be populated
        self.assertGreaterEqual(len(result["declared_only_skills"]), 15)

    def test_missing_cv_text_returns_unknown_gracefully(self):
        """Test that empty or None text gracefully flags unknown dimensions with score=None."""
        result = resume_evaluation({}, {}, "")
        self.assertIsNone(result["score"])
        self.assertFalse(result["text_available"])
        for d in result["dimensions"]:
            self.assertEqual(d["status"], "unknown")
            self.assertIsNone(d["score"])


class TestPhase1RemediationSuite(unittest.TestCase):
    """Rigorous verification suite for Phase 1 Independent Audit Remediation (REM-101 to REM-116)."""

    def test_rem_101_step_regex_precision(self):
        from market_taxonomy import CERTIFICATIONS_CATALOG
        step_pat = re.compile(CERTIFICATIONS_CATALOG["STEP"].pattern, re.IGNORECASE)
        # Adversarial false positive tests
        self.assertIsNone(step_pat.search("The final step is a video interview."))
        self.assertIsNone(step_pat.search("Multi-step pipeline transformations."))
        self.assertIsNone(step_pat.search("Step into our new office."))
        self.assertIsNone(step_pat.search("Next steps will be communicated via email."))
        # True positive tests
        self.assertIsNotNone(step_pat.search("يشترط اجتياز اختبار ستيب بدرجة 85"))
        self.assertIsNotNone(step_pat.search("شهادة كفايات اللغة الإنجليزية مطلوبة"))
        self.assertIsNotNone(step_pat.search("Valid STEP exam score is required"))
        self.assertIsNotNone(step_pat.search("STEP test required"))

    def test_rem_102_career_graph_matrix_and_certs_in_matching(self):
        from web_app import evaluate_job_match
        profile = {
            "title": "Data Engineer",
            "career_graph": {
                "skill_matrix": [
                    {"skill": "python", "evidence_tier": "verified_impact"},
                    {"skill": "spark", "evidence_tier": "verified_experience"},
                ],
                "certifications": [{"name": "AWS Solutions Architect", "year": "2023"}],
            },
            "experience_years": 4,
        }
        fit = evaluate_job_match("Data Engineer", "Tech", "Requirements: Python, Spark, and AWS Solutions Architect.", [], profile)
        self.assertIn("python", fit["matched_skills"])
        self.assertIn("spark", fit["matched_skills"])
        self.assertIn("AWS Solutions Architect", fit["matched_skills"])

    def test_rem_103_arabic_experience_evidence_and_recency(self):
        from career_engine import build_career_graph
        profile = {
            "skills": ["python", "docker"],
            "experience_entries": [
                {
                    "title": "مهندس برمجيات",
                    "company": "تقنية",
                    "end": "2024",
                    "bullets": [
                        "طورت منصة بيانات باستخدام بايثون وخفضت زمن الاستجابة بنسبة 30%",
                        "نشرت بيئات دوكر على الخوادم",
                    ],
                }
            ],
        }
        cg = build_career_graph(profile)
        py = [s for s in cg["skill_matrix"] if s["skill"] == "python"][0]
        dk = [s for s in cg["skill_matrix"] if s["skill"] == "docker"][0]
        self.assertEqual(py["evidence_tier"], "verified_impact")
        self.assertEqual(py["recency"], 1.0)
        self.assertEqual(dk["evidence_tier"], "verified_experience")
        self.assertEqual(dk["recency"], 1.0)

    def test_rem_104_and_115_certifications_catalog_integrity(self):
        from market_taxonomy import CERTIFICATIONS_CATALOG
        from market_insights import CERTIFICATION_PATTERNS
        self.assertEqual(len(CERTIFICATIONS_CATALOG), 52)
        self.assertEqual(len(CERTIFICATION_PATTERNS), 52)
        self.assertIn("CBAP", CERTIFICATIONS_CATALOG)
        self.assertIn("SOCPA", CERTIFICATIONS_CATALOG)
        self.assertIn("NEBOSH", CERTIFICATIONS_CATALOG)

    def test_rem_105_role_families_catalog_and_acronym_resolution(self):
        from market_taxonomy import ROLE_FAMILIES_CATALOG, resolve_role_family
        self.assertEqual(len(ROLE_FAMILIES_CATALOG), 18)
        # Check all adjacent families exist
        for key, fam in ROLE_FAMILIES_CATALOG.items():
            for adj in fam.adjacent_families:
                self.assertIn(adj, ROLE_FAMILIES_CATALOG, f"Missing adjacent family: {adj} referenced in {key}")
        # Test acronym boundaries (IT != Security, IT -> it_systems)
        fam_it = resolve_role_family("IT Specialist")
        self.assertIsNotNone(fam_it)
        self.assertEqual(fam_it.canonical, "it_systems")
        fam_ai = resolve_role_family("Lead AI Engineer")
        self.assertIsNotNone(fam_ai)
        self.assertEqual(fam_ai.canonical, "data_ai")

    def test_rem_106_modality_adversarial_patterns(self):
        from market_taxonomy import classify_token_window_modality
        # Negation with Arabic
        text1 = "الشهادة المهنية لا يشترط توفرها عند التقديم"
        mod1, _ = classify_token_window_modality(text1, (0, 16))
        self.assertEqual(mod1, "not_required")

        # Negation lookback
        text2 = "Driver license is not required for this remote role"
        mod2, _ = classify_token_window_modality(text2, (0, 14))
        self.assertEqual(mod2, "not_required")

        # Preferred in parentheses
        text3 = "Requirements: Python. (Docker is a plus)"
        span_dock = (text3.index("Docker"), text3.index("Docker") + 6)
        mod3, _ = classify_token_window_modality(text3, span_dock)
        self.assertEqual(mod3, "preferred")

        # Contrastive "not only X but Y"
        text4 = "We require not only basic SQL but advanced Python programming"
        span_py = (text4.index("Python"), text4.index("Python") + 6)
        mod4, _ = classify_token_window_modality(text4, span_py)
        self.assertEqual(mod4, "required")

    def test_rem_107_and_114_calendar_years_not_counted_as_outcomes(self):
        from market_insights import QUANTIFIED_METRICS
        from career_engine import QUANTIFIED_OUTCOME_RE
        sample = "Worked from 2020 to 2024 at Acme Corp"
        self.assertIsNone(QUANTIFIED_METRICS.search(sample))
        self.assertIsNone(QUANTIFIED_OUTCOME_RE.search(sample))
        # Quantified outcome must match
        quant = "Increased throughput by 35% and saved $50,000"
        self.assertIsNotNone(QUANTIFIED_METRICS.search(quant))
        self.assertIsNotNone(QUANTIFIED_OUTCOME_RE.search(quant))

    def test_rem_108_ats_readability_with_assess_extraction_quality(self):
        from market_insights import resume_evaluation
        cv_text = "Corrupted text \ufffd (cid:123) broken stream"
        res = resume_evaluation({}, {}, cv_text)
        read_dim = [d for d in res["dimensions"] if d["key"] == "readability"][0]
        self.assertEqual(read_dim["score"], 0)

    def test_rem_109_unified_skill_taxonomy_structure(self):
        from market_taxonomy import UNIFIED_SKILL_TAXONOMY
        self.assertGreaterEqual(len(UNIFIED_SKILL_TAXONOMY), 30)
        for name, spec in UNIFIED_SKILL_TAXONOMY.items():
            self.assertTrue(hasattr(spec, "sector"))
            self.assertTrue(hasattr(spec, "skill_type"))
            self.assertTrue(hasattr(spec, "learnability"))
            self.assertIn(spec.learnability, ("fast_learnable", "moderate", "deep_experiential"))

    def test_rem_110_mandatory_gate_cap_score_and_band(self):
        from web_app import evaluate_job_match
        fit = evaluate_job_match(
            "Senior Accountant", "Bank",
            "Requirements: IFRS, VAT, Excel, financial reporting. Must hold valid SOCPA license (mandatory).",
            [],
            {"title": "Senior Accountant", "skills": ["ifrs", "vat", "excel", "financial-reporting"], "certifications": [], "experience_years": 6}
        )
        self.assertLessEqual(fit["score"], 58)
        self.assertNotEqual(fit["fit_band"], "Strong Fit")
        self.assertTrue(any("SOCPA" in w for w in fit["gate_warnings"]))

    def test_rem_111_backfill_url_fallback(self):
        from market_insights import MarketCorpus
        import tempfile, os, sqlite3
        with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tf:
            db_path = tf.name
        try:
            corpus = MarketCorpus(db_path)
            with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as af:
                arch_path = af.name
            with sqlite3.connect(arch_path) as conn:
                conn.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, portal TEXT, title TEXT, company TEXT, description TEXT, location TEXT, url TEXT, skills TEXT, date TEXT, deadline TEXT)")
                conn.execute("INSERT INTO jobs VALUES ('j1', 'bayt', 'Dev', 'Co', 'Needs python and docker', 'Riyadh', '', '[]', '2024-01-01', '')")
            imported = corpus.backfill_from_job_archive(arch_path)
            self.assertEqual(imported["added"], 1)
            with corpus._connect() as conn:
                row = conn.execute("SELECT url, skills FROM public_jobs").fetchone()
                self.assertIsNotNone(row)
                self.assertTrue(row["url"].startswith("https://archive.local.invalid/bayt/j1"))
                skills = json.loads(row["skills"])
                self.assertIn("python", skills)
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)
            if os.path.exists(arch_path):
                os.unlink(arch_path)

    def test_rem_113_apply_cv_to_profile_stale_cleanup_and_undated_recency(self):
        from web_app import apply_cv_to_profile
        from career_engine import build_career_graph
        p1 = apply_cv_to_profile({}, {"title": "SWE", "ai": {"field": "Software"}})
        self.assertEqual(p1.get("ai_enrichment"), {"field": "Software"})
        p2 = apply_cv_to_profile(p1, {"title": "Accountant"})
        self.assertEqual(p2.get("ai_enrichment"), {})
        # Undated entry recency
        cg = build_career_graph({"skills": ["python"], "experience_entries": [{"title": "Dev", "company": "Co"}]})
        entry = cg["experience_entries"][0]
        self.assertEqual(entry["recency_score"], 0.80)
        self.assertEqual(entry.get("recency_warning"), "undated_entry_defaulted_to_0.80")


class TestPhase2And3IntelligenceSuite(unittest.TestCase):
    """Unit tests for Phase 2 & 3: Gap Engine, Pathways, Roadmap, Simulator, and Reframer."""

    def setUp(self):
        self.candidate = {
            "title": "Data Analyst",
            "skills": ["python", "sql", "excel"],
            "experience_years": 3,
            "work_history": [
                {
                    "role": "Data Analyst",
                    "company": "STC",
                    "start_year": 2022,
                    "end_year": 2024,
                    "quantified_impact": True,
                    "evidence_id": "ev-stc-01",
                    "tools_and_skills": ["python", "sql"],
                    "bullets": ["Increased ETL pipeline reliability by 35% using python [ev-stc-01]"],
                }
            ],
            "education_and_certifications": [
                {"title": "B.Sc. Computer Science", "type": "degree", "year": 2021}
            ],
            "portfolio_projects": [
                {"title": "Customer Churn Model", "tech_stack": ["python", "pandas", "scikit-learn"], "evidence_id": "ev-proj-01"}
            ],
        }

    def test_ci_201_gap_categorization_and_priority(self):
        from career_engine import build_career_graph, categorize_gaps, compute_gap_priority, compute_role_readiness
        cg = build_career_graph(self.candidate)
        gaps_result = categorize_gaps(cg, "Machine Learning Engineer")
        self.assertIn("gaps", gaps_result)
        self.assertIn("breakdown_by_category", gaps_result)
        # Check priority formula: deterministic formula score in [0, 100]
        p_val = compute_gap_priority(0.5, "must_have", "G1")
        self.assertEqual(p_val, 50.5)
        readiness = compute_role_readiness(cg, "Machine Learning Engineer")
        self.assertIn("readiness_score", readiness)
        self.assertIn("fit_band", readiness)
        self.assertIsInstance(readiness["readiness_score"], int)

    def test_ci_202_recommender_certifications_and_projects(self):
        from career_engine import build_career_graph, recommend_certifications_and_projects
        cg = build_career_graph(self.candidate)
        recs = recommend_certifications_and_projects(cg, "Data Scientist")
        self.assertIn("certifications", recs)
        self.assertIn("proof_projects", recs)
        self.assertTrue(len(recs["proof_projects"]) >= 1)
        for proj in recs["proof_projects"]:
            self.assertIn("project_name_ar", proj)
            self.assertIn("recommended_tech_stack", proj)

    def test_ci_301_four_career_pathways(self):
        from career_engine import build_career_graph, compute_career_pathways
        cg = build_career_graph(self.candidate)
        pathways = compute_career_pathways(cg, target_role="Data Scientist")
        self.assertIn("current_fit", pathways)
        self.assertIn("adjacent_pivot", pathways)
        self.assertIn("vertical_progression", pathways)
        self.assertIn("bridge_role", pathways)
        self.assertEqual(pathways["current_fit"]["pathway_type"], "current_fit")
        self.assertEqual(pathways["adjacent_pivot"]["pathway_type"], "adjacent_pivot")
        self.assertEqual(pathways["vertical_progression"]["pathway_type"], "vertical_upgrade")
        self.assertEqual(pathways["bridge_role"]["pathway_type"], "bridge_role")

    def test_ci_302_roadmap_lifecycle(self):
        from career_engine import build_career_graph, categorize_gaps, compute_role_readiness
        from career_roadmap import CareerIntelligenceStore
        import tempfile, os

        with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tf:
            db_path = tf.name
        try:
            store = CareerIntelligenceStore(db_path)
            cg = build_career_graph(self.candidate)
            gaps = categorize_gaps(cg, "Data Scientist")
            readiness = compute_role_readiness(cg, "Data Scientist")
            roadmap = store.generate_and_save_roadmap("user-test", "Data Scientist", readiness["readiness_score"], gaps)

            self.assertIsNotNone(roadmap["id"])
            self.assertGreaterEqual(len(roadmap["milestones"]), 1)
            # Retrieve active roadmap
            active = store.get_active_roadmap("user-test")
            self.assertEqual(active["id"], roadmap["id"])
            # Update milestone status
            first_m = active["milestones"][0]
            update = store.update_milestone_status("user-test", first_m["id"], "completed")
            self.assertEqual(update["status"], "completed")
            self.assertTrue(update["completed_at"])
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)

    def test_ci_304_instant_simulator(self):
        from career_engine import build_career_graph, simulate_role_readiness
        cg = build_career_graph(self.candidate)
        sim = simulate_role_readiness(cg, "Machine Learning Engineer", location="Riyadh")
        self.assertEqual(sim["target_role"], "Machine Learning Engineer")
        self.assertEqual(sim["location"], "Riyadh")
        self.assertIn("readiness_score", sim)
        self.assertIn("fit_band", sim)
        self.assertIn("readiness_judgment_ar", sim)
        self.assertIn("fastest_3_steps", sim)
        self.assertTrue(sim["mandatory_gate_passed"])

    def test_ci_305_transferable_experience_reframer(self):
        from career_engine import build_career_graph, reframe_transferable_experience
        cg = build_career_graph(self.candidate)
        res = reframe_transferable_experience(cg, "Machine Learning Engineer")
        self.assertEqual(res["target_role"], "Machine Learning Engineer")
        self.assertGreaterEqual(res["total_reframed"], 1)
        for item in res["reframed_items"]:
            self.assertTrue(item["evidence_id"].startswith("ev-"))
            self.assertIn("reframed_bullet_ar", item)
            self.assertIn("reframed_bullet_en", item)
            self.assertIn(item["evidence_id"], item["reframed_bullet_ar"])
            self.assertIn(item["evidence_id"], item["reframed_bullet_en"])


class TestPhase4AdvancedIntelligenceSuite(unittest.TestCase):
    """Unit tests for Phase 4: Grounded Advisor, Outcome Loop, Saturation Detector & QA."""

    def test_ci_401_advisor_chat_session_and_fallback(self):
        from career_roadmap import CareerIntelligenceStore
        from web_app import _deterministic_advisor_reply
        import tempfile, os

        with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tf:
            db_path = tf.name
        try:
            store = CareerIntelligenceStore(db_path)
            sess = store.get_or_create_advisor_session("user-adv-test", "Data Engineer")
            self.assertTrue(sess["id"].startswith("adv-"))

            # Multi-turn interaction
            store.append_advisor_message(sess["id"], "user", "كيف أرفع جاهزيتي؟")
            store.append_advisor_message(sess["id"], "assistant", "يمكنك سد فجوات SQL و Spark")
            store.append_advisor_message(sess["id"], "user", "ما هو أفضل مسار بديل؟")

            history = store.get_advisor_messages(sess["id"])
            self.assertEqual(len(history), 3)

            # Test deterministic fallback reply
            reply = _deterministic_advisor_reply(
                "ما هي أولويتي الآن؟",
                "Data Engineer",
                {"readiness_score": 62, "fit_band": "Pivot Ready"},
                {"mandatory_statutory_gaps": [], "top_priority_gaps": [{"name": "Spark", "category": "G5"}]},
                {"is_saturated": False},
                None,
                {"has_data": False},
                language="ar",
            )
            self.assertIn("reply", reply)
            self.assertIn("Spark", reply["reply"])
            self.assertGreaterEqual(len(reply["suggested_actions"]), 1)
            self.assertIn("evidence_ids", reply)
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)

    def test_ci_402_outcome_diagnostics_loop(self):
        from career_engine import build_career_graph, diagnose_application_outcomes
        cg = build_career_graph({"skills": ["python", "excel"]})
        # 4 applications with 3 rejections all requiring "docker"
        tracker_items = [
            {"job_id": "1", "status": "rejected", "skills": ["python", "docker"]},
            {"job_id": "2", "status": "rejected", "skills": ["sql", "docker"]},
            {"job_id": "3", "status": "rejected", "skills": ["docker", "kubernetes"]},
            {"job_id": "4", "status": "applied", "skills": ["docker"]},
        ]
        diag = diagnose_application_outcomes("u-diag", cg, tracker_items)
        self.assertTrue(diag["has_data"])
        self.assertEqual(diag["total_applications"], 4)
        self.assertEqual(diag["status_breakdown"]["rejected"], 3)
        self.assertIn("docker", diag["recurring_missing_skills"])
        self.assertTrue(any(d["pattern"] == "missing_recurring_skill" for d in diag["diagnostics"]))

    def test_ci_403_certificate_saturation_detector(self):
        from career_engine import build_career_graph, detect_certificate_saturation
        from career_roadmap import CareerIntelligenceStore
        import tempfile, os

        # Profile with 6 theoretical courses and 0 projects
        candidate_saturated = {
            "education_and_certifications": [
                {"title": "Intro to Python Course", "type": "course"},
                {"title": "Data Science Bootcamp Certificate", "type": "course"},
                {"title": "Machine Learning Fundamentals", "type": "course"},
                {"title": "Deep Learning Specialization", "type": "course"},
                {"title": "Cloud Computing Essentials", "type": "course"},
                {"title": "SQL for Beginners", "type": "course"},
            ],
            "portfolio_projects": [],
            "work_history": [],
        }
        cg = build_career_graph(candidate_saturated)
        sat = detect_certificate_saturation(cg)

        self.assertTrue(sat["is_saturated"])
        self.assertEqual(sat["severity"], "high")
        self.assertEqual(sat["course_count"], 6)
        self.assertEqual(sat["project_count"], 0)
        self.assertEqual(sat["diagnostics"][0]["code"], "CERT_SATURATION_NO_PROJECTS")

        # Acceptance Criterion: Priority in roadmap shifted to portfolio proof project
        with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tf:
            db_path = tf.name
        try:
            store = CareerIntelligenceStore(db_path)
            roadmap = store.generate_and_save_roadmap(
                "u-sat", "Data Scientist", 50, {"gaps": []}, saturation_info=sat
            )
            first_m = roadmap["milestones"][0]
            self.assertEqual(first_m["category"], "project_proof")
            self.assertEqual(first_m["horizon"], 1)
            self.assertIn("مشروع تطبيقي", first_m["title_ar"])
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)


class TestCareerIntelligenceWebEndpoints(unittest.TestCase):
    """End-to-End integration tests for Career Intelligence Flask endpoints."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = {"id": "test-career-user", "email": "career@example.com", "name": "Fatima"}
        self.patches = [
            patch.object(web_app, "USER_SPACES", Path(self.tmp.name)),
            patch.object(web_app, "get_current_user", side_effect=lambda: self.user),
            patch.dict("os.environ", {"OPENROUTER_API_KEY": "", "GEMINI_API_KEY": ""}),
        ]
        for p in self.patches:
            p.start()
        self.client = web_app.app.test_client()
        web_app.save_profile(self.user, {
            "name": "Fatima",
            "title": "Data Analyst",
            "target_roles": ["Data Analyst", "Data Scientist"],
            "skills": ["python", "sql", "excel"],
            "summary": "Experienced Data Analyst.",
            "experience": "Analyzed commercial datasets using Python and SQL at STC from 2021 to 2024.",
            "experience_years": 3,
            "languages": ["Arabic", "English"],
        })

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_endpoint_career_hub(self):
        resp = self.client.get("/api/career/hub")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["target_role"], "Data Analyst")
        self.assertIn("readiness", data)
        self.assertIn("pathways", data)
        self.assertIn("roadmap", data)
        self.assertIn("saturation", data)
        self.assertIn("tracker_diagnostics", data)

    def test_endpoint_simulate_role(self):
        resp = self.client.post("/api/career/simulate-role", json={"target_role": "Machine Learning Engineer"})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["simulation"]["target_role"], "Machine Learning Engineer")
        self.assertIn("readiness_score", data["simulation"])
        self.assertIn("fastest_3_steps", data["simulation"])

    def test_endpoint_reframe_experience(self):
        resp = self.client.post("/api/career/reframe-experience", json={"target_role": "Data Scientist"})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertIn("reframing", data)
        self.assertEqual(data["reframing"]["target_role"], "Data Scientist")

    def test_endpoint_advisor_chat_multi_turn(self):
        # First turn
        resp1 = self.client.post("/api/career/advisor/chat", json={
            "message": "ما هي خطواتي القادمة؟",
            "target_role": "Data Analyst",
        })
        self.assertEqual(resp1.status_code, 200)
        data1 = resp1.get_json()
        self.assertTrue(data1["success"])
        self.assertIn("reply", data1)
        self.assertGreaterEqual(len(data1["suggested_actions"]), 1)
        sess_id = data1["session_id"]

        # Second turn in same session
        resp2 = self.client.post("/api/career/advisor/chat", json={
            "message": "كيف أستعد لمقابلة العمل؟",
            "session_id": sess_id,
            "target_role": "Data Analyst",
        })
        self.assertEqual(resp2.status_code, 200)
        data2 = resp2.get_json()
        self.assertTrue(data2["success"])
        self.assertEqual(data2["session_id"], sess_id)

    def test_endpoint_career_diagnostics(self):
        resp = self.client.get("/api/career/diagnostics")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertIn("diagnostics", data)


if __name__ == "__main__":
    unittest.main()





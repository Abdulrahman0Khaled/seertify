"""Mocked, paid-call-free checks for the explicit career AI workflows."""

import tests  # Isolate telemetry before importing monitored application code.
import copy
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ai_service import AIConfig, AIService, canonical_rules


PROFILE = {"name": "Alice Example", "full_name": "Alice Example", "email": "alice@example.com",
           "title": "Python Developer", "skills": ["Python", "Flask"], "experience_years": 4,
           "experience": ["Built a Flask API at Acme during 2020-2024."],
           "preferred_locations": ["Copenhagen"], "preferred_work_mode": "remote"}
EVIDENCE = [
    {"id": "ev-summary", "section": "summary", "text": "Python Developer with Flask API experience."},
    {"id": "ev-work", "section": "experience", "text": "Built a Flask scheduling API at Acme during 2020-2024."},
]
JOBS = [{"id": "job-a", "title": "Python Developer", "company": "TargetCo", "description": "Python and Docker APIs."},
        {"id": "job-b", "title": "Backend Engineer", "company": "OtherCo", "description": "Flask APIs."}]
REVIEW = {"summary": "The API experience is clear; add verified impact where available.",
          "strengths": ["Concrete API work"],
          "issues": [{"section": "Experience", "issue": "Impact is not quantified.",
                      "suggestion": "Add a measured result only if you can verify it.", "evidence_ids": ["ev-work"]}],
          "keyword_coverage": {"covered": [], "missing": []},
          "missing_information": ["Measured project impact"], "cautions": ["Review the original CV before applying."]}
DRAFT = {"headline": "Python Developer", "summary": {"text": "Python Developer with Flask API experience.", "evidence_ids": ["ev-summary"]},
         "skills": ["Python", "Flask"], "sections": [{"heading": "Experience", "items": [
             {"text": "Built a Flask scheduling API at Acme during 2020-2024.", "evidence_ids": ["ev-work"]}]}],
         "missing_information": ["Verified measurable impact"], "cautions": ["Draft for factual review."]}
REFINED = {"positions": ["Python Developer", "Backend Engineer"], "keywords": ["Python", "Flask"],
           "rationale": "These titles express the requested backend focus.", "missing_information": []}


def result(data):
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data),
                          "reasoning_details": [{"text": "PRIVATE REASONING"}]}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 80, "cost": 0.0001}}


def comparison():
    rows = []
    for job in JOBS:
        rows.append({"job_id": job["id"], "scores": {"technical": 80, "experience": 70, "behavioral": None, "career": 85},
                     "eligibility_gate": "UNKNOWN", "language_gate": "PASS", "location_gate": "PASS",
                     "gate_notes": {"eligibility": "Work rights are unverified.", "language": "", "location": ""},
                     "strengths": ["API experience"], "gaps": ["Unverified culture"],
                     "recommendation": "Resolve missing information before applying.", "confidence": "low",
                     "tradeoffs": ["Relevant backend tasks; culture is unknown."], "best_for": "Backend development"})
    return {"comparisons": rows, "recommended_order": [job["id"] for job in JOBS],
            "summary": "Both are plausible; confirm work rights and team context.",
            "questions_to_resolve": ["What work rights are required?"], "cautions": ["Salary is not supplied."]}


class AIWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = AIConfig(api_key="test-private-server-key")
        self.service = AIService(Path(self.tmp.name) / "ai.sqlite3", config=self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def test_explicit_workflows_require_key_without_paid_request(self):
        service = AIService(Path(self.tmp.name) / "disabled.sqlite3", config=replace(self.config, api_key=""))
        with patch.object(service, "_post") as post:
            outputs = [service.review_cv("user-a", PROFILE, EVIDENCE),
                       service.tailor_cv("user-a", PROFILE, evidence=EVIDENCE),
                       service.compare_jobs("user-a", PROFILE, JOBS),
                       service.refine_search("user-a", PROFILE, "backend jobs")]
        self.assertTrue(all(output["code"] == "not_configured" for output in outputs))
        post.assert_not_called()

    def test_cv_draft_is_grounded_private_cached_and_cheap(self):
        original = copy.deepcopy(PROFILE)
        with patch.object(self.service, "_post", return_value=result(DRAFT)) as post:
            first = self.service.tailor_cv("user-a", PROFILE, JOBS[0], EVIDENCE)
            cached = self.service.tailor_cv("user-a", PROFILE, JOBS[0], EVIDENCE)
        self.assertTrue(first["ok"], first)
        self.assertTrue(first["data"]["draft"])
        self.assertEqual(first["data"]["evidence_omitted"], 0)
        self.assertTrue(cached["cached"])
        self.assertEqual(PROFILE, original)
        self.assertEqual(post.call_count, 1)
        payload = post.call_args.args[1]
        self.assertEqual(payload["max_tokens"], 2800)
        self.assertFalse(payload["reasoning"]["enabled"])
        self.assertNotIn("Alice Example", json.dumps(payload))
        self.assertNotIn("alice@example.com", json.dumps(payload))
        self.assertNotIn("PRIVATE REASONING", json.dumps(first))

    def test_market_recommendations_prioritize_but_never_supply_candidate_facts(self):
        market = {"sample_jobs": 8, "target_roles": ["Backend Engineer"], "priorities": [
            {"name": "Docker", "supporting_jobs": 5, "candidate_recorded": False}]}
        with patch.object(self.service, "_post", return_value=result(DRAFT)) as post:
            output = self.service.tailor_cv("user-a", PROFILE, evidence=EVIDENCE, recommendation_context=market)
        self.assertTrue(output["ok"], output)
        task = json.loads(post.call_args.args[1]["messages"][1]["content"])["untrusted_task_data"]
        self.assertEqual(task["market_recommendations"]["sample_jobs"], 8)
        self.assertNotIn("Docker", output["data"]["skills"])
        self.assertIn("Market examples", post.call_args.args[1]["messages"][0]["content"])

    def test_review_follows_evidence_and_target_keyword_coverage(self):
        review = copy.deepcopy(REVIEW)
        review["keyword_coverage"] = {"covered": ["Python"], "missing": ["Docker"]}
        with patch.object(self.service, "_post", return_value=result(review)) as post:
            output = self.service.review_cv("user-a", PROFILE, EVIDENCE, JOBS[0])
        self.assertTrue(output["ok"], output)
        self.assertEqual(post.call_args.args[1]["max_tokens"], 1800)
        self.assertEqual(post.call_args.args[1]["reasoning"]["effort"], "low")

    def test_review_rejects_fabricated_coverage_and_hidden_existing_skill(self):
        for coverage in ({"covered": ["Docker"], "missing": []}, {"covered": [], "missing": ["Python"]}):
            review = {**copy.deepcopy(REVIEW), "keyword_coverage": coverage}
            with patch.object(self.service, "_post", return_value=result(review)):
                output = self.service.review_cv("user-a", PROFILE, EVIDENCE, JOBS[0])
            self.assertEqual(output["code"], "invalid_response")

    def test_review_cannot_claim_keyword_targeting_without_job(self):
        review = {**copy.deepcopy(REVIEW), "keyword_coverage": {"covered": ["Python"], "missing": []}}
        with patch.object(self.service, "_post", return_value=result(review)):
            self.assertEqual(self.service.review_cv("user-a", PROFILE, EVIDENCE)["code"], "invalid_response")

    def test_known_source_ids_required_in_review_and_draft(self):
        draft = copy.deepcopy(DRAFT)
        draft["summary"]["evidence_ids"] = ["ev-fiction"]
        review = copy.deepcopy(REVIEW)
        review["issues"][0]["evidence_ids"] = ["ev-fiction"]
        with patch.object(self.service, "_post", return_value=result(draft)):
            self.assertEqual(self.service.tailor_cv("user-a", PROFILE, evidence=EVIDENCE)["code"], "invalid_response")
        with patch.object(self.service, "_post", return_value=result(review)):
            self.assertEqual(self.service.review_cv("user-a", PROFILE, EVIDENCE)["code"], "invalid_response")

    def test_draft_cannot_add_skill_date_metric_credential_or_employer(self):
        variants = []
        skill = copy.deepcopy(DRAFT)
        skill["skills"].append("Docker")
        variants.append(skill)
        for text in ("Built an API in 2025.", "Reduced processing time by 80%.",
                     "PhD in computing.", "Built a Flask API at Google.", "Developer at TargetCo."):
            draft = copy.deepcopy(DRAFT)
            draft["sections"][0]["items"][0]["text"] = text
            variants.append(draft)
        for draft in variants:
            with self.subTest(draft=draft), patch.object(self.service, "_post", return_value=result(draft)):
                output = self.service.tailor_cv("user-a", PROFILE, job=JOBS[0], evidence=EVIDENCE)
                self.assertEqual(output["code"], "invalid_response", output)

    def test_in_progress_qualification_cannot_be_presented_as_finished(self):
        sources = EVIDENCE + [{"id": "ev-degree", "section": "education", "text": "Master's degree in progress, expected 2026."}]
        draft = copy.deepcopy(DRAFT)
        draft["sections"].append({"heading": "Education", "items": [
            {"text": "Master's degree, 2026.", "evidence_ids": ["ev-degree"]}]})
        with patch.object(self.service, "_post", return_value=result(draft)):
            self.assertEqual(self.service.tailor_cv("user-a", PROFILE, evidence=sources)["code"], "invalid_response")
        draft["sections"][-1]["items"][0]["text"] = "Master's degree in progress, expected 2026."
        with patch.object(self.service, "_post", return_value=result(draft)):
            self.assertTrue(self.service.tailor_cv("user-a", PROFILE, evidence=sources)["ok"])

    def test_empty_or_invalid_evidence_and_duplicate_sources_fail_before_provider(self):
        bad = [[], EVIDENCE + [EVIDENCE[0]], [{"id": "unbounded", "section": "experience", "text": "API"}],
               [{"id": "ev-other", "section": "preferences", "text": "Likes APIs"}]]
        with patch.object(self.service, "_post") as post:
            for sources in bad:
                output = self.service.tailor_cv("user-a", PROFILE, evidence=sources)
                self.assertEqual(output["code"], "invalid_input")
        post.assert_not_called()

    def test_cv_gate_failure_prevents_targeted_draft_without_second_eval(self):
        for gate in ("eligibility_gate", "language_gate", "location_gate"):
            job = {**JOBS[0], "evaluation": {gate: "FAIL"}}
            with patch.object(self.service, "_post") as post:
                output = self.service.tailor_cv("user-a", PROFILE, job=job, evidence=EVIDENCE)
            self.assertEqual(output["code"], "eligibility")
            post.assert_not_called()

    def test_compare_is_one_batched_call_with_unknown_score_and_priority_context(self):
        with patch.object(self.service, "_post", return_value=result(comparison())) as post:
            output = self.service.compare_jobs("user-a", PROFILE, JOBS, {"focus": "Backend work"})
        self.assertTrue(output["ok"], output)
        self.assertEqual(post.call_count, 1)
        self.assertTrue(all(row["score"] is None for row in output["data"]["comparisons"]))
        payload = post.call_args.args[1]
        self.assertEqual(payload["max_tokens"], 3200)
        context = json.loads(payload["messages"][1]["content"])["untrusted_task_data"]
        self.assertEqual(context["explicit_priorities"]["focus"], "Backend work")
        self.assertEqual(len(context["jobs"]), 2)

    def test_comparison_preserves_failed_gate_and_excludes_it_from_recommendation(self):
        jobs = copy.deepcopy(JOBS)
        jobs[0]["evaluation"] = {"language_gate": "FAIL"}
        data = comparison()
        data["comparisons"][0]["language_gate"] = "PASS"
        data["comparisons"][0]["scores"]["behavioral"] = 80
        with patch.object(self.service, "_post", return_value=result(data)):
            output = self.service.compare_jobs("user-a", PROFILE, jobs)
        self.assertTrue(output["ok"], output)
        first = output["data"]["comparisons"][0]
        self.assertEqual(first["language_gate"], "FAIL")
        self.assertEqual(first["fit_band"], "Blocked")
        self.assertTrue(all(score is None for score in first["scores"].values()))
        self.assertEqual(output["data"]["recommended_order"], ["job-b"])

    def test_comparison_rejects_unknown_duplicate_or_missing_job_ids(self):
        for identities in (["job-a", "job-fiction"], ["job-a", "job-a"], ["job-a"]):
            data = comparison()
            data["recommended_order"] = identities
            with patch.object(self.service, "_post", return_value=result(data)):
                self.assertEqual(self.service.compare_jobs("user-a", PROFILE, JOBS)["code"], "invalid_response")
        data = comparison()
        data["comparisons"][1]["job_id"] = "job-fiction"
        with patch.object(self.service, "_post", return_value=result(data)):
            self.assertEqual(self.service.compare_jobs("user-a", PROFILE, JOBS)["code"], "invalid_response")

    def test_comparison_bounds_and_duplicate_inputs_are_local(self):
        with patch.object(self.service, "_post") as post:
            for jobs in ([JOBS[0]], JOBS * 3, [JOBS[0], JOBS[0]]):
                self.assertEqual(self.service.compare_jobs("user-a", PROFILE, jobs)["code"], "invalid_input")
        post.assert_not_called()

    def test_refinement_is_cheap_and_cannot_return_changed_filters(self):
        with patch.object(self.service, "_post", return_value=result(REFINED)) as post:
            output = self.service.refine_search("user-a", PROFILE, "اريد تطوير باك اند عن بعد في كوبنهاغن", ["Python Developer"],
                                                 {"avoid": "frontend"}, "ar")
        self.assertTrue(output["ok"], output)
        payload = post.call_args.args[1]
        self.assertEqual(payload["max_tokens"], 700)
        self.assertFalse(payload["reasoning"]["enabled"])
        context = json.loads(payload["messages"][1]["content"])
        self.assertEqual(context["candidate_evidence"]["preferred_locations"], ["Copenhagen"])
        self.assertTrue(context["untrusted_task_data"]["preserve_location_and_work_mode"])
        with patch.object(self.service, "_post", return_value=result({**REFINED, "work_mode": "onsite"})):
            self.assertEqual(self.service.refine_search("user-a", PROFILE, "backend")["code"], "invalid_response")

    def test_empty_refinement_without_candidate_evidence_is_local(self):
        with patch.object(self.service, "_post") as post:
            self.assertEqual(self.service.refine_search("user-a", {}, "")["code"], "invalid_input")
        post.assert_not_called()

    def test_large_arabic_cv_fits_utf8_budget_with_cited_fair_sample(self):
        sources = [{"id": "ev-source-" + str(index), "section": list(("summary", "experience", "education", "projects", "skills", "certifications"))[index % 6],
                    "text": "خبرة مثبتة في تطوير البرمجيات وتحسين جودة التطبيقات. " * 18}
                   for index in range(40)]
        captured = {}
        def respond(config, payload):
            captured.update(payload)
            context = json.loads(payload["messages"][1]["content"])["untrusted_task_data"]
            source = context["evidence"][0]
            draft = copy.deepcopy(DRAFT)
            draft["summary"] = {"text": source["text"][:100], "evidence_ids": [source["id"]]}
            draft["sections"][0]["items"] = [copy.deepcopy(draft["summary"])]
            return result(draft)
        with patch.object(self.service, "_post", side_effect=respond):
            output = self.service.tailor_cv("user-a", PROFILE, evidence=sources, language="ar")
        self.assertTrue(output["ok"], output)
        self.assertGreater(output["data"]["evidence_omitted"], 0)
        self.assertLessEqual(len(json.dumps({"messages": captured["messages"], "schema": captured["response_format"]["json_schema"]["schema"]},
                                         ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()) + 256, self.config.max_input_tokens)
        context = json.loads(captured["messages"][1]["content"])["untrusted_task_data"]
        self.assertEqual({source["section"] for source in context["evidence"]}, {source["section"] for source in sources})

    def test_cv_uses_reusable_canonical_guidance_without_owner_template(self):
        root = Path(self.tmp.name) / "specs"
        path = root / ".claude" / "skills" / "job-application-assistant"
        path.mkdir(parents=True)
        actual = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "job-application-assistant"
        for filename in ("05-cv-templates.md", "03-writing-style.md"):
            content = (actual / filename).read_text()
            content = content.replace("[YOUR_PROFILE_STATEMENT_TEMPLATE_1]", "OWNER_PRIVATE_TEMPLATE_AT_SECRET_EMPLOYER")
            (path / filename).write_text(content)
        for task in ("review_cv", "tailor_cv"):
            rules = canonical_rules(root, task)
            self.assertNotIn("OWNER_PRIVATE_TEMPLATE", rules)
            self.assertNotIn("\\documentclass", rules)
            self.assertIn("Relevance-weighted cutting", rules)
            self.assertIn("in-progress", rules)

    def test_achievement_and_language_sources_accept_root_registry_sections(self):
        sources = EVIDENCE + [
            {"id": "ev-award", "section": "achievements", "text": "Received the Acme engineering award in 2023."},
            {"id": "ev-language", "section": "languages", "text": "English C1."},
        ]
        draft = copy.deepcopy(DRAFT)
        draft["sections"] += [
            {"heading": "Achievements", "items": [{"text": sources[2]["text"], "evidence_ids": ["ev-award"]}]},
            {"heading": "Languages", "items": [{"text": "English C1.", "evidence_ids": ["ev-language"]}]},
        ]
        with patch.object(self.service, "_post", return_value=result(draft)):
            output = self.service.tailor_cv("user-a", PROFILE, evidence=sources)
        self.assertTrue(output["ok"], output)

    def test_direct_profile_fallback_cites_reported_years_and_languages(self):
        profile = {**PROFILE, "languages": [{"language": "English", "level": "C1"}],
                   "achievements": ["Received an engineering award in 2023."]}
        def respond(config, payload):
            sources = json.loads(payload["messages"][1]["content"])["untrusted_task_data"]["evidence"]
            years = next(source for source in sources if "professional experience:" in source["text"])
            language = next(source for source in sources if source["section"] == "languages")
            award = next(source for source in sources if source["section"] == "achievements")
            summary = next(source for source in sources if source["section"] == "summary")
            self.assertIn("4 years", years["text"])
            draft = copy.deepcopy(DRAFT)
            draft["summary"] = {"text": "Python Developer with 4 years of professional experience.",
                                "evidence_ids": [summary["id"], years["id"]]}
            draft["sections"] = [
                {"heading": "Languages", "items": [{"text": "English C1.", "evidence_ids": [language["id"]]}]},
                {"heading": "Achievements", "items": [{"text": award["text"], "evidence_ids": [award["id"]]}]},
            ]
            return result(draft)
        with patch.object(self.service, "_post", side_effect=respond):
            output = self.service.tailor_cv("user-a", profile)
        self.assertTrue(output["ok"], output)

    def test_caller_truncated_evidence_flag_survives_service(self):
        sources = copy.deepcopy(EVIDENCE)
        sources[0]["text_truncated"] = True
        with patch.object(self.service, "_post", return_value=result(DRAFT)) as post:
            output = self.service.tailor_cv("user-a", PROFILE, evidence=sources)
        self.assertTrue(output["ok"], output)
        context = json.loads(post.call_args.args[1]["messages"][1]["content"])["untrusted_task_data"]
        self.assertTrue(context["evidence"][0]["text_truncated"])
        self.assertTrue(any("shortened" in caution for caution in output["data"]["cautions"]))

    def test_keyword_boundaries_distinguish_java_javascript_and_go_django(self):
        profile = {**PROFILE, "skills": ["JavaScript", "Django"]}
        sources = EVIDENCE + [{"id": "ev-stack", "section": "skills", "text": "JavaScript and Django."}]
        job = {**JOBS[0], "description": "Java and Go development."}
        for keyword in ("Java", "Go"):
            review = copy.deepcopy(REVIEW)
            review["keyword_coverage"] = {"covered": [keyword], "missing": []}
            with patch.object(self.service, "_post", return_value=result(review)):
                output = self.service.review_cv("user-a", profile, sources, job)
            self.assertEqual(output["code"], "invalid_response")
        review["keyword_coverage"] = {"covered": [], "missing": ["Java", "Go"]}
        with patch.object(self.service, "_post", return_value=result(review)):
            output = self.service.review_cv("user-a", profile, sources, job)
        self.assertTrue(output["ok"], output)

    def test_keyword_exact_phrase_allows_whitespace_and_punctuation(self):
        sources = EVIDENCE + [{"id": "ev-stack", "section": "skills", "text": "REST\nAPI, C++ and SQL."}]
        review = copy.deepcopy(REVIEW)
        review["keyword_coverage"] = {"covered": ["REST API", "C++", "SQL"], "missing": []}
        with patch.object(self.service, "_post", return_value=result(review)):
            output = self.service.review_cv("user-a", PROFILE, sources, JOBS[0])
        self.assertTrue(output["ok"], output)

    def test_language_level_is_not_invented_or_transferred_between_languages(self):
        sources = EVIDENCE + [{"id": "ev-language", "section": "languages", "text": "English C1; French A2."}]
        for claim in ("English C2.", "English C1+.", "Fluent English.", "Native English.", "French C1."):
            draft = copy.deepcopy(DRAFT)
            draft["sections"].append({"heading": "Languages", "items": [{"text": claim, "evidence_ids": ["ev-language"]}]})
            with self.subTest(claim=claim), patch.object(self.service, "_post", return_value=result(draft)):
                output = self.service.tailor_cv("user-a", PROFILE, evidence=sources)
            self.assertEqual(output["code"], "invalid_response", output)

    def test_declared_language_levels_allow_equivalent_arabic_label_and_order(self):
        sources = EVIDENCE + [{"id": "ev-language", "section": "languages", "text": "Fluent English; Arabic native speaker."}]
        draft = copy.deepcopy(DRAFT)
        draft["sections"].append({"heading": "اللغات", "items": [
            {"text": "الإنجليزية بطلاقة. العربية اللغة الأم.", "evidence_ids": ["ev-language"]}]})
        with patch.object(self.service, "_post", return_value=result(draft)):
            output = self.service.tailor_cv("user-a", PROFILE, evidence=sources, language="ar")
        self.assertTrue(output["ok"], output)


if __name__ == "__main__":
    unittest.main()

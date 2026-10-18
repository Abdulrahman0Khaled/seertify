# Claim Grounding and Entailment Validation Report (FA-010 & FA-009)

**Severity:** P1 (FA-010) / P2 (FA-009)  
**Status:** CLOSED — VERIFIED  

---

## 1. CV Claim Entailment Verification (FA-010)

### Problem
Previous entailment checking allowed generated claims to fabricate metrics (e.g. changing 35% to 90%) or escalate leadership scope (e.g. converting a developer bullet into "Spearheaded and directed entire enterprise architecture") without triggering warnings.

### Resolution
In `cv_drafts.py`, rewritten `verify_claim_entailment`:
1. **Metric & Numeric Hallucination Check:**
   - Extracts all numbers, currencies, percentages, and multipliers (`\b\d+(?:[.,]\d+)?\b`).
   - Flags `HALLUCINATED_METRIC` if claim contains numbers absent from evidence.
2. **Outcome & Magnitude Inflation Check:**
   - Detects fabricated scale markers (`doubled`, `tripled`, `revenue`, `profit`, `millions`, `أرباح`, `ملايين`, `ضعف`).
   - Flags `UNVERIFIED_CLAIM` if magnitude claims are unsupported by source evidence.
3. **Seniority & Leadership Escalation Check:**
   - Detects ungrounded leadership verbs (`spearheaded`, `directed`, `architected`, `founded`, `قاد`, `أدار`, `أسس`).
   - Flags `UNVERIFIED_CLAIM` if claim introduces executive or founding actions without backing evidence.
4. **Token Overlap Threshold:**
   - Requires `>= 0.30` content token overlap against evidence tokens.

### Adversarial Test Evidence
1. **Supported Claim:**
   - *Evidence:* "Led cloud migration of PostgreSQL to AWS RDS, cutting infrastructure cost by 35% across 8 services."
   - *Claim:* "Spearheaded PostgreSQL migration to AWS RDS with 35% cost reduction."
   - *Result:* `SUPPORTED` (Overlap 0.62, metric 35% preserved).
2. **Hallucinated Metric:**
   - *Claim:* "Spearheaded PostgreSQL migration to AWS RDS saving 90% infrastructure cost."
   - *Result:* `HALLUCINATED_METRIC` (Discrepancy: claim 90% vs evidence 35%).
3. **Seniority & Scale Escalation:**
   - *Evidence:* "Assisted team in updating React components and writing unit tests."
   - *Claim:* "Founded and spearheaded frontend architecture doubling company revenue."
   - *Result:* `UNVERIFIED_CLAIM` (Seniority escalation + magnitude inflation flagged).

---

## 2. Arabic Skill & Certification Normalization (FA-009)

### Problem
Candidates entering skills or certifications using common Arabic transliterations (e.g., `اس كيو ال` or `شهادة مدير مشاريع محترف`) experienced zero matches or false positive text matching against generic Arabic phrases.

### Resolution
1. **SQL Variations in `market_taxonomy.py`:**
   Added to `ARABIC_SKILL_TRANSLATIONS`:
   - `"اس كيو ال": "sql"`
   - `"إس كيو إل": "sql"`
   - `"اس كيو إل": "sql"`
   - `"إس كيو ال": "sql"`
   - `"قواعد بيانات sql": "sql"`
   - `"قواعد بيانات سيكوال": "sql"`
2. **PMP Arabic Regex:**
   Added `|شهادة\s+مدير\s+مشاريع\s+محترف|مدير\s+مشاريع\s+محترف|إدارة\s+المشاريع\s+الاحترافية` to `CERTIFICATIONS_CATALOG["PMP"]`.
3. **Negative False Positive Adversarial Test:**
   - Input: `"خبرة في العمل الجماعي تحت الضغط"` -> `normalize_skill_slug` yields zero false positive skill keywords.
   - Input: `"شهادة حضور دورة تدريبية"` -> `normalize_certification_name` returns `None`.


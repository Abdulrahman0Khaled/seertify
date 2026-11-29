"""
career_roadmap.py - Persistent Career Intelligence & 30/60/90-Day Roadmap Service

Manages SQLite storage for:
1. elicited_cv_facts: User-provided natural answers grounded with ev-user-N IDs.
2. career_roadmaps: 3-Horizon (14 / 45 / 90 days) actionable roadmap plans.
3. roadmap_milestones: Granular tasks with dynamic status (todo, in_progress, completed).
4. advisor_sessions: Grounded career advisor conversation memory.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT_DIR / ".runtime" / "career_intelligence.sqlite3"


class CareerIntelligenceStore:
    def __init__(self, db_path: Optional[str | Path] = None):
        self.db_path = Path(db_path or os.environ.get("CAREER_INTELLIGENCE_DB", str(DEFAULT_DB_PATH)))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS elicited_cv_facts (
                    id TEXT PRIMARY KEY,
                    user TEXT NOT NULL,
                    skill TEXT NOT NULL,
                    gap_category TEXT NOT NULL,
                    user_answer TEXT NOT NULL,
                    role_title TEXT DEFAULT '',
                    company TEXT DEFAULT '',
                    synthesized_bullet_ar TEXT DEFAULT '',
                    synthesized_bullet_en TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_elicited_user ON elicited_cv_facts(user)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS career_roadmaps (
                    id TEXT PRIMARY KEY,
                    user TEXT NOT NULL,
                    target_role TEXT NOT NULL,
                    current_readiness INTEGER NOT NULL,
                    target_readiness INTEGER NOT NULL,
                    status TEXT DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_roadmaps_user ON career_roadmaps(user)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS roadmap_milestones (
                    id TEXT PRIMARY KEY,
                    roadmap_id TEXT NOT NULL,
                    horizon INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    title_ar TEXT NOT NULL,
                    title_en TEXT NOT NULL,
                    description_ar TEXT NOT NULL,
                    description_en TEXT NOT NULL,
                    status TEXT DEFAULT 'todo',
                    readiness_impact INTEGER DEFAULT 0,
                    closes_gap TEXT DEFAULT '',
                    project_brief TEXT DEFAULT '',
                    completed_at TEXT DEFAULT ''
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_milestones_roadmap ON roadmap_milestones(roadmap_id)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS advisor_sessions (
                    id TEXT PRIMARY KEY,
                    user TEXT NOT NULL,
                    target_role TEXT DEFAULT '',
                    messages_json TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_advisor_user ON advisor_sessions(user)")

    # ─────────────────────────────────────────────────────────────────────────
    # Elicited CV Facts
    # ─────────────────────────────────────────────────────────────────────────

    def save_elicited_fact(
        self,
        user: str,
        skill: str,
        gap_category: str,
        user_answer: str,
        role_title: str = "",
        company: str = "",
        synthesized_bullet_ar: str = "",
        synthesized_bullet_en: str = "",
    ) -> dict[str, Any]:
        """Saves a user elicitation answer and generates an evidence citation ID (ev-user-N)."""
        now_str = datetime.now(timezone.utc).isoformat()
        fact_id = f"ev-user-{uuid.uuid4().hex[:8]}"

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO elicited_cv_facts (
                    id, user, skill, gap_category, user_answer,
                    role_title, company, synthesized_bullet_ar, synthesized_bullet_en, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fact_id,
                    user,
                    skill,
                    gap_category,
                    user_answer,
                    role_title,
                    company,
                    synthesized_bullet_ar,
                    synthesized_bullet_en,
                    now_str,
                ),
            )
        return {
            "id": fact_id,
            "user": user,
            "skill": skill,
            "gap_category": gap_category,
            "user_answer": user_answer,
            "role_title": role_title,
            "company": company,
            "synthesized_bullet_ar": synthesized_bullet_ar,
            "synthesized_bullet_en": synthesized_bullet_en,
            "created_at": now_str,
        }

    def list_elicited_facts(self, user: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM elicited_cv_facts WHERE user=? ORDER BY created_at DESC",
                (user,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ─────────────────────────────────────────────────────────────────────────
    # Career Roadmaps & 3-Horizon Milestones
    # ─────────────────────────────────────────────────────────────────────────

    def generate_and_save_roadmap(
        self,
        user: str,
        target_role: str,
        current_readiness: int,
        gap_analysis: dict[str, Any],
        recommender_output: Optional[dict[str, Any]] = None,
        saturation_info: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Builds a persistent 3-Horizon (14 / 45 / 90 days) action plan grounded in gaps."""
        now_str = datetime.now(timezone.utc).isoformat()
        roadmap_id = f"rdmp-{uuid.uuid4().hex[:12]}"

        gaps = gap_analysis.get("gaps", [])
        g2_gaps = [g for g in gaps if g["category"] == "G2"][:3]
        g3_gaps = [g for g in gaps if g["category"] == "G3"][:2]
        g4_gaps = [g for g in gaps if g["category"] == "G4"][:2]
        g5_gaps = [g for g in gaps if g["category"] == "G5"][:3]
        g6_gaps = [g for g in gaps if g["category"] == "G6"][:2]

        proof_projects = (recommender_output or {}).get("proof_projects", [])

        milestones: list[dict[str, Any]] = []

        # If certificate saturation is detected (CI-403), prioritize a portfolio capstone in Horizon 1
        if saturation_info and saturation_info.get("is_saturated"):
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}",
                "roadmap_id": roadmap_id,
                "horizon": 1,
                "category": "project_proof",
                "title_ar": "بناء مشروع تطبيقي عملي (تجاوز تشبع الشهادات النظرية)",
                "title_en": "Build practical capstone project (overcoming course saturation)",
                "description_ar": "لديك تشبع في الشهادات النظرية؛ ابدأ فوراً ببناء مشروع تطبيقي متكامل ونشره على GitHub لإثبات الكفاءة لأصحاب العمل.",
                "description_en": "Address theoretical course saturation by immediately building and publishing an end-to-end applied proof project.",
                "status": "todo",
                "readiness_impact": 12,
                "closes_gap": "G5:AppliedPortfolioProject",
                "project_brief": json.dumps({"action": "build_portfolio_project", "priority": "CRITICAL"}),
            })

        # ── Horizon 1 (Days 1–14): Quick Wins & Representation Fixes ──
        # Fix G2 (declared skills)
        for g in g2_gaps:
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}",
                "roadmap_id": roadmap_id,
                "horizon": 1,
                "category": "quick_cv_win",
                "title_ar": f"إثبات مهارة {g['name']} في السيرة الذاتية",
                "title_en": f"Evidencing {g['name']} in CV experience bullets",
                "description_ar": f"أجب عن سؤال الاستجواب التفاعلي لربط مهارة {g['name']} بنقطة إنجاز مقاسة.",
                "description_en": f"Answer the elicitation prompt to link {g['name']} to a concrete quantified achievement.",
                "status": "todo",
                "readiness_impact": g.get("readiness_delta_if_fixed", 6),
                "closes_gap": f"G2:{g['name']}",
                "project_brief": "",
            })

        # G3 gaps can be the only remaining gaps in a well-populated profile.
        # They need evidence work, rather than silently producing an empty plan.
        for g in g3_gaps:
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}", "roadmap_id": roadmap_id,
                "horizon": 1, "category": "quick_cv_win",
                "title_ar": f"توضيح أثر خبرتك في {g['name']}",
                "title_en": f"Document the impact of {g['name']}",
                "description_ar": "راجع مثالاً من خبرتك وأضف نتيجته الحقيقية وسياقها، دون اختلاق أرقام أو إنجازات.",
                "description_en": "Review a work example and document its actual outcome and context without inventing metrics.",
                "status": "todo", "readiness_impact": 0,
                "closes_gap": "", "project_brief": "",
            })

        # Fix G4 (latent candidates)
        for g in g4_gaps:
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}",
                "roadmap_id": roadmap_id,
                "horizon": 1,
                "category": "quick_cv_win",
                "title_ar": f"تأكيد وإدراج مهارة {g['name']}",
                "title_en": f"Confirming & listing latent skill {g['name']}",
                "description_ar": f"مهارة شائعة في هذا الدور؛ أكد ممارستك لها مع ذكر السياق الوظيفي.",
                "description_en": f"Highly demanded in this role; confirm your practice with role context.",
                "status": "todo",
                "readiness_impact": g.get("readiness_delta_if_fixed", 5),
                "closes_gap": f"G4:{g['name']}",
                "project_brief": "",
            })

        # ── Horizon 2 (Days 15–45): Capability Building & Portfolio Proof ──
        for idx, g in enumerate(g5_gaps[:2]):
            proj = proof_projects[idx] if idx < len(proof_projects) else None
            p_brief = json.dumps(proj) if proj else ""
            p_name = proj.get("project_name_ar") if proj else f"مشروع تطبيقي لإتقان {g['name']}"
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}",
                "roadmap_id": roadmap_id,
                "horizon": 2,
                "category": "skill_and_project",
                "title_ar": p_name,
                "title_en": f"Capstone proof project for {g['name']}",
                "description_ar": f"تنفيذ مشروع عملي متكامل وإضافته لمحفظة أعمالك وقسم المشاريع في السيرة.",
                "description_en": f"Build and document an end-to-end proof project demonstrating {g['name']}.",
                "status": "todo",
                "readiness_impact": g.get("readiness_delta_if_fixed", 8),
                "closes_gap": f"G5:{g['name']}",
                "project_brief": p_brief,
            })

        # ── Horizon 3 (Days 46–90): Professional Gates & Target Pivot ──
        for g in g6_gaps:
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}",
                "roadmap_id": roadmap_id,
                "horizon": 3,
                "category": "certification_gate",
                "title_ar": f"التحضير لشهادة / ترخيص {g['name']}",
                "title_en": f"Preparing for {g['name']} certification gate",
                "description_ar": f"بوابة مهنية أساسية مطلوبة في {g.get('demand_percent', 25)}% من وظائف الدور.",
                "description_en": f"Key market gate demanded in {g.get('demand_percent', 25)}% of target role postings.",
                "status": "todo",
                "readiness_impact": g.get("readiness_delta_if_fixed", 15),
                "closes_gap": f"G6:{g['name']}",
                "project_brief": "",
            })

        if not milestones:
            # No diagnosed gap is not the absence of a roadmap. Offer a
            # verifiable review task; completion must not fabricate skills or
            # promise an unmeasured readiness increase.
            milestones.append({
                "id": f"m-{uuid.uuid4().hex[:8]}", "roadmap_id": roadmap_id,
                "horizon": 1, "category": "profile_review",
                "title_ar": "راجع ملفك وأدلة خبرتك للوظيفة المستهدفة",
                "title_en": "Review your profile and evidence for the target role",
                "description_ar": "أكد المسمى المستهدف، وراجع سيرتك وأمثلة خبرتك، ثم حدّث التحليل. لم يحدد التحليل فجوة قابلة للتحويل إلى خطوة تعلم حالياً.",
                "description_en": "Confirm the target role, review your CV and work examples, then refresh the analysis. No actionable learning gap was identified.",
                "status": "todo", "readiness_impact": 0,
                "closes_gap": "", "project_brief": "",
            })

        target_readiness = max(current_readiness, min(95, current_readiness + sum(m["readiness_impact"] for m in milestones)))

        with self._connect() as conn:
            # Set older roadmaps for user to archived
            conn.execute("UPDATE career_roadmaps SET status='archived' WHERE user=?", (user,))
            conn.execute(
                """
                INSERT INTO career_roadmaps (
                    id, user, target_role, current_readiness, target_readiness, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (roadmap_id, user, target_role, current_readiness, target_readiness, now_str, now_str),
            )
            for m in milestones:
                conn.execute(
                    """
                    INSERT INTO roadmap_milestones (
                        id, roadmap_id, horizon, category, title_ar, title_en,
                        description_ar, description_en, status, readiness_impact, closes_gap, project_brief
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        m["id"],
                        m["roadmap_id"],
                        m["horizon"],
                        m["category"],
                        m["title_ar"],
                        m["title_en"],
                        m["description_ar"],
                        m["description_en"],
                        m["status"],
                        m["readiness_impact"],
                        m["closes_gap"],
                        m["project_brief"],
                    ),
                )

        return {
            "id": roadmap_id,
            "user": user,
            "target_role": target_role,
            "current_readiness": current_readiness,
            "target_readiness": target_readiness,
            "status": "active",
            "milestones": milestones,
            "created_at": now_str,
        }

    def get_active_roadmap(self, user: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM career_roadmaps WHERE user=? AND status='active' ORDER BY updated_at DESC LIMIT 1",
                (user,),
            ).fetchone()
            if not row:
                return None
            rdmp = dict(row)
            m_rows = conn.execute(
                "SELECT * FROM roadmap_milestones WHERE roadmap_id=? ORDER BY horizon ASC",
                (rdmp["id"],),
            ).fetchall()
            rdmp["milestones"] = [dict(m) for m in m_rows]
            return rdmp

    def update_milestone_status(self, user: str, milestone_id: str, new_status: str) -> dict[str, Any]:
        valid_statuses = ("todo", "in_progress", "completed", "skipped")
        if new_status not in valid_statuses:
            raise ValueError(f"Invalid status: {new_status}. Must be one of {valid_statuses}")

        now_str = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM roadmap_milestones WHERE id=?", (milestone_id,)).fetchone()
            if not row:
                raise ValueError("Milestone not found")
            m = dict(row)

            # Security isolation: verify milestone belongs to a roadmap owned by this user
            rdmp = conn.execute(
                "SELECT * FROM career_roadmaps WHERE id=? AND user=?",
                (m["roadmap_id"], user),
            ).fetchone()
            if not rdmp:
                return False

            old_status = m["status"]
            impact = int(m.get("readiness_impact") or 0)
            current_rd = int(rdmp["current_readiness"] or 0)
            if old_status != "completed" and new_status == "completed":
                new_readiness = min(95, current_rd + impact)
            elif old_status == "completed" and new_status != "completed":
                new_readiness = max(0, current_rd - impact)
            else:
                new_readiness = current_rd

            conn.execute(
                "UPDATE roadmap_milestones SET status=?, completed_at=? WHERE id=?",
                (new_status, now_str if new_status == "completed" else "", milestone_id),
            )
            conn.execute(
                "UPDATE career_roadmaps SET current_readiness=?, updated_at=? WHERE id=?",
                (new_readiness, now_str, m["roadmap_id"]),
            )

        return {
            "milestone_id": milestone_id,
            "status": new_status,
            "completed_at": now_str if new_status == "completed" else "",
            "readiness_impact": m["readiness_impact"],
            "closes_gap": m["closes_gap"],
            "current_readiness": new_readiness,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Advisor Sessions (CI-401)
    # ─────────────────────────────────────────────────────────────────────────

    def get_or_create_advisor_session(self, user: str, target_role: str = "") -> dict[str, Any]:
        """Gets the most recent advisor session for the user or creates a new one."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM advisor_sessions WHERE user=? ORDER BY updated_at DESC LIMIT 1",
                (user,),
            ).fetchone()
            if row:
                session = dict(row)
                session["messages"] = json.loads(session.get("messages_json") or "[]")
                return session

            session_id = f"adv-{uuid.uuid4().hex[:12]}"
            now_str = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                INSERT INTO advisor_sessions (id, user, target_role, messages_json, created_at, updated_at)
                VALUES (?, ?, ?, '[]', ?, ?)
                """,
                (session_id, user, target_role, now_str, now_str),
            )
            return {
                "id": session_id,
                "user": user,
                "target_role": target_role,
                "messages": [],
                "created_at": now_str,
                "updated_at": now_str,
            }

    def get_advisor_session(self, user: str, session_id: str) -> Optional[dict[str, Any]]:
        """Gets an advisor session for a specific user, ensuring ownership isolation."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM advisor_sessions WHERE id=? AND user=?",
                (session_id, user),
            ).fetchone()
            if not row:
                return None
            session = dict(row)
            session["messages"] = json.loads(session.get("messages_json") or "[]")
            return session

    def append_advisor_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: Optional[dict[str, Any]] = None,
        user: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Appends a message to the advisor session and persists to SQLite with strict ownership check."""
        if not user or not str(user).strip():
            raise PermissionError("user is required for advisor session access")
        now_str = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM advisor_sessions WHERE id=? AND user=?",
                (session_id, user),
            ).fetchone()
            if not row:
                raise PermissionError("Advisor session not found or access denied")
            session = dict(row)
            messages = json.loads(session.get("messages_json") or "[]")
            new_msg = {
                "role": role,
                "content": content,
                "timestamp": now_str,
                "metadata": metadata or {},
            }
            messages.append(new_msg)
            if len(messages) > 24:
                messages = messages[-24:]

            conn.execute(
                "UPDATE advisor_sessions SET messages_json=?, updated_at=? WHERE id=? AND user=?",
                (json.dumps(messages), now_str, session_id, user),
            )
            return messages

    def get_advisor_messages(self, session_id: str, user: Optional[str] = None) -> list[dict[str, Any]]:
        if not user or not str(user).strip():
            raise PermissionError("user is required for advisor session access")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT messages_json FROM advisor_sessions WHERE id=? AND user=?",
                (session_id, user),
            ).fetchone()
            if not row:
                return []
            return json.loads(row["messages_json"] or "[]")


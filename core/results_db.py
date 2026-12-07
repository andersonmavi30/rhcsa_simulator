"""
SQLite backend for RHCSA Simulator v4.0.0
Replaces JSON file storage with structured database.
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from config import settings


logger = logging.getLogger(__name__)


class ResultsDB:
    """SQLite backend for exam results and practice history."""

    def __init__(self, db_path=None):
        self.db_path = str(db_path or settings.DB_PATH)
        self._init_db()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        """Create tables if they don't exist."""
        conn = self._get_conn()
        try:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS exam_results (
                    exam_id TEXT PRIMARY KEY,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    duration_seconds INTEGER,
                    total_score INTEGER NOT NULL,
                    max_score INTEGER NOT NULL,
                    percentage REAL NOT NULL,
                    passed INTEGER NOT NULL,
                    reboot_passed INTEGER,
                    task_count INTEGER,
                    mode TEXT DEFAULT 'exam',
                    created_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS task_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    exam_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    domain INTEGER,
                    description TEXT,
                    score INTEGER NOT NULL,
                    max_score INTEGER NOT NULL,
                    passed INTEGER NOT NULL,
                    persistence_passed INTEGER,
                    checks_json TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (exam_id) REFERENCES exam_results(exam_id)
                );

                CREATE TABLE IF NOT EXISTS practice_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    domain INTEGER,
                    score INTEGER NOT NULL,
                    max_score INTEGER NOT NULL,
                    passed INTEGER NOT NULL,
                    persistence_passed INTEGER,
                    mode TEXT DEFAULT 'practice',
                    created_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS weak_areas (
                    category TEXT PRIMARY KEY,
                    attempts INTEGER DEFAULT 0,
                    passes INTEGER DEFAULT 0,
                    total_score INTEGER DEFAULT 0,
                    total_max_score INTEGER DEFAULT 0,
                    success_rate REAL DEFAULT 0.0,
                    last_attempt TEXT,
                    spaced_repetition_due TEXT,
                    easiness_factor REAL DEFAULT 2.5,
                    interval_days INTEGER DEFAULT 1,
                    repetitions INTEGER DEFAULT 0
                );


                CREATE TABLE IF NOT EXISTS study_sessions (
                    session_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    variant TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    duration_seconds INTEGER,
                    created_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS study_task_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    category TEXT,
                    domain INTEGER,
                    chapter TEXT,
                    objective TEXT,
                    task_source TEXT,
                    started_at TEXT,
                    finished_at TEXT,
                    elapsed_seconds INTEGER,
                    attempts INTEGER DEFAULT 0,
                    hints_used INTEGER DEFAULT 0,
                    passed INTEGER NOT NULL,
                    score INTEGER,
                    max_score INTEGER,
                    attempt_log_json TEXT,
                    hint_events_json TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (session_id)
                        REFERENCES study_sessions(session_id)
                );

                CREATE INDEX IF NOT EXISTS idx_study_sessions_mode
                    ON study_sessions(mode);

                CREATE INDEX IF NOT EXISTS idx_study_task_session
                    ON study_task_evidence(session_id);

                CREATE INDEX IF NOT EXISTS idx_study_task_category
                    ON study_task_evidence(category);

                CREATE INDEX IF NOT EXISTS idx_task_results_exam
                    ON task_results(exam_id);
                CREATE INDEX IF NOT EXISTS idx_task_results_category
                    ON task_results(category);
                CREATE INDEX IF NOT EXISTS idx_practice_category
                    ON practice_history(category);
                CREATE INDEX IF NOT EXISTS idx_practice_created
                    ON practice_history(created_at);
            """)
            conn.commit()

            # Migration: add Study Tracker evidence columns.
            evidence_columns = {
                "checks_json": "TEXT",
                "persistence_passed": "INTEGER",
                "reboot_passed": "INTEGER",
                "boot_blockers_json": "TEXT",
                "tasks_lost_points_json": "TEXT",
                "fault_injected": "INTEGER DEFAULT 0",
                "scenario_type": "TEXT",
                "commands_executed_json": "TEXT",
            }

            for col, sql_type in evidence_columns.items():
                try:
                    conn.execute(
                        f"ALTER TABLE study_task_evidence "
                        f"ADD COLUMN {col} {sql_type}"
                    )
                    conn.commit()
                except sqlite3.OperationalError:
                    pass

            # Migration: persist the active RHCSA exam version.
            version_columns = {
                "exam_version": "INTEGER",
            }

            for table in ("study_sessions", "study_task_evidence"):
                for col, sql_type in version_columns.items():
                    try:
                        conn.execute(
                            f"ALTER TABLE {table} ADD COLUMN {col} {sql_type}"
                        )
                        conn.commit()
                    except sqlite3.OperationalError:
                        pass

            # Migration: persist the active RHCSA exam version.
            version_columns = {
                "exam_version": "INTEGER",
            }

            for table in ("study_sessions", "study_task_evidence"):
                for col, sql_type in version_columns.items():
                    try:
                        conn.execute(
                            f"ALTER TABLE {table} ADD COLUMN {col} {sql_type}"
                        )
                        conn.commit()
                    except sqlite3.OperationalError:
                        pass

            # Migration: add hints/exam_tips columns if not present
            for col in ('hints_json', 'exam_tips_json'):
                try:
                    conn.execute(f"ALTER TABLE task_results ADD COLUMN {col} TEXT")
                    conn.commit()
                except sqlite3.OperationalError:
                    pass  # column already exists
        finally:
            conn.close()


    def save_study_session(
        self,
        session_id,
        mode,
        variant=None,
        started_at=None,
        finished_at=None,
        duration_seconds=None,
        exam_version=None,
    ):
        """Persist one Study Tracker session."""
        conn = self._get_conn()
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO study_sessions
                (session_id, mode, variant, started_at, finished_at,
                 duration_seconds, exam_version)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    mode,
                    variant,
                    started_at,
                    finished_at,
                    duration_seconds,
                    exam_version,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get_study_sessions(self, limit=None):
        """Return persisted Study Tracker sessions."""
        conn = self._get_conn()
        try:
            query = (
                "SELECT * FROM study_sessions "
                "ORDER BY created_at DESC"
            )
            params = ()

            if limit is not None:
                query += " LIMIT ?"
                params = (int(limit),)

            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def save_task_evidence(
        self,
        session_id,
        task_id,
        mode,
        category=None,
        domain=None,
        chapter=None,
        objective=None,
        task_source=None,
        started_at=None,
        finished_at=None,
        elapsed_seconds=None,
        attempts=0,
        hints_used=0,
        passed=False,
        score=None,
        max_score=None,
        attempt_log=None,
        hint_events=None,
        checks=None,
        persistence_passed=None,
        reboot_passed=None,
        boot_blockers=None,
        tasks_lost_points=None,
        fault_injected=False,
        scenario_type=None,
        commands_executed=None,
        exam_version=None,
    ):
        """Persist detailed evidence for one completed task."""
        conn = self._get_conn()
        try:
            conn.execute(
                """
                INSERT INTO study_task_evidence
                (session_id, task_id, mode, category, domain, chapter,
                 objective, task_source, started_at, finished_at,
                 elapsed_seconds, attempts, hints_used, passed, score,
                 max_score, attempt_log_json, hint_events_json,
                 checks_json, persistence_passed, reboot_passed,
                 boot_blockers_json, tasks_lost_points_json,
                 fault_injected, scenario_type, commands_executed_json,
                 exam_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    task_id,
                    mode,
                    category,
                    domain,
                    chapter,
                    objective,
                    task_source,
                    started_at,
                    finished_at,
                    elapsed_seconds,
                    attempts,
                    hints_used,
                    1 if passed else 0,
                    score,
                    max_score,
                    json.dumps(attempt_log or []),
                    json.dumps(hint_events or []),
                    json.dumps(checks or []),
                    (
                        1 if persistence_passed
                        else 0 if persistence_passed is not None
                        else None
                    ),
                    (
                        1 if reboot_passed
                        else 0 if reboot_passed is not None
                        else None
                    ),
                    json.dumps(boot_blockers or []),
                    json.dumps(tasks_lost_points or []),
                    1 if fault_injected else 0,
                    scenario_type,
                    json.dumps(commands_executed or []),
                    exam_version,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get_task_evidence(self, session_id=None, task_id=None):
        """Return detailed Study Tracker task evidence."""
        conn = self._get_conn()
        try:
            query = "SELECT * FROM study_task_evidence WHERE 1=1"
            params = []

            if session_id is not None:
                query += " AND session_id = ?"
                params.append(session_id)

            if task_id is not None:
                query += " AND task_id = ?"
                params.append(task_id)

            query += " ORDER BY id ASC"

            rows = conn.execute(query, params).fetchall()
            result = []

            for row in rows:
                item = dict(row)
                json_fields = {
                    "attempt_log_json": "attempt_log",
                    "hint_events_json": "hint_events",
                    "checks_json": "checks",
                    "boot_blockers_json": "boot_blockers",
                    "tasks_lost_points_json": "tasks_lost_points",
                    "commands_executed_json": "commands_executed",
                }

                for database_field, result_field in json_fields.items():
                    value = item.pop(database_field, None)
                    item[result_field] = json.loads(value or "[]")

                result.append(item)

            return result
        finally:
            conn.close()


    def save_session_context(self, context):
        """Persist a complete SessionContext snapshot."""
        self.save_study_session(
            session_id=context.session_id,
            mode=context.mode,
            variant=context.variant,
            started_at=context.started_at,
            finished_at=context.finished_at,
            exam_version=getattr(context, "exam_version", None),
            duration_seconds=(
                context._elapsed_seconds(
                    context.started_at,
                    context.finished_at,
                )
                if context.finished_at
                else None
            ),
        )

        conn = self._get_conn()
        try:
            conn.execute(
                "DELETE FROM study_task_evidence WHERE session_id = ?",
                (context.session_id,),
            )
            conn.commit()
        finally:
            conn.close()

        for task in context.task_history:
            result = task.get("result") or {}

            self.save_task_evidence(
                session_id=context.session_id,
                task_id=task.get("task_id"),
                mode=context.mode,
                category=task.get("category"),
                domain=task.get("domain"),
                chapter=task.get("chapter"),
                objective=task.get("objective"),
                task_source=task.get("task_source"),
                started_at=task.get("started_at"),
                finished_at=task.get("finished_at"),
                elapsed_seconds=task.get("elapsed_seconds"),
                attempts=task.get("attempts", 0),
                hints_used=task.get("hints_used", 0),
                passed=result.get("passed", False),
                score=result.get("score"),
                max_score=result.get("max_score"),
                attempt_log=task.get("attempt_log", []),
                hint_events=task.get("hint_events", []),
                checks=(task.get("evidence") or {}).get(
                    "validation", {}
                ).get("checks", []),
                persistence_passed=result.get(
                    "persistence_passed"
                ),
                reboot_passed=(
                    (task.get("evidence") or {}).get("reboot") or {}
                ).get("boot_success"),
                boot_blockers=(
                    (task.get("evidence") or {}).get("reboot") or {}
                ).get("boot_blockers", []),
                tasks_lost_points=(
                    (task.get("evidence") or {}).get("reboot") or {}
                ).get("tasks_lost_points", []),
                fault_injected=(task.get("evidence") or {}).get(
                    "fault_injected", False
                ),
                scenario_type=(task.get("evidence") or {}).get(
                    "scenario_type"
                ),
                commands_executed=(task.get("evidence") or {}).get(
                    "commands_executed", []
                ),
                exam_version=getattr(context, "exam_version", None),
            )

    def save_exam_result(self, exam_id, start_time, end_time, duration_seconds,
                         total_score, max_score, passed, reboot_passed=None,
                         task_count=None, mode='exam'):
        """Save an exam result."""
        percentage = (total_score / max_score * 100) if max_score > 0 else 0
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT OR REPLACE INTO exam_results
                (exam_id, start_time, end_time, duration_seconds, total_score,
                 max_score, percentage, passed, reboot_passed, task_count, mode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (exam_id, start_time, end_time, duration_seconds,
                  total_score, max_score, percentage,
                  1 if passed else 0,
                  1 if reboot_passed else (0 if reboot_passed is not None else None),
                  task_count, mode))
            conn.commit()
        finally:
            conn.close()
        self._autosave()

    def save_task_result(self, exam_id, task_id, category, difficulty, domain,
                         description, score, max_score, passed,
                         persistence_passed=None, checks=None,
                         hints=None, exam_tips=None):
        """Save a per-task result."""
        checks_json = json.dumps(checks) if checks else None
        hints_json = json.dumps(hints) if hints else None
        exam_tips_json = json.dumps(exam_tips) if exam_tips else None
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO task_results
                (exam_id, task_id, category, difficulty, domain, description,
                 score, max_score, passed, persistence_passed, checks_json,
                 hints_json, exam_tips_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (exam_id, task_id, category, difficulty, domain, description,
                  score, max_score, 1 if passed else 0,
                  1 if persistence_passed else (0 if persistence_passed is not None else None),
                  checks_json, hints_json, exam_tips_json))
            conn.commit()
        finally:
            conn.close()
        self._autosave()

    def get_exam_task_results(self, exam_id):
        """Get all per-task results for a specific exam, in order."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT * FROM task_results WHERE exam_id = ? ORDER BY id ASC
            """, (exam_id,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def save_practice_attempt(self, task_id, category, difficulty, domain,
                               score, max_score, passed,
                               persistence_passed=None, mode='practice'):
        """Save a practice attempt."""
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO practice_history
                (task_id, category, difficulty, domain, score, max_score,
                 passed, persistence_passed, mode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (task_id, category, difficulty, domain, score, max_score,
                  1 if passed else 0,
                  1 if persistence_passed else (0 if persistence_passed is not None else None),
                  mode))
            conn.commit()
            self._update_weak_area(category, score, max_score, passed)
        finally:
            conn.close()
        self._autosave()

    def _autosave(self):
        """Mirror the DB to the on-disk autosave code (progress_code.autosave)
        after each recorded result, so history survives a reinstall — the DB
        itself lives inside INSTALL_DIR, which install.sh wipes. Best-effort:
        recording a result must never fail because the autosave couldn't be
        written."""
        try:
            from core import progress_code
            progress_code.autosave(self)
        except Exception:
            pass

    def _update_weak_area(self, category, score, max_score, passed, when=None):
        """Update weak area stats using SM-2 algorithm.

        `when` (ISO string) backdates the attempt — used when replaying
        history in rebuild_weak_areas(); defaults to now for live updates."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM weak_areas WHERE category = ?", (category,)
            ).fetchone()

            now = when or datetime.now().isoformat()

            if row is None:
                ef = 2.5
                interval = 1
                reps = 0
            else:
                ef = row['easiness_factor']
                interval = row['interval_days']
                reps = row['repetitions']

            # SM-2 algorithm.
            # Map the pass/fail + score onto SM-2's 0-5 quality grade. A perfect
            # score must reach 5 — at q=4 the EF delta is exactly 0, so without a
            # 5 the easiness factor could only ever stay flat or shrink toward the
            # 1.3 floor (intervals would never grow).
            if passed:
                if score >= max_score:
                    quality = 5
                elif score >= max_score * 0.9:
                    quality = 4
                else:
                    quality = 3
                reps += 1
                if reps == 1:
                    interval = 1
                elif reps == 2:
                    interval = 6
                else:
                    interval = int(interval * ef)
            else:
                quality = 1
                reps = 0
                interval = 1

            ef = max(1.3, ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
            base = datetime.fromisoformat(now) if when else datetime.now()
            due = (base + timedelta(days=interval)).isoformat()

            attempts = (row['attempts'] + 1) if row else 1
            passes = (row['passes'] + (1 if passed else 0)) if row else (1 if passed else 0)
            total_score_acc = (row['total_score'] + score) if row else score
            total_max_acc = (row['total_max_score'] + max_score) if row else max_score
            success_rate = passes / attempts if attempts > 0 else 0

            conn.execute("""
                INSERT OR REPLACE INTO weak_areas
                (category, attempts, passes, total_score, total_max_score,
                 success_rate, last_attempt, spaced_repetition_due,
                 easiness_factor, interval_days, repetitions)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (category, attempts, passes, total_score_acc, total_max_acc,
                  success_rate, now, due, ef, interval, reps))
            conn.commit()
        finally:
            conn.close()

    def list_recent_practice(self, limit=30):
        """Most recent practice/adaptive attempts, newest first (for pruning)."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT id, task_id, category, score, max_score, passed, mode,
                       created_at
                FROM practice_history ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def delete_practice_attempts(self, ids):
        """Delete specific practice attempts by row id. Returns rows deleted.
        Callers should rebuild_weak_areas() afterwards."""
        if not ids:
            return 0
        conn = self._get_conn()
        try:
            marks = ','.join('?' for _ in ids)
            cur = conn.execute(
                f"DELETE FROM practice_history WHERE id IN ({marks})",
                list(ids))
            conn.commit()
        finally:
            conn.close()
        self._autosave()
        return cur.rowcount

    def rebuild_weak_areas(self):
        """Recompute ALL weak-area/SM-2 state from the surviving practice
        history. Without this, pruned attempts kept polluting the adaptive
        stats: deleting rows never touched weak_areas. Replays every attempt
        in order, backdated to its original timestamp."""
        conn = self._get_conn()
        try:
            conn.execute("DELETE FROM weak_areas")
            conn.commit()
            rows = conn.execute(
                "SELECT category, score, max_score, passed, created_at "
                "FROM practice_history ORDER BY created_at ASC, id ASC"
            ).fetchall()
        finally:
            conn.close()
        for r in rows:
            when = None
            try:
                # SQLite CURRENT_TIMESTAMP is 'YYYY-MM-DD HH:MM:SS'
                when = datetime.strptime(
                    r['created_at'], '%Y-%m-%d %H:%M:%S').isoformat()
            except (TypeError, ValueError):
                pass
            self._update_weak_area(r['category'], r['score'],
                                   r['max_score'], bool(r['passed']),
                                   when=when)
        self._autosave()
        return len(rows)

    def get_recent_exams(self, limit=10):
        """Get recent exam results."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT * FROM exam_results
                ORDER BY created_at DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_weak_categories(self, threshold=0.7, limit=5):
        """Get categories with success rate below threshold."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT * FROM weak_areas
                WHERE success_rate < ? AND attempts >= 3
                ORDER BY success_rate ASC LIMIT ?
            """, (threshold, limit)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_due_categories(self):
        """Get categories due for spaced repetition practice."""
        now = datetime.now().isoformat()
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT * FROM weak_areas
                WHERE spaced_repetition_due <= ?
                ORDER BY success_rate ASC
            """, (now,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_category_stats(self, category):
        """Get stats for a specific category."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM weak_areas WHERE category = ?", (category,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_all_category_stats(self):
        """Get stats for all categories."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM weak_areas ORDER BY success_rate ASC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_persistence_failure_tasks(self):
        """Get task IDs that frequently fail persistence checks."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT task_id, category, COUNT(*) as failures
                FROM task_results
                WHERE persistence_passed = 0
                GROUP BY task_id
                ORDER BY failures DESC
                LIMIT 10
            """).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_exam_count(self):
        """Get total number of exams taken."""
        conn = self._get_conn()
        try:
            row = conn.execute("SELECT COUNT(*) as cnt FROM exam_results").fetchone()
            return row['cnt']
        finally:
            conn.close()

    def get_practice_count(self):
        """Get total number of practice attempts."""
        conn = self._get_conn()
        try:
            row = conn.execute("SELECT COUNT(*) as cnt FROM practice_history").fetchone()
            return row['cnt']
        finally:
            conn.close()



    def get_activity_history(self, limit=None, mode=None):
        """Return task activity ordered from newest to oldest."""
        conn = self._get_conn()
        try:
            query = """
                SELECT *
                FROM study_task_evidence
            """
            params = []
            if mode is not None:
                query += " WHERE mode = ?"
                params.append(mode)

            query += " ORDER BY created_at DESC, id DESC"

            if limit is not None:
                query += " LIMIT ?"
                params.append(int(limit))

            return [
                dict(row)
                for row in conn.execute(query, params).fetchall()
            ]
        finally:
            conn.close()

    def get_total_study_time(self, mode=None):
        """Return accumulated study time in seconds."""
        conn = self._get_conn()
        try:
            query = """
                SELECT
                    COALESCE(SUM(duration_seconds), 0) AS session_seconds,
                    COALESCE((
                        SELECT SUM(elapsed_seconds)
                        FROM study_task_evidence
                        {where_tasks}
                    ), 0) AS task_seconds
                FROM study_sessions
                {where_sessions}
            """

            where_sessions = ""
            where_tasks = ""
            params = []

            if mode is not None:
                where_sessions = "WHERE mode = ?"
                where_tasks = "WHERE mode = ?"
                params = [mode, mode]

            query = query.format(
                where_sessions=where_sessions,
                where_tasks=where_tasks,
            )

            row = conn.execute(query, params).fetchone()
            return {
                "session_seconds": row["session_seconds"] or 0,
                "task_seconds": row["task_seconds"] or 0,
            }
        finally:
            conn.close()

    def get_hint_usage(self, mode=None):
        """Return hint usage totals and usage by mode."""
        conn = self._get_conn()
        try:
            query = """
                SELECT
                    COALESCE(SUM(hints_used), 0) AS hints_used,
                    COUNT(*) AS tasks
                FROM study_task_evidence
            """
            params = []

            if mode is not None:
                query += " WHERE mode = ?"
                params.append(mode)

            row = conn.execute(query, params).fetchone()
            return {
                "hints_used": row["hints_used"] or 0,
                "tasks": row["tasks"] or 0,
            }
        finally:
            conn.close()

    def get_approval_rate(self, mode=None):
        """Return task approval totals and rate."""
        conn = self._get_conn()
        try:
            query = """
                SELECT
                    COUNT(*) AS total_tasks,
                    COALESCE(SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END), 0)
                        AS approved_tasks
                FROM study_task_evidence
            """
            params = []

            if mode is not None:
                query += " WHERE mode = ?"
                params.append(mode)

            row = conn.execute(query, params).fetchone()
            total = row["total_tasks"] or 0
            approved = row["approved_tasks"] or 0

            return {
                "total_tasks": total,
                "approved_tasks": approved,
                "approval_rate": approved / total if total else 0.0,
            }
        finally:
            conn.close()

    def get_pending_tasks(self, mode=None):
        """Return task evidence entries not yet approved."""
        conn = self._get_conn()
        try:
            query = """
                SELECT *
                FROM study_task_evidence
                WHERE passed = 0
            """
            params = []

            if mode is not None:
                query += " AND mode = ?"
                params.append(mode)

            query += " ORDER BY created_at ASC, id ASC"

            return [
                dict(row)
                for row in conn.execute(query, params).fetchall()
            ]
        finally:
            conn.close()

    def get_mode_comparison(self):
        """Compare activity, time and approval by simulator mode."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """
                SELECT
                    mode,
                    COUNT(*) AS tasks,
                    COALESCE(SUM(attempts), 0) AS attempts,
                    COALESCE(SUM(hints_used), 0) AS hints_used,
                    COALESCE(SUM(elapsed_seconds), 0) AS elapsed_seconds,
                    COALESCE(
                        SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END), 0
                    ) AS approved_tasks
                FROM study_task_evidence
                GROUP BY mode
                ORDER BY mode
                """
            ).fetchall()

            result = []
            for row in rows:
                item = dict(row)
                item["approval_rate"] = (
                    item["approved_tasks"] / item["tasks"]
                    if item["tasks"] else 0.0
                )
                result.append(item)

            return result
        finally:
            conn.close()

    def get_mastery_report(self, dimension="category", min_attempts=3,
                           mastery_rate=0.80):
        """Return exposure, practice, approval and mastery by dimension.

        Supported dimensions: category, domain, chapter, objective, mode,
        exam_version.
        """
        allowed = {
            "category": "category",
            "domain": "domain",
            "chapter": "chapter",
            "objective": "objective",
            "mode": "mode",
            "exam_version": "exam_version",
        }

        if dimension not in allowed:
            raise ValueError(f"Unsupported mastery dimension: {dimension}")

        field = allowed[dimension]
        conn = self._get_conn()

        try:
            rows = conn.execute(
                f"""
                SELECT
                    {field} AS dimension_value,
                    COUNT(*) AS exposure_count,
                    COALESCE(SUM(attempts), 0) AS practice_attempts,
                    SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END)
                        AS approved_tasks,
                    COALESCE(SUM(score), 0) AS total_score,
                    COALESCE(SUM(max_score), 0) AS total_max_score,
                    COALESCE(SUM(hints_used), 0) AS hints_used,
                    COALESCE(SUM(elapsed_seconds), 0) AS elapsed_seconds
                FROM study_task_evidence
                WHERE {field} IS NOT NULL
                GROUP BY {field}
                ORDER BY {field}
                """
            ).fetchall()

            report = []
            for row in rows:
                item = dict(row)
                exposure = item["exposure_count"] or 0
                attempts = item["practice_attempts"] or 0
                approved = item["approved_tasks"] or 0
                max_score = item["total_max_score"] or 0

                item["approval_rate"] = (
                    approved / exposure if exposure else 0.0
                )
                item["score_rate"] = (
                    item["total_score"] / max_score
                    if max_score else 0.0
                )
                item["mastered"] = (
                    attempts >= int(min_attempts)
                    and item["approval_rate"] >= float(mastery_rate)
                )
                report.append(item)

            return report
        finally:
            conn.close()


    def get_progress_by_chapter(self, min_attempts=3,
                                mastery_rate=0.80):
        """Return mastery metrics grouped by study chapter."""
        return self.get_mastery_report(
            dimension="chapter",
            min_attempts=min_attempts,
            mastery_rate=mastery_rate,
        )

    def compare_exam_versions(self, min_attempts=3,
                               mastery_rate=0.80):
        """Compare mastery metrics between RHCSA versions."""
        return self.get_mastery_report(
            dimension="exam_version",
            min_attempts=min_attempts,
            mastery_rate=mastery_rate,
        )

    def get_progress_by_objective(self, min_attempts=3,
                                  mastery_rate=0.80):
        """Return mastery metrics grouped by official objective."""
        return self.get_mastery_report(
            dimension="objective",
            min_attempts=min_attempts,
            mastery_rate=mastery_rate,
        )

    def get_progress_by_domain(self, min_attempts=3,
                               mastery_rate=0.80):
        """Return mastery metrics grouped by RHCSA domain."""
        return self.get_mastery_report(
            dimension="domain",
            min_attempts=min_attempts,
            mastery_rate=mastery_rate,
        )

    def get_progress_by_mode(self, min_attempts=3,
                             mastery_rate=0.80):
        """Return mastery metrics grouped by simulator mode."""
        return self.get_mastery_report(
            dimension="mode",
            min_attempts=min_attempts,
            mastery_rate=mastery_rate,
        )

    # ── Portable progress (snapshot code) ────────────────────────────────────

    def dump_progress(self):
        """Return all progress needed to reconstruct history + SM-2 state as a
        plain dict. Large regenerable text (descriptions, checks, hints) is
        omitted to keep the exported code small."""
        conn = self._get_conn()
        try:
            exams = [dict(r) for r in conn.execute(
                "SELECT exam_id, start_time, end_time, duration_seconds, "
                "total_score, max_score, percentage, passed, reboot_passed, "
                "task_count, mode FROM exam_results").fetchall()]
            tasks = [dict(r) for r in conn.execute(
                "SELECT exam_id, task_id, category, difficulty, domain, score, "
                "max_score, passed, persistence_passed, created_at "
                "FROM task_results").fetchall()]
            practice = [dict(r) for r in conn.execute(
                "SELECT task_id, category, difficulty, domain, score, max_score, "
                "passed, persistence_passed, mode, created_at "
                "FROM practice_history").fetchall()]
            weak = [dict(r) for r in conn.execute(
                "SELECT category, attempts, passes, total_score, total_max_score, "
                "success_rate, last_attempt, spaced_repetition_due, "
                "easiness_factor, interval_days, repetitions "
                "FROM weak_areas").fetchall()]
            study_sessions = [dict(r) for r in conn.execute(
                "SELECT session_id, mode, variant, started_at, finished_at, "
                "duration_seconds, created_at "
                "FROM study_sessions").fetchall()]
            study_evidence = [dict(r) for r in conn.execute(
                "SELECT session_id, task_id, mode, category, domain, chapter, "
                "objective, task_source, started_at, finished_at, "
                "elapsed_seconds, attempts, hints_used, passed, score, "
                "max_score, attempt_log_json, hint_events_json, created_at "
                "FROM study_task_evidence").fetchall()]

            return {
                'exams': exams,
                'tasks': tasks,
                'practice': practice,
                'weak': weak,
                'study_sessions': study_sessions,
                'study_evidence': study_evidence,
            }
        finally:
            conn.close()

    def load_progress(self, data, mode='replace'):
        """Insert progress from a dump_progress() dict. mode='replace' wipes
        existing history first; mode='merge' keeps it and skips duplicates.
        Returns a dict of how many rows were added per table."""
        counts = {
            'exams': 0,
            'tasks': 0,
            'practice': 0,
            'weak': 0,
            'study_sessions': 0,
            'study_evidence': 0,
        }
        conn = self._get_conn()
        try:
            if mode == 'replace':
                for t in ('task_results', 'exam_results',
                          'practice_history', 'weak_areas'):
                    conn.execute(f"DELETE FROM {t}")

            for e in data.get('exams', []):
                conn.execute("""
                    INSERT OR REPLACE INTO exam_results
                    (exam_id, start_time, end_time, duration_seconds, total_score,
                     max_score, percentage, passed, reboot_passed, task_count, mode)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (e.get('exam_id'), e.get('start_time'), e.get('end_time'),
                      e.get('duration_seconds'), e.get('total_score'),
                      e.get('max_score'), e.get('percentage'), e.get('passed'),
                      e.get('reboot_passed'), e.get('task_count'),
                      e.get('mode', 'exam')))
                counts['exams'] += 1

            for t in data.get('tasks', []):
                if mode == 'merge' and conn.execute(
                        "SELECT 1 FROM task_results WHERE exam_id=? AND task_id=? "
                        "LIMIT 1", (t.get('exam_id'), t.get('task_id'))).fetchone():
                    continue
                conn.execute("""
                    INSERT INTO task_results
                    (exam_id, task_id, category, difficulty, domain, score,
                     max_score, passed, persistence_passed, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (t.get('exam_id'), t.get('task_id'), t.get('category'),
                      t.get('difficulty'), t.get('domain'), t.get('score'),
                      t.get('max_score'), t.get('passed'),
                      t.get('persistence_passed'), t.get('created_at')))
                counts['tasks'] += 1

            for p in data.get('practice', []):
                if mode == 'merge' and conn.execute(
                        "SELECT 1 FROM practice_history WHERE task_id=? AND "
                        "created_at=? AND score=? LIMIT 1",
                        (p.get('task_id'), p.get('created_at'),
                         p.get('score'))).fetchone():
                    continue
                conn.execute("""
                    INSERT INTO practice_history
                    (task_id, category, difficulty, domain, score, max_score,
                     passed, persistence_passed, mode, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (p.get('task_id'), p.get('category'), p.get('difficulty'),
                      p.get('domain'), p.get('score'), p.get('max_score'),
                      p.get('passed'), p.get('persistence_passed'),
                      p.get('mode', 'practice'), p.get('created_at')))
                counts['practice'] += 1

            for session in data.get('study_sessions', []):
                conn.execute(
                    '''
                    INSERT OR REPLACE INTO study_sessions
                    (session_id, mode, variant, started_at, finished_at,
                     duration_seconds, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        session.get('session_id'),
                        session.get('mode'),
                        session.get('variant'),
                        session.get('started_at'),
                        session.get('finished_at'),
                        session.get('duration_seconds'),
                        session.get('created_at'),
                    ),
                )
                counts['study_sessions'] += 1

            for evidence in data.get('study_evidence', []):
                if mode == 'merge' and conn.execute(
                    '''
                    SELECT 1
                    FROM study_task_evidence
                    WHERE session_id = ? AND task_id = ?
                    LIMIT 1
                    ''',
                    (
                        evidence.get('session_id'),
                        evidence.get('task_id'),
                    ),
                ).fetchone():
                    continue

                conn.execute(
                    '''
                    INSERT INTO study_task_evidence
                    (session_id, task_id, mode, category, domain, chapter,
                     objective, task_source, started_at, finished_at,
                     elapsed_seconds, attempts, hints_used, passed, score,
                     max_score, attempt_log_json, hint_events_json,
                     created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            ?, ?, ?)
                    ''',
                    (
                        evidence.get('session_id'),
                        evidence.get('task_id'),
                        evidence.get('mode'),
                        evidence.get('category'),
                        evidence.get('domain'),
                        evidence.get('chapter'),
                        evidence.get('objective'),
                        evidence.get('task_source'),
                        evidence.get('started_at'),
                        evidence.get('finished_at'),
                        evidence.get('elapsed_seconds'),
                        evidence.get('attempts', 0),
                        evidence.get('hints_used', 0),
                        evidence.get('passed', 0),
                        evidence.get('score'),
                        evidence.get('max_score'),
                        evidence.get(
                            'attempt_log_json',
                            '[]',
                        ),
                        evidence.get(
                            'hint_events_json',
                            '[]',
                        ),
                        evidence.get('created_at'),
                    ),
                )
                counts['study_evidence'] += 1

            # SM-2 state is authoritative in the snapshot — take the imported row.
            for w in data.get('weak', []):
                conn.execute("""
                    INSERT OR REPLACE INTO weak_areas
                    (category, attempts, passes, total_score, total_max_score,
                     success_rate, last_attempt, spaced_repetition_due,
                     easiness_factor, interval_days, repetitions)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (w.get('category'), w.get('attempts'), w.get('passes'),
                      w.get('total_score'), w.get('total_max_score'),
                      w.get('success_rate'), w.get('last_attempt'),
                      w.get('spaced_repetition_due'), w.get('easiness_factor'),
                      w.get('interval_days'), w.get('repetitions')))
                counts['weak'] += 1

            conn.commit()
        finally:
            conn.close()
        self._autosave()
        return counts

    def list_exams(self):
        """All exams (id, date, score) for a prune/selection UI."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                "SELECT exam_id, start_time, percentage, passed, mode "
                "FROM exam_results ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def delete_exam(self, exam_id):
        """Remove one exam and its per-task rows. Returns rows deleted."""
        conn = self._get_conn()
        try:
            conn.execute("DELETE FROM task_results WHERE exam_id=?", (exam_id,))
            cur = conn.execute("DELETE FROM exam_results WHERE exam_id=?", (exam_id,))
            conn.commit()
        finally:
            conn.close()
        self._autosave()
        return cur.rowcount

    def clear_practice_history(self):
        """Delete all practice/adaptive attempts. Returns rows deleted."""
        conn = self._get_conn()
        try:
            cur = conn.execute("DELETE FROM practice_history")
            conn.commit()
        finally:
            conn.close()
        self._autosave()
        return cur.rowcount

    def reset_category(self, category):
        """Clear the SM-2 / weak-area state for one category."""
        conn = self._get_conn()
        try:
            cur = conn.execute("DELETE FROM weak_areas WHERE category=?", (category,))
            conn.commit()
        finally:
            conn.close()
        self._autosave()
        return cur.rowcount

    def clear_all_progress(self):
        """Wipe every progress table (used before a full restore)."""
        conn = self._get_conn()
        try:
            for t in (
                'study_task_evidence',
                'study_sessions',
                'task_results',
                'exam_results',
                'practice_history',
                'weak_areas',
            ):
                conn.execute(f"DELETE FROM {t}")
            conn.commit()
        finally:
            conn.close()
        self._autosave()


_results_db = None


def get_results_db():
    global _results_db
    if _results_db is None:
        _results_db = ResultsDB()
    return _results_db

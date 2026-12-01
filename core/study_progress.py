"""
Persistent study progress for RHCSA Simulator.

Stores studied chapters and objectives in the simulator SQLite database.
"""

import sqlite3
from datetime import datetime, timezone

from config import settings
from config.study_mapping import (
    get_chapters_for_category,
    get_objectives_for_category,
)


class StudyProgress:
    """Persistent chapter and objective tracker."""

    def __init__(self, db_path=None):
        self.db_path = str(db_path or settings.DB_PATH)
        self._init_db()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = self._get_conn()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS study_progress (
                    kind TEXT NOT NULL,
                    value TEXT NOT NULL,
                    category TEXT,
                    first_studied_at TEXT NOT NULL,
                    last_studied_at TEXT NOT NULL,
                    visits INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (kind, value)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_study_progress_kind
                ON study_progress(kind)
                """
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def _record(self, kind, value, category=None):
        value = str(value)
        now = self._now()

        conn = self._get_conn()
        try:
            row = conn.execute(
                """
                SELECT visits
                FROM study_progress
                WHERE kind = ? AND value = ?
                """,
                (kind, value),
            ).fetchone()

            if row:
                conn.execute(
                    """
                    UPDATE study_progress
                    SET category = COALESCE(?, category),
                        last_studied_at = ?,
                        visits = visits + 1
                    WHERE kind = ? AND value = ?
                    """,
                    (category, now, kind, value),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO study_progress
                    (kind, value, category, first_studied_at,
                     last_studied_at, visits)
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    (kind, value, category, now, now),
                )

            conn.commit()
        finally:
            conn.close()

    def mark_chapter_studied(self, chapter, category=None):
        """Mark one chapter as studied."""
        self._record("chapter", int(chapter), category)

    def mark_objective_studied(self, objective, category=None):
        """Mark one objective as studied."""
        self._record("objective", objective, category)

    def mark_category_studied(self, category):
        """Mark all mapped chapters and objectives for a category."""
        for chapter in get_chapters_for_category(category):
            self.mark_chapter_studied(chapter, category)

        for objective in get_objectives_for_category(category):
            self.mark_objective_studied(objective, category)

    def get_studied_chapters(self):
        """Return studied chapter numbers."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """
                SELECT value
                FROM study_progress
                WHERE kind = 'chapter'
                ORDER BY CAST(value AS INTEGER)
                """
            ).fetchall()
            return [int(row["value"]) for row in rows]
        finally:
            conn.close()

    def get_studied_objectives(self):
        """Return studied objective identifiers."""
        conn = self._get_conn()
        try:
            rows = conn.execute(
                """
                SELECT value
                FROM study_progress
                WHERE kind = 'objective'
                ORDER BY value
                """
            ).fetchall()
            return [row["value"] for row in rows]
        finally:
            conn.close()

    def is_chapter_studied(self, chapter):
        return int(chapter) in set(self.get_studied_chapters())

    def is_objective_studied(self, objective):
        return objective in set(self.get_studied_objectives())

    def get_progress(self):
        """Return a JSON-serializable progress snapshot."""
        return {
            "chapters": self.get_studied_chapters(),
            "objectives": self.get_studied_objectives(),
        }

    def clear(self):
        """Clear only study progress."""
        conn = self._get_conn()
        try:
            conn.execute("DELETE FROM study_progress")
            conn.commit()
        finally:
            conn.close()


def get_study_progress(db_path=None):
    """Return a StudyProgress instance."""
    return StudyProgress(db_path=db_path)

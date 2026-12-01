"""Read models backed by the local database."""

from offline_quiz.data.database import Database
from offline_quiz.data.models import DashboardSummary


class DashboardRepository:
    """Loads persisted study totals for the dashboard."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_summary(self) -> DashboardSummary:
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM questions) AS total_questions,
                    (
                        SELECT COUNT(*) FROM sources
                        WHERE status != 'failed'
                    ) AS source_count,
                    (
                        SELECT COUNT(*) FROM attempts
                        WHERE status IN ('completed', 'timed_out')
                    ) AS quiz_attempts,
                    (
                        SELECT
                            CASE
                                WHEN SUM(question_count) > 0
                                THEN SUM(correct_count) * 100.0 / SUM(question_count)
                                ELSE NULL
                            END
                        FROM attempts
                        WHERE status IN ('completed', 'timed_out')
                    ) AS accuracy_percent
                """
            ).fetchone()

        return DashboardSummary(
            total_questions=row["total_questions"],
            source_count=row["source_count"],
            quiz_attempts=row["quiz_attempts"],
            accuracy_percent=row["accuracy_percent"],
        )

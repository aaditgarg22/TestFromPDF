import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from offline_quiz.data.database import (
    SCHEMA_VERSION,
    Database,
    DatabaseVersionError,
    default_database_path,
)
from offline_quiz.data.models import (
    AnswerOption,
    Question,
)
from offline_quiz.data.repositories import DashboardRepository


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database_path = Path(self.temp_directory.name) / "study.sqlite3"
        self.database = Database(self.database_path)

    def test_schema_is_created_with_foreign_keys_enabled(self) -> None:
        with self.database.connection() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            foreign_keys_enabled = connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }

        self.assertEqual(version, SCHEMA_VERSION)
        self.assertEqual(foreign_keys_enabled, 1)
        self.assertTrue(
            {
                "sources",
                "questions",
                "answer_options",
                "question_answers",
                "bookmarks",
                "attempts",
                "responses",
                "response_option_snapshots",
            }.issubset(tables)
        )

    def test_database_reopens_without_losing_saved_records(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO questions (id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "persistent-question",
                    "Saved question",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )

        reopened_database = Database(self.database_path)
        with reopened_database.connection() as connection:
            question = connection.execute(
                "SELECT question_text FROM questions WHERE id = ?",
                ("persistent-question",),
            ).fetchone()

        self.assertEqual(question["question_text"], "Saved question")

    def test_source_removal_detaches_but_preserves_questions(self) -> None:
        source_id = "source-1"
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO sources (id, file_name, stored_path, imported_at)
                VALUES (?, ?, ?, ?)
                """,
                (source_id, "biology.pdf", "library/biology.pdf", "2026-01-01T00:00:00Z"),
            )
            connection.execute(
                """
                INSERT INTO questions (id, source_id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "question-1",
                    source_id,
                    "Which answer is correct?",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )

        with self.database.transaction() as connection:
            connection.execute("DELETE FROM sources WHERE id = ?", (source_id,))

        with self.database.connection() as connection:
            question = connection.execute(
                "SELECT source_id, question_text FROM questions WHERE id = ?",
                ("question-1",),
            ).fetchone()

        self.assertIsNotNone(question)
        self.assertIsNone(question["source_id"])
        self.assertEqual(question["question_text"], "Which answer is correct?")

    def test_transaction_rolls_back_all_writes_after_failure(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "force rollback"):
            with self.database.transaction() as connection:
                connection.execute(
                    """
                    INSERT INTO sources (id, file_name, stored_path, imported_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    ("source-rollback", "notes.pdf", "library/notes.pdf", "2026-01-01T00:00:00Z"),
                )
                raise RuntimeError("force rollback")

        with self.database.connection() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM sources WHERE id = ?",
                ("source-rollback",),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_answer_link_cannot_point_to_another_questions_option(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO questions (id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?), (?, ?, ?, ?)
                """,
                (
                    "question-a",
                    "Question A",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                    "question-b",
                    "Question B",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.execute(
                """
                INSERT INTO answer_options (id, question_id, label, option_text)
                VALUES (?, ?, ?, ?)
                """,
                ("option-b", "question-b", "A", "Answer B"),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT INTO question_answers (question_id, option_id) VALUES (?, ?)",
                    ("question-a", "option-b"),
                )

    def test_question_can_have_multiple_correct_answer_rows(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO questions (id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "multi-answer-question",
                    "Select all correct answers.",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.executemany(
                """
                INSERT INTO answer_options (id, question_id, label, option_text)
                VALUES (?, ?, ?, ?)
                """,
                (
                    ("multi-option-a", "multi-answer-question", "A", "First"),
                    ("multi-option-b", "multi-answer-question", "B", "Second"),
                ),
            )
            connection.executemany(
                "INSERT INTO question_answers (question_id, option_id) VALUES (?, ?)",
                (
                    ("multi-answer-question", "multi-option-a"),
                    ("multi-answer-question", "multi-option-b"),
                ),
            )

        with self.database.connection() as connection:
            correct_count = connection.execute(
                """
                SELECT COUNT(*) FROM question_answers
                WHERE question_id = ?
                """,
                ("multi-answer-question",),
            ).fetchone()[0]

        self.assertEqual(correct_count, 2)

    def test_duplicate_pdf_hash_is_rejected(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO sources (id, file_name, stored_path, sha256, imported_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "source-hash-a",
                    "first.pdf",
                    "library/first.pdf",
                    "same-content-hash",
                    "2026-01-01T00:00:00Z",
                ),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            with self.database.transaction() as connection:
                connection.execute(
                    """
                    INSERT INTO sources (id, file_name, stored_path, sha256, imported_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        "source-hash-b",
                        "copy.pdf",
                        "library/copy.pdf",
                        "same-content-hash",
                        "2026-01-02T00:00:00Z",
                    ),
                )

    def test_response_snapshots_survive_question_deletion(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO questions (id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "question-snapshot",
                    "Original question text",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.execute(
                """
                INSERT INTO answer_options (id, question_id, label, option_text)
                VALUES (?, ?, ?, ?)
                """,
                ("option-snapshot", "question-snapshot", "A", "Original option"),
            )
            connection.execute(
                """
                INSERT INTO attempts (id, mode, status, started_at, question_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                ("attempt-snapshot", "exam", "in_progress", "2026-01-01T00:00:00Z", 1),
            )
            connection.execute(
                """
                INSERT INTO responses (
                    id, attempt_id, question_id, position, question_text_snapshot
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "response-snapshot",
                    "attempt-snapshot",
                    "question-snapshot",
                    0,
                    "Original question text",
                ),
            )
            connection.execute(
                """
                INSERT INTO response_option_snapshots (
                    response_id, option_order, option_id, label_snapshot,
                    option_text_snapshot, is_selected, is_correct
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "response-snapshot",
                    0,
                    "option-snapshot",
                    "A",
                    "Original option",
                    1,
                    1,
                ),
            )
            connection.execute(
                "DELETE FROM questions WHERE id = ?",
                ("question-snapshot",),
            )

        with self.database.connection() as connection:
            response = connection.execute(
                "SELECT question_id, question_text_snapshot FROM responses WHERE id = ?",
                ("response-snapshot",),
            ).fetchone()
            option_snapshot = connection.execute(
                """
                SELECT option_id, label_snapshot, option_text_snapshot
                FROM response_option_snapshots WHERE response_id = ?
                """,
                ("response-snapshot",),
            ).fetchone()

        self.assertIsNone(response["question_id"])
        self.assertEqual(response["question_text_snapshot"], "Original question text")
        self.assertIsNone(option_snapshot["option_id"])
        self.assertEqual(option_snapshot["label_snapshot"], "A")
        self.assertEqual(option_snapshot["option_text_snapshot"], "Original option")

    def test_dashboard_repository_reads_persisted_counts_and_accuracy(self) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO sources (id, file_name, stored_path, imported_at)
                VALUES (?, ?, ?, ?)
                """,
                ("source-dashboard", "history.pdf", "library/history.pdf", "2026-01-01T00:00:00Z"),
            )
            connection.execute(
                """
                INSERT INTO questions (id, source_id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?), (?, ?, ?, ?, ?)
                """,
                (
                    "dashboard-q1",
                    "source-dashboard",
                    "Question 1",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                    "dashboard-q2",
                    "source-dashboard",
                    "Question 2",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.executemany(
                """
                INSERT INTO attempts (
                    id, mode, status, started_at, question_count,
                    correct_count, unanswered_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (
                        "attempt-1",
                        "practice",
                        "completed",
                        "2026-01-01T00:00:00Z",
                        2,
                        1,
                        1,
                    ),
                    (
                        "attempt-2",
                        "exam",
                        "timed_out",
                        "2026-01-02T00:00:00Z",
                        1,
                        1,
                        0,
                    ),
                    (
                        "attempt-open",
                        "exam",
                        "in_progress",
                        "2026-01-03T00:00:00Z",
                        5,
                        5,
                        0,
                    ),
                ),
            )

        summary = DashboardRepository(self.database).get_summary()
        self.assertEqual(summary.total_questions, 2)
        self.assertEqual(summary.source_count, 1)
        self.assertEqual(summary.quiz_attempts, 2)
        self.assertAlmostEqual(summary.accuracy_percent, 200 / 3)

    def test_empty_dashboard_repository_returns_no_accuracy_percentage(self) -> None:
        summary = DashboardRepository(self.database).get_summary()

        self.assertEqual(summary.total_questions, 0)
        self.assertEqual(summary.source_count, 0)
        self.assertEqual(summary.quiz_attempts, 0)
        self.assertIsNone(summary.accuracy_percent)

    def test_new_question_model_supports_multiple_correct_options(self) -> None:
        first = AnswerOption(label="A", option_text="First answer")
        second = AnswerOption(label="B", option_text="Second answer")
        question = Question(
            question_text="Select all correct answers.",
            options=(first, second),
            correct_option_ids=(first.id, second.id),
        )

        self.assertEqual(len(question.correct_option_ids), 2)

    def test_question_model_rejects_an_answer_from_another_question(self) -> None:
        option = AnswerOption(label="A", option_text="Answer")

        with self.assertRaisesRegex(ValueError, "must belong to this question"):
            Question(
                question_text="Select the correct answer.",
                options=(option,),
                correct_option_ids=("not-this-option",),
            )

    def test_default_database_is_under_local_app_data(self) -> None:
        with patch.dict(os.environ, {"LOCALAPPDATA": r"C:\Users\student\AppData\Local"}):
            path = default_database_path()

        self.assertEqual(
            path,
            Path(r"C:\Users\student\AppData\Local")
            / "OfflinePDFQuiz"
            / "offline_pdf_quiz.sqlite3",
        )

    def test_newer_database_schema_is_rejected(self) -> None:
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.execute("PRAGMA user_version = 999")

        with self.assertRaises(DatabaseVersionError):
            Database(self.database_path)


if __name__ == "__main__":
    unittest.main()

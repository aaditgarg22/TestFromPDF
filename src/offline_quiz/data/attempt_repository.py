"""Persistence for resumable quiz attempts and immutable answer snapshots."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    Attempt,
    AttemptMode,
    AttemptResult,
    AttemptStatus,
    Question,
    QuestionFilter,
    QuizQuestion,
    ResponseOptionSnapshot,
    new_id,
    utc_now,
)


@dataclass(frozen=True)
class AttemptHistoryEntry:
    attempt: Attempt
    source_name: str | None


class AttemptRepository:
    """Create, autosave, resume, score, and list quiz attempts."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, attempt: Attempt, questions: Iterable[Question]) -> None:
        questions = tuple(questions)
        if not questions:
            raise ValueError("A quiz needs at least one question.")
        if attempt.time_limit_seconds is not None and attempt.time_limit_seconds <= 0:
            raise ValueError("The timer must be a positive number of seconds.")
        if attempt.status is not AttemptStatus.IN_PROGRESS:
            raise ValueError("A new quiz must be in progress.")

        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO attempts (
                    id, source_id, mode, status, started_at, question_count,
                    question_filter, shuffle_questions, shuffle_options,
                    current_position, time_limit_seconds, deadline_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt.id,
                    attempt.source_id,
                    attempt.mode.value,
                    attempt.status.value,
                    attempt.started_at.isoformat(),
                    len(questions),
                    attempt.question_filter.value,
                    int(attempt.shuffle_questions),
                    int(attempt.shuffle_options),
                    attempt.current_position,
                    attempt.time_limit_seconds,
                    attempt.deadline_at.isoformat() if attempt.deadline_at else None,
                ),
            )
            for position, question in enumerate(questions):
                response_id = new_id()
                connection.execute(
                    """
                    INSERT INTO responses (
                        id, attempt_id, question_id, position,
                        question_text_snapshot, explanation_snapshot
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        response_id,
                        attempt.id,
                        question.id,
                        position,
                        question.question_text,
                        question.explanation,
                    ),
                )
                connection.executemany(
                    """
                    INSERT INTO response_option_snapshots (
                        response_id, option_order, option_id, label_snapshot,
                        option_text_snapshot, is_selected, is_correct
                    )
                    VALUES (?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        (
                            response_id,
                            option_order,
                            option.id,
                            option.label,
                            option.option_text,
                            int(option.id in question.correct_option_ids),
                        )
                        for option_order, option in enumerate(question.options)
                    ),
                )

    def get(self, attempt_id: str) -> AttemptResult | None:
        with self.database.connection() as connection:
            attempt_row = connection.execute(
                "SELECT * FROM attempts WHERE id = ?",
                (attempt_id,),
            ).fetchone()
            if attempt_row is None:
                return None
            response_rows = connection.execute(
                """
                SELECT * FROM responses
                WHERE attempt_id = ?
                ORDER BY position
                """,
                (attempt_id,),
            ).fetchall()
            responses = []
            for response in response_rows:
                option_rows = connection.execute(
                    """
                    SELECT * FROM response_option_snapshots
                    WHERE response_id = ?
                    ORDER BY option_order
                    """,
                    (response["id"],),
                ).fetchall()
                responses.append(
                    QuizQuestion(
                        response_id=response["id"],
                        question_id=response["question_id"],
                        position=response["position"],
                        question_text=response["question_text_snapshot"],
                        explanation=response["explanation_snapshot"],
                        options=tuple(
                            ResponseOptionSnapshot(
                                option_id=option["option_id"],
                                label=option["label_snapshot"],
                                option_text=option["option_text_snapshot"],
                                is_selected=bool(option["is_selected"]),
                                is_correct=bool(option["is_correct"]),
                            )
                            for option in option_rows
                        ),
                        is_correct=(
                            bool(response["is_correct"])
                            if response["is_correct"] is not None
                            else None
                        ),
                        is_marked=bool(response["is_marked"]),
                    )
                )
            return AttemptResult(
                attempt=self._attempt_from_row(attempt_row),
                responses=tuple(responses),
            )

    def save_response(
        self,
        response_id: str,
        selected_option_orders: Iterable[int],
        is_correct: bool | None = None,
    ) -> None:
        selected = set(selected_option_orders)
        with self.database.transaction() as connection:
            response = connection.execute(
                """
                SELECT r.id, a.status
                FROM responses r
                JOIN attempts a ON a.id = r.attempt_id
                WHERE r.id = ?
                """,
                (response_id,),
            ).fetchone()
            if response is None:
                raise ValueError("This quiz response no longer exists.")
            if response["status"] != AttemptStatus.IN_PROGRESS.value:
                raise ValueError("Answers cannot be changed after quiz submission.")
            options = connection.execute(
                """
                SELECT option_order, option_id
                FROM response_option_snapshots
                WHERE response_id = ?
                """,
                (response_id,),
            ).fetchall()
            valid_orders = {row["option_order"] for row in options}
            if not selected.issubset(valid_orders):
                raise ValueError("Selected answers do not belong to this question.")
            connection.executemany(
                """
                UPDATE response_option_snapshots
                SET is_selected = ?
                WHERE response_id = ? AND option_order = ?
                """,
                (
                    (
                        int(row["option_order"] in selected),
                        response_id,
                        row["option_order"],
                    )
                    for row in options
                ),
            )
            connection.execute(
                "UPDATE responses SET is_correct = ? WHERE id = ?",
                (
                    int(is_correct) if is_correct is not None else None,
                    response_id,
                ),
            )

    def set_marked(self, response_id: str, marked: bool) -> None:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE responses SET is_marked = ?
                WHERE id = ? AND attempt_id IN (
                    SELECT id FROM attempts WHERE status = 'in_progress'
                )
                """,
                (int(marked), response_id),
            )
            if not cursor.rowcount:
                exists = connection.execute(
                    "SELECT 1 FROM responses WHERE id = ?",
                    (response_id,),
                ).fetchone()
                if exists is None:
                    raise ValueError("This quiz response no longer exists.")
                raise ValueError("Review marks cannot change after quiz submission.")

    def set_position(self, attempt_id: str, position: int) -> None:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE attempts SET current_position = ?
                WHERE id = ? AND status = 'in_progress'
                """,
                (max(0, position), attempt_id),
            )
            if not cursor.rowcount:
                raise ValueError("This quiz is no longer in progress.")

    def submit(
        self,
        attempt_id: str,
        status: AttemptStatus = AttemptStatus.COMPLETED,
    ) -> AttemptResult:
        if status not in (AttemptStatus.COMPLETED, AttemptStatus.TIMED_OUT):
            raise ValueError("A quiz can only be submitted as completed or timed out.")
        with self.database.transaction() as connection:
            attempt = connection.execute(
                "SELECT status FROM attempts WHERE id = ?",
                (attempt_id,),
            ).fetchone()
            if attempt is None:
                raise ValueError("This quiz attempt no longer exists.")
            if attempt["status"] != AttemptStatus.IN_PROGRESS.value:
                raise ValueError("This quiz has already been submitted.")

            response_rows = connection.execute(
                """
                SELECT id FROM responses WHERE attempt_id = ? ORDER BY position
                """,
                (attempt_id,),
            ).fetchall()
            correct_count = 0
            unanswered_count = 0
            for response in response_rows:
                options = connection.execute(
                    """
                    SELECT is_selected, is_correct
                    FROM response_option_snapshots
                    WHERE response_id = ?
                    """,
                    (response["id"],),
                ).fetchall()
                selected = {i for i, row in enumerate(options) if row["is_selected"]}
                correct = {i for i, row in enumerate(options) if row["is_correct"]}
                is_unanswered = not selected
                is_correct = not is_unanswered and selected == correct
                correct_count += int(is_correct)
                unanswered_count += int(is_unanswered)
                connection.execute(
                    "UPDATE responses SET is_correct = ? WHERE id = ?",
                    (
                        None if is_unanswered else int(is_correct),
                        response["id"],
                    ),
                )

            total = len(response_rows)
            connection.execute(
                """
                UPDATE attempts
                SET status = ?, submitted_at = ?, correct_count = ?,
                    incorrect_count = ?, unanswered_count = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    utc_now().isoformat(),
                    correct_count,
                    total - correct_count - unanswered_count,
                    unanswered_count,
                    attempt_id,
                ),
            )
        result = self.get(attempt_id)
        if result is None:
            raise RuntimeError("The submitted quiz could not be loaded.")
        return result

    def list_history(
        self,
        source_id: str | None = None,
    ) -> tuple[AttemptHistoryEntry, ...]:
        source_condition = "AND a.source_id = ?" if source_id is not None else ""
        with self.database.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT a.*, s.file_name AS source_name
                FROM attempts a
                LEFT JOIN sources s ON s.id = a.source_id
                WHERE a.status IN ('completed', 'timed_out')
                {source_condition}
                ORDER BY a.started_at DESC
                """,
                (source_id,) if source_id is not None else (),
            ).fetchall()
        return tuple(
            AttemptHistoryEntry(
                attempt=self._attempt_from_row(row),
                source_name=row["source_name"],
            )
            for row in rows
        )

    def get_in_progress(self) -> AttemptResult | None:
        with self.database.connection() as connection:
            row = connection.execute(
                """
                SELECT id FROM attempts
                WHERE status = 'in_progress'
                ORDER BY started_at DESC LIMIT 1
                """
            ).fetchone()
        return self.get(row["id"]) if row else None

    @staticmethod
    def _attempt_from_row(row: sqlite3.Row) -> Attempt:
        deadline = (
            datetime.fromisoformat(row["deadline_at"])
            if row["deadline_at"]
            else None
        )
        return Attempt(
            id=row["id"],
            source_id=row["source_id"],
            mode=AttemptMode(row["mode"]),
            status=AttemptStatus(row["status"]),
            started_at=datetime.fromisoformat(row["started_at"]),
            submitted_at=(
                datetime.fromisoformat(row["submitted_at"])
                if row["submitted_at"]
                else None
            ),
            question_count=row["question_count"],
            correct_count=row["correct_count"],
            incorrect_count=row["incorrect_count"],
            unanswered_count=row["unanswered_count"],
            question_filter=QuestionFilter(row["question_filter"]),
            shuffle_questions=bool(row["shuffle_questions"]),
            shuffle_options=bool(row["shuffle_options"]),
            current_position=row["current_position"],
            time_limit_seconds=row["time_limit_seconds"],
            deadline_at=deadline,
        )

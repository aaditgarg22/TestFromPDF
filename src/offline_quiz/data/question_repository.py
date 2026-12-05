"""Persistence operations for reviewed question-bank entries."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    Question,
    QuestionBankEntry,
    utc_now,
)


@dataclass(frozen=True)
class QuestionSaveResult:
    saved_ids: tuple[str, ...]
    duplicate_ids: tuple[str, ...]


class QuestionRepository:
    """Save only complete questions explicitly selected by the review workflow."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def save_reviewed(self, questions: Iterable[Question]) -> QuestionSaveResult:
        questions = tuple(questions)
        if not questions:
            return QuestionSaveResult((), ())

        for question in questions:
            self.validate(question)

        saved_ids: list[str] = []
        duplicate_ids: list[str] = []
        now = utc_now().isoformat()

        with self.database.transaction() as connection:
            existing_by_source: dict[str, set[str]] = {}
            source_ids = {
                question.source_id
                for question in questions
                if question.source_id is not None
            }
            for source_id in source_ids:
                rows = connection.execute(
                    "SELECT question_text FROM questions WHERE source_id = ?",
                    (source_id,),
                ).fetchall()
                existing_by_source[source_id] = {
                    self._normalize_text(row["question_text"]) for row in rows
                }

            for question in questions:
                normalized_text = self._normalize_text(question.question_text)
                existing_texts = (
                    existing_by_source.setdefault(question.source_id, set())
                    if question.source_id is not None
                    else None
                )
                if existing_texts is not None and normalized_text in existing_texts:
                    duplicate_ids.append(question.id)
                    continue

                connection.execute(
                    """
                    INSERT INTO questions (
                        id, source_id, question_text, explanation, notes,
                        page_number, sort_order, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        question.id,
                        question.source_id,
                        question.question_text.strip(),
                        question.explanation,
                        question.notes,
                        question.page_number,
                        question.sort_order,
                        question.created_at.isoformat(),
                        now,
                    ),
                )
                self._insert_options(connection, question)
                saved_ids.append(question.id)
                if existing_texts is not None:
                    existing_texts.add(normalized_text)

        return QuestionSaveResult(tuple(saved_ids), tuple(duplicate_ids))

    def list_entries(
        self,
        search_text: str = "",
        source_id: str | None = None,
        bookmarked_only: bool = False,
        missed_only: bool = False,
    ) -> tuple[QuestionBankEntry, ...]:
        conditions = []
        parameters: list[object] = []
        if search_text.strip():
            conditions.append("q.question_text LIKE ? ESCAPE '\\'")
            escaped = (
                search_text.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            parameters.append(f"%{escaped}%")
        if source_id is not None:
            conditions.append("q.source_id = ?")
            parameters.append(source_id)
        if bookmarked_only:
            conditions.append("b.question_id IS NOT NULL")
        if missed_only:
            conditions.append(
                """
                EXISTS (
                    SELECT 1
                    FROM responses r
                    JOIN attempts a ON a.id = r.attempt_id
                    WHERE r.question_id = q.id
                      AND r.is_correct = 0
                      AND a.status IN ('completed', 'timed_out')
                )
                """
            )
        where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""

        with self.database.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT
                    q.*,
                    s.file_name AS source_name,
                    b.question_id IS NOT NULL AS bookmarked,
                    ao.id AS option_id,
                    ao.label AS option_label,
                    ao.option_text AS option_text,
                    ao.sort_order AS option_sort_order,
                    qa.option_id AS correct_option_id,
                    (
                        SELECT COUNT(*)
                        FROM responses r
                        JOIN attempts a ON a.id = r.attempt_id
                        WHERE r.question_id = q.id
                          AND r.is_correct = 0
                          AND a.status IN ('completed', 'timed_out')
                    ) AS missed_count,
                    (
                        SELECT COUNT(*)
                        FROM responses r
                        JOIN attempts a ON a.id = r.attempt_id
                        WHERE r.question_id = q.id
                          AND r.is_correct IS NOT NULL
                          AND a.status IN ('completed', 'timed_out')
                    ) AS attempt_count,
                    (
                        SELECT COUNT(*)
                        FROM responses r
                        JOIN attempts a ON a.id = r.attempt_id
                        WHERE r.question_id = q.id
                          AND r.is_correct = 1
                          AND a.status IN ('completed', 'timed_out')
                    ) AS correct_count
                FROM questions q
                LEFT JOIN sources s ON s.id = q.source_id
                LEFT JOIN bookmarks b ON b.question_id = q.id
                LEFT JOIN answer_options ao ON ao.question_id = q.id
                LEFT JOIN question_answers qa
                    ON qa.question_id = ao.question_id AND qa.option_id = ao.id
                {where_clause}
                ORDER BY q.sort_order, q.created_at DESC, ao.sort_order
                """,
                parameters,
            ).fetchall()
        entries = []
        current_id = None
        question_row = None
        options = []
        correct_ids = []
        for row in rows:
            if row["id"] != current_id:
                if question_row is not None:
                    entries.append(
                        self._entry_from_joined_rows(
                            question_row,
                            options,
                            correct_ids,
                        )
                    )
                current_id = row["id"]
                question_row = row
                options = []
                correct_ids = []
            if row["option_id"] is not None:
                options.append(
                    AnswerOption(
                        id=row["option_id"],
                        label=row["option_label"],
                        option_text=row["option_text"],
                        sort_order=row["option_sort_order"],
                    )
                )
                if row["correct_option_id"] is not None:
                    correct_ids.append(row["correct_option_id"])
        if question_row is not None:
            entries.append(
                self._entry_from_joined_rows(question_row, options, correct_ids)
            )
        return tuple(entries)

    def get(self, question_id: str) -> Question | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM questions WHERE id = ?",
                (question_id,),
            ).fetchone()
            return self._load_question(connection, row) if row else None

    def save(self, question: Question) -> None:
        self.validate(question)
        now = utc_now().isoformat()
        with self.database.transaction() as connection:
            exists = connection.execute(
                "SELECT 1 FROM questions WHERE id = ?",
                (question.id,),
            ).fetchone()
            if exists:
                connection.execute(
                    """
                    UPDATE questions
                    SET source_id = ?, question_text = ?, explanation = ?,
                        notes = ?, page_number = ?, sort_order = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        question.source_id,
                        question.question_text.strip(),
                        question.explanation.strip(),
                        question.notes.strip(),
                        question.page_number,
                        question.sort_order,
                        now,
                        question.id,
                    ),
                )
                connection.execute(
                    "DELETE FROM answer_options WHERE question_id = ?",
                    (question.id,),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO questions (
                        id, source_id, question_text, explanation, notes,
                        page_number, sort_order, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        question.id,
                        question.source_id,
                        question.question_text.strip(),
                        question.explanation.strip(),
                        question.notes.strip(),
                        question.page_number,
                        question.sort_order,
                        question.created_at.isoformat(),
                        now,
                    ),
                )
            self._insert_options(connection, question)

    def delete(self, question_id: str) -> bool:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM questions WHERE id = ?",
                (question_id,),
            )
            return cursor.rowcount > 0

    def set_bookmark(self, question_id: str, bookmarked: bool, note: str = "") -> None:
        with self.database.transaction() as connection:
            if bookmarked:
                connection.execute(
                    """
                    INSERT INTO bookmarks (question_id, note, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(question_id) DO UPDATE SET note = excluded.note
                    """,
                    (question_id, note.strip(), utc_now().isoformat()),
                )
            else:
                connection.execute(
                    "DELETE FROM bookmarks WHERE question_id = ?",
                    (question_id,),
                )

    @staticmethod
    def validate(question: Question) -> None:
        if not question.question_text.strip():
            raise ValueError("Question text cannot be empty.")
        if len(question.options) < 2:
            raise ValueError("A question needs at least two answer choices.")
        if any(not option.label.strip() for option in question.options):
            raise ValueError("Every answer choice needs a label.")
        if any(not option.option_text.strip() for option in question.options):
            raise ValueError("Every answer choice needs text.")
        labels = [option.label.strip().casefold() for option in question.options]
        if len(set(labels)) != len(labels):
            raise ValueError("Answer-choice labels must be unique.")
        if not question.correct_option_ids:
            raise ValueError("Select at least one correct answer.")

    @staticmethod
    def _insert_options(
        connection: sqlite3.Connection,
        question: Question,
    ) -> None:
        connection.executemany(
            """
            INSERT INTO answer_options (
                id, question_id, label, option_text, sort_order
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                (
                    option.id,
                    question.id,
                    option.label.strip(),
                    option.option_text.strip(),
                    option.sort_order,
                )
                for option in question.options
            ),
        )
        connection.executemany(
            "INSERT INTO question_answers (question_id, option_id) VALUES (?, ?)",
            ((question.id, option_id) for option_id in question.correct_option_ids),
        )

    @staticmethod
    def _load_question(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
    ) -> Question:
        option_rows = connection.execute(
            """
            SELECT ao.*, qa.option_id IS NOT NULL AS is_correct
            FROM answer_options ao
            LEFT JOIN question_answers qa
                ON qa.question_id = ao.question_id AND qa.option_id = ao.id
            WHERE ao.question_id = ?
            ORDER BY ao.sort_order, ao.label
            """,
            (row["id"],),
        ).fetchall()
        options = tuple(
            AnswerOption(
                id=option["id"],
                label=option["label"],
                option_text=option["option_text"],
                sort_order=option["sort_order"],
            )
            for option in option_rows
        )
        return Question(
            id=row["id"],
            source_id=row["source_id"],
            question_text=row["question_text"],
            options=options,
            correct_option_ids=tuple(
                option["id"] for option in option_rows if option["is_correct"]
            ),
            page_number=row["page_number"],
            explanation=row["explanation"],
            notes=row["notes"],
            sort_order=row["sort_order"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    @staticmethod
    def _entry_from_joined_rows(
        row: sqlite3.Row,
        options: list[AnswerOption],
        correct_ids: list[str],
    ) -> QuestionBankEntry:
        question = Question(
            id=row["id"],
            source_id=row["source_id"],
            question_text=row["question_text"],
            options=tuple(options),
            correct_option_ids=tuple(correct_ids),
            page_number=row["page_number"],
            explanation=row["explanation"],
            notes=row["notes"],
            sort_order=row["sort_order"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
        return QuestionBankEntry(
            question=question,
            source_name=row["source_name"],
            bookmarked=bool(row["bookmarked"]),
            attempt_count=row["attempt_count"],
            correct_count=row["correct_count"],
            missed_count=row["missed_count"],
        )

    @staticmethod
    def _normalize_text(value: str) -> str:
        return " ".join(value.casefold().split())

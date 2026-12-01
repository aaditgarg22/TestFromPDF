"""Persistence operations for reviewed question-bank entries."""

from dataclasses import dataclass
from typing import Iterable

from offline_quiz.data.database import Database
from offline_quiz.data.models import Question, utc_now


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
                    """
                    INSERT INTO question_answers (question_id, option_id)
                    VALUES (?, ?)
                    """,
                    (
                        (question.id, option_id)
                        for option_id in question.correct_option_ids
                    ),
                )
                saved_ids.append(question.id)
                if existing_texts is not None:
                    existing_texts.add(normalized_text)

        return QuestionSaveResult(tuple(saved_ids), tuple(duplicate_ids))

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
    def _normalize_text(value: str) -> str:
        return " ".join(value.casefold().split())

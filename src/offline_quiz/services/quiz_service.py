"""Quiz selection rules and orchestration independent of the desktop UI."""

import random
from dataclasses import replace
from datetime import timedelta
from typing import Iterable

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    Attempt,
    AttemptMode,
    AttemptResult,
    AttemptStatus,
    Question,
    QuestionFilter,
    utc_now,
)
from offline_quiz.data.question_repository import QuestionRepository


class InsufficientQuestionsError(ValueError):
    """Raised when the selected filters cannot supply the requested quiz size."""


class QuizService:
    """Select eligible questions and coordinate persisted quiz attempts."""

    def __init__(self, database: Database) -> None:
        self.question_repository = QuestionRepository(database)
        self.attempt_repository = AttemptRepository(database)

    def available_questions(
        self,
        source_id: str | None = None,
        question_filter: QuestionFilter = QuestionFilter.ALL,
    ) -> tuple[Question, ...]:
        question_filter = QuestionFilter(question_filter)
        entries = self.question_repository.list_entries(
            source_id=source_id,
            bookmarked_only=question_filter is QuestionFilter.BOOKMARKED,
            missed_only=question_filter is QuestionFilter.MISSED,
        )
        return tuple(entry.question for entry in entries)

    def start(
        self,
        mode: AttemptMode,
        question_count: int,
        source_id: str | None = None,
        question_filter: QuestionFilter = QuestionFilter.ALL,
        shuffle_questions: bool = False,
        shuffle_options: bool = False,
        time_limit_seconds: int | None = None,
        question_ids: Iterable[str] | None = None,
    ) -> AttemptResult:
        mode = AttemptMode(mode)
        question_filter = QuestionFilter(question_filter)
        questions = list(self.available_questions(source_id, question_filter))
        if question_ids is not None:
            allowed_ids = set(question_ids)
            questions = [question for question in questions if question.id in allowed_ids]
        if question_count < 1:
            raise InsufficientQuestionsError("Choose at least one question.")
        if len(questions) < question_count:
            raise InsufficientQuestionsError(
                f"Only {len(questions)} question(s) match the selected source and "
                f"filters; {question_count} were requested."
            )

        if shuffle_questions:
            random.SystemRandom().shuffle(questions)
        questions = questions[:question_count]
        if shuffle_options:
            rng = random.SystemRandom()
            questions = [
                self._shuffle_question_options(question, rng)
                for question in questions
            ]

        started_at = utc_now()
        attempt = Attempt(
            mode=mode,
            source_id=source_id,
            started_at=started_at,
            question_count=len(questions),
            question_filter=question_filter,
            shuffle_questions=shuffle_questions,
            shuffle_options=shuffle_options,
            time_limit_seconds=time_limit_seconds,
            deadline_at=(
                started_at + timedelta(seconds=time_limit_seconds)
                if time_limit_seconds is not None
                else None
            ),
        )
        self.attempt_repository.create(attempt, questions)
        result = self.attempt_repository.get(attempt.id)
        if result is None:
            raise RuntimeError("The new quiz attempt could not be loaded.")
        return result

    def resume(self, attempt_id: str) -> AttemptResult:
        result = self.attempt_repository.get(attempt_id)
        if result is None or result.attempt.status is not AttemptStatus.IN_PROGRESS:
            raise ValueError("There is no unfinished quiz to resume.")
        return result

    def submit(
        self,
        attempt_id: str,
        timed_out: bool = False,
    ) -> AttemptResult:
        return self.attempt_repository.submit(
            attempt_id,
            AttemptStatus.TIMED_OUT if timed_out else AttemptStatus.COMPLETED,
        )

    @staticmethod
    def _shuffle_question_options(question: Question, rng) -> Question:
        options = list(question.options)
        rng.shuffle(options)
        relabeled = tuple(
            replace(option, label=chr(ord("A") + index), sort_order=index)
            for index, option in enumerate(options)
        )
        return replace(question, options=relabeled)

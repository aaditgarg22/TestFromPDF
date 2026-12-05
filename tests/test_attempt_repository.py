import tempfile
import unittest
from pathlib import Path

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    Attempt,
    AttemptMode,
    AttemptStatus,
    Question,
    QuestionFilter,
)
from offline_quiz.data.question_repository import QuestionRepository


class AttemptRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database = Database(Path(self.temp_directory.name) / "study.sqlite3")
        self.repository = AttemptRepository(self.database)
        self.questions = (
            self.make_question("first", ("a", "b")),
            self.make_question("second", ("c",)),
        )
        self.question_repository = QuestionRepository(self.database)
        for question in self.questions:
            self.question_repository.save(question)

    @staticmethod
    def make_question(text: str, correct: tuple[str, ...]) -> Question:
        options = tuple(
            AnswerOption(
                id=f"{text}-{label}",
                label=label.upper(),
                option_text=f"Choice {label}",
                sort_order=index,
            )
            for index, label in enumerate(("a", "b", "c"))
        )
        return Question(
            id=f"question-{text}",
            question_text=f"Question {text}?",
            options=options,
            correct_option_ids=tuple(f"{text}-{label}" for label in correct),
            explanation=f"Explanation {text}",
        )

    def create_attempt(self) -> Attempt:
        attempt = Attempt(
            mode=AttemptMode.EXAM,
            question_count=len(self.questions),
            question_filter=QuestionFilter.BOOKMARKED,
            shuffle_questions=True,
            shuffle_options=True,
        )
        self.repository.create(attempt, self.questions)
        return attempt

    def test_create_and_load_persist_question_and_answer_snapshots(self) -> None:
        attempt = self.create_attempt()

        loaded = self.repository.get(attempt.id)

        self.assertIsNotNone(loaded)
        self.assertEqual(len(loaded.responses), 2)
        self.assertEqual(
            loaded.responses[0].question_text,
            "Question first?",
        )
        self.assertEqual(
            {
                option.label
                for option in loaded.responses[0].options
                if option.is_correct
            },
            {"A", "B"},
        )
        self.assertTrue(loaded.attempt.shuffle_options)
        self.assertEqual(
            loaded.attempt.question_filter,
            QuestionFilter.BOOKMARKED,
        )

    def test_response_autosave_and_review_mark_survive_reopening_database(self) -> None:
        attempt = self.create_attempt()
        response = self.repository.get(attempt.id).responses[0]
        self.repository.save_response(response.response_id, {0, 1})
        self.repository.set_marked(response.response_id, True)
        self.repository.set_position(attempt.id, 1)

        reopened = AttemptRepository(Database(self.database.path)).get(attempt.id)

        self.assertEqual(reopened.attempt.current_position, 1)
        self.assertTrue(reopened.responses[0].is_marked)
        self.assertEqual(
            {
                index
                for index, option in enumerate(reopened.responses[0].options)
                if option.is_selected
            },
            {0, 1},
        )

    def test_submission_uses_exact_match_and_counts_unanswered(self) -> None:
        attempt = self.create_attempt()
        responses = self.repository.get(attempt.id).responses
        self.repository.save_response(responses[0].response_id, {0, 1})
        self.repository.save_response(responses[1].response_id, set())

        result = self.repository.submit(attempt.id)

        self.assertEqual(result.attempt.status, AttemptStatus.COMPLETED)
        self.assertEqual(result.attempt.correct_count, 1)
        self.assertEqual(result.attempt.incorrect_count, 0)
        self.assertEqual(result.attempt.unanswered_count, 1)
        self.assertIsNone(self.repository.get_in_progress())

    def test_selecting_an_extra_correct_option_is_not_exact_match(self) -> None:
        attempt = self.create_attempt()
        response = self.repository.get(attempt.id).responses[0]
        self.repository.save_response(response.response_id, {0, 1, 2})
        second = self.repository.get(attempt.id).responses[1]
        self.repository.save_response(second.response_id, {2})

        result = self.repository.submit(attempt.id)

        self.assertEqual(result.attempt.correct_count, 1)
        self.assertEqual(result.attempt.incorrect_count, 1)


if __name__ == "__main__":
    unittest.main()

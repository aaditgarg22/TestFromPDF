import tempfile
import unittest
from pathlib import Path

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    Attempt,
    AttemptMode,
    Question,
    QuestionFilter,
    Source,
    PdfExtractionStatus,
    PdfTextExtraction,
)
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.quiz_service import (
    InsufficientQuestionsError,
    QuizService,
)


class QuizServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database = Database(Path(self.temp_directory.name) / "study.sqlite3")
        self.source = Source(
            id="source",
            file_name="science.pdf",
            stored_path="science.pdf",
        )
        SourceRepository(self.database).add_import(
            self.source,
            PdfTextExtraction(
                status=PdfExtractionStatus.EXTRACTED,
                pages=(),
                page_count=0,
                text_page_count=0,
            ),
        )
        self.questions = tuple(
            self.make_question(f"question-{index}", index)
            for index in range(3)
        )
        self.question_repository = QuestionRepository(self.database)
        for question in self.questions:
            self.question_repository.save(question)
        self.service = QuizService(self.database)

    def make_question(self, question_id: str, correct_index: int) -> Question:
        options = tuple(
            AnswerOption(
                id=f"{question_id}-option-{index}",
                label=chr(ord("A") + index),
                option_text=f"Choice {index}",
                sort_order=index,
            )
            for index in range(3)
        )
        return Question(
            id=question_id,
            source_id=self.source.id,
            question_text=f"Question {question_id}?",
            options=options,
            correct_option_ids=(options[correct_index].id,),
        )

    def test_selected_filters_and_source_determine_the_available_pool(self) -> None:
        question = self.questions[0]
        self.question_repository.set_bookmark(question.id, True)

        available = self.service.available_questions(
            self.source.id,
            QuestionFilter.BOOKMARKED,
        )

        self.assertEqual([item.id for item in available], [question.id])

    def test_insufficient_filtered_questions_are_not_substituted(self) -> None:
        self.question_repository.set_bookmark(self.questions[0].id, True)

        with self.assertRaisesRegex(InsufficientQuestionsError, "Only 1 question"):
            self.service.start(
                mode=AttemptMode.PRACTICE,
                question_count=2,
                source_id=self.source.id,
                question_filter=QuestionFilter.BOOKMARKED,
            )

    def test_start_saves_mode_shuffle_and_timer_settings(self) -> None:
        result = self.service.start(
            mode=AttemptMode.EXAM,
            question_count=2,
            source_id=self.source.id,
            shuffle_questions=True,
            shuffle_options=True,
            time_limit_seconds=120,
        )

        self.assertEqual(result.attempt.question_count, 2)
        self.assertTrue(result.attempt.shuffle_questions)
        self.assertTrue(result.attempt.shuffle_options)
        self.assertEqual(result.attempt.time_limit_seconds, 120)
        self.assertIsNotNone(result.attempt.deadline_at)
        for response in result.responses:
            self.assertEqual(
                [option.label for option in response.options],
                ["A", "B", "C"],
            )
            self.assertEqual(
                len([option for option in response.options if option.is_correct]),
                1,
            )

    def test_missed_filter_contains_only_questions_missed_in_completed_attempts(self) -> None:
        attempt = Attempt(mode=AttemptMode.PRACTICE, source_id=self.source.id)
        AttemptRepository(self.database).create(attempt, (self.questions[0],))
        response = AttemptRepository(self.database).get(attempt.id).responses[0]
        AttemptRepository(self.database).save_response(response.response_id, {1})
        AttemptRepository(self.database).submit(attempt.id)

        missed = self.service.available_questions(
            self.source.id,
            QuestionFilter.MISSED,
        )

        self.assertEqual([question.id for question in missed], [self.questions[0].id])


if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    Attempt,
    AttemptMode,
    PdfExtractionStatus,
    PdfTextExtraction,
    Question,
    Source,
)
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.ui.quiz_history_page import QuizHistoryPage
from offline_quiz.ui.quiz_results_page import QuizResultsPage


class ResultsHistoryPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Database(Path(self.temporary.name) / "study.sqlite3")
        self.source = Source(
            id="history-source",
            file_name="history.pdf",
            stored_path="history.pdf",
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
        options = (
            AnswerOption("A", "First", id="option-a", sort_order=0),
            AnswerOption("B", "Second", id="option-b", sort_order=1),
        )
        self.question = Question(
            id="history-question",
            source_id=self.source.id,
            question_text="Which answer?",
            options=options,
            correct_option_ids=("option-b",),
            explanation="Second is correct.",
        )
        QuestionRepository(self.database).save(self.question)
        self.attempt_repository = AttemptRepository(self.database)
        attempt = Attempt(
            mode=AttemptMode.EXAM,
            source_id=self.source.id,
        )
        self.attempt_repository.create(attempt, (self.question,))
        response = self.attempt_repository.get(attempt.id).responses[0]
        self.attempt_repository.save_response(response.response_id, {0})
        self.result = self.attempt_repository.submit(attempt.id)

    def test_results_show_snapshots_and_offer_only_retryable_missed_questions(self) -> None:
        page = QuizResultsPage(self.result)
        self.addCleanup(page.close)

        self.assertIn("0 correct out of 1", page.score_label.text())
        self.assertTrue(page.retry_button.isEnabled())
        self.assertEqual(page._missed_ids, (self.question.id,))
        page._show_response(0)
        self.assertIn("your choice", page.answer_detail.text())
        self.assertIn("correct", page.answer_detail.text())
        self.assertIn("Second is correct.", page.explanation_label.text())

    def test_history_filters_by_pdf_source_and_opens_saved_result(self) -> None:
        page = QuizHistoryPage(self.database)
        self.addCleanup(page.close)
        selected_ids = []
        page.attempt_selected.connect(selected_ids.append)

        self.assertEqual(page.history_table.rowCount(), 1)
        self.assertEqual(page.source_filter.count(), 2)
        page.source_filter.setCurrentIndex(1)
        self.assertEqual(page.history_table.rowCount(), 1)
        page.history_table.selectRow(0)
        page.open_selected()
        self.assertEqual(selected_ids, [self.result.attempt.id])

    def test_results_exclude_unanswered_questions_from_retry_list(self) -> None:
        attempt = Attempt(
            mode=AttemptMode.PRACTICE,
            source_id=self.source.id,
        )
        self.attempt_repository.create(attempt, (self.question,))
        unanswered = self.attempt_repository.submit(attempt.id)
        page = QuizResultsPage(unanswered)
        self.addCleanup(page.close)

        self.assertFalse(page.retry_button.isEnabled())
        self.assertEqual(page._missed_ids, ())


if __name__ == "__main__":
    unittest.main()

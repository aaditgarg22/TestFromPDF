import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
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
    utc_now,
)
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.quiz_service import QuizService
from offline_quiz.ui.quiz_session_page import QuizSessionPage


class QuizSessionPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def close_page(self, page: QuizSessionPage) -> None:
        page.close()
        page.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Database(Path(self.temporary.name) / "study.sqlite3")
        self.source = Source(
            id="source",
            file_name="study.pdf",
            stored_path="study.pdf",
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
            id="question",
            source_id=self.source.id,
            question_text="Which answer?",
            options=options,
            correct_option_ids=("option-b",),
            explanation="The second choice is correct.",
        )
        QuestionRepository(self.database).save(self.question)
        self.service = QuizService(self.database)

    def start_page(self, mode: AttemptMode) -> QuizSessionPage:
        result = self.service.start(
            mode=mode,
            question_count=1,
            source_id=self.source.id,
        )
        page = QuizSessionPage(self.database, result)
        self.addCleanup(self.close_page, page)
        return page

    def test_practice_gives_exact_match_feedback_and_explanation(self) -> None:
        page = self.start_page(AttemptMode.PRACTICE)

        page._answer_checks[1].setChecked(True)
        page._check_practice_answer()

        self.assertIn("Correct.", page.feedback_label.text())
        self.assertIn("The second choice is correct.", page.feedback_label.text())
        self.assertFalse(page.check_button.isEnabled())

    def test_exam_hides_correctness_and_autosaves_answer_and_review_mark(self) -> None:
        page = self.start_page(AttemptMode.EXAM)
        page._answer_checks[0].setChecked(True)
        page.mark_checkbox.setChecked(True)

        saved = AttemptRepository(self.database).get(page.attempt.id)

        self.assertFalse(page.feedback_label.isVisible())
        self.assertTrue(saved.responses[0].is_marked)
        self.assertTrue(saved.responses[0].options[0].is_selected)
        self.assertIn("Answered", page.navigation_list.item(0).text())
        self.assertIn("Marked for review", page.navigation_list.item(0).text())

    def test_timer_expiry_submits_attempt_as_timed_out(self) -> None:
        attempt = Attempt(
            mode=AttemptMode.EXAM,
            source_id=self.source.id,
            question_count=1,
            deadline_at=utc_now() - timedelta(seconds=1),
        )
        AttemptRepository(self.database).create(attempt, (self.question,))
        result = AttemptRepository(self.database).get(attempt.id)
        page = QuizSessionPage(self.database, result)
        self.addCleanup(self.close_page, page)
        page.show()
        self.app.processEvents()

        submitted = AttemptRepository(self.database).get(attempt.id)
        self.assertEqual(submitted.attempt.status.value, "timed_out")


if __name__ == "__main__":
    unittest.main()

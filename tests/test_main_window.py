import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from offline_quiz.data.database import Database
from offline_quiz.data.models import AnswerOption, Question
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.services.pdf_library import PdfLibraryService
from offline_quiz.ui.main_window import MainWindow
from offline_quiz.ui.theme import APPLICATION_STYLESHEET, PALETTE, configure_application


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        configure_application(cls.app)

    def create_window(self) -> MainWindow:
        temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temp_directory.cleanup)
        database = Database(Path(temp_directory.name) / "study.sqlite3")
        window = MainWindow(
            pdf_library_service=PdfLibraryService(database)
        )
        self.addCleanup(window.close)
        return window

    def test_window_opens_on_dashboard(self) -> None:
        window = self.create_window()

        self.assertEqual(window.windowTitle(), "Offline PDF Quiz")
        heading = window.dashboard_page.findChild(QLabel, "dashboardTitle")
        self.assertIsNotNone(heading)
        self.assertEqual(heading.text(), "Dashboard")
        self.assertIs(window.page_stack.currentWidget(), window.dashboard_page)

    def test_window_has_a_usable_minimum_size(self) -> None:
        window = self.create_window()

        self.assertGreaterEqual(window.minimumWidth(), 860)
        self.assertGreaterEqual(window.minimumHeight(), 580)

    def test_implemented_navigation_items_are_enabled(self) -> None:
        window = self.create_window()

        dashboard = window.findChild(QPushButton, "navigationItem")
        self.assertIsNotNone(dashboard)
        self.assertTrue(window.navigation_buttons["Dashboard"].isEnabled())
        self.assertTrue(window.navigation_buttons["Dashboard"].isChecked())
        self.assertTrue(window.navigation_buttons["PDF Library"].isEnabled())
        for label in (
            "Question Banks",
            "Start Quiz",
            "Bookmarks",
            "Quiz History",
            "Settings",
        ):
            self.assertTrue(window.navigation_buttons[label].isEnabled())
        self.assertIsNotNone(window.pdf_library_page)

    def test_question_bank_and_quiz_navigation_open_their_pages(self) -> None:
        window = self.create_window()

        for label, page in (
            ("Question Banks", window.question_bank_page),
            ("Start Quiz", window.quiz_setup_page),
            ("Bookmarks", window.bookmarks_page),
            ("Quiz History", window.quiz_history_page),
            ("Settings", window.settings_page),
        ):
            window.navigation_buttons[label].click()
            self.assertIs(window.page_stack.currentWidget(), page)

    def test_complete_practice_attempt_flows_through_results_and_history(self) -> None:
        window = self.create_window()
        question = Question(
            id="end-to-end-question",
            question_text="Which choice is correct?",
            options=(
                AnswerOption("A", "Incorrect", id="end-to-end-a", sort_order=0),
                AnswerOption("B", "Correct", id="end-to-end-b", sort_order=1),
            ),
            correct_option_ids=("end-to-end-b",),
        )
        QuestionRepository(window.pdf_library_service.database).save(question)
        window._refresh_question_features()
        window.navigation_buttons["Start Quiz"].click()
        window.quiz_setup_page.mode_combo.setCurrentIndex(0)
        window.quiz_setup_page.start_button.click()

        self.assertIs(
            window.page_stack.currentWidget(),
            window.quiz_session_page,
        )
        window.quiz_session_page._answer_checks[1].setChecked(True)
        window.quiz_session_page._check_practice_answer()
        self.assertIn("Correct.", window.quiz_session_page.feedback_label.text())
        window.quiz_session_page._submit()

        self.assertIs(
            window.page_stack.currentWidget(),
            window.quiz_results_page,
        )
        self.assertIn("1 correct out of 1", window.quiz_results_page.score_label.text())
        window.navigation_buttons["Quiz History"].click()
        self.assertEqual(window.quiz_history_page.history_table.rowCount(), 1)

    def test_pdf_library_navigation_opens_the_import_page(self) -> None:
        window = self.create_window()

        window.navigation_buttons["PDF Library"].click()

        self.assertIs(
            window.page_stack.currentWidget(),
            window.pdf_library_page,
        )

    def test_application_uses_the_shared_four_color_palette(self) -> None:
        self.assertEqual(len(PALETTE), 4)
        self.assertEqual(PALETTE["canvas"], "#ECDFD2")
        self.assertEqual(self.app.styleSheet(), APPLICATION_STYLESHEET)


if __name__ == "__main__":
    unittest.main()

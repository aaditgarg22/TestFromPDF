"""Main application window and navigation."""

import sqlite3

from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.models import DashboardSummary
from offline_quiz.data.repositories import DashboardRepository
from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.models import AttemptMode, AttemptStatus, QuestionFilter
from offline_quiz.ui.dashboard_page import DashboardPage
from offline_quiz.ui.import_review_page import ImportReviewPage
from offline_quiz.ui.pdf_library_page import PdfLibraryPage
from offline_quiz.ui.question_bank_page import QuestionBankPage
from offline_quiz.ui.quiz_history_page import QuizHistoryPage
from offline_quiz.ui.quiz_results_page import QuizResultsPage
from offline_quiz.ui.quiz_session_page import QuizSessionPage
from offline_quiz.ui.quiz_setup_page import QuizSetupPage
from offline_quiz.ui.settings_page import SettingsPage
from offline_quiz.services.pdf_library import PdfLibraryService
from offline_quiz.services.quiz_service import QuizService


class MainWindow(QMainWindow):
    """Application shell connecting modular desktop pages to local services."""

    NAVIGATION_ITEMS = (
        ("Dashboard", True),
        ("PDF Library", True),
        ("Question Banks", True),
        ("Start Quiz", True),
        ("Bookmarks", True),
        ("Quiz History", True),
        ("Settings", True),
    )

    def __init__(
        self,
        summary: DashboardSummary | None = None,
        pdf_library_service: PdfLibraryService | None = None,
    ) -> None:
        super().__init__()
        self.pdf_library_service = pdf_library_service
        self.setWindowTitle("Offline PDF Quiz")
        self.resize(1180, 760)
        self.setMinimumSize(860, 580)

        shell = QWidget()
        shell.setObjectName("appSurface")
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(20, 26, 20, 20)
        sidebar_layout.setSpacing(8)

        brand = QLabel("Offline PDF Quiz")
        brand.setObjectName("brand")
        sidebar_layout.addWidget(brand)
        sidebar_layout.addSpacing(24)

        navigation_group = QButtonGroup(self)
        navigation_group.setExclusive(True)
        self.navigation_buttons: dict[str, QPushButton] = {}

        for label, available in self.NAVIGATION_ITEMS:
            button = QPushButton(label)
            button.setObjectName("navigationItem")
            button.setAccessibleName(label)
            button.setCheckable(True)
            button.setEnabled(available)
            button.setToolTip(
                f"Open {label.lower()}"
                if available
                else "This section is not available yet."
            )
            navigation_group.addButton(button)
            sidebar_layout.addWidget(button)
            self.navigation_buttons[label] = button

        self.navigation_buttons["Dashboard"].setChecked(True)

        sidebar_layout.addStretch(1)
        navigation_note = QLabel("Your study library stays on this device.")
        navigation_note.setObjectName("navigationNote")
        navigation_note.setWordWrap(True)
        sidebar_layout.addWidget(navigation_note)
        shell_layout.addWidget(sidebar)

        divider = QFrame()
        divider.setObjectName("sidebarDivider")
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFixedWidth(1)
        shell_layout.addWidget(divider)

        self.dashboard_page = DashboardPage(summary)
        self.dashboard_repository = (
            DashboardRepository(pdf_library_service.database)
            if pdf_library_service is not None
            else None
        )
        self.page_stack = QStackedWidget()
        self.page_stack.setObjectName("pageStack")
        self.page_stack.addWidget(self.dashboard_page)
        self.navigation_buttons["Dashboard"].clicked.connect(
            lambda: self._show_page("Dashboard", self.dashboard_page)
        )

        self.pdf_library_page: PdfLibraryPage | None = None
        self.import_review_page: ImportReviewPage | None = None
        self.question_bank_page: QuestionBankPage | None = None
        self.bookmarks_page: QuestionBankPage | None = None
        self.quiz_setup_page: QuizSetupPage | None = None
        self.quiz_session_page: QuizSessionPage | None = None
        self.quiz_results_page: QuizResultsPage | None = None
        self.quiz_history_page: QuizHistoryPage | None = None
        self.settings_page: SettingsPage | None = None
        if pdf_library_service is not None:
            self.pdf_library_page = PdfLibraryPage(pdf_library_service)
            self.pdf_library_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.pdf_library_page.library_changed.connect(
                self._refresh_question_features
            )
            self.pdf_library_page.review_requested.connect(
                self._open_question_review
            )
            self.page_stack.addWidget(self.pdf_library_page)
            self.navigation_buttons["PDF Library"].clicked.connect(
                lambda: self._show_page("PDF Library", self.pdf_library_page)
            )
            database = pdf_library_service.database
            self.question_bank_page = QuestionBankPage(database)
            self.bookmarks_page = QuestionBankPage(
                database,
                bookmarked_only=True,
            )
            self.quiz_setup_page = QuizSetupPage(database)
            self.quiz_history_page = QuizHistoryPage(database)
            self.settings_page = SettingsPage(
                database,
                pdf_library_service.source_directory,
            )
            self.page_stack.addWidget(self.question_bank_page)
            self.page_stack.addWidget(self.bookmarks_page)
            self.page_stack.addWidget(self.quiz_setup_page)
            self.page_stack.addWidget(self.quiz_history_page)
            self.page_stack.addWidget(self.settings_page)

            for label, page in (
                ("Question Banks", self.question_bank_page),
                ("Start Quiz", self.quiz_setup_page),
                ("Bookmarks", self.bookmarks_page),
                ("Quiz History", self.quiz_history_page),
                ("Settings", self.settings_page),
            ):
                self.navigation_buttons[label].clicked.connect(
                    lambda _checked=False, name=label, target=page: self._show_page(
                        name,
                        target,
                    )
                )
            self.question_bank_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.question_bank_page.questions_changed.connect(
                self._refresh_question_features
            )
            self.bookmarks_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.bookmarks_page.questions_changed.connect(
                self._refresh_question_features
            )
            self.quiz_setup_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.quiz_setup_page.attempt_started.connect(self._open_attempt)
            self.quiz_history_page.attempt_selected.connect(self._open_attempt_results)
            self.quiz_history_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.settings_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.settings_page.data_restored.connect(self._refresh_restored_data)
        else:
            for label, button in self.navigation_buttons.items():
                if label != "Dashboard":
                    button.setEnabled(False)

        self.page_stack.setCurrentWidget(self.dashboard_page)
        shell_layout.addWidget(self.page_stack, 1)

        accent_band = QFrame()
        accent_band.setObjectName("accentBand")
        accent_band.setFixedHeight(8)

        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(shell, 1)
        root_layout.addWidget(accent_band)

        self.setCentralWidget(root)
        self.statusBar().showMessage("Dashboard")

    def _show_page(self, label: str, page: QWidget) -> None:
        if label == "Dashboard":
            self._refresh_dashboard()
        elif label == "Question Banks" and self.question_bank_page is not None:
            self.question_bank_page.refresh_sources()
            self.question_bank_page.refresh()
        elif label == "Bookmarks" and self.bookmarks_page is not None:
            self.bookmarks_page.refresh_sources()
            self.bookmarks_page.refresh()
        elif label == "Start Quiz" and self.quiz_setup_page is not None:
            self.quiz_setup_page.refresh_sources()
            self.quiz_setup_page.refresh_availability()
        elif label == "Quiz History" and self.quiz_history_page is not None:
            self.quiz_history_page.refresh()
        self.page_stack.setCurrentWidget(page)
        self.statusBar().showMessage(label)

    def _refresh_dashboard(self) -> None:
        if self.dashboard_repository is None:
            return
        try:
            summary = self.dashboard_repository.get_summary()
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Dashboard update failed",
                f"Study totals could not be refreshed.\n\n{error}",
            )
            return
        self.dashboard_page.set_summary(summary)

    def _open_question_review(self, source_id: str) -> None:
        if self.pdf_library_service is None:
            return
        try:
            review_page = ImportReviewPage(
                self.pdf_library_service.database,
                source_id,
            )
        except ValueError as error:
            QMessageBox.warning(self, "Questions cannot be reviewed", str(error))
            return

        if self.import_review_page is not None:
            self.page_stack.removeWidget(self.import_review_page)
            self.import_review_page.deleteLater()

        self.import_review_page = review_page
        review_page.return_requested.connect(self._return_to_pdf_library)
        review_page.questions_saved.connect(self._refresh_library_after_review)
        review_page.status_message.connect(self.statusBar().showMessage)
        self.page_stack.addWidget(review_page)
        self.page_stack.setCurrentWidget(review_page)
        self.statusBar().showMessage("Review Questions")

    def _return_to_pdf_library(self) -> None:
        if self.pdf_library_page is not None:
            self.page_stack.setCurrentWidget(self.pdf_library_page)
            self.statusBar().showMessage("PDF Library")

    def _refresh_library_after_review(self) -> None:
        if self.pdf_library_page is not None:
            self.pdf_library_page.refresh_sources()
        self._refresh_dashboard()
        self._refresh_question_features()

    def _refresh_question_features(self) -> None:
        if self.question_bank_page is not None:
            self.question_bank_page.refresh_sources()
            self.question_bank_page.refresh()
        if self.bookmarks_page is not None:
            self.bookmarks_page.refresh_sources()
            self.bookmarks_page.refresh()
        if self.quiz_setup_page is not None:
            self.quiz_setup_page.refresh_sources()
            self.quiz_setup_page.refresh_availability()
        if self.quiz_history_page is not None:
            self.quiz_history_page.refresh_sources()
            self.quiz_history_page.refresh()
        self._refresh_dashboard()

    def _refresh_restored_data(self) -> None:
        if self.pdf_library_page is not None:
            self.pdf_library_page.refresh_sources()
        self._refresh_question_features()
        if self.quiz_history_page is not None:
            self.quiz_history_page.refresh()

    def _open_attempt(self, attempt_id: str) -> None:
        if self.pdf_library_service is None:
            return
        try:
            result = AttemptRepository(
                self.pdf_library_service.database
            ).get(attempt_id)
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Quiz could not be loaded",
                f"Saved quiz data could not be read.\n\n{error}",
            )
            return
        if result is None:
            QMessageBox.warning(
                self,
                "Quiz not found",
                "This saved quiz could not be found.",
            )
            return
        if result.attempt.status is not AttemptStatus.IN_PROGRESS:
            self._open_attempt_results(attempt_id)
            return
        try:
            session = QuizSessionPage(
                self.pdf_library_service.database,
                result,
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Quiz could not be opened",
                f"The saved quiz could not be resumed.\n\n{error}",
            )
            return
        if self.quiz_session_page is not None:
            self.page_stack.removeWidget(self.quiz_session_page)
            self.quiz_session_page.deleteLater()
        self.quiz_session_page = session
        session.attempt_finished.connect(self._open_attempt_results)
        session.leave_requested.connect(self._return_to_quiz_setup)
        session.status_message.connect(self.statusBar().showMessage)
        self.page_stack.addWidget(session)
        self.page_stack.setCurrentWidget(session)
        self.statusBar().showMessage("Quiz in progress")

    def _open_attempt_results(self, attempt_id: str) -> None:
        if self.pdf_library_service is None:
            return
        try:
            result = AttemptRepository(
                self.pdf_library_service.database
            ).get(attempt_id)
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Results could not be loaded",
                f"Saved quiz results could not be read.\n\n{error}",
            )
            return
        if result is None:
            QMessageBox.warning(self, "Results not found", "This quiz was not found.")
            return
        if self.quiz_results_page is not None:
            self.page_stack.removeWidget(self.quiz_results_page)
            self.quiz_results_page.deleteLater()
        results = QuizResultsPage(result)
        results.retry_missed_requested.connect(self._retry_missed)
        results.history_requested.connect(self._return_to_history)
        results.setup_requested.connect(self._return_to_quiz_setup)
        self.quiz_results_page = results
        self.page_stack.addWidget(results)
        self.page_stack.setCurrentWidget(results)
        self.statusBar().showMessage("Quiz results")
        self._refresh_dashboard()
        if self.quiz_history_page is not None:
            self.quiz_history_page.refresh()

    def _retry_missed(self, source_id: str, question_ids) -> None:
        if self.pdf_library_service is None:
            return
        try:
            result = QuizService(self.pdf_library_service.database).start(
                mode=AttemptMode.PRACTICE,
                question_count=len(question_ids),
                source_id=source_id or None,
                question_filter=QuestionFilter.MISSED,
                question_ids=question_ids,
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(
                self,
                "Missed questions could not be retried",
                str(error),
            )
            return
        self._open_attempt(result.attempt.id)

    def _return_to_quiz_setup(self) -> None:
        if self.quiz_setup_page is not None:
            self.quiz_setup_page.refresh_availability()
            self.page_stack.setCurrentWidget(self.quiz_setup_page)
            self.navigation_buttons["Start Quiz"].setChecked(True)
            self.statusBar().showMessage("Start Quiz")

    def _return_to_history(self) -> None:
        if self.quiz_history_page is not None:
            self.quiz_history_page.refresh()
            self.page_stack.setCurrentWidget(self.quiz_history_page)
            self.navigation_buttons["Quiz History"].setChecked(True)
            self.statusBar().showMessage("Quiz History")

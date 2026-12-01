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
from offline_quiz.ui.dashboard_page import DashboardPage
from offline_quiz.ui.import_review_page import ImportReviewPage
from offline_quiz.ui.pdf_library_page import PdfLibraryPage
from offline_quiz.services.pdf_library import PdfLibraryService


class MainWindow(QMainWindow):
    """Application shell with dashboard and staged navigation."""

    NAVIGATION_ITEMS = (
        ("Dashboard", True),
        ("PDF Library", True),
        ("Question Banks", False),
        ("Start Quiz", False),
        ("Bookmarks", False),
        ("Quiz History", False),
        ("Settings", False),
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
                "Open dashboard"
                if available
                else "This section is not available yet."
            )
            navigation_group.addButton(button)
            sidebar_layout.addWidget(button)
            self.navigation_buttons[label] = button

        self.navigation_buttons["Dashboard"].setChecked(True)

        sidebar_layout.addStretch(1)
        navigation_note = QLabel("Other sections are not available yet.")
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
        if pdf_library_service is not None:
            self.pdf_library_page = PdfLibraryPage(pdf_library_service)
            self.pdf_library_page.status_message.connect(
                self.statusBar().showMessage
            )
            self.pdf_library_page.library_changed.connect(self._refresh_dashboard)
            self.pdf_library_page.review_requested.connect(
                self._open_question_review
            )
            self.page_stack.addWidget(self.pdf_library_page)
            self.navigation_buttons["PDF Library"].clicked.connect(
                lambda: self._show_page("PDF Library", self.pdf_library_page)
            )
        else:
            self.navigation_buttons["PDF Library"].setEnabled(False)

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

"""Browse persisted completed attempts and reopen their results."""

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.attempt_repository import AttemptHistoryEntry, AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import AttemptStatus
from offline_quiz.data.source_repository import SourceRepository


class QuizHistoryPage(QWidget):
    """Display previous quiz attempts with source-aware filtering."""

    attempt_selected = Signal(str)
    status_message = Signal(str)

    def __init__(self, database: Database, parent=None) -> None:
        super().__init__(parent)
        self.repository = AttemptRepository(database)
        self.source_repository = SourceRepository(database)
        self._entries: tuple[AttemptHistoryEntry, ...] = ()
        self.setObjectName("quizHistoryPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(12)
        title = QLabel("Quiz History")
        title.setObjectName("dashboardTitle")
        layout.addWidget(title)
        description = QLabel(
            "Completed attempts and their answer snapshots are stored locally."
        )
        description.setObjectName("dashboardDescription")
        layout.addWidget(description)

        self.source_filter = QComboBox()
        self.source_filter.addItem("All sources", None)
        self.source_filter.currentIndexChanged.connect(self.refresh)
        layout.addWidget(self.source_filter)

        self.history_table = QTableWidget(0, 6)
        self.history_table.setObjectName("quizHistoryTable")
        self.history_table.setHorizontalHeaderLabels(
            ["Date", "PDF source", "Mode", "Score", "Unanswered", "Status"]
        )
        self.history_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.history_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.horizontalHeader().setStretchLastSection(True)
        self.history_table.itemDoubleClicked.connect(
            lambda _item: self.open_selected()
        )
        layout.addWidget(self.history_table, 1)

        self.empty_state = QLabel(
            "No completed quizzes yet. Start a quiz to build your study history."
        )
        self.empty_state.setObjectName("emptyStateDescription")
        self.empty_state.setWordWrap(True)
        self.empty_state.setVisible(False)
        layout.addWidget(self.empty_state)
        self.open_button = QPushButton("View results")
        self.open_button.clicked.connect(self.open_selected)
        self.open_button.setEnabled(False)
        layout.addWidget(self.open_button)
        self.history_table.itemSelectionChanged.connect(
            lambda: self.open_button.setEnabled(
                self.history_table.currentRow() >= 0
            )
        )
        self.refresh_sources()
        self.refresh()

    def refresh_sources(self) -> None:
        selected = self.source_filter.currentData()
        self.source_filter.blockSignals(True)
        self.source_filter.clear()
        self.source_filter.addItem("All sources", None)
        for source, _count in self.source_repository.list_all():
            self.source_filter.addItem(source.file_name, source.id)
        index = self.source_filter.findData(selected)
        self.source_filter.setCurrentIndex(max(0, index))
        self.source_filter.blockSignals(False)

    def refresh(self) -> None:
        try:
            self._entries = self.repository.list_history(
                self.source_filter.currentData()
            )
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Quiz history could not be loaded",
                f"Saved attempts could not be read.\n\n{error}",
            )
            return
        self.history_table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            attempt = entry.attempt
            total = attempt.question_count
            percent = attempt.correct_count * 100 / total if total else 0
            values = (
                attempt.started_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                entry.source_name or "All question banks",
                attempt.mode.value.title(),
                f"{attempt.correct_count}/{total} ({percent:.1f}%)",
                str(attempt.unanswered_count),
                (
                    "Timed out"
                    if attempt.status is AttemptStatus.TIMED_OUT
                    else "Completed"
                ),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, attempt.id)
                self.history_table.setItem(row, column, item)
        self.empty_state.setVisible(not self._entries)
        self.history_table.setVisible(bool(self._entries))
        self.open_button.setEnabled(False)

    def open_selected(self) -> None:
        row = self.history_table.currentRow()
        if not 0 <= row < len(self._entries):
            return
        self.attempt_selected.emit(self._entries[row].attempt.id)

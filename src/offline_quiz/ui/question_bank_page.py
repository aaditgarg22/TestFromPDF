"""Question-bank and bookmark browsing with reusable CRUD actions."""

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.database import Database
from offline_quiz.data.models import Question, QuestionBankEntry
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.ui.question_editor_dialog import QuestionEditorDialog


class QuestionBankPage(QWidget):
    """Search, filter, edit, and bookmark saved questions."""

    status_message = Signal(str)
    questions_changed = Signal()

    def __init__(
        self,
        database: Database,
        bookmarked_only: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.repository = QuestionRepository(database)
        self.source_repository = SourceRepository(database)
        self.bookmarked_only = bookmarked_only
        self._entries: tuple[QuestionBankEntry, ...] = ()
        self.setObjectName("questionBankPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(12)

        self.title = QLabel("Bookmarks" if bookmarked_only else "Question Banks")
        self.title.setObjectName("dashboardTitle")
        layout.addWidget(self.title)
        self.description = QLabel(
            "Review saved questions, search by text, and keep difficult items close."
            if bookmarked_only
            else "Create and maintain your local question bank. Questions stay on this device."
        )
        self.description.setObjectName("dashboardDescription")
        self.description.setWordWrap(True)
        layout.addWidget(self.description)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search question text")
        self.search_edit.setAccessibleName("Search questions")
        self.search_edit.textChanged.connect(self.refresh)
        filters.addWidget(self.search_edit, 2)

        self.source_filter = QComboBox()
        self.source_filter.addItem("All sources", None)
        self.source_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.source_filter, 1)

        self.question_filter = QComboBox()
        self.question_filter.addItem("All questions", "all")
        self.question_filter.addItem("Missed questions", "missed")
        if not bookmarked_only:
            self.question_filter.addItem("Bookmarked questions", "bookmarked")
        self.question_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.question_filter, 1)
        layout.addLayout(filters)

        self.questions_table = QTableWidget(0, 5)
        self.questions_table.setObjectName("questionBankTable")
        self.questions_table.setHorizontalHeaderLabels(
            ["Question", "PDF source", "Correct / answered", "Missed", "Bookmark"]
        )
        self.questions_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.questions_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.questions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.questions_table.verticalHeader().setVisible(False)
        self.questions_table.horizontalHeader().setStretchLastSection(True)
        self.questions_table.itemSelectionChanged.connect(
            self._update_action_buttons
        )
        self.questions_table.itemDoubleClicked.connect(lambda _item: self.edit_question())
        layout.addWidget(self.questions_table, 1)

        self.empty_state = QLabel(
            "No questions match these filters. Import a text PDF or add a question."
        )
        self.empty_state.setObjectName("emptyStateDescription")
        self.empty_state.setWordWrap(True)
        self.empty_state.setVisible(False)
        layout.addWidget(self.empty_state)

        actions = QHBoxLayout()
        self.add_button = QPushButton("Add question")
        self.add_button.clicked.connect(self.add_question)
        actions.addWidget(self.add_button)
        self.edit_button = QPushButton("Edit question")
        self.edit_button.clicked.connect(self.edit_question)
        actions.addWidget(self.edit_button)
        self.bookmark_button = QPushButton("Bookmark")
        self.bookmark_button.clicked.connect(self.toggle_bookmark)
        actions.addWidget(self.bookmark_button)
        self.delete_button = QPushButton("Delete question")
        self.delete_button.clicked.connect(self.delete_question)
        actions.addWidget(self.delete_button)
        actions.addStretch(1)
        self.count_label = QLabel()
        self.count_label.setObjectName("metricLabel")
        actions.addWidget(self.count_label)
        layout.addLayout(actions)

        self._update_action_buttons()
        self.refresh_sources()
        self.refresh()

    def refresh_sources(self) -> None:
        current_source = self.source_filter.currentData()
        self.source_filter.blockSignals(True)
        self.source_filter.clear()
        self.source_filter.addItem("All sources", None)
        for source, _count in self.source_repository.list_all():
            self.source_filter.addItem(source.file_name, source.id)
        index = self.source_filter.findData(current_source)
        self.source_filter.setCurrentIndex(max(0, index))
        self.source_filter.blockSignals(False)

    def refresh(self, *_args) -> None:
        filter_kind = self.question_filter.currentData()
        try:
            self._entries = self.repository.list_entries(
                search_text=self.search_edit.text(),
                source_id=self.source_filter.currentData(),
                bookmarked_only=(
                    self.bookmarked_only or filter_kind == "bookmarked"
                ),
                missed_only=filter_kind == "missed",
            )
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Questions could not be loaded",
                f"The local question bank could not be read.\n\n{error}",
            )
            return

        self.questions_table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            question_item = QTableWidgetItem(entry.question.question_text)
            question_item.setData(
                Qt.ItemDataRole.UserRole,
                entry.question.id,
            )
            self.questions_table.setItem(row, 0, question_item)
            self.questions_table.setItem(
                row,
                1,
                QTableWidgetItem(entry.source_name or "Manual question"),
            )
            self.questions_table.setItem(
                row,
                2,
                QTableWidgetItem(
                    f"{entry.correct_count} / {entry.attempt_count}"
                ),
            )
            self.questions_table.setItem(
                row,
                3,
                QTableWidgetItem(str(entry.missed_count)),
            )
            self.questions_table.setItem(
                row,
                4,
                QTableWidgetItem("Bookmarked" if entry.bookmarked else ""),
            )
        self.empty_state.setVisible(not self._entries)
        self.questions_table.setVisible(bool(self._entries))
        self.count_label.setText(
            f"{len(self._entries)} question(s)"
        )
        self._update_action_buttons()

    def add_question(self) -> None:
        sources = tuple(
            source for source, _count in self.source_repository.list_all()
        )
        dialog = QuestionEditorDialog(sources, parent=self)
        if dialog.exec() != QuestionEditorDialog.DialogCode.Accepted:
            return
        question = dialog.result
        if question is None:
            return
        self._save_question(question, "Question added.")

    def edit_question(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        sources = tuple(
            source for source, _count in self.source_repository.list_all()
        )
        dialog = QuestionEditorDialog(
            sources,
            question=entry.question,
            parent=self,
        )
        if dialog.exec() != QuestionEditorDialog.DialogCode.Accepted:
            return
        question = dialog.result
        if question is None:
            return
        self._save_question(question, "Question updated.")

    def delete_question(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete question?",
            "Delete this question from the bank? Saved quiz results will keep their snapshots.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer is not QMessageBox.StandardButton.Yes:
            return
        try:
            if self.repository.delete(entry.question.id):
                self.status_message.emit("Question deleted.")
                self.questions_changed.emit()
                self.refresh()
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Question could not be deleted",
                f"The question was not deleted.\n\n{error}",
            )

    def toggle_bookmark(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        bookmarked = not entry.bookmarked
        try:
            self.repository.set_bookmark(
                entry.question.id,
                bookmarked,
                entry.question.notes if bookmarked else "",
            )
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Bookmark could not be updated",
                f"The bookmark was not changed.\n\n{error}",
            )
            return
        self.status_message.emit(
            "Question bookmarked." if bookmarked else "Bookmark removed."
        )
        self.questions_changed.emit()
        self.refresh()

    def _save_question(self, question: Question, message: str) -> None:
        try:
            self.repository.save(question)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Question could not be saved",
                f"No changes were saved.\n\n{error}",
            )
            return
        self.status_message.emit(message)
        self.questions_changed.emit()
        self.refresh_sources()
        self.refresh()

    def _selected_entry(self) -> QuestionBankEntry | None:
        row = self.questions_table.currentRow()
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def _update_action_buttons(self) -> None:
        selected = self._selected_entry() is not None
        for button in (self.edit_button, self.bookmark_button, self.delete_button):
            button.setEnabled(selected)
        entry = self._selected_entry()
        if entry is not None:
            self.bookmark_button.setText(
                "Remove bookmark" if entry.bookmarked else "Bookmark"
            )

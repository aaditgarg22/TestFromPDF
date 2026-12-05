"""Reusable editor for manual and imported question-bank entries."""

from uuid import uuid4

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from PySide6.QtCore import Qt

from offline_quiz.data.models import AnswerOption, Question, Source, utc_now
from offline_quiz.data.question_repository import QuestionRepository


class QuestionEditorDialog(QDialog):
    """Edit a full multiple-choice question while preserving stable IDs."""

    def __init__(
        self,
        sources: tuple[Source, ...],
        question: Question | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._question = question
        self._result: Question | None = None
        self.setWindowTitle("Edit question" if question else "Add question")
        self.resize(680, 620)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.source_combo = QComboBox()
        self.source_combo.addItem("No PDF source", None)
        for source in sources:
            self.source_combo.addItem(source.file_name, source.id)
        if question:
            index = self.source_combo.findData(question.source_id)
            self.source_combo.setCurrentIndex(max(0, index))
        form.addRow("PDF source", self.source_combo)

        self.question_edit = QPlainTextEdit()
        self.question_edit.setPlaceholderText("Write the question.")
        self.question_edit.setMaximumHeight(100)
        form.addRow("Question", self.question_edit)
        layout.addLayout(form)

        choice_header = QHBoxLayout()
        choice_header.addWidget(QLabel("Answer choices"))
        choice_header.addStretch(1)
        add_choice = QPushButton("Add choice")
        add_choice.clicked.connect(self._add_choice)
        choice_header.addWidget(add_choice)
        remove_choice = QPushButton("Remove selected")
        remove_choice.clicked.connect(self._remove_choice)
        choice_header.addWidget(remove_choice)
        layout.addLayout(choice_header)

        self.choices_table = QTableWidget(0, 3)
        self.choices_table.setHorizontalHeaderLabels(
            ["Label", "Choice text", "Correct answer"]
        )
        self.choices_table.verticalHeader().setVisible(False)
        self.choices_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.choices_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.choices_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.choices_table, 1)

        self.explanation_edit = QPlainTextEdit()
        self.explanation_edit.setPlaceholderText("Optional explanation.")
        self.explanation_edit.setMaximumHeight(70)
        details_form = QFormLayout()
        details_form.addRow("Explanation", self.explanation_edit)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Optional personal note.")
        self.notes_edit.setMaximumHeight(70)
        details_form.addRow("Study note", self.notes_edit)
        layout.addLayout(details_form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if question:
            self.question_edit.setPlainText(question.question_text)
            self.explanation_edit.setPlainText(question.explanation)
            self.notes_edit.setPlainText(question.notes)
            correct_ids = set(question.correct_option_ids)
            for option in question.options:
                self._append_choice(
                    option.label,
                    option.option_text,
                    option.id,
                    option.id in correct_ids,
                )
        else:
            self._append_choice("A", "", str(uuid4()), False)
            self._append_choice("B", "", str(uuid4()), False)
            self._append_choice("C", "", str(uuid4()), False)
            self._append_choice("D", "", str(uuid4()), False)

    @property
    def result(self) -> Question | None:
        return self._result

    def _add_choice(self) -> None:
        used = {
            self.choices_table.item(row, 0).text().strip().upper()
            for row in range(self.choices_table.rowCount())
            if self.choices_table.item(row, 0)
        }
        label = next(
            (
                chr(ord("A") + index)
                for index in range(26)
                if chr(ord("A") + index) not in used
            ),
            "",
        )
        self._append_choice(label, "", str(uuid4()), False)

    def _remove_choice(self) -> None:
        row = self.choices_table.currentRow()
        if self.choices_table.rowCount() > 2 and row >= 0:
            self.choices_table.removeRow(row)

    def _append_choice(
        self,
        label: str,
        text: str,
        option_id: str,
        correct: bool,
    ) -> None:
        row = self.choices_table.rowCount()
        self.choices_table.insertRow(row)
        label_item = QTableWidgetItem(label)
        label_item.setData(Qt.ItemDataRole.UserRole, option_id)
        self.choices_table.setItem(row, 0, label_item)
        self.choices_table.setItem(row, 1, QTableWidgetItem(text))
        correct_check = QCheckBox("Correct")
        correct_check.setChecked(correct)
        self.choices_table.setCellWidget(row, 2, correct_check)

    def _accept_if_valid(self) -> None:
        options = []
        correct_ids = []
        for row in range(self.choices_table.rowCount()):
            label_item = self.choices_table.item(row, 0)
            text_item = self.choices_table.item(row, 1)
            check = self.choices_table.cellWidget(row, 2)
            if label_item is None or text_item is None:
                continue
            option_id = label_item.data(Qt.ItemDataRole.UserRole) or str(uuid4())
            option = AnswerOption(
                id=option_id,
                label=label_item.text().strip(),
                option_text=text_item.text().strip(),
                sort_order=row,
            )
            options.append(option)
            if isinstance(check, QCheckBox) and check.isChecked():
                correct_ids.append(option.id)

        selected_source = self.source_combo.currentData()
        previous_source = self._question.source_id if self._question else None
        question = Question(
            id=self._question.id if self._question else str(uuid4()),
            source_id=selected_source,
            question_text=self.question_edit.toPlainText().strip(),
            options=tuple(options),
            correct_option_ids=tuple(correct_ids),
            page_number=(
                self._question.page_number
                if self._question and selected_source == previous_source
                else None
            ),
            explanation=self.explanation_edit.toPlainText().strip(),
            notes=self.notes_edit.toPlainText().strip(),
            sort_order=self._question.sort_order if self._question else 0,
            created_at=self._question.created_at if self._question else utc_now(),
        )
        try:
            QuestionRepository.validate(question)
        except ValueError as error:
            QMessageBox.warning(self, "Question needs attention", str(error))
            return
        self._result = question
        self.accept()

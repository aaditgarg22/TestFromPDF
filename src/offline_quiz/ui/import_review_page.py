"""Editable, human-reviewed question drafts parsed from one PDF source."""

import sqlite3
from dataclasses import dataclass
from uuid import uuid4

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    PdfExtractionStatus,
    Question,
)
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.question_parser import (
    ParsedQuestion,
    QuestionParseResult,
    parse_multiple_choice_questions,
)


@dataclass
class _EditableOption:
    label: str
    text: str
    correct: bool = False
    id: str = ""


@dataclass
class _EditableQuestion:
    parsed: ParsedQuestion
    question_text: str
    options: list[_EditableOption]
    explanation: str
    warnings: tuple[str, ...]
    id: str
    reviewed: bool = False
    saved: bool = False


class ImportReviewPage(QWidget):
    """Require explicit human review before parsed questions enter the bank."""

    return_requested = Signal()
    questions_saved = Signal()
    status_message = Signal(str)

    def __init__(self, database: Database, source_id: str) -> None:
        super().__init__()
        self.source_repository = SourceRepository(database)
        self.question_repository = QuestionRepository(database)
        self.source = self.source_repository.get(source_id)
        if self.source is None:
            raise ValueError("This PDF source is no longer in the library.")
        if self.source.extraction_status is not PdfExtractionStatus.EXTRACTED:
            raise ValueError("This PDF does not have selectable text to review.")

        self.parse_result: QuestionParseResult = parse_multiple_choice_questions(
            self.source_repository.get_extracted_pages(source_id)
        )
        self._drafts = [
            _EditableQuestion(
                parsed=question,
                question_text=question.question_text,
                options=[
                    _EditableOption(
                        label=option.label,
                        text=option.text,
                        correct=option.label in question.correct_labels,
                        id=str(uuid4()),
                    )
                    for option in question.options
                ],
                explanation=question.explanation,
                warnings=question.warnings,
                id=str(uuid4()),
            )
            for question in self.parse_result.questions
        ]
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(0)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        title = QLabel("Review extracted questions")
        title.setObjectName("dashboardTitle")
        top_row.addWidget(title)
        top_row.addStretch(1)
        back_button = QPushButton("Back to PDF Library")
        back_button.clicked.connect(self.return_requested)
        top_row.addWidget(back_button)
        layout.addLayout(top_row)

        source_label = QLabel(
            f"{self.source.file_name} - {self.source.text_page_count} pages with text"
        )
        source_label.setObjectName("dashboardDescription")
        layout.addSpacing(8)
        layout.addWidget(source_label)

        instructions = QLabel(
            "Review the extracted questions and answers. Mark them individually "
            "or bulk-mark complete, warning-free questions. Nothing is saved "
            "until you choose Save reviewed questions."
        )
        instructions.setObjectName("reviewInstructions")
        instructions.setWordWrap(True)
        layout.addSpacing(8)
        layout.addWidget(instructions)

        self.parse_warnings = QLabel()
        self.parse_warnings.setObjectName("parseWarnings")
        self.parse_warnings.setWordWrap(True)
        self.parse_warnings.setVisible(bool(self.parse_result.warnings))
        if self.parse_result.warnings:
            self.parse_warnings.setText(
                "Parser notes:\n- " + "\n- ".join(self.parse_result.warnings)
            )
        layout.addSpacing(8)
        layout.addWidget(self.parse_warnings)
        layout.addSpacing(16)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        self.question_list = QListWidget()
        self.question_list.setObjectName("parsedQuestionList")
        self.question_list.setMinimumWidth(210)
        self.question_list.currentRowChanged.connect(self._load_question)
        self._empty_list_label = QLabel(
            "No numbered questions were detected. Check the PDF's question layout."
        )
        self._empty_list_label.setObjectName("emptyStateDescription")
        self._empty_list_label.setWordWrap(True)
        self._empty_list_label.setVisible(not self._drafts)

        list_panel = QWidget()
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(8)
        list_heading = QLabel("Parsed questions")
        list_heading.setObjectName("metricLabel")
        list_layout.addWidget(list_heading)
        list_layout.addWidget(self._empty_list_label)
        list_layout.addWidget(self.question_list, 1)
        self.discard_button = QPushButton("Discard this question")
        self.discard_button.setEnabled(False)
        self.discard_button.clicked.connect(self._confirm_discard)
        list_layout.addWidget(self.discard_button)
        splitter.addWidget(list_panel)

        editor_panel = QWidget()
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(16, 0, 0, 0)
        editor_layout.setSpacing(8)

        question_label = QLabel("Question text")
        question_label.setObjectName("metricLabel")
        editor_layout.addWidget(question_label)
        self.question_text_edit = QPlainTextEdit()
        self.question_text_edit.setObjectName("questionTextEditor")
        self.question_text_edit.setPlaceholderText("Enter the full question.")
        self.question_text_edit.setMinimumHeight(68)
        self.question_text_edit.setMaximumHeight(110)
        self.question_text_edit.textChanged.connect(self._content_changed)
        editor_layout.addWidget(self.question_text_edit)

        options_header = QHBoxLayout()
        options_label = QLabel("Answer choices")
        options_label.setObjectName("metricLabel")
        options_header.addWidget(options_label)
        options_header.addStretch(1)
        self.add_option_button = QPushButton("Add choice")
        self.add_option_button.clicked.connect(self.add_option)
        options_header.addWidget(self.add_option_button)
        self.remove_option_button = QPushButton("Remove choice")
        self.remove_option_button.clicked.connect(self.remove_selected_option)
        options_header.addWidget(self.remove_option_button)
        editor_layout.addLayout(options_header)

        self.options_table = QTableWidget(0, 3)
        self.options_table.setObjectName("reviewOptionsTable")
        self.options_table.setHorizontalHeaderLabels(
            ["Label", "Choice text", "Correct answer"]
        )
        self.options_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.options_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.options_table.setMinimumHeight(130)
        self.options_table.setEditTriggers(
            QTableWidget.EditTrigger.AllEditTriggers
        )
        self.options_table.verticalHeader().setVisible(False)
        self.options_table.horizontalHeader().setStretchLastSection(True)
        self.options_table.itemChanged.connect(self._content_changed)
        editor_layout.addWidget(self.options_table, 1)

        explanation_label = QLabel("Explanation (optional)")
        explanation_label.setObjectName("metricLabel")
        editor_layout.addWidget(explanation_label)
        self.explanation_edit = QPlainTextEdit()
        self.explanation_edit.setObjectName("explanationEditor")
        self.explanation_edit.setPlaceholderText("Add an explanation if available.")
        self.explanation_edit.setMaximumHeight(72)
        self.explanation_edit.textChanged.connect(self._content_changed)
        editor_layout.addWidget(self.explanation_edit)

        self.validation_label = QLabel()
        self.validation_label.setObjectName("reviewWarnings")
        self.validation_label.setWordWrap(True)
        editor_layout.addWidget(self.validation_label)

        self.reviewed_checkbox = QCheckBox(
            "I checked this question, its choices, and its correct answer"
        )
        self.reviewed_checkbox.setObjectName("questionReviewedCheckbox")
        self.reviewed_checkbox.toggled.connect(self._reviewed_changed)
        editor_layout.addWidget(self.reviewed_checkbox)

        self.saved_label = QLabel()
        self.saved_label.setObjectName("savedStatus")
        self.saved_label.setVisible(False)
        editor_layout.addWidget(self.saved_label)

        splitter.addWidget(editor_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        footer.addWidget(
            QLabel("Incomplete or parser-flagged questions still need individual review.")
        )
        footer.addStretch(1)
        self.review_all_button = QPushButton("Mark all ready questions reviewed")
        self.review_all_button.setToolTip(
            "Bulk review marks only complete questions without parser warnings. "
            "Flagged or incomplete questions remain unreviewed."
        )
        self.review_all_button.clicked.connect(self.review_all_questions)
        footer.addWidget(self.review_all_button)
        footer.addSpacing(10)
        self.save_button = QPushButton("Save reviewed questions")
        self.save_button.clicked.connect(self.save_reviewed_questions)
        footer.addWidget(self.save_button)
        layout.addSpacing(12)
        layout.addLayout(footer)

        for question in self._drafts:
            item = QListWidgetItem()
            self.question_list.addItem(item)
            self._update_list_item(self.question_list.count() - 1)
        if self._drafts:
            self.question_list.setCurrentRow(0)
        else:
            self._set_editor_enabled(False)
        self._update_action_buttons()

    def add_option(self) -> None:
        draft = self._current_draft()
        if draft is None or draft.saved:
            return
        self._read_editor_into_draft(draft)
        used_labels = {option.label.strip().upper() for option in draft.options}
        label = next(
            (
                chr(ord("A") + index)
                for index in range(26)
                if chr(ord("A") + index) not in used_labels
            ),
            "",
        )
        draft.options.append(_EditableOption(label=label, text="", id=str(uuid4())))
        self._mark_draft_unreviewed(draft)
        self._load_editor(draft)
        self._update_current_list_item()
        self._update_action_buttons()

    def remove_selected_option(self) -> None:
        draft = self._current_draft()
        row = self.options_table.currentRow()
        if draft is None or draft.saved or row < 0 or row >= len(draft.options):
            return
        self._read_editor_into_draft(draft)
        draft.options.pop(row)
        self._mark_draft_unreviewed(draft)
        self._load_editor(draft)
        self._update_current_list_item()
        self._update_action_buttons()

    def discard_current_question(self) -> bool:
        row = self.question_list.currentRow()
        if row < 0 or row >= len(self._drafts) or self._drafts[row].saved:
            return False

        self._drafts.pop(row)
        self.question_list.blockSignals(True)
        self.question_list.takeItem(row)
        if self._drafts:
            next_row = min(row, len(self._drafts) - 1)
            self.question_list.setCurrentRow(next_row)
        self.question_list.blockSignals(False)

        self._empty_list_label.setVisible(not self._drafts)
        self._update_action_buttons()
        if self._drafts:
            self._load_editor(self._drafts[self.question_list.currentRow()])
        else:
            self._set_editor_enabled(False)
            self._loading = True
            try:
                self.question_text_edit.clear()
                self.explanation_edit.clear()
                self.options_table.setRowCount(0)
                self.reviewed_checkbox.setChecked(False)
                self.validation_label.clear()
            finally:
                self._loading = False
        self._update_discard_button()
        self.status_message.emit("Discarded the selected question draft.")
        return True

    def review_all_questions(self) -> None:
        current = self._current_draft()
        if current is not None and not current.saved:
            self._read_editor_into_draft(current)

        reviewable = [
            draft
            for draft in self._drafts
            if not draft.saved
            and not self.parse_result.warnings
            and not draft.warnings
            and not self._validation_errors(draft)
        ]
        reviewable_ids = {draft.id for draft in reviewable}
        skipped_count = sum(
            not draft.saved and draft.id not in reviewable_ids
            for draft in self._drafts
        )
        for draft in reviewable:
            draft.reviewed = True

        self._refresh_question_list()
        self._load_editor(self._current_draft())
        self._update_action_buttons()

        if reviewable:
            message = f"Marked {len(reviewable)} ready question(s) as reviewed."
            if skipped_count:
                message += (
                    f" {skipped_count} incomplete or parser-flagged question(s) "
                    "still need individual review."
                )
        else:
            message = (
                "No complete, warning-free questions were ready for bulk review. "
                "Incomplete or parser-flagged questions still need individual review."
            )
        self.status_message.emit(message)

    def save_reviewed_questions(self) -> None:
        current = self._current_draft()
        if current is not None:
            self._read_editor_into_draft(current)

        reviewed = [
            (draft, self._validation_errors(draft))
            for draft in self._drafts
            if draft.reviewed and not draft.saved
        ]
        invalid = [
            (draft, errors)
            for draft, errors in reviewed
            if errors
        ]
        if invalid:
            details = "\n".join(
                f"Question {draft.parsed.number}: {', '.join(errors)}"
                for draft, errors in invalid
            )
            QMessageBox.warning(
                self,
                "Some reviewed questions are incomplete",
                "Fix these items before saving any reviewed questions:\n\n" + details,
            )
            return

        if not reviewed:
            QMessageBox.information(
                self,
                "Nothing ready to save",
                "Mark each complete question you have checked as reviewed first.",
            )
            return

        questions = [self._to_question(draft) for draft, _ in reviewed]
        try:
            result = self.question_repository.save_reviewed(questions)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Questions could not be saved",
                f"No reviewed questions were saved.\n\n{error}",
            )
            return

        completed_ids = set(result.saved_ids) | set(result.duplicate_ids)
        for draft, _ in reviewed:
            if self._to_question(draft).id in completed_ids:
                draft.saved = True
        self._refresh_question_list()
        self._update_action_buttons()
        self._load_editor(self._current_draft())
        self._update_discard_button()

        saved_count = len(result.saved_ids)
        duplicate_count = len(result.duplicate_ids)
        message = f"Saved {saved_count} question(s)."
        if duplicate_count:
            message += f" Skipped {duplicate_count} duplicate(s)."
        remaining_count = sum(not draft.saved for draft in self._drafts)
        if remaining_count:
            message += f" {remaining_count} question(s) still need review."

        self.status_message.emit(message)
        self.questions_saved.emit()
        QMessageBox.information(self, "Review saved", message)

    def _load_question(self, row: int) -> None:
        self._update_discard_button()
        if row < 0 or row >= len(self._drafts):
            self._set_editor_enabled(False)
            return
        self._load_editor(self._drafts[row])

    def _load_editor(self, draft: _EditableQuestion | None) -> None:
        self._loading = True
        try:
            enabled = draft is not None
            self._set_editor_enabled(enabled and not draft.saved if draft else False)
            if draft is None:
                return

            self.question_text_edit.setPlainText(draft.question_text)
            self.explanation_edit.setPlainText(draft.explanation)
            self.options_table.setRowCount(len(draft.options))
            for row, option in enumerate(draft.options):
                self.options_table.setItem(row, 0, QTableWidgetItem(option.label))
                self.options_table.setItem(row, 1, QTableWidgetItem(option.text))
                correct_checkbox = QCheckBox("Correct")
                correct_checkbox.setChecked(option.correct)
                correct_checkbox.toggled.connect(self._content_changed)
                self.options_table.setCellWidget(row, 2, correct_checkbox)

            self.reviewed_checkbox.setChecked(draft.reviewed)
            self.reviewed_checkbox.setEnabled(not draft.saved)
            self.saved_label.setVisible(draft.saved)
            self.saved_label.setText(
                "Saved to the question bank; this draft is now read-only."
                if draft.saved
                else ""
            )
            self._update_validation_label(draft)
            self._update_current_list_item()
        finally:
            self._loading = False

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in (
            self.question_text_edit,
            self.explanation_edit,
            self.options_table,
            self.add_option_button,
            self.remove_option_button,
            self.reviewed_checkbox,
        ):
            widget.setEnabled(enabled)

    def _content_changed(self, *_args) -> None:
        if self._loading:
            return
        draft = self._current_draft()
        if draft is None or draft.saved:
            return
        self._read_editor_into_draft(draft)
        self._mark_draft_unreviewed(draft)
        self._update_validation_label(draft)
        self._update_current_list_item()
        self._update_action_buttons()

    def _reviewed_changed(self, checked: bool) -> None:
        if self._loading:
            return
        draft = self._current_draft()
        if draft is None or draft.saved:
            return
        self._read_editor_into_draft(draft)
        draft.reviewed = checked
        self._update_current_list_item()

    def _read_editor_into_draft(self, draft: _EditableQuestion) -> None:
        draft.question_text = self.question_text_edit.toPlainText().strip()
        draft.explanation = self.explanation_edit.toPlainText().strip()

        options: list[_EditableOption] = []
        for row in range(self.options_table.rowCount()):
            label_item = self.options_table.item(row, 0)
            text_item = self.options_table.item(row, 1)
            correct_checkbox = self.options_table.cellWidget(row, 2)
            option_id = (
                draft.options[row].id
                if row < len(draft.options)
                else str(uuid4())
            )
            options.append(
                _EditableOption(
                    label=label_item.text().strip() if label_item else "",
                    text=text_item.text().strip() if text_item else "",
                    correct=(
                        correct_checkbox.isChecked()
                        if isinstance(correct_checkbox, QCheckBox)
                        else False
                    ),
                    id=option_id,
                )
            )
        draft.options = options

    def _mark_draft_unreviewed(self, draft: _EditableQuestion) -> None:
        draft.reviewed = False
        self._loading = True
        try:
            self.reviewed_checkbox.setChecked(False)
        finally:
            self._loading = False

    def _validation_errors(self, draft: _EditableQuestion) -> list[str]:
        errors: list[str] = []
        if not draft.question_text.strip():
            errors.append("question text is empty")
        if len(draft.options) < 2:
            errors.append("at least two answer choices are required")
        if any(not option.label.strip() for option in draft.options):
            errors.append("every answer choice needs a label")
        if any(not option.text.strip() for option in draft.options):
            errors.append("every answer choice needs text")
        labels = [option.label.strip().casefold() for option in draft.options]
        if len(set(labels)) != len(labels):
            errors.append("answer-choice labels must be unique")
        if not any(option.correct for option in draft.options):
            errors.append("select at least one correct answer")
        return errors

    def _update_validation_label(self, draft: _EditableQuestion) -> None:
        validation = self._validation_errors(draft)
        parser_notes = list(draft.warnings)
        lines = []
        if parser_notes:
            lines.append("Check the parser's notes:")
            lines.extend(f"- {warning}" for warning in parser_notes)
        if validation:
            lines.append("To save, fix:")
            lines.extend(f"- {error}" for error in validation)
        if not lines:
            lines.append("Question is complete. Review it before saving.")
        self.validation_label.setText("\n".join(lines))

    def _update_current_list_item(self) -> None:
        row = self.question_list.currentRow()
        if 0 <= row < self.question_list.count():
            self._update_list_item(row)

    def _refresh_question_list(self) -> None:
        for row in range(self.question_list.count()):
            self._update_list_item(row)

    def _update_list_item(self, row: int) -> None:
        draft = self._drafts[row]
        state = "Saved" if draft.saved else (
            "Reviewed" if draft.reviewed else "Needs review"
        )
        warning_marker = " - Check warnings" if draft.warnings else ""
        question_preview = " ".join(draft.question_text.split())
        if len(question_preview) > 58:
            question_preview = question_preview[:55].rstrip() + "..."
        item = self.question_list.item(row)
        item.setText(
            f"Question {draft.parsed.number} - Page {draft.parsed.page_number}\n"
            f"{question_preview}\n{state}{warning_marker}"
        )

    def _confirm_discard(self) -> None:
        draft = self._current_draft()
        if draft is None or draft.saved:
            return
        answer = QMessageBox.question(
            self,
            "Discard question draft?",
            f"Discard parsed question {draft.parsed.number}? It has not been saved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer is QMessageBox.StandardButton.Yes:
            self.discard_current_question()

    def _update_discard_button(self) -> None:
        draft = self._current_draft()
        self.discard_button.setEnabled(draft is not None and not draft.saved)

    def _update_action_buttons(self) -> None:
        self.save_button.setEnabled(any(not draft.saved for draft in self._drafts))
        self.review_all_button.setEnabled(
            any(
                not draft.saved
                and not self.parse_result.warnings
                and not draft.warnings
                and not self._validation_errors(draft)
                for draft in self._drafts
            )
        )

    def _current_draft(self) -> _EditableQuestion | None:
        row = self.question_list.currentRow()
        if row < 0 or row >= len(self._drafts):
            return None
        return self._drafts[row]

    def _to_question(self, draft: _EditableQuestion) -> Question:
        options = tuple(
            AnswerOption(
                id=option.id,
                label=option.label.strip(),
                option_text=option.text.strip(),
                sort_order=index,
            )
            for index, option in enumerate(draft.options)
        )
        option_ids_by_label = {
            option.label.strip().casefold(): option.id for option in options
        }
        correct_ids = tuple(
            option_ids_by_label[option.label.strip().casefold()]
            for option in draft.options
            if option.correct
        )
        return Question(
            id=draft.id,
            question_text=draft.question_text,
            options=options,
            correct_option_ids=correct_ids,
            source_id=self.source.id,
            page_number=draft.parsed.page_number,
            explanation=draft.explanation,
            sort_order=draft.parsed.number,
        )

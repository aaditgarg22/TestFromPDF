"""Autosaving practice and exam sessions with answer feedback and navigation."""

import sqlite3
from dataclasses import replace
from datetime import datetime, timezone

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AttemptMode,
    AttemptResult,
    AttemptStatus,
    QuizQuestion,
)
from offline_quiz.services.quiz_service import QuizService


class QuizSessionPage(QWidget):
    """Run a persistent quiz; practice reveals feedback, exams defer it."""

    attempt_finished = Signal(str)
    leave_requested = Signal()
    status_message = Signal(str)

    def __init__(
        self,
        database: Database,
        attempt_result: AttemptResult,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.repository = AttemptRepository(database)
        self.quiz_service = QuizService(database)
        self.attempt = attempt_result.attempt
        self.responses: list[QuizQuestion] = list(attempt_result.responses)
        self.position = min(
            max(0, self.attempt.current_position),
            max(0, len(self.responses) - 1),
        )
        self._loading = False
        self._deadline_expired = False
        self._answer_checks: list[QCheckBox] = []
        self.setObjectName("quizSessionPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(12)
        header = QHBoxLayout()
        self.title = QLabel(
            "Practice session"
            if self.attempt.mode is AttemptMode.PRACTICE
            else "Exam session"
        )
        self.title.setObjectName("dashboardTitle")
        header.addWidget(self.title)
        header.addStretch(1)
        self.timer_label = QLabel()
        self.timer_label.setObjectName("savedStatus")
        header.addWidget(self.timer_label)
        self.leave_button = QPushButton("Save & exit")
        self.leave_button.clicked.connect(self._leave)
        header.addWidget(self.leave_button)
        layout.addLayout(header)

        self.progress_label = QLabel()
        self.progress_label.setObjectName("dashboardDescription")
        layout.addWidget(self.progress_label)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        self.question_panel = QWidget()
        question_layout = QVBoxLayout(self.question_panel)
        question_layout.setContentsMargins(0, 0, 16, 0)
        self.question_text = QLabel()
        self.question_text.setObjectName("emptyStateHeading")
        self.question_text.setWordWrap(True)
        self.question_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        question_layout.addWidget(self.question_text)

        self.answer_layout = QVBoxLayout()
        self.answer_layout.setSpacing(10)
        question_layout.addLayout(self.answer_layout)
        self.feedback_label = QLabel()
        self.feedback_label.setObjectName("reviewWarnings")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setVisible(False)
        question_layout.addWidget(self.feedback_label)
        question_layout.addStretch(1)

        controls = QHBoxLayout()
        self.previous_button = QPushButton("Previous")
        self.previous_button.clicked.connect(lambda: self._navigate(-1))
        controls.addWidget(self.previous_button)
        self.mark_checkbox = QCheckBox("Mark for review")
        self.mark_checkbox.toggled.connect(self._mark_current)
        controls.addWidget(self.mark_checkbox)
        controls.addStretch(1)
        self.check_button = QPushButton("Check answer")
        self.check_button.clicked.connect(self._check_practice_answer)
        self.check_button.setVisible(self.attempt.mode is AttemptMode.PRACTICE)
        controls.addWidget(self.check_button)
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(lambda: self._navigate(1))
        controls.addWidget(self.next_button)
        self.finish_button = QPushButton(
            "Finish practice"
            if self.attempt.mode is AttemptMode.PRACTICE
            else "Submit exam"
        )
        self.finish_button.clicked.connect(self._confirm_submit)
        controls.addWidget(self.finish_button)
        question_layout.addLayout(controls)
        splitter.addWidget(self.question_panel)

        self.navigation_list = QListWidget()
        self.navigation_list.setObjectName("parsedQuestionList")
        self.navigation_list.setMinimumWidth(210)
        self.navigation_list.currentRowChanged.connect(self._jump_to_question)
        splitter.addWidget(self.navigation_list)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_timer)
        self._refresh_navigation()
        self._show_question()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.attempt.deadline_at is not None and not self._timer.isActive():
            self._timer.start()
            self._update_timer()

    def _show_question(self) -> None:
        if not self.responses:
            self.question_text.setText("This quiz has no questions.")
            return
        response = self.responses[self.position]
        self._loading = True
        try:
            self.progress_label.setText(
                f"Question {self.position + 1} of {len(self.responses)}"
            )
            self.question_text.setText(response.question_text)
            while self.answer_layout.count():
                item = self.answer_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
            self._answer_checks = []
            for index, option in enumerate(response.options):
                check = QCheckBox(f"{option.label}. {option.option_text}")
                check.setAccessibleName(
                    f"Choice {option.label}: {option.option_text}"
                )
                check.setChecked(option.is_selected)
                check.toggled.connect(self._answers_changed)
                self.answer_layout.addWidget(check)
                self._answer_checks.append(check)

            self.mark_checkbox.setVisible(
                self.attempt.mode is AttemptMode.EXAM
            )
            self.mark_checkbox.setChecked(response.is_marked)
            self.previous_button.setEnabled(self.position > 0)
            self.next_button.setEnabled(self.position < len(self.responses) - 1)
            self.finish_button.setText(
                "Finish practice"
                if self.attempt.mode is AttemptMode.PRACTICE
                else "Submit exam"
            )
            self.check_button.setEnabled(
                self.attempt.mode is AttemptMode.PRACTICE
                and response.is_correct is None
            )
            if self.attempt.mode is AttemptMode.PRACTICE:
                self._show_practice_feedback(response)
            else:
                self.feedback_label.clear()
                self.feedback_label.setVisible(False)
            self.navigation_list.setCurrentRow(self.position)
            self._update_navigation_item(self.position)
        finally:
            self._loading = False

    def _answers_changed(self, *_args) -> None:
        if self._loading or not self.responses:
            return
        response = self.responses[self.position]
        selected = {
            index
            for index, check in enumerate(self._answer_checks)
            if check.isChecked()
        }
        try:
            self.repository.save_response(response.response_id, selected)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Answer could not be saved",
                f"Your selection was not saved.\n\n{error}",
            )
            self._show_question()
            return
        options = tuple(
            replace(option, is_selected=index in selected)
            for index, option in enumerate(response.options)
        )
        self.responses[self.position] = replace(
            response,
            options=options,
            is_correct=None,
        )
        self.check_button.setEnabled(
            self.attempt.mode is AttemptMode.PRACTICE
        )
        self._refresh_navigation()

    def _check_practice_answer(self) -> None:
        response = self.responses[self.position]
        selected = {
            index
            for index, option in enumerate(response.options)
            if option.is_selected
        }
        if not selected:
            self.feedback_label.setText("Choose at least one answer first.")
            self.feedback_label.setVisible(True)
            return
        correct = {
            index
            for index, option in enumerate(response.options)
            if option.is_correct
        }
        is_correct = selected == correct
        try:
            self.repository.save_response(
                response.response_id,
                selected,
                is_correct=is_correct,
            )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Answer could not be checked",
                f"Your answer could not be checked.\n\n{error}",
            )
            return
        self.responses[self.position] = replace(
            response,
            is_correct=is_correct,
        )
        self._show_practice_feedback(self.responses[self.position])
        self.check_button.setEnabled(False)
        self._refresh_navigation()

    def _show_practice_feedback(self, response: QuizQuestion) -> None:
        if response.is_correct is None:
            self.feedback_label.clear()
            self.feedback_label.setVisible(False)
            return
        correct_labels = ", ".join(
            option.label for option in response.options if option.is_correct
        )
        heading = "Correct." if response.is_correct else "Not quite."
        explanation = (
            f"\n\n{response.explanation}" if response.explanation else ""
        )
        self.feedback_label.setText(
            f"{heading} Correct answer: {correct_labels}.{explanation}"
        )
        self.feedback_label.setVisible(True)

    def _navigate(self, delta: int) -> None:
        next_position = self.position + delta
        if not 0 <= next_position < len(self.responses):
            return
        self.position = next_position
        self._persist_position()
        self._show_question()

    def _jump_to_question(self, row: int) -> None:
        if self._loading or not 0 <= row < len(self.responses):
            return
        self.position = row
        self._persist_position()
        self._show_question()

    def _persist_position(self) -> None:
        try:
            self.repository.set_position(self.attempt.id, self.position)
        except (ValueError, sqlite3.Error) as error:
            self.status_message.emit(f"Quiz position was not saved: {error}")

    def _mark_current(self, marked: bool) -> None:
        if self._loading or not self.responses:
            return
        response = self.responses[self.position]
        try:
            self.repository.set_marked(response.response_id, marked)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Review mark could not be saved",
                f"The question's review mark was not saved.\n\n{error}",
            )
            self._show_question()
            return
        self.responses[self.position] = replace(response, is_marked=marked)
        self._refresh_navigation()

    def _refresh_navigation(self) -> None:
        current_row = self.navigation_list.currentRow()
        self.navigation_list.blockSignals(True)
        self.navigation_list.clear()
        for index, response in enumerate(self.responses):
            self.navigation_list.addItem(self._navigation_text(index, response))
        self.navigation_list.setCurrentRow(
            self.position if self.responses else -1
        )
        self.navigation_list.blockSignals(False)
        if current_row == self.position:
            self._update_navigation_item(self.position)

    def _update_navigation_item(self, index: int) -> None:
        if not 0 <= index < len(self.responses):
            return
        self.navigation_list.item(index).setText(
            self._navigation_text(index, self.responses[index])
        )

    def _navigation_text(self, index: int, response: QuizQuestion) -> str:
        selected = any(option.is_selected for option in response.options)
        status = "Answered" if selected else "Unanswered"
        if response.is_marked:
            status += " · Marked for review"
        return f"Question {index + 1} — {status}"

    def _confirm_submit(self) -> None:
        unresolved = sum(
            not any(option.is_selected for option in response.options)
            for response in self.responses
        )
        mode = "practice" if self.attempt.mode is AttemptMode.PRACTICE else "exam"
        message = f"Finish this {mode} quiz?"
        if unresolved:
            message += f"\n\n{unresolved} question(s) are unanswered."
        dialog = QMessageBox(
            QMessageBox.Icon.Question,
            "Submit quiz?",
            message,
            QMessageBox.StandardButton.Cancel,
            self,
        )
        submit_button = dialog.addButton(
            "Submit quiz",
            QMessageBox.ButtonRole.AcceptRole,
        )
        dialog.exec()
        if dialog.clickedButton() is submit_button:
            self._submit()

    def _submit(self, timed_out: bool = False) -> None:
        timed_out = timed_out or self._deadline_expired
        self._timer.stop()
        try:
            self.quiz_service.submit(self.attempt.id, timed_out=timed_out)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Quiz could not be submitted",
                f"The attempt remains saved and can be resumed.\n\n{error}",
            )
            if self._deadline_expired:
                self.timer_label.setText(
                    "Time expired — submit again to save the attempt."
                )
            return
        self.attempt_finished.emit(self.attempt.id)

    def _update_timer(self) -> None:
        if self.attempt.deadline_at is None:
            self.timer_label.clear()
            return
        remaining = max(
            0,
            int(
                (
                    self.attempt.deadline_at
                    - datetime.now(timezone.utc)
                ).total_seconds()
            ),
        )
        minutes, seconds = divmod(remaining, 60)
        self.timer_label.setText(f"Time remaining: {minutes:02d}:{seconds:02d}")
        if remaining <= 0:
            self._deadline_expired = True
            self._submit(timed_out=True)

    def _leave(self) -> None:
        self._timer.stop()
        self.leave_requested.emit()

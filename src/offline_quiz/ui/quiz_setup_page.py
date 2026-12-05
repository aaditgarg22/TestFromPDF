"""Quiz configuration and eligible-question feedback."""

import sqlite3

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import AttemptMode, QuestionFilter
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.quiz_service import (
    InsufficientQuestionsError,
    QuizService,
)


class QuizSetupPage(QWidget):
    """Configure a practice or exam quiz without selecting ineligible questions."""

    attempt_started = Signal(str)
    status_message = Signal(str)

    def __init__(self, database: Database, parent=None) -> None:
        super().__init__(parent)
        self.database = database
        self.quiz_service = QuizService(database)
        self.source_repository = SourceRepository(database)
        self._count_initialized = False
        self.setObjectName("quizSetupPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(14)

        title = QLabel("Start Quiz")
        title.setObjectName("dashboardTitle")
        layout.addWidget(title)
        description = QLabel(
            "Choose a question set and mode. All selections and progress stay on this device."
        )
        description.setObjectName("dashboardDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()
        self.source_combo = QComboBox()
        self.source_combo.addItem("All question banks", None)
        self.source_combo.currentIndexChanged.connect(self.refresh_availability)
        form.addRow("Question bank", self.source_combo)

        self.filter_combo = QComboBox()
        self.filter_combo.addItem("All questions", QuestionFilter.ALL)
        self.filter_combo.addItem("Previously missed", QuestionFilter.MISSED)
        self.filter_combo.addItem("Bookmarked questions", QuestionFilter.BOOKMARKED)
        self.filter_combo.currentIndexChanged.connect(self.refresh_availability)
        form.addRow("Question set", self.filter_combo)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Practice - immediate feedback", AttemptMode.PRACTICE)
        self.mode_combo.addItem("Exam - results after submission", AttemptMode.EXAM)
        self.mode_combo.currentIndexChanged.connect(self._update_timer_enabled)
        form.addRow("Mode", self.mode_combo)

        count_row = QHBoxLayout()
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 1)
        self.count_spin.setValue(1)
        self.count_spin.setAccessibleName("Number of questions")
        count_row.addWidget(self.count_spin)
        self.available_label = QLabel()
        self.available_label.setObjectName("metricLabel")
        count_row.addWidget(self.available_label)
        count_row.addStretch(1)
        form.addRow("Number of questions", count_row)

        self.shuffle_questions_check = QCheckBox("Shuffle question order")
        form.addRow("", self.shuffle_questions_check)
        self.shuffle_options_check = QCheckBox("Shuffle answer choices")
        form.addRow("", self.shuffle_options_check)

        timer_row = QHBoxLayout()
        self.timer_check = QCheckBox("Enable countdown")
        timer_row.addWidget(self.timer_check)
        self.timer_minutes_spin = QSpinBox()
        self.timer_minutes_spin.setRange(1, 180)
        self.timer_minutes_spin.setValue(30)
        self.timer_minutes_spin.setSuffix(" minutes")
        self.timer_minutes_spin.setEnabled(False)
        self.timer_check.toggled.connect(self._update_timer_enabled)
        timer_row.addWidget(self.timer_minutes_spin)
        timer_row.addStretch(1)
        form.addRow("Exam timer", timer_row)
        layout.addLayout(form)

        self.availability_message = QLabel()
        self.availability_message.setObjectName("reviewWarnings")
        self.availability_message.setWordWrap(True)
        layout.addWidget(self.availability_message)

        actions = QHBoxLayout()
        self.start_button = QPushButton("Start quiz")
        self.start_button.clicked.connect(self.start_quiz)
        actions.addWidget(self.start_button)
        self.resume_button = QPushButton("Resume unfinished quiz")
        self.resume_button.clicked.connect(self.resume_quiz)
        actions.addWidget(self.resume_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)

        self.refresh_sources()
        self._update_timer_enabled()
        self.refresh_availability()

    def refresh_sources(self) -> None:
        selected_source = self.source_combo.currentData()
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        self.source_combo.addItem("All question banks", None)
        for source, _count in self.source_repository.list_all():
            self.source_combo.addItem(source.file_name, source.id)
        index = self.source_combo.findData(selected_source)
        self.source_combo.setCurrentIndex(max(0, index))
        self.source_combo.blockSignals(False)

    def refresh_availability(self, *_args) -> None:
        try:
            questions = self.quiz_service.available_questions(
                self.source_combo.currentData(),
                self.filter_combo.currentData(),
            )
            unfinished = AttemptRepository(self.database).get_in_progress()
        except sqlite3.Error as error:
            self.start_button.setEnabled(False)
            self.availability_message.setText(
                f"Question availability could not be loaded.\n\n{error}"
            )
            return

        available = len(questions)
        self.available_label.setText(f"{available} available")
        self.count_spin.setRange(1, max(1, available))
        if available:
            if not self._count_initialized:
                self.count_spin.setValue(min(10, available))
                self._count_initialized = True
            elif self.count_spin.value() > available:
                self.count_spin.setValue(available)
            self.availability_message.setText(
                f"{available} question(s) match the selected source and filters."
            )
        else:
            self.availability_message.setText(
                "No questions match this selection. Add questions or choose another filter."
            )
        self.start_button.setEnabled(available > 0)
        self.resume_button.setEnabled(unfinished is not None)
        if unfinished is not None:
            self.resume_button.setText(
                f"Resume {unfinished.attempt.mode.value} quiz "
                f"({unfinished.attempt.question_count} questions)"
            )
        else:
            self.resume_button.setText("Resume unfinished quiz")

    def start_quiz(self) -> None:
        timer_seconds = (
            self.timer_minutes_spin.value() * 60
            if self.timer_check.isChecked()
            else None
        )
        try:
            result = self.quiz_service.start(
                mode=self.mode_combo.currentData(),
                question_count=self.count_spin.value(),
                source_id=self.source_combo.currentData(),
                question_filter=self.filter_combo.currentData(),
                shuffle_questions=self.shuffle_questions_check.isChecked(),
                shuffle_options=self.shuffle_options_check.isChecked(),
                time_limit_seconds=timer_seconds,
            )
        except (InsufficientQuestionsError, sqlite3.Error, ValueError) as error:
            QMessageBox.warning(
                self,
                "Quiz could not start",
                str(error),
            )
            self.refresh_availability()
            return
        self.attempt_started.emit(result.attempt.id)

    def resume_quiz(self) -> None:
        try:
            unfinished = AttemptRepository(self.database).get_in_progress()
            if unfinished is None:
                QMessageBox.information(
                    self,
                    "No unfinished quiz",
                    "There is no saved quiz to resume.",
                )
                self.refresh_availability()
                return
            self.attempt_started.emit(unfinished.attempt.id)
        except sqlite3.Error as error:
            QMessageBox.critical(
                self,
                "Quiz could not be resumed",
                f"Saved quiz progress could not be loaded.\n\n{error}",
            )

    def _update_timer_enabled(self, *_args) -> None:
        is_exam = self.mode_combo.currentData() == AttemptMode.EXAM.value
        self.timer_check.setEnabled(is_exam)
        self.timer_minutes_spin.setEnabled(
            is_exam and self.timer_check.isChecked()
        )

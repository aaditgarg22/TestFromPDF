"""Submitted-attempt results with answer snapshots and retry-missed action."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.models import AttemptResult


class QuizResultsPage(QWidget):
    """Show exact-match scoring and the user's saved response snapshots."""

    retry_missed_requested = Signal(str, object)
    history_requested = Signal()
    setup_requested = Signal()

    def __init__(self, result: AttemptResult, parent=None) -> None:
        super().__init__(parent)
        self.result = result
        self.setObjectName("quizResultsPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(12)

        title = QLabel("Quiz results")
        title.setObjectName("dashboardTitle")
        layout.addWidget(title)
        total = self.result.attempt.question_count
        percent = (
            self.result.attempt.correct_count * 100 / total if total else 0
        )
        self.score_label = QLabel(
            f"{self.result.attempt.correct_count} correct out of {total} "
            f"({percent:.1f}%)"
        )
        self.score_label.setObjectName("dashboardDescription")
        layout.addWidget(self.score_label)
        self.counts_label = QLabel(
            f"Incorrect: {self.result.attempt.incorrect_count}   "
            f"Unanswered: {self.result.attempt.unanswered_count}"
        )
        layout.addWidget(self.counts_label)

        splitter = QSplitter()
        self.response_list = QListWidget()
        self.response_list.setObjectName("parsedQuestionList")
        self.response_list.currentRowChanged.connect(self._show_response)
        splitter.addWidget(self.response_list)

        detail_panel = QWidget()
        detail_layout = QVBoxLayout(detail_panel)
        self.question_label = QLabel()
        self.question_label.setObjectName("emptyStateHeading")
        self.question_label.setWordWrap(True)
        self.question_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self.question_label)
        self.answer_detail = QLabel()
        self.answer_detail.setObjectName("reviewWarnings")
        self.answer_detail.setWordWrap(True)
        self.answer_detail.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self.answer_detail)
        self.explanation_label = QLabel()
        self.explanation_label.setWordWrap(True)
        self.explanation_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        detail_layout.addWidget(self.explanation_label)
        detail_layout.addStretch(1)
        splitter.addWidget(detail_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        actions = QHBoxLayout()
        self.retry_button = QPushButton("Retry missed questions")
        self.retry_button.clicked.connect(self._retry_missed)
        actions.addWidget(self.retry_button)
        actions.addStretch(1)
        history_button = QPushButton("Quiz history")
        history_button.clicked.connect(self.history_requested)
        actions.addWidget(history_button)
        setup_button = QPushButton("Start another quiz")
        setup_button.clicked.connect(self.setup_requested)
        actions.addWidget(setup_button)
        layout.addLayout(actions)

        self._missed_ids = tuple(
            response.question_id
            for response in result.responses
            if response.is_correct is False and response.question_id
        )
        self.retry_button.setEnabled(bool(self._missed_ids))
        for index, response in enumerate(result.responses):
            state = "Correct" if response.is_correct else (
                "Unanswered"
                if not any(option.is_selected for option in response.options)
                else "Incorrect"
            )
            marker = " — Marked for review" if response.is_marked else ""
            self.response_list.addItem(f"Question {index + 1} — {state}{marker}")
        if result.responses:
            self.response_list.setCurrentRow(0)

    def _show_response(self, row: int) -> None:
        if not 0 <= row < len(self.result.responses):
            return
        response = self.result.responses[row]
        self.question_label.setText(response.question_text)
        lines = []
        for option in response.options:
            state = []
            if option.is_selected:
                state.append("your choice")
            if option.is_correct:
                state.append("correct")
            suffix = f" ({', '.join(state)})" if state else ""
            lines.append(f"{option.label}. {option.option_text}{suffix}")
        self.answer_detail.setText("\n".join(lines))
        self.explanation_label.setText(
            f"Explanation: {response.explanation}"
            if response.explanation
            else ""
        )

    def _retry_missed(self) -> None:
        if not self._missed_ids:
            QMessageBox.information(
                self,
                "No missed questions",
                "This attempt has no missed questions that can be retried.",
            )
            return
        self.retry_missed_requested.emit(
            self.result.attempt.source_id or "",
            self._missed_ids,
        )

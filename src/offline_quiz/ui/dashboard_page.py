"""Dashboard view for the local study summary."""

from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.models import DashboardSummary


class DashboardPage(QWidget):
    """Study totals with a clear empty state for a new local library."""

    def __init__(self, summary: DashboardSummary | None = None) -> None:
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 36)
        layout.setSpacing(0)

        title = QLabel("Dashboard")
        title.setObjectName("dashboardTitle")
        layout.addWidget(title)

        description = QLabel("A snapshot of your question library and quiz progress.")
        description.setObjectName("dashboardDescription")
        description.setWordWrap(True)
        layout.addSpacing(8)
        layout.addWidget(description)
        layout.addSpacing(28)

        summary_strip = QWidget()
        summary_strip.setObjectName("summaryStrip")
        metrics_layout = QHBoxLayout(summary_strip)
        metrics_layout.setContentsMargins(12, 12, 12, 12)
        metrics_layout.setSpacing(0)

        self._metric_values: dict[str, QLabel] = {}
        metrics = (
            ("questions", "0", "Total questions"),
            ("sources", "0", "PDF sources"),
            ("attempts", "0", "Quiz attempts"),
            ("accuracy", "--", "Overall accuracy"),
        )

        for index, (key, initial_value, label_text) in enumerate(metrics):
            if index:
                separator = QFrame()
                separator.setObjectName("metricSeparator")
                separator.setFrameShape(QFrame.Shape.VLine)
                separator.setFixedWidth(1)
                metrics_layout.addWidget(separator)

            cell = QWidget()
            cell.setObjectName("metricCell")
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(14, 14, 14, 14)
            cell_layout.setSpacing(6)

            value = QLabel(initial_value)
            value.setObjectName(f"{key}MetricValue")
            value.setAccessibleName(label_text)
            self._metric_values[key] = value
            cell_layout.addWidget(value)

            label = QLabel(label_text)
            label.setObjectName("metricLabel")
            label.setWordWrap(True)
            cell_layout.addWidget(label)

            metrics_layout.addWidget(cell, 1)

        layout.addWidget(summary_strip)
        layout.addSpacing(36)

        self._empty_heading = QLabel("Your study dashboard is ready.")
        self._empty_heading.setObjectName("emptyStateHeading")
        layout.addWidget(self._empty_heading)

        self._empty_description = QLabel(
            "Question totals and quiz progress will appear here as you build "
            "your library and complete quizzes."
        )
        self._empty_description.setObjectName("emptyStateDescription")
        self._empty_description.setWordWrap(True)
        self._empty_description.setMaximumWidth(640)
        layout.addSpacing(8)
        layout.addWidget(self._empty_description)
        layout.addStretch(1)

        self.set_summary(summary if summary is not None else DashboardSummary())

    def set_summary(self, summary: DashboardSummary) -> None:
        """Display a summary provided by the local data layer."""
        self._metric_values["questions"].setText(str(summary.total_questions))
        self._metric_values["sources"].setText(str(summary.source_count))
        self._metric_values["attempts"].setText(str(summary.quiz_attempts))
        accuracy = (
            "--"
            if summary.accuracy_percent is None
            else f"{summary.accuracy_percent:.0f}%"
        )
        self._metric_values["accuracy"].setText(accuracy)

        has_study_data = any(
            (
                summary.total_questions,
                summary.source_count,
                summary.quiz_attempts,
            )
        )
        self._empty_heading.setVisible(not has_study_data)
        self._empty_description.setVisible(not has_study_data)

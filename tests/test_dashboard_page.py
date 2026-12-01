import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from offline_quiz.data.models import DashboardSummary
from offline_quiz.ui.dashboard_page import DashboardPage


class DashboardPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_new_dashboard_shows_zero_counts_and_unavailable_accuracy(self) -> None:
        page = DashboardPage()

        self.assertEqual(
            page.findChild(QLabel, "questionsMetricValue").text(), "0"
        )
        self.assertEqual(page.findChild(QLabel, "sourcesMetricValue").text(), "0")
        self.assertEqual(page.findChild(QLabel, "attemptsMetricValue").text(), "0")
        self.assertEqual(page.findChild(QLabel, "accuracyMetricValue").text(), "--")
        self.assertFalse(page.findChild(QLabel, "emptyStateHeading").isHidden())

    def test_summary_updates_metrics_and_hides_empty_state(self) -> None:
        page = DashboardPage()
        page.set_summary(
            DashboardSummary(
                total_questions=24,
                source_count=2,
                quiz_attempts=5,
                accuracy_percent=80,
            )
        )

        self.assertEqual(
            page.findChild(QLabel, "questionsMetricValue").text(), "24"
        )
        self.assertEqual(page.findChild(QLabel, "sourcesMetricValue").text(), "2")
        self.assertEqual(page.findChild(QLabel, "attemptsMetricValue").text(), "5")
        self.assertEqual(page.findChild(QLabel, "accuracyMetricValue").text(), "80%")
        self.assertTrue(page.findChild(QLabel, "emptyStateHeading").isHidden())


if __name__ == "__main__":
    unittest.main()

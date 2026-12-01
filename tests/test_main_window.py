import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from offline_quiz.data.database import Database
from offline_quiz.services.pdf_library import PdfLibraryService
from offline_quiz.ui.main_window import MainWindow
from offline_quiz.ui.theme import APPLICATION_STYLESHEET, PALETTE, configure_application


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        configure_application(cls.app)

    def create_window(self) -> MainWindow:
        temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temp_directory.cleanup)
        database = Database(Path(temp_directory.name) / "study.sqlite3")
        window = MainWindow(
            pdf_library_service=PdfLibraryService(database)
        )
        self.addCleanup(window.close)
        return window

    def test_window_opens_on_dashboard(self) -> None:
        window = self.create_window()

        self.assertEqual(window.windowTitle(), "Offline PDF Quiz")
        heading = window.dashboard_page.findChild(QLabel, "dashboardTitle")
        self.assertIsNotNone(heading)
        self.assertEqual(heading.text(), "Dashboard")
        self.assertIs(window.page_stack.currentWidget(), window.dashboard_page)

    def test_window_has_a_usable_minimum_size(self) -> None:
        window = self.create_window()

        self.assertGreaterEqual(window.minimumWidth(), 860)
        self.assertGreaterEqual(window.minimumHeight(), 580)

    def test_only_implemented_navigation_items_are_enabled(self) -> None:
        window = self.create_window()

        dashboard = window.findChild(QPushButton, "navigationItem")
        self.assertIsNotNone(dashboard)
        self.assertTrue(window.navigation_buttons["Dashboard"].isEnabled())
        self.assertTrue(window.navigation_buttons["Dashboard"].isChecked())
        self.assertTrue(window.navigation_buttons["PDF Library"].isEnabled())
        self.assertTrue(
            all(
                not button.isEnabled()
                for label, button in window.navigation_buttons.items()
                if label not in {"Dashboard", "PDF Library"}
            )
        )
        self.assertIsNotNone(window.pdf_library_page)

    def test_pdf_library_navigation_opens_the_import_page(self) -> None:
        window = self.create_window()

        window.navigation_buttons["PDF Library"].click()

        self.assertIs(
            window.page_stack.currentWidget(),
            window.pdf_library_page,
        )

    def test_application_uses_the_shared_four_color_palette(self) -> None:
        self.assertEqual(len(PALETTE), 4)
        self.assertEqual(PALETTE["canvas"], "#ECDFD2")
        self.assertEqual(self.app.styleSheet(), APPLICATION_STYLESHEET)


if __name__ == "__main__":
    unittest.main()

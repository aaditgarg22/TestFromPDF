"""Application entry point."""

import sqlite3
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from offline_quiz.data.database import Database, DatabaseVersionError
from offline_quiz.data.repositories import DashboardRepository
from offline_quiz.services.pdf_library import PdfLibraryService
from offline_quiz.ui.main_window import MainWindow
from offline_quiz.ui.theme import configure_application


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Offline PDF Quiz")
    configure_application(app)

    try:
        database = Database()
        summary = DashboardRepository(database).get_summary()
        pdf_library_service = PdfLibraryService(database)
    except (OSError, sqlite3.Error, DatabaseVersionError) as error:
        QMessageBox.critical(
            None,
            "Unable to open the local database",
            f"Your study data could not be loaded.\n\n{error}",
        )
        return 1

    window = MainWindow(summary, pdf_library_service)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

"""Local data location, backup creation, and validated restore controls."""

import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.database import Database
from offline_quiz.services.backup_service import BackupService


class SettingsPage(QWidget):
    """Keep local data visible and make backups safe to create and restore."""

    data_restored = Signal()
    status_message = Signal(str)

    def __init__(
        self,
        database: Database,
        pdf_directory: str | Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.backup_service = BackupService(database, pdf_directory)
        self.setObjectName("settingsPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 28, 40, 32)
        layout.setSpacing(14)
        title = QLabel("Settings")
        title.setObjectName("dashboardTitle")
        layout.addWidget(title)
        description = QLabel(
            "The application works offline. Your question bank, quiz history, and PDFs are stored locally."
        )
        description.setObjectName("dashboardDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        locations = QFormLayout()
        self.database_path_label = QLabel(str(database.path))
        self.database_path_label.setWordWrap(True)
        locations.addRow("Study database", self.database_path_label)
        self.pdf_path_label = QLabel(str(self.backup_service.pdf_directory))
        self.pdf_path_label.setWordWrap(True)
        locations.addRow("Imported PDFs", self.pdf_path_label)
        layout.addLayout(locations)

        backup_button = QPushButton("Create backup")
        backup_button.clicked.connect(self.create_backup)
        layout.addWidget(backup_button)
        restore_button = QPushButton("Restore from backup")
        restore_button.clicked.connect(self.restore_backup)
        layout.addWidget(restore_button)
        layout.addStretch(1)

    def create_backup(self) -> None:
        suggested_name = (
            f"OfflinePDFQuiz-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
        )
        destination, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Create local backup",
            str(Path.home() / suggested_name),
            "Offline PDF Quiz backup (*.zip)",
        )
        if not destination:
            return
        try:
            path = self.backup_service.create_backup(destination)
        except (OSError, sqlite3.Error, ValueError) as error:
            QMessageBox.critical(
                self,
                "Backup could not be created",
                f"No backup was created.\n\n{error}",
            )
            return
        message = f"Backup created at:\n{path}"
        self.status_message.emit("Backup created successfully.")
        QMessageBox.information(self, "Backup created", message)

    def restore_backup(self) -> None:
        backup_path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Choose a backup to restore",
            str(Path.home()),
            "Offline PDF Quiz backup (*.zip)",
        )
        if not backup_path:
            return
        try:
            manifest = self.backup_service.validate_backup(backup_path)
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "Backup validation failed",
                f"This backup was not restored because it failed validation.\n\n{error}",
            )
            return
        answer = QMessageBox.question(
            self,
            "Replace local study data?",
            (
                "This validated backup will replace the current question bank, "
                "quiz history, bookmarks, and imported PDF library. This cannot "
                "be undone from the app. Create a backup of your current data first "
                "if you may need it.\n\n"
                f"PDF files in backup: {len(manifest['pdfs'])}"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer is not QMessageBox.StandardButton.Yes:
            return
        try:
            self.backup_service.restore_backup(backup_path)
        except (OSError, RuntimeError, sqlite3.Error, ValueError) as error:
            QMessageBox.critical(
                self,
                "Backup could not be restored",
                f"Your current data was preserved where possible.\n\n{error}",
            )
            return
        self.data_restored.emit()
        self.status_message.emit("Backup restored successfully.")
        QMessageBox.information(
            self,
            "Backup restored",
            "The selected backup has replaced the local study data.",
        )

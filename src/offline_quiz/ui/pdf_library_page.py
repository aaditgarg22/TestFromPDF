"""PDF source selection, local import, and extracted-text status."""

import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from offline_quiz.data.models import PdfExtractionStatus
from offline_quiz.services.pdf_library import (
    PdfImportResult,
    PdfLibraryService,
    SourceStorageError,
)


class PdfLibraryPage(QWidget):
    """Import PDF files, keep local copies, and show text-extraction results."""

    status_message = Signal(str)
    library_changed = Signal()
    review_requested = Signal(str)

    def __init__(self, service: PdfLibraryService) -> None:
        super().__init__()
        self.service = service

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 36)
        layout.setSpacing(0)

        heading = QLabel("PDF Library")
        heading.setObjectName("dashboardTitle")
        layout.addWidget(heading)

        description = QLabel(
            "Import PDFs with selectable text. Their copies and extracted page "
            "text stay on this device. Scanned or image-only PDFs are not supported."
        )
        description.setObjectName("dashboardDescription")
        description.setWordWrap(True)
        description.setMaximumWidth(760)
        layout.addSpacing(8)
        layout.addWidget(description)
        layout.addSpacing(22)

        actions = QHBoxLayout()
        actions.setSpacing(10)

        self.import_button = QPushButton("Import PDFs")
        self.import_button.setAccessibleName("Import one or more PDF files")
        self.import_button.clicked.connect(self._choose_pdfs)
        actions.addWidget(self.import_button)

        actions.addStretch(1)

        self.open_button = QPushButton("Open PDF")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.open_selected_pdf)
        actions.addWidget(self.open_button)

        self.review_button = QPushButton("Review Questions")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self._review_selected)
        actions.addWidget(self.review_button)

        self.remove_button = QPushButton("Remove from Library")
        self.remove_button.setEnabled(False)
        self.remove_button.clicked.connect(self._confirm_remove_selected)
        actions.addWidget(self.remove_button)
        layout.addLayout(actions)
        layout.addSpacing(16)

        self.empty_state = QLabel("No PDFs imported yet.")
        self.empty_state.setObjectName("emptyStateHeading")
        layout.addWidget(self.empty_state)
        layout.addSpacing(10)

        self.sources_table = QTableWidget(0, 5)
        self.sources_table.setObjectName("pdfSourcesTable")
        self.sources_table.setHorizontalHeaderLabels(
            ["PDF", "Text extraction", "Pages", "Text pages", "Questions"]
        )
        self.sources_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.sources_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.sources_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.sources_table.setAlternatingRowColors(True)
        self.sources_table.verticalHeader().setVisible(False)
        header = self.sources_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.sources_table.itemSelectionChanged.connect(
            self._update_selection_actions
        )
        layout.addWidget(self.sources_table, 1)

        note = QLabel(
            "Removing a PDF keeps its questions in your bank and unlinks them "
            "from that source."
        )
        note.setObjectName("privacyNote")
        note.setWordWrap(True)
        layout.addSpacing(12)
        layout.addWidget(note)

        self.refresh_sources()

    def refresh_sources(self) -> None:
        selected_source_id = self.selected_source_id()
        sources = self.service.list_sources()
        self.sources_table.setRowCount(len(sources))

        selected_row = -1
        for row_index, (source, question_count) in enumerate(sources):
            name_item = QTableWidgetItem(source.file_name)
            name_item.setData(Qt.ItemDataRole.UserRole, source.id)
            self.sources_table.setItem(row_index, 0, name_item)

            status_item = QTableWidgetItem(
                self._status_label(source.extraction_status)
            )
            status_item.setToolTip(source.extraction_message)
            self.sources_table.setItem(row_index, 1, status_item)

            values = (
                source.page_count,
                source.text_page_count,
                question_count,
            )
            for offset, value in enumerate(values, start=2):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.sources_table.setItem(row_index, offset, item)

            if source.id == selected_source_id:
                selected_row = row_index

        if selected_row >= 0:
            self.sources_table.selectRow(selected_row)
        self.empty_state.setVisible(not sources)
        self.sources_table.setVisible(bool(sources))
        self._update_selection_actions()

    def import_paths(self, paths: list[str | Path]) -> list[PdfImportResult]:
        try:
            results = self.service.import_pdfs(paths)
        except (OSError, sqlite3.Error):
            self.refresh_sources()
            raise
        self.refresh_sources()
        if results:
            self.status_message.emit(self._import_status_message(results))
            if any(
                result.source_id is not None and not result.duplicate
                for result in results
            ):
                self.library_changed.emit()
        return results

    def selected_source_id(self) -> str | None:
        if not self.sources_table.selectionModel().hasSelection():
            return None
        row = self.sources_table.currentRow()
        if row < 0:
            return None
        item = self.sources_table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def open_selected_pdf(self) -> bool:
        source_id = self.selected_source_id()
        if source_id is None:
            return False
        source = self.service.repository.get(source_id)
        if source is None or not Path(source.stored_path).is_file():
            QMessageBox.warning(
                self,
                "PDF unavailable",
                "The saved PDF file could not be found in your local library.",
            )
            return False
        opened = QDesktopServices.openUrl(
            QUrl.fromLocalFile(source.stored_path)
        )
        if not opened:
            QMessageBox.warning(
                self,
                "Could not open PDF",
                "Windows could not open this PDF. Check that a PDF reader is installed.",
            )
        return opened

    def remove_source(self, source_id: str):
        source = self.service.remove_source(source_id)
        self.refresh_sources()
        if source is not None:
            self.status_message.emit(
                f"Removed {source.file_name}. Its questions were kept."
            )
            self.library_changed.emit()
        return source

    def _choose_pdfs(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Choose PDFs to import",
            "",
            "PDF files (*.pdf);;All files (*.*)",
        )
        if not paths:
            return
        try:
            results = self.import_paths(paths)
        except (OSError, sqlite3.Error) as error:
            QMessageBox.critical(
                self,
                "PDF import failed",
                f"The selected PDFs could not be added to your local library.\n\n{error}",
            )
            return
        self._show_import_results(results)

    def _confirm_remove_selected(self) -> None:
        source_id = self.selected_source_id()
        if source_id is None:
            return
        source = self.service.repository.get(source_id)
        if source is None:
            self.refresh_sources()
            return

        confirmation = QMessageBox(self)
        confirmation.setWindowTitle("Remove PDF from Library?")
        confirmation.setText(
            f"Remove “{source.file_name}” and its saved PDF and extracted text? "
            "Any questions from it will be kept and unlinked from the source."
        )
        remove_button = confirmation.addButton(
            "Remove PDF", QMessageBox.ButtonRole.DestructiveRole
        )
        cancel_button = confirmation.addButton(
            "Cancel", QMessageBox.ButtonRole.RejectRole
        )
        confirmation.setDefaultButton(cancel_button)
        confirmation.exec()
        if confirmation.clickedButton() is not remove_button:
            return
        try:
            self.remove_source(source_id)
        except (OSError, sqlite3.Error, SourceStorageError) as error:
            QMessageBox.critical(
                self,
                "Could not remove PDF",
                f"The PDF could not be fully removed from your library.\n\n{error}",
            )

    def _update_selection_actions(self) -> None:
        source_id = self.selected_source_id()
        selected = source_id is not None
        self.open_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
        source = self.service.repository.get(source_id) if source_id else None
        can_review = (
            source is not None
            and source.extraction_status is PdfExtractionStatus.EXTRACTED
        )
        self.review_button.setEnabled(can_review)
        self.review_button.setToolTip(
            "Parse and review questions from this PDF."
            if can_review
            else "Select a PDF with successfully extracted text first."
        )

    def _review_selected(self) -> None:
        source_id = self.selected_source_id()
        if source_id is not None:
            self.review_requested.emit(source_id)

    def _show_import_results(self, results: list[PdfImportResult]) -> None:
        if not results:
            return
        successful = sum(
            result.status is PdfExtractionStatus.EXTRACTED for result in results
        )
        duplicates = sum(result.duplicate for result in results)
        warnings = [
            f"- {result.file_name}: {result.message}"
            for result in results
            if result.status is not PdfExtractionStatus.EXTRACTED
            or result.duplicate
        ]
        message = (
            f"Text extracted from {successful} PDF(s). "
            f"Already-imported duplicates skipped: {duplicates}."
        )
        if warnings:
            message += "\n\nReview these results:\n" + "\n".join(warnings)
            QMessageBox.warning(self, "PDF import results", message)
        else:
            QMessageBox.information(self, "PDF import complete", message)

    @staticmethod
    def _import_status_message(results: list[PdfImportResult]) -> str:
        successful = sum(
            result.status is PdfExtractionStatus.EXTRACTED for result in results
        )
        return f"PDF import finished. Text extracted from {successful} file(s)."

    @staticmethod
    def _status_label(status: PdfExtractionStatus) -> str:
        labels = {
            PdfExtractionStatus.PENDING: "Pending",
            PdfExtractionStatus.EXTRACTED: "Text extracted",
            PdfExtractionStatus.NO_TEXT: "No selectable text",
            PdfExtractionStatus.PASSWORD_PROTECTED: "Password protected",
            PdfExtractionStatus.FAILED: "Extraction failed",
        }
        return labels[status]

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtWidgets import QApplication, QLabel

from offline_quiz.data.database import Database, MIGRATIONS
from offline_quiz.data.models import PdfExtractionStatus
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.pdf_library import (
    PdfLibraryService,
    SourceStorageError,
)
from offline_quiz.services.pdf_text_extractor import (
    InvalidPdfError,
    PasswordProtectedPdfError,
    extract_pdf_text,
)
from offline_quiz.ui.pdf_library_page import PdfLibraryPage
from offline_quiz.ui.main_window import MainWindow


class PdfLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.root = Path(self.temp_directory.name)
        self.database = Database(self.root / "app-data" / "study.sqlite3")
        self.library = PdfLibraryService(
            self.database,
            self.root / "app-data" / "pdfs",
        )

    def create_pdf(self, name: str, pages: tuple[str, ...]) -> Path:
        path = self.root / name
        document = pymupdf.open()
        for page_text in pages:
            page = document.new_page()
            if page_text:
                page.insert_text((72, 72), page_text)
        document.save(path)
        document.close()
        return path

    def test_extracts_selectable_text_with_original_page_numbers(self) -> None:
        pdf_path = self.create_pdf(
            "questions.pdf",
            ("First page question", "", "Third page question"),
        )

        extraction = extract_pdf_text(pdf_path)

        self.assertEqual(extraction.status, PdfExtractionStatus.EXTRACTED)
        self.assertEqual(extraction.page_count, 3)
        self.assertEqual(extraction.text_page_count, 2)
        self.assertEqual(
            [page.page_number for page in extraction.pages],
            [1, 2, 3],
        )
        self.assertIn("First page question", extraction.pages[0].text)
        self.assertEqual(extraction.pages[1].text, "")
        self.assertIn("Third page question", extraction.pages[2].text)

    def test_reports_image_only_pdf_without_attempting_ocr(self) -> None:
        pdf_path = self.create_pdf("image-only.pdf", ("",))

        extraction = extract_pdf_text(pdf_path)

        self.assertEqual(extraction.status, PdfExtractionStatus.NO_TEXT)
        self.assertEqual(extraction.page_count, 1)
        self.assertEqual(extraction.text_page_count, 0)
        self.assertIn("Scanned or image-only", extraction.message)

    def test_rejects_invalid_pdf_content(self) -> None:
        invalid_path = self.root / "not-really-a-pdf.pdf"
        invalid_path.write_text("not a PDF", encoding="utf-8")

        with self.assertRaises(InvalidPdfError):
            extract_pdf_text(invalid_path)

    def test_reports_password_protected_pdf(self) -> None:
        pdf_path = self.root / "locked.pdf"
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "Protected question")
        document.save(
            pdf_path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-password",
            user_pw="user-password",
        )
        document.close()

        with self.assertRaises(PasswordProtectedPdfError):
            extract_pdf_text(pdf_path)

    def test_import_copies_pdf_and_persists_each_page_text(self) -> None:
        pdf_path = self.create_pdf("source.pdf", ("Question text on page one", "Page two"))

        result = self.library.import_pdf(pdf_path)

        self.assertEqual(result.status, PdfExtractionStatus.EXTRACTED)
        source, question_count = self.library.list_sources()[0]
        self.assertEqual(source.file_name, "source.pdf")
        self.assertEqual(source.page_count, 2)
        self.assertEqual(source.text_page_count, 2)
        self.assertEqual(question_count, 0)
        self.assertTrue(Path(source.stored_path).is_file())
        self.assertEqual(
            Path(source.stored_path).read_bytes(),
            pdf_path.read_bytes(),
        )
        extracted_pages = self.library.get_extracted_pages(source.id)
        self.assertEqual(len(extracted_pages), 2)
        self.assertIn("Question text on page one", extracted_pages[0].text)
        self.assertIn("Page two", extracted_pages[1].text)

    def test_duplicate_pdf_is_not_imported_twice(self) -> None:
        first_pdf = self.create_pdf("first.pdf", ("Identical PDF contents",))
        second_pdf = self.root / "renamed-copy.pdf"
        second_pdf.write_bytes(first_pdf.read_bytes())

        first_result = self.library.import_pdf(first_pdf)
        duplicate_result = self.library.import_pdf(second_pdf)

        self.assertIsNotNone(first_result.source_id)
        self.assertTrue(duplicate_result.duplicate)
        self.assertEqual(duplicate_result.source_id, first_result.source_id)
        self.assertEqual(len(self.library.list_sources()), 1)

    def test_invalid_and_non_pdf_files_are_not_added(self) -> None:
        invalid_pdf = self.root / "invalid.pdf"
        invalid_pdf.write_text("not a PDF", encoding="utf-8")
        text_file = self.root / "questions.txt"
        text_file.write_text("not a PDF", encoding="utf-8")

        results = self.library.import_pdfs([invalid_pdf, text_file])

        self.assertTrue(all(result.source_id is None for result in results))
        self.assertIn("valid .pdf", results[0].message)
        self.assertIn(".pdf extension", results[1].message)
        self.assertEqual(self.library.list_sources(), [])

    def test_textless_and_password_protected_sources_show_clear_status(self) -> None:
        no_text_pdf = self.create_pdf("no-text.pdf", ("",))
        locked_pdf = self.root / "locked.pdf"
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "Protected question")
        document.save(
            locked_pdf,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-password",
            user_pw="user-password",
        )
        document.close()

        no_text_result = self.library.import_pdf(no_text_pdf)
        locked_result = self.library.import_pdf(locked_pdf)
        sources = {
            source.file_name: source
            for source, _ in self.library.list_sources()
        }

        self.assertEqual(no_text_result.status, PdfExtractionStatus.NO_TEXT)
        self.assertEqual(
            sources["no-text.pdf"].extraction_status,
            PdfExtractionStatus.NO_TEXT,
        )
        self.assertEqual(
            locked_result.status,
            PdfExtractionStatus.PASSWORD_PROTECTED,
        )
        self.assertEqual(
            sources["locked.pdf"].extraction_status,
            PdfExtractionStatus.PASSWORD_PROTECTED,
        )
        self.assertIn("password-protected", locked_result.message)

    def test_removing_pdf_keeps_questions_and_removes_extracted_text(self) -> None:
        pdf_path = self.create_pdf("retain-questions.pdf", ("Keep this question",))
        result = self.library.import_pdf(pdf_path)
        source = self.library.repository.get(result.source_id)
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO questions (id, source_id, question_text, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "question-to-keep",
                    source.id,
                    "Keep this question",
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z",
                ),
            )

        removed = self.library.remove_source(source.id)

        self.assertEqual(removed.id, source.id)
        self.assertFalse(Path(source.stored_path).exists())
        self.assertEqual(self.library.get_extracted_pages(source.id), ())
        with self.database.connection() as connection:
            question = connection.execute(
                "SELECT source_id, question_text FROM questions WHERE id = ?",
                ("question-to-keep",),
            ).fetchone()
        self.assertIsNone(question["source_id"])
        self.assertEqual(question["question_text"], "Keep this question")

    def test_remove_refuses_to_delete_file_outside_library(self) -> None:
        pdf_path = self.create_pdf("safe.pdf", ("Keep file",))
        result = self.library.import_pdf(pdf_path)
        external_path = self.root / "do-not-delete.pdf"
        external_path.write_bytes(b"keep")
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE sources SET stored_path = ? WHERE id = ?",
                (str(external_path), result.source_id),
            )

        with self.assertRaises(SourceStorageError):
            self.library.remove_source(result.source_id)

        self.assertTrue(external_path.exists())
        self.assertIsNotNone(self.library.repository.get(result.source_id))

    def test_pdf_library_page_lists_and_imports_selected_files(self) -> None:
        pdf_path = self.create_pdf("visible-source.pdf", ("Visible PDF text",))
        page = PdfLibraryPage(self.library)
        self.addCleanup(page.close)

        results = page.import_paths([pdf_path])

        self.assertEqual(len(results), 1)
        self.assertEqual(page.sources_table.rowCount(), 1)
        self.assertEqual(page.sources_table.item(0, 0).text(), "visible-source.pdf")
        self.assertEqual(page.sources_table.item(0, 1).text(), "Text extracted")
        self.assertEqual(page.sources_table.item(0, 2).text(), "1")
        self.assertEqual(page.sources_table.item(0, 3).text(), "1")
        self.assertEqual(page.sources_table.item(0, 4).text(), "0")
        self.assertFalse(page.open_button.isEnabled())
        self.assertFalse(page.remove_button.isEnabled())

        page.sources_table.selectRow(0)
        self.assertTrue(page.open_button.isEnabled())
        self.assertTrue(page.remove_button.isEnabled())

    def test_imported_sources_refresh_dashboard_totals(self) -> None:
        pdf_path = self.create_pdf("dashboard-source.pdf", ("Question text",))
        window = MainWindow(pdf_library_service=self.library)
        self.addCleanup(window.close)

        window.pdf_library_page.import_paths([pdf_path])

        self.assertEqual(
            window.dashboard_page.findChild(
                QLabel,
                "sourcesMetricValue",
            ).text(),
            "1",
        )

    def test_selected_pdf_opens_the_editable_question_review(self) -> None:
        pdf_path = self.create_pdf(
            "reviewable.pdf",
            (
                "1. Which answer is correct?\n"
                "A. First\n"
                "B. Second\n"
                "Answer: B",
            ),
        )
        window = MainWindow(pdf_library_service=self.library)
        self.addCleanup(window.close)
        window.navigation_buttons["PDF Library"].click()
        window.pdf_library_page.import_paths([pdf_path])

        window.pdf_library_page.sources_table.selectRow(0)
        self.assertTrue(window.pdf_library_page.review_button.isEnabled())
        window.pdf_library_page.review_button.click()

        self.assertIs(
            window.page_stack.currentWidget(),
            window.import_review_page,
        )
        self.assertEqual(len(window.import_review_page._drafts), 1)

    def test_v1_database_is_migrated_without_losing_source_records(self) -> None:
        legacy_path = self.root / "legacy.sqlite3"
        with closing(sqlite3.connect(legacy_path)) as connection:
            connection.executescript(
                f"""
                BEGIN IMMEDIATE;
                {MIGRATIONS[1]}
                INSERT INTO sources
                    (id, file_name, stored_path, imported_at)
                VALUES
                    ('old-source', 'old.pdf', 'pdfs/old.pdf', '2026-01-01T00:00:00+00:00');
                INSERT INTO questions
                    (id, source_id, question_text, created_at, updated_at)
                VALUES
                    (
                        'old-question',
                        'old-source',
                        'Legacy question',
                        '2026-01-01T00:00:00+00:00',
                        '2026-01-01T00:00:00+00:00'
                    );
                PRAGMA user_version = 1;
                COMMIT;
                """
            )

        migrated_database = Database(legacy_path)
        migrated_source = SourceRepository(migrated_database).get("old-source")

        self.assertIsNotNone(migrated_source)
        self.assertEqual(migrated_source.extraction_status, PdfExtractionStatus.PENDING)
        with migrated_database.connection() as connection:
            self.assertEqual(
                connection.execute("PRAGMA user_version").fetchone()[0],
                3,
            )
            attempt_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(attempts)")
            }
            response_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(responses)")
            }
            self.assertTrue(
                {"question_filter", "current_position", "deadline_at"}.issubset(
                    attempt_columns
                )
            )
            self.assertIn("is_marked", response_columns)
            self.assertEqual(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM sqlite_master
                    WHERE type = 'table' AND name = 'extracted_pages'
                    """
                ).fetchone()[0],
                1,
            )
            question = connection.execute(
                "SELECT question_text FROM questions WHERE id = 'old-question'"
            ).fetchone()
        self.assertEqual(question["question_text"], "Legacy question")


if __name__ == "__main__":
    unittest.main()

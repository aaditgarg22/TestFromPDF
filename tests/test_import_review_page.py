import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox, QTableWidgetItem

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    ExtractedPage,
    PdfExtractionStatus,
    PdfTextExtraction,
    Source,
)
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.ui.import_review_page import ImportReviewPage


class ImportReviewPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database = Database(Path(self.temp_directory.name) / "study.sqlite3")
        self.source = Source(
            id="review-source",
            file_name="questions.pdf",
            stored_path="pdfs/questions.pdf",
        )
        self.pages = (
            ExtractedPage(
                1,
                "\n".join(
                    (
                        "1. Which number is even?",
                        "A. Three",
                        "B. Four",
                        "C. Six",
                        "Answer: B and C",
                        "Explanation: Both divide by two.",
                    )
                ),
            ),
            ExtractedPage(
                2,
                "\n".join(
                    (
                        "2. Which is a fruit?",
                        "A. Apple",
                        "B. Chair",
                        "Answer: A",
                    )
                ),
            ),
        )
        SourceRepository(self.database).add_import(
            self.source,
            PdfTextExtraction(
                status=PdfExtractionStatus.EXTRACTED,
                pages=self.pages,
                page_count=2,
                text_page_count=2,
                message="Extracted.",
            ),
        )

    def create_page(self) -> ImportReviewPage:
        page = ImportReviewPage(self.database, self.source.id)
        self.addCleanup(page.close)
        return page

    def question_count(self) -> int:
        with self.database.connection() as connection:
            return connection.execute("SELECT COUNT(*) FROM questions").fetchone()[0]

    def test_questions_are_not_saved_until_explicitly_reviewed(self) -> None:
        page = self.create_page()

        self.assertEqual(len(page._drafts), 2)
        self.assertFalse(page.reviewed_checkbox.isChecked())
        self.assertEqual(self.question_count(), 0)

    def test_edits_and_multiple_correct_answers_save_as_reviewed_content(self) -> None:
        page = self.create_page()
        page.question_text_edit.setPlainText("Edited question text")
        page.explanation_edit.setPlainText("Edited explanation")
        page.options_table.item(0, 0).setText("A")
        page.options_table.item(0, 1).setText("Three")
        page.options_table.item(1, 0).setText("B")
        page.options_table.item(1, 1).setText("Four")
        page.options_table.item(2, 0).setText("C")
        page.options_table.item(2, 1).setText("Six")
        page.options_table.cellWidget(0, 2).setChecked(False)
        page.options_table.cellWidget(1, 2).setChecked(True)
        page.options_table.cellWidget(2, 2).setChecked(True)
        page.reviewed_checkbox.setChecked(True)

        self.assertEqual(self.question_count(), 0)
        with patch.object(QMessageBox, "information"):
            page.save_reviewed_questions()

        self.assertEqual(self.question_count(), 1)
        with self.database.connection() as connection:
            question = connection.execute(
                "SELECT question_text, explanation, page_number FROM questions"
            ).fetchone()
            answers = connection.execute(
                """
                SELECT answer_options.label
                FROM question_answers
                JOIN answer_options ON answer_options.id = question_answers.option_id
                ORDER BY answer_options.label
                """
            ).fetchall()
        self.assertEqual(question["question_text"], "Edited question text")
        self.assertEqual(question["explanation"], "Edited explanation")
        self.assertEqual(question["page_number"], 1)
        self.assertEqual([row["label"] for row in answers], ["B", "C"])
        self.assertTrue(page._drafts[0].saved)
        self.assertFalse(page.question_text_edit.isEnabled())

    def test_only_questions_marked_reviewed_are_saved(self) -> None:
        page = self.create_page()
        page.reviewed_checkbox.setChecked(True)

        with patch.object(QMessageBox, "information"):
            page.save_reviewed_questions()

        self.assertEqual(self.question_count(), 1)
        self.assertTrue(page._drafts[0].saved)
        self.assertFalse(page._drafts[1].saved)

    def test_bulk_review_marks_all_ready_questions_for_saving(self) -> None:
        page = self.create_page()

        page.review_all_button.click()

        self.assertTrue(all(draft.reviewed for draft in page._drafts))
        self.assertTrue(page.reviewed_checkbox.isChecked())
        with patch.object(QMessageBox, "information"):
            page.save_reviewed_questions()
        self.assertEqual(self.question_count(), 2)

    def test_bulk_review_leaves_parser_flagged_questions_unreviewed(self) -> None:
        page = self.create_page()
        page._drafts[1].warnings = ("The answer could not be confidently parsed.",)

        page.review_all_button.click()

        self.assertTrue(page._drafts[0].reviewed)
        self.assertFalse(page._drafts[1].reviewed)
        self.assertIn("Check warnings", page.question_list.item(1).text())

    def test_bulk_review_leaves_incomplete_questions_unreviewed(self) -> None:
        page = self.create_page()
        page.question_list.setCurrentRow(1)
        page.options_table.cellWidget(0, 2).setChecked(False)

        page.review_all_button.click()

        self.assertTrue(page._drafts[0].reviewed)
        self.assertFalse(page._drafts[1].reviewed)

    def test_invalid_reviewed_question_blocks_the_save(self) -> None:
        page = self.create_page()
        page.options_table.setRowCount(1)
        page.options_table.setItem(0, 0, QTableWidgetItem("A"))
        page.options_table.setItem(0, 1, QTableWidgetItem("Only choice"))
        correct = QCheckBox("Correct")
        correct.setChecked(True)
        page.options_table.setCellWidget(0, 2, correct)
        page.reviewed_checkbox.setChecked(True)

        with patch.object(QMessageBox, "warning") as warning:
            page.save_reviewed_questions()

        self.assertEqual(self.question_count(), 0)
        warning.assert_called_once()

    def test_editing_after_review_unchecks_the_review_confirmation(self) -> None:
        page = self.create_page()
        page.reviewed_checkbox.setChecked(True)

        page.question_text_edit.setPlainText("Changed after reviewing")

        self.assertFalse(page.reviewed_checkbox.isChecked())
        self.assertFalse(page._drafts[0].reviewed)

    def test_discard_removes_only_the_selected_unsaved_draft(self) -> None:
        page = self.create_page()

        discarded = page.discard_current_question()

        self.assertTrue(discarded)
        self.assertEqual(len(page._drafts), 1)
        self.assertEqual(page._drafts[0].parsed.number, 2)
        self.assertEqual(self.question_count(), 0)

    def test_saved_question_cannot_be_discarded_from_the_review_list(self) -> None:
        page = self.create_page()
        page.reviewed_checkbox.setChecked(True)
        with patch.object(QMessageBox, "information"):
            page.save_reviewed_questions()

        self.assertFalse(page.discard_current_question())
        self.assertEqual(len(page._drafts), 2)

    def test_adding_and_removing_a_choice_resets_review_confirmation(self) -> None:
        page = self.create_page()
        page.reviewed_checkbox.setChecked(True)

        page.add_option()

        self.assertEqual(page.options_table.rowCount(), 4)
        self.assertFalse(page.reviewed_checkbox.isChecked())
        page.options_table.selectRow(3)
        page.remove_selected_option()

        self.assertEqual(page.options_table.rowCount(), 3)
        self.assertFalse(page.reviewed_checkbox.isChecked())


if __name__ == "__main__":
    unittest.main()

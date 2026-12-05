import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from offline_quiz.data.database import Database
from offline_quiz.data.models import AnswerOption, Question
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.ui.question_bank_page import QuestionBankPage
from offline_quiz.ui.question_editor_dialog import QuestionEditorDialog


class QuestionBankPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database = Database(Path(self.temp_directory.name) / "study.sqlite3")
        self.repository = QuestionRepository(self.database)

    def make_question(self) -> Question:
        options = (
            AnswerOption("A", "First", id="option-a", sort_order=0),
            AnswerOption("B", "Second", id="option-b", sort_order=1),
        )
        return Question(
            id="question",
            question_text="A reusable search question?",
            options=options,
            correct_option_ids=("option-b",),
        )

    def test_manual_question_editor_validates_and_builds_a_new_question(self) -> None:
        dialog = QuestionEditorDialog(())
        dialog.question_edit.setPlainText("Which choice is correct?")
        for row in range(dialog.choices_table.rowCount()):
            dialog.choices_table.item(row, 1).setText(f"Choice {row + 1}")
        dialog.choices_table.cellWidget(1, 2).setChecked(True)

        dialog._accept_if_valid()

        self.assertIsNotNone(dialog.result)
        self.assertEqual(dialog.result.question_text, "Which choice is correct?")
        self.assertEqual(len(dialog.result.correct_option_ids), 1)

    def test_question_editor_preserves_question_and_option_ids_when_editing(self) -> None:
        question = self.make_question()
        dialog = QuestionEditorDialog((), question=question)
        dialog.question_edit.setPlainText("Edited question?")

        dialog._accept_if_valid()

        self.assertEqual(dialog.result.id, question.id)
        self.assertEqual(
            [option.id for option in dialog.result.options],
            [option.id for option in question.options],
        )

    def test_search_and_bookmark_actions_filter_the_bank(self) -> None:
        self.repository.save(self.make_question())
        page = QuestionBankPage(self.database)
        page.search_edit.setText("reusable")
        self.assertEqual(page.questions_table.rowCount(), 1)
        page.questions_table.selectRow(0)
        page.bookmark_button.click()

        self.assertEqual(
            len(self.repository.list_entries(bookmarked_only=True)),
            1,
        )
        bookmarks = QuestionBankPage(self.database, bookmarked_only=True)
        self.assertEqual(bookmarks.questions_table.rowCount(), 1)

    def test_search_does_not_treat_wildcards_as_unrestricted_matches(self) -> None:
        self.repository.save(self.make_question())
        page = QuestionBankPage(self.database)
        page.search_edit.setText("%")

        self.assertEqual(page.questions_table.rowCount(), 0)


if __name__ == "__main__":
    unittest.main()

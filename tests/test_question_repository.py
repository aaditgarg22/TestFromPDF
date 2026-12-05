import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from offline_quiz.data.database import Database
from offline_quiz.data.models import AnswerOption, Question, Source
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.pdf_text_extractor import PdfTextExtraction
from offline_quiz.data.models import PdfExtractionStatus


class QuestionRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_directory.cleanup)
        self.database = Database(Path(self.temp_directory.name) / "study.sqlite3")
        self.repository = QuestionRepository(self.database)
        self.source = Source(
            id="review-source",
            file_name="review.pdf",
            stored_path="pdfs/review.pdf",
        )
        SourceRepository(self.database).add_import(
            self.source,
            PdfTextExtraction(
                status=PdfExtractionStatus.EXTRACTED,
                pages=(),
                page_count=1,
                text_page_count=1,
                message="Extracted.",
            ),
        )

    def make_question(self, text: str = "Which answer is correct?") -> Question:
        option_a = AnswerOption(
            id="option-a",
            label="A",
            option_text="First answer",
            sort_order=0,
        )
        option_b = AnswerOption(
            id="option-b",
            label="B",
            option_text="Second answer",
            sort_order=1,
        )
        return Question(
            id=f"question-{text}",
            source_id=self.source.id,
            question_text=text,
            options=(option_a, option_b),
            correct_option_ids=(option_b.id,),
            page_number=2,
        )

    def test_saves_question_choices_answers_and_source_page(self) -> None:
        result = self.repository.save_reviewed([self.make_question()])

        self.assertEqual(len(result.saved_ids), 1)
        with self.database.connection() as connection:
            question = connection.execute(
                """
                SELECT source_id, question_text, page_number
                FROM questions WHERE id = ?
                """,
                (result.saved_ids[0],),
            ).fetchone()
            options = connection.execute(
                """
                SELECT answer_options.label, question_answers.option_id IS NOT NULL AS correct
                FROM answer_options
                LEFT JOIN question_answers
                    ON question_answers.option_id = answer_options.id
                WHERE answer_options.question_id = ?
                ORDER BY answer_options.sort_order
                """,
                (result.saved_ids[0],),
            ).fetchall()

        self.assertEqual(question["source_id"], self.source.id)
        self.assertEqual(question["question_text"], "Which answer is correct?")
        self.assertEqual(question["page_number"], 2)
        self.assertEqual([(row["label"], row["correct"]) for row in options], [("A", 0), ("B", 1)])

    def test_allows_multiple_correct_choices(self) -> None:
        question = self.make_question()
        question = Question(
            id=question.id,
            source_id=question.source_id,
            question_text=question.question_text,
            options=question.options,
            correct_option_ids=tuple(option.id for option in question.options),
            page_number=question.page_number,
        )

        self.repository.save_reviewed([question])

        with self.database.connection() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM question_answers WHERE question_id = ?",
                (question.id,),
            ).fetchone()[0]
        self.assertEqual(count, 2)

    def test_skips_existing_question_with_same_normalized_text_and_source(self) -> None:
        first = self.make_question("  Which   answer is correct? ")
        second = Question(
            id="question-duplicate",
            source_id=self.source.id,
            question_text="which answer is correct?",
            options=first.options,
            correct_option_ids=first.correct_option_ids,
            page_number=3,
        )

        result = self.repository.save_reviewed([first, second])

        self.assertEqual(result.saved_ids, (first.id,))
        self.assertEqual(result.duplicate_ids, (second.id,))

    def test_rejects_incomplete_questions_without_writing_any_records(self) -> None:
        complete = self.make_question()
        incomplete = Question(
            id="incomplete",
            source_id=self.source.id,
            question_text="Missing correct answer",
            options=complete.options,
            page_number=4,
        )

        with self.assertRaisesRegex(ValueError, "at least one correct answer"):
            self.repository.save_reviewed([complete, incomplete])

        with self.database.connection() as connection:
            count = connection.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        self.assertEqual(count, 0)

    def test_search_filter_and_bookmark_operations_return_question_details(self) -> None:
        question = self.make_question("Which answer is correct?")
        self.repository.save(question)
        self.repository.set_bookmark(question.id, True, "Review this later")

        entries = self.repository.list_entries(
            search_text="answer",
            source_id=self.source.id,
            bookmarked_only=True,
        )

        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0].bookmarked)
        self.assertEqual(entries[0].source_name, self.source.file_name)
        self.assertEqual(entries[0].question.correct_option_ids, ("option-b",))
        self.assertEqual(
            self.repository.list_entries(search_text="not present"),
            (),
        )

    def test_saving_existing_question_updates_it_without_changing_its_id(self) -> None:
        question = self.make_question()
        self.repository.save(question)
        updated = Question(
            id=question.id,
            source_id=question.source_id,
            question_text="Updated question?",
            options=question.options,
            correct_option_ids=question.correct_option_ids,
            explanation="New explanation",
        )

        self.repository.save(updated)

        saved = self.repository.get(question.id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.question_text, "Updated question?")
        self.assertEqual(saved.explanation, "New explanation")

    def test_delete_removes_question_and_its_bookmark(self) -> None:
        question = self.make_question()
        self.repository.save(question)
        self.repository.set_bookmark(question.id, True)

        self.assertTrue(self.repository.delete(question.id))
        self.assertIsNone(self.repository.get(question.id))
        with self.database.connection() as connection:
            bookmark_count = connection.execute(
                "SELECT COUNT(*) FROM bookmarks WHERE question_id = ?",
                (question.id,),
            ).fetchone()[0]
        self.assertEqual(bookmark_count, 0)


if __name__ == "__main__":
    unittest.main()

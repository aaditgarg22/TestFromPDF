import tempfile
import unittest
from pathlib import Path

from offline_quiz.data.attempt_repository import AttemptRepository
from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    AnswerOption,
    Attempt,
    AttemptMode,
    PdfExtractionStatus,
    PdfTextExtraction,
    Question,
    Source,
)
from offline_quiz.data.question_repository import QuestionRepository
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.backup_service import (
    BackupService,
    BackupValidationError,
)


class BackupServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = Database(self.root / "study.sqlite3")
        self.pdf_directory = self.root / "pdfs"
        self.pdf_directory.mkdir()
        self.pdf_path = self.pdf_directory / "source-id.pdf"
        self.pdf_path.write_bytes(b"%PDF-1.7\nsample")
        self.source = Source(
            id="source-id",
            file_name="source.pdf",
            stored_path=str(self.pdf_path),
        )
        SourceRepository(self.database).add_import(
            self.source,
            PdfTextExtraction(
                status=PdfExtractionStatus.EXTRACTED,
                pages=(),
                page_count=0,
                text_page_count=0,
            ),
        )
        options = (
            AnswerOption("A", "One", id="option-a", sort_order=0),
            AnswerOption("B", "Two", id="option-b", sort_order=1),
        )
        self.question = Question(
            id="question-id",
            source_id=self.source.id,
            question_text="Which one?",
            options=options,
            correct_option_ids=("option-b",),
        )
        self.question_repository = QuestionRepository(self.database)
        self.question_repository.save(self.question)
        self.question_repository.set_bookmark(self.question.id, True, "Review")

    def test_backup_validates_and_restores_database_history_and_pdf(self) -> None:
        attempts = AttemptRepository(self.database)
        attempt = Attempt(
            mode=AttemptMode.PRACTICE,
            source_id=self.source.id,
        )
        attempts.create(attempt, (self.question,))
        response = attempts.get(attempt.id).responses[0]
        attempts.save_response(response.response_id, {1}, is_correct=True)
        attempts.submit(attempt.id)

        service = BackupService(self.database, self.pdf_directory)
        backup = service.create_backup(self.root / "backup.zip")
        manifest = service.validate_backup(backup)
        self.assertEqual(len(manifest["pdfs"]), 1)

        self.question_repository.delete(self.question.id)
        self.pdf_path.unlink()
        service.restore_backup(backup)

        restored_question = self.question_repository.get(self.question.id)
        self.assertIsNotNone(restored_question)
        self.assertTrue(self.pdf_path.is_file())
        self.assertEqual(len(self.question_repository.list_entries(bookmarked_only=True)), 1)
        self.assertEqual(len(attempts.list_history()), 1)

    def test_restore_refuses_corrupt_or_unrecognized_archives(self) -> None:
        invalid_backup = self.root / "invalid.zip"
        invalid_backup.write_bytes(b"not a zip file")
        service = BackupService(self.database, self.pdf_directory)

        with self.assertRaises(BackupValidationError):
            service.validate_backup(invalid_backup)

    def test_backup_does_not_overwrite_an_existing_file(self) -> None:
        backup = self.root / "backup.zip"
        backup.write_bytes(b"existing")
        service = BackupService(self.database, self.pdf_directory)

        with self.assertRaises(FileExistsError):
            service.create_backup(backup)


if __name__ == "__main__":
    unittest.main()

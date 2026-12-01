"""Import, extract, open, and remove locally stored PDF sources."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    ExtractedPage,
    PdfExtractionStatus,
    PdfTextExtraction,
    Source,
    SourceStatus,
    new_id,
)
from offline_quiz.data.source_repository import SourceRepository
from offline_quiz.services.pdf_text_extractor import (
    InvalidPdfError,
    PasswordProtectedPdfError,
    extract_pdf_text,
)


class SourceStorageError(RuntimeError):
    """Raised when an imported PDF cannot be safely removed from local storage."""


@dataclass(frozen=True)
class PdfImportResult:
    file_name: str
    source_id: str | None
    status: PdfExtractionStatus | None
    message: str
    duplicate: bool = False


class PdfLibraryService:
    """Keep PDF files and their extracted text in the local app data directory."""

    def __init__(
        self,
        database: Database,
        source_directory: str | Path | None = None,
    ) -> None:
        self.database = database
        self.repository = SourceRepository(database)
        self.source_directory = (
            Path(source_directory)
            if source_directory is not None
            else database.path.parent / "pdfs"
        )

    def import_pdfs(self, paths: Iterable[str | Path]) -> list[PdfImportResult]:
        return [self.import_pdf(path) for path in paths]

    def import_pdf(self, path: str | Path) -> PdfImportResult:
        source_path = Path(path).expanduser()
        file_name = source_path.name or str(path)
        if source_path.suffix.casefold() != ".pdf":
            return PdfImportResult(
                file_name, None, None, "Choose a file with the .pdf extension."
            )
        if not source_path.is_file():
            return PdfImportResult(
                file_name, None, None, "The selected file could not be found."
            )

        source_id = new_id()
        stored_path = self.source_directory / f"{source_id}.pdf"
        staging_path = self.source_directory / f".{source_id}.partial"

        try:
            self.source_directory.mkdir(parents=True, exist_ok=True)
            file_hash = self._copy_and_hash(source_path, staging_path)
            existing_source = self.repository.get_by_sha256(file_hash)
            if existing_source is not None:
                return PdfImportResult(
                    file_name=file_name,
                    source_id=existing_source.id,
                    status=existing_source.extraction_status,
                    message="This PDF is already in your library.",
                    duplicate=True,
                )

            try:
                extraction = extract_pdf_text(staging_path)
            except PasswordProtectedPdfError as error:
                extraction = PdfTextExtraction(
                    status=PdfExtractionStatus.PASSWORD_PROTECTED,
                    pages=(),
                    page_count=0,
                    text_page_count=0,
                    message=str(error),
                )
            except InvalidPdfError as error:
                return PdfImportResult(file_name, None, None, str(error))

            os.replace(staging_path, stored_path)
            source = Source(
                id=source_id,
                file_name=source_path.name,
                stored_path=str(stored_path),
                sha256=file_hash,
                status=(
                    SourceStatus.NEEDS_REVIEW
                    if extraction.status is PdfExtractionStatus.EXTRACTED
                    else SourceStatus.FAILED
                ),
                extraction_status=extraction.status,
                extraction_message=extraction.message,
                page_count=extraction.page_count,
                text_page_count=extraction.text_page_count,
            )
            try:
                self.repository.add_import(source, extraction)
            except BaseException:
                stored_path.unlink(missing_ok=True)
                raise

            return PdfImportResult(
                file_name=file_name,
                source_id=source_id,
                status=extraction.status,
                message=extraction.message,
            )
        except OSError as error:
            return PdfImportResult(
                file_name=file_name,
                source_id=None,
                status=None,
                message=f"The file could not be copied into the library: {error}",
            )
        finally:
            staging_path.unlink(missing_ok=True)

    def list_sources(self) -> list[tuple[Source, int]]:
        return self.repository.list_all()

    def get_extracted_pages(self, source_id: str) -> tuple[ExtractedPage, ...]:
        return self.repository.get_extracted_pages(source_id)

    def remove_source(self, source_id: str) -> Source | None:
        source = self.repository.get(source_id)
        if source is None:
            return None

        stored_path = Path(source.stored_path).resolve()
        source_root = self.source_directory.resolve()
        try:
            stored_path.relative_to(source_root)
        except ValueError as error:
            raise SourceStorageError(
                "The stored PDF is outside the managed library folder."
            ) from error

        removed_source = self.repository.remove(source_id)
        if removed_source is None:
            return None
        try:
            stored_path.unlink(missing_ok=True)
        except OSError as error:
            raise SourceStorageError(
                "The source record was removed, but its stored PDF could not be "
                f"deleted: {error}"
            ) from error
        return removed_source

    @staticmethod
    def _copy_and_hash(source_path: Path, destination_path: Path) -> str:
        digest = hashlib.sha256()
        with source_path.open("rb") as source, destination_path.open("xb") as target:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                target.write(chunk)
        return digest.hexdigest()

"""Persistence operations for imported PDF sources and extracted page text."""

import sqlite3
from datetime import datetime

from offline_quiz.data.database import Database
from offline_quiz.data.models import (
    ExtractedPage,
    PdfExtractionStatus,
    PdfTextExtraction,
    Source,
    SourceStatus,
)


class SourceRepository:
    """Stores and retrieves local PDF source metadata and page text."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_by_sha256(self, file_hash: str) -> Source | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM sources WHERE sha256 = ?",
                (file_hash,),
            ).fetchone()
        return self._source_from_row(row) if row is not None else None

    def add_import(
        self,
        source: Source,
        extraction: PdfTextExtraction,
    ) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO sources (
                    id, file_name, stored_path, sha256, status, imported_at,
                    extraction_status, extraction_message, page_count,
                    text_page_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source.id,
                    source.file_name,
                    source.stored_path,
                    source.sha256,
                    source.status.value,
                    source.imported_at.isoformat(),
                    extraction.status.value,
                    extraction.message,
                    extraction.page_count,
                    extraction.text_page_count,
                ),
            )
            connection.executemany(
                """
                INSERT INTO extracted_pages (source_id, page_number, text_content)
                VALUES (?, ?, ?)
                """,
                (
                    (source.id, page.page_number, page.text)
                    for page in extraction.pages
                ),
            )

    def list_all(self) -> list[tuple[Source, int]]:
        with self.database.connection() as connection:
            rows = connection.execute(
                """
                SELECT sources.*,
                    (
                        SELECT COUNT(*) FROM questions
                        WHERE questions.source_id = sources.id
                    ) AS question_count
                FROM sources
                ORDER BY imported_at DESC, file_name COLLATE NOCASE
                """
            ).fetchall()
        return [
            (self._source_from_row(row), row["question_count"])
            for row in rows
        ]

    def get(self, source_id: str) -> Source | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM sources WHERE id = ?",
                (source_id,),
            ).fetchone()
        return self._source_from_row(row) if row is not None else None

    def get_extracted_pages(self, source_id: str) -> tuple[ExtractedPage, ...]:
        with self.database.connection() as connection:
            rows = connection.execute(
                """
                SELECT page_number, text_content
                FROM extracted_pages
                WHERE source_id = ?
                ORDER BY page_number
                """,
                (source_id,),
            ).fetchall()
        return tuple(
            ExtractedPage(row["page_number"], row["text_content"]) for row in rows
        )

    def remove(self, source_id: str) -> Source | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM sources WHERE id = ?",
                (source_id,),
            ).fetchone()
            if row is None:
                return None
            source = self._source_from_row(row)
            connection.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        return source

    @staticmethod
    def _source_from_row(row: sqlite3.Row) -> Source:
        return Source(
            id=row["id"],
            file_name=row["file_name"],
            stored_path=row["stored_path"],
            sha256=row["sha256"],
            status=SourceStatus(row["status"]),
            extraction_status=PdfExtractionStatus(row["extraction_status"]),
            extraction_message=row["extraction_message"],
            page_count=row["page_count"],
            text_page_count=row["text_page_count"],
            imported_at=datetime.fromisoformat(row["imported_at"]),
        )

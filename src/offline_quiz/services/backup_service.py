"""Validated, local-only backups of the database and imported PDF files."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path, PurePosixPath

from offline_quiz.data.database import Database, SCHEMA_VERSION
from offline_quiz.data.source_repository import SourceRepository


BACKUP_FORMAT_VERSION = 1
DATABASE_MEMBER = "database.sqlite3"
MANIFEST_MEMBER = "manifest.json"


class BackupValidationError(ValueError):
    """Raised when an archive is not a complete, safe application backup."""


class BackupService:
    """Create and restore validated app backups without network access."""

    def __init__(
        self,
        database: Database,
        pdf_directory: str | Path | None = None,
    ) -> None:
        self.database = database
        self.pdf_directory = (
            Path(pdf_directory)
            if pdf_directory is not None
            else database.path.parent / "pdfs"
        )
        self.source_repository = SourceRepository(database)

    def create_backup(self, destination: str | Path) -> Path:
        destination = Path(destination).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(
                f"A file already exists at {destination}; choose a different name."
            )

        with tempfile.TemporaryDirectory(
            dir=destination.parent,
            prefix=".offline-quiz-backup-",
        ) as temporary:
            temporary_path = Path(temporary)
            database_copy = temporary_path / DATABASE_MEMBER
            self._copy_database(self.database.path, database_copy)

            pdf_records = []
            sources = self.source_repository.list_all()
            for source, _count in sources:
                pdf_path = Path(source.stored_path)
                if not pdf_path.is_file():
                    raise FileNotFoundError(
                        f"The imported PDF '{source.file_name}' is missing from "
                        f"local storage: {pdf_path}"
                    )
                member = f"pdfs/{source.id}.pdf"
                pdf_records.append(
                    {
                        "source_id": source.id,
                        "member": member,
                        "sha256": self._sha256_file(pdf_path),
                    }
                )

            manifest = {
                "format_version": BACKUP_FORMAT_VERSION,
                "schema_version": SCHEMA_VERSION,
                "database_sha256": self._sha256_file(database_copy),
                "pdfs": pdf_records,
            }
            manifest_path = temporary_path / MANIFEST_MEMBER
            manifest_path.write_text(
                json.dumps(manifest, indent=2),
                encoding="utf-8",
            )

            staged_archive = temporary_path / "backup.zip"
            with zipfile.ZipFile(
                staged_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:
                archive.write(database_copy, DATABASE_MEMBER)
                archive.write(manifest_path, MANIFEST_MEMBER)
                for record, (source, _count) in zip(pdf_records, sources):
                    archive.write(source.stored_path, record["member"])

            os.rename(staged_archive, destination)
        return destination

    def validate_backup(self, backup_path: str | Path) -> dict:
        backup_path = Path(backup_path).expanduser()
        if not backup_path.is_file():
            raise FileNotFoundError(f"Backup file not found: {backup_path}")
        try:
            with zipfile.ZipFile(backup_path, "r") as archive:
                bad_member = archive.testzip()
                if bad_member:
                    raise BackupValidationError(
                        f"The backup contains a damaged file: {bad_member}"
                    )
                manifest = json.loads(archive.read(MANIFEST_MEMBER))
                if not isinstance(manifest, dict):
                    raise BackupValidationError("The backup manifest is malformed.")
                if (
                    not isinstance(manifest.get("schema_version"), int)
                    or manifest["schema_version"] > SCHEMA_VERSION
                ):
                    raise BackupValidationError(
                        "This backup database version is not supported."
                    )
                if len(archive.namelist()) != len(set(archive.namelist())):
                    raise BackupValidationError(
                        "The backup contains duplicate file entries."
                    )
                if manifest.get("format_version") != BACKUP_FORMAT_VERSION:
                    raise BackupValidationError(
                        "This backup format is not supported by this version."
                    )
                names = set(archive.namelist())
                if DATABASE_MEMBER not in names:
                    raise BackupValidationError(
                        "The backup does not contain its local database."
                    )
                self._validate_manifest_members(manifest, names)
                if self._sha256_stream(archive.open(DATABASE_MEMBER)) != manifest.get(
                    "database_sha256"
                ):
                    raise BackupValidationError(
                        "The database checksum does not match the backup manifest."
                    )
                for record in manifest["pdfs"]:
                    if self._sha256_stream(archive.open(record["member"])) != record.get(
                        "sha256"
                    ):
                        raise BackupValidationError(
                            f"The imported PDF {record['source_id']} failed its checksum."
                        )
                    with archive.open(record["member"]) as pdf_file:
                        if b"%PDF-" not in pdf_file.read(1024):
                            raise BackupValidationError(
                                f"The imported PDF {record['source_id']} is invalid."
                            )
                with tempfile.TemporaryDirectory(
                    prefix="offline-quiz-validate-"
                ) as temporary:
                    database_copy = Path(temporary) / DATABASE_MEMBER
                    self._copy_member(archive, DATABASE_MEMBER, database_copy)
                    database_source_ids = self._validate_database_file(database_copy)
                manifest_source_ids = {
                    record["source_id"] for record in manifest["pdfs"]
                }
                if database_source_ids != manifest_source_ids:
                    raise BackupValidationError(
                        "The PDF list does not match the source records in the database."
                    )
                return manifest
        except BackupValidationError:
            raise
        except (OSError, KeyError, TypeError, json.JSONDecodeError, zipfile.BadZipFile) as error:
            raise BackupValidationError(
                f"This is not a valid Offline PDF Quiz backup: {error}"
            ) from error

    def restore_backup(self, backup_path: str | Path) -> None:
        backup_path = Path(backup_path).expanduser()
        manifest = self.validate_backup(backup_path)
        self.database.path.parent.mkdir(parents=True, exist_ok=True)
        self.pdf_directory.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(
            dir=self.database.path.parent,
            prefix=".offline-quiz-restore-",
        ) as temporary:
            staging = Path(temporary)
            staged_database = staging / DATABASE_MEMBER
            staged_pdfs = staging / "pdfs"
            staged_pdfs.mkdir()

            with zipfile.ZipFile(backup_path, "r") as archive:
                self._copy_member(
                    archive,
                    DATABASE_MEMBER,
                    staged_database,
                )
                for record in manifest["pdfs"]:
                    self._copy_member(
                        archive,
                        record["member"],
                        staged_pdfs / f"{record['source_id']}.pdf",
                    )

            Database(staged_database)
            database_connection = sqlite3.connect(staged_database)
            try:
                database_connection.execute("PRAGMA foreign_keys = ON")
                database_connection.executemany(
                    "UPDATE sources SET stored_path = ? WHERE id = ?",
                    (
                        (
                            str(self.pdf_directory / f"{record['source_id']}.pdf"),
                            record["source_id"],
                        )
                        for record in manifest["pdfs"]
                    ),
                )
                database_connection.commit()
                database_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                database_connection.execute("PRAGMA journal_mode = DELETE")
            finally:
                database_connection.close()
            self._validate_database_file(staged_database)

            rollback_database = staging / "previous.sqlite3"
            self._copy_database(self.database.path, rollback_database)
            rollback_pdfs = staging / "previous-pdfs"
            rollback_pdfs.mkdir()
            replaced_pdfs: list[tuple[Path, Path | None]] = []
            replaced_sidecars: list[tuple[Path, Path]] = []
            database_replaced = False

            try:
                with self.database.connection() as connection:
                    checkpoint = connection.execute(
                        "PRAGMA wal_checkpoint(TRUNCATE)"
                    ).fetchone()
                    if checkpoint and checkpoint[0]:
                        raise RuntimeError(
                            "The local database is busy and cannot be safely restored."
                        )

                for record in manifest["pdfs"]:
                    destination = self.pdf_directory / f"{record['source_id']}.pdf"
                    previous = None
                    if destination.exists():
                        previous = rollback_pdfs / destination.name
                        os.replace(destination, previous)
                    replaced_pdfs.append((destination, previous))
                    os.replace(
                        staged_pdfs / f"{record['source_id']}.pdf",
                        destination,
                    )

                previous_database = staging / "database-before-restore.sqlite3"
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(f"{self.database.path}{suffix}")
                    if sidecar.exists():
                        saved_sidecar = staging / f"previous{suffix}"
                        os.replace(sidecar, saved_sidecar)
                        replaced_sidecars.append((sidecar, saved_sidecar))
                os.replace(self.database.path, previous_database)
                database_replaced = True
                os.replace(staged_database, self.database.path)
            except BaseException:
                if database_replaced:
                    restored_database = staging / "failed-restore.sqlite3"
                    if self.database.path.exists():
                        os.replace(self.database.path, restored_database)
                    os.replace(previous_database, self.database.path)
                for destination, previous in reversed(replaced_pdfs):
                    destination.unlink(missing_ok=True)
                    if previous is not None and previous.exists():
                        os.replace(previous, destination)
                for sidecar, saved_sidecar in reversed(replaced_sidecars):
                    if saved_sidecar.exists():
                        os.replace(saved_sidecar, sidecar)
                raise

    @staticmethod
    def _validate_manifest_members(manifest: dict, archive_names: set[str]) -> None:
        pdfs = manifest.get("pdfs")
        if not isinstance(pdfs, list):
            raise BackupValidationError("The PDF manifest is missing or malformed.")
        source_ids = set()
        members = {DATABASE_MEMBER, MANIFEST_MEMBER}
        for record in pdfs:
            if not isinstance(record, dict):
                raise BackupValidationError("A PDF manifest entry is malformed.")
            source_id = record.get("source_id")
            member = record.get("member")
            if (
                not isinstance(source_id, str)
                or not re.fullmatch(r"[A-Za-z0-9-]+", source_id)
            ):
                raise BackupValidationError("A PDF source ID is missing.")
            if source_id in source_ids:
                raise BackupValidationError("The backup lists a PDF source more than once.")
            source_ids.add(source_id)
            if member != f"pdfs/{source_id}.pdf":
                raise BackupValidationError("The backup contains an unsafe PDF path.")
            path = PurePosixPath(member)
            if path.is_absolute() or ".." in path.parts:
                raise BackupValidationError("The backup contains an unsafe PDF path.")
            members.add(member)
        if members != archive_names:
            raise BackupValidationError(
                "The backup contains missing or unexpected archive entries."
            )

    @staticmethod
    def _validate_database_file(path: Path) -> set[str]:
        try:
            with closing(sqlite3.connect(path)) as connection:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
                schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
                foreign_key_errors = connection.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()
                if integrity != "ok":
                    raise BackupValidationError(
                        f"The database integrity check failed: {integrity}"
                    )
                if schema_version > SCHEMA_VERSION:
                    raise BackupValidationError(
                        "This backup was created by a newer application version."
                    )
                if foreign_key_errors:
                    raise BackupValidationError(
                        "The database contains broken record relationships."
                    )
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                if not {"sources", "questions", "attempts", "responses"}.issubset(
                    tables
                ):
                    raise BackupValidationError(
                        "The database does not contain Offline PDF Quiz data."
                    )
                return {
                    row[0] for row in connection.execute("SELECT id FROM sources")
                }
        except sqlite3.Error as error:
            raise BackupValidationError(
                f"The backup database could not be opened: {error}"
            ) from error

    @staticmethod
    def _copy_database(source: Path, destination: Path) -> None:
        with closing(sqlite3.connect(source)) as source_connection:
            with closing(sqlite3.connect(destination)) as destination_connection:
                source_connection.backup(destination_connection)

    @staticmethod
    def _copy_member(
        archive: zipfile.ZipFile,
        member: str,
        destination: Path,
    ) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(member, "r") as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target)

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _sha256_stream(stream) -> str:
        digest = hashlib.sha256()
        with stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

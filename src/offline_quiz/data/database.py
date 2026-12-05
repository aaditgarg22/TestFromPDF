"""SQLite connection, schema initialization, and transaction management."""

import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 3

SCHEMA_V1_SQL = """
CREATE TABLE sources (
    id TEXT PRIMARY KEY NOT NULL,
    file_name TEXT NOT NULL CHECK (length(trim(file_name)) > 0),
    stored_path TEXT NOT NULL UNIQUE,
    sha256 TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'needs_review'
        CHECK (status IN ('needs_review', 'ready', 'failed')),
    imported_at TEXT NOT NULL
);

CREATE TABLE questions (
    id TEXT PRIMARY KEY NOT NULL,
    source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
    question_text TEXT NOT NULL CHECK (length(trim(question_text)) > 0),
    explanation TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    page_number INTEGER CHECK (page_number IS NULL OR page_number > 0),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX questions_by_source ON questions(source_id);

CREATE TABLE answer_options (
    id TEXT PRIMARY KEY NOT NULL,
    question_id TEXT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    option_text TEXT NOT NULL CHECK (length(trim(option_text)) > 0),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    UNIQUE (question_id, label),
    UNIQUE (question_id, id)
);

CREATE TABLE question_answers (
    question_id TEXT NOT NULL,
    option_id TEXT NOT NULL,
    PRIMARY KEY (question_id, option_id),
    FOREIGN KEY (question_id, option_id)
        REFERENCES answer_options(question_id, id) ON DELETE CASCADE
);

CREATE TABLE bookmarks (
    question_id TEXT PRIMARY KEY NOT NULL
        REFERENCES questions(id) ON DELETE CASCADE,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE attempts (
    id TEXT PRIMARY KEY NOT NULL,
    source_id TEXT REFERENCES sources(id) ON DELETE SET NULL,
    mode TEXT NOT NULL CHECK (mode IN ('practice', 'exam')),
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed', 'timed_out', 'cancelled')),
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    question_count INTEGER NOT NULL DEFAULT 0 CHECK (question_count >= 0),
    correct_count INTEGER NOT NULL DEFAULT 0 CHECK (correct_count >= 0),
    incorrect_count INTEGER NOT NULL DEFAULT 0 CHECK (incorrect_count >= 0),
    unanswered_count INTEGER NOT NULL DEFAULT 0 CHECK (unanswered_count >= 0),
    CHECK (
        (
            status IN ('completed', 'timed_out')
            AND correct_count + incorrect_count + unanswered_count = question_count
        )
        OR (
            status IN ('in_progress', 'cancelled')
            AND correct_count + incorrect_count + unanswered_count <= question_count
        )
    )
);
CREATE INDEX attempts_by_source ON attempts(source_id);

CREATE TABLE responses (
    id TEXT PRIMARY KEY NOT NULL,
    attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    question_id TEXT REFERENCES questions(id) ON DELETE SET NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    question_text_snapshot TEXT NOT NULL,
    explanation_snapshot TEXT NOT NULL DEFAULT '',
    is_correct INTEGER CHECK (is_correct IS NULL OR is_correct IN (0, 1)),
    UNIQUE (attempt_id, position)
);
CREATE INDEX responses_by_question ON responses(question_id);

CREATE TABLE response_option_snapshots (
    response_id TEXT NOT NULL REFERENCES responses(id) ON DELETE CASCADE,
    option_order INTEGER NOT NULL CHECK (option_order >= 0),
    option_id TEXT REFERENCES answer_options(id) ON DELETE SET NULL,
    label_snapshot TEXT NOT NULL,
    option_text_snapshot TEXT NOT NULL,
    is_selected INTEGER NOT NULL CHECK (is_selected IN (0, 1)),
    is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    PRIMARY KEY (response_id, option_order)
);
"""

SCHEMA_V2_SQL = """
ALTER TABLE sources ADD COLUMN extraction_status TEXT NOT NULL DEFAULT 'pending'
    CHECK (
        extraction_status IN (
            'pending', 'extracted', 'no_text', 'password_protected', 'failed'
        )
    );
ALTER TABLE sources ADD COLUMN extraction_message TEXT NOT NULL DEFAULT '';
ALTER TABLE sources ADD COLUMN page_count INTEGER NOT NULL DEFAULT 0
    CHECK (page_count >= 0);
ALTER TABLE sources ADD COLUMN text_page_count INTEGER NOT NULL DEFAULT 0
    CHECK (text_page_count >= 0 AND text_page_count <= page_count);

CREATE TABLE extracted_pages (
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL CHECK (page_number > 0),
    text_content TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source_id, page_number)
);
"""

SCHEMA_V3_SQL = """
ALTER TABLE attempts ADD COLUMN question_filter TEXT NOT NULL DEFAULT 'all'
    CHECK (question_filter IN ('all', 'missed', 'bookmarked'));
ALTER TABLE attempts ADD COLUMN shuffle_questions INTEGER NOT NULL DEFAULT 0
    CHECK (shuffle_questions IN (0, 1));
ALTER TABLE attempts ADD COLUMN shuffle_options INTEGER NOT NULL DEFAULT 0
    CHECK (shuffle_options IN (0, 1));
ALTER TABLE attempts ADD COLUMN current_position INTEGER NOT NULL DEFAULT 0
    CHECK (current_position >= 0);
ALTER TABLE attempts ADD COLUMN time_limit_seconds INTEGER
    CHECK (time_limit_seconds IS NULL OR time_limit_seconds > 0);
ALTER TABLE attempts ADD COLUMN deadline_at TEXT;
ALTER TABLE responses ADD COLUMN is_marked INTEGER NOT NULL DEFAULT 0
    CHECK (is_marked IN (0, 1));
CREATE INDEX attempts_by_status ON attempts(status, started_at);
CREATE INDEX responses_by_attempt_position ON responses(attempt_id, position);
"""

MIGRATIONS = {
    1: SCHEMA_V1_SQL,
    2: SCHEMA_V2_SQL,
    3: SCHEMA_V3_SQL,
}


class DatabaseVersionError(RuntimeError):
    """Raised when a database was created by a newer application version."""


def default_database_path() -> Path:
    """Return a per-user local path for the SQLite database."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        data_root = Path(local_app_data)
    elif sys.platform == "win32":
        data_root = Path.home() / "AppData" / "Local"
    else:
        xdg_data_home = os.environ.get("XDG_DATA_HOME")
        data_root = (
            Path(xdg_data_home)
            if xdg_data_home
            else Path.home() / ".local" / "share"
        )
    return data_root / "OfflinePDFQuiz" / "offline_pdf_quiz.sqlite3"


class Database:
    """A local SQLite database with foreign keys and atomic write transactions."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Open a short-lived connection for read operations."""
        connection = self._open_connection()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run writes in one immediate transaction, rolling back on failure."""
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            else:
                connection.commit()

    def _open_connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize_schema(self) -> None:
        with closing(self._open_connection()) as connection:
            current_version = connection.execute("PRAGMA user_version").fetchone()[0]
            if current_version > SCHEMA_VERSION:
                raise DatabaseVersionError(
                    f"Database version {current_version} is newer than supported "
                    f"version {SCHEMA_VERSION}."
                )
            connection.execute("PRAGMA journal_mode = WAL")
            for version in range(current_version + 1, SCHEMA_VERSION + 1):
                migration = (
                    "BEGIN IMMEDIATE;\n"
                    f"{MIGRATIONS[version]}\n"
                    f"PRAGMA user_version = {version};\n"
                    "COMMIT;"
                )
                try:
                    connection.executescript(migration)
                except BaseException:
                    if connection.in_transaction:
                        connection.rollback()
                    raise

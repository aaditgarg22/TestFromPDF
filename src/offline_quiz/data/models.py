"""Typed models for the local question bank and quiz history."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4


def new_id() -> str:
    """Return a stable UUID suitable for a persisted record."""
    return str(uuid4())


def utc_now() -> datetime:
    """Return the current UTC time for persisted timestamps."""
    return datetime.now(timezone.utc)


class SourceStatus(str, Enum):
    NEEDS_REVIEW = "needs_review"
    READY = "ready"
    FAILED = "failed"


class PdfExtractionStatus(str, Enum):
    PENDING = "pending"
    EXTRACTED = "extracted"
    NO_TEXT = "no_text"
    PASSWORD_PROTECTED = "password_protected"
    FAILED = "failed"


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str


@dataclass(frozen=True)
class PdfTextExtraction:
    status: PdfExtractionStatus
    pages: tuple[ExtractedPage, ...]
    page_count: int
    text_page_count: int
    message: str = ""


class AttemptMode(str, Enum):
    PRACTICE = "practice"
    EXAM = "exam"


class AttemptStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class QuestionFilter(str, Enum):
    ALL = "all"
    MISSED = "missed"
    BOOKMARKED = "bookmarked"


@dataclass(frozen=True)
class DashboardSummary:
    total_questions: int = 0
    source_count: int = 0
    quiz_attempts: int = 0
    accuracy_percent: float | None = None


@dataclass(frozen=True)
class Source:
    file_name: str
    stored_path: str
    id: str = field(default_factory=new_id)
    sha256: str | None = None
    status: SourceStatus = SourceStatus.NEEDS_REVIEW
    extraction_status: PdfExtractionStatus = PdfExtractionStatus.PENDING
    extraction_message: str = ""
    page_count: int = 0
    text_page_count: int = 0
    imported_at: datetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class AnswerOption:
    label: str
    option_text: str
    id: str = field(default_factory=new_id)
    sort_order: int = 0


@dataclass(frozen=True)
class Question:
    question_text: str
    options: tuple[AnswerOption, ...] = ()
    correct_option_ids: tuple[str, ...] = ()
    id: str = field(default_factory=new_id)
    source_id: str | None = None
    page_number: int | None = None
    explanation: str = ""
    notes: str = ""
    sort_order: int = 0
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        option_ids = {option.id for option in self.options}
        if len(option_ids) != len(self.options):
            raise ValueError("Question option IDs must be unique.")
        if not set(self.correct_option_ids).issubset(option_ids):
            raise ValueError("Correct answer IDs must belong to this question.")
        if len(set(self.correct_option_ids)) != len(self.correct_option_ids):
            raise ValueError("Correct answer IDs must not contain duplicates.")


@dataclass(frozen=True)
class Bookmark:
    question_id: str
    note: str = ""
    created_at: datetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class Attempt:
    mode: AttemptMode
    id: str = field(default_factory=new_id)
    source_id: str | None = None
    status: AttemptStatus = AttemptStatus.IN_PROGRESS
    started_at: datetime = field(default_factory=utc_now)
    submitted_at: datetime | None = None
    question_count: int = 0
    correct_count: int = 0
    incorrect_count: int = 0
    unanswered_count: int = 0
    question_filter: QuestionFilter = QuestionFilter.ALL
    shuffle_questions: bool = False
    shuffle_options: bool = False
    current_position: int = 0
    time_limit_seconds: int | None = None
    deadline_at: datetime | None = None


@dataclass(frozen=True)
class QuestionBankEntry:
    question: Question
    source_name: str | None = None
    bookmarked: bool = False
    attempt_count: int = 0
    correct_count: int = 0
    missed_count: int = 0


@dataclass(frozen=True)
class QuizQuestion:
    response_id: str
    question_id: str | None
    position: int
    question_text: str
    explanation: str
    options: tuple["ResponseOptionSnapshot", ...]
    is_correct: bool | None = None
    is_marked: bool = False


@dataclass(frozen=True)
class AttemptResult:
    attempt: Attempt
    responses: tuple["QuizQuestion", ...]


@dataclass(frozen=True)
class ResponseOptionSnapshot:
    label: str
    option_text: str
    is_selected: bool
    is_correct: bool
    option_id: str | None = None


@dataclass(frozen=True)
class QuestionResponse:
    attempt_id: str
    question_text_snapshot: str
    options: tuple[ResponseOptionSnapshot, ...]
    id: str = field(default_factory=new_id)
    question_id: str | None = None
    explanation_snapshot: str = ""
    position: int = 0
    is_correct: bool | None = None

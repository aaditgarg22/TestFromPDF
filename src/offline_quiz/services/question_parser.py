"""Deterministic parsing for common numbered multiple-choice PDF layouts."""

import re
from dataclasses import dataclass
from typing import Iterable

from offline_quiz.data.models import ExtractedPage


QUESTION_START = re.compile(
    r"^\s*(?:(?:question|q)\s*)?(\d{1,4})\s*[.)\-:]\s*(.*?)\s*$",
    re.IGNORECASE,
)
OPTION_LINE = re.compile(
    r"^\s*(?:\(([A-Za-z])\)|\[([A-Za-z])\]|([A-Za-z])\s*[.)\:])\s*(.*?)\s*$"
)
ANSWER_LINE = re.compile(
    r"^\s*(?:correct\s+)?(?:answer|ans|key)\s*[:\-]\s*(.*?)\s*$",
    re.IGNORECASE,
)
EXPLANATION_LINE = re.compile(r"^\s*explanation\s*[:\-]\s*(.*?)\s*$", re.IGNORECASE)
ANSWER_KEY_HEADING = re.compile(
    r"^\s*(?:(?:answer|answers)\s+key|answers?|key)\s*[:\-]?\s*(.*?)\s*$",
    re.IGNORECASE,
)
ANSWER_KEY_ENTRY = re.compile(
    r"(?:^|[\s,;])(?:q(?:uestion)?\s*)?(\d{1,4})\s*[\).:\-]\s*"
    r"([A-Za-z](?:\s*(?:,|and|&)\s*[A-Za-z])*)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedOption:
    label: str
    text: str


@dataclass(frozen=True)
class ParsedQuestion:
    number: int
    page_number: int
    question_text: str
    options: tuple[ParsedOption, ...]
    correct_labels: tuple[str, ...]
    explanation: str
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class QuestionParseResult:
    questions: tuple[ParsedQuestion, ...]
    warnings: tuple[str, ...] = ()


@dataclass
class _QuestionBuilder:
    number: int
    page_number: int
    question_lines: list[str]
    options: list[ParsedOption]
    correct_labels: list[str]
    explanation_lines: list[str]
    in_explanation: bool = False
    warnings: list[str] | None = None

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def parse_multiple_choice_questions(
    pages: Iterable[ExtractedPage],
) -> QuestionParseResult:
    """Parse numbered questions and answer keys without treating them as verified."""
    builders: list[_QuestionBuilder] = []
    answer_key: dict[int, list[str]] = {}
    global_warnings: list[str] = []
    current: _QuestionBuilder | None = None
    in_answer_key = False

    def finish_current() -> None:
        nonlocal current
        if current is not None:
            builders.append(current)
            current = None

    for page in pages:
        for raw_line in page.text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if in_answer_key:
                _collect_answer_key(line, answer_key)
                continue

            if current is not None:
                explanation_match = EXPLANATION_LINE.match(line)
                if explanation_match:
                    current.in_explanation = True
                    if explanation_match.group(1).strip():
                        current.explanation_lines.append(
                            explanation_match.group(1).strip()
                        )
                    continue

                answer_match = ANSWER_LINE.match(line)
                if answer_match:
                    labels = _parse_answer_labels(answer_match.group(1))
                    if labels:
                        current.correct_labels = labels
                    else:
                        current.warnings.append(
                            "The inline answer could not be understood."
                        )
                    continue

            key_heading = ANSWER_KEY_HEADING.match(line)
            if key_heading:
                finish_current()
                in_answer_key = True
                _collect_answer_key(key_heading.group(1), answer_key)
                continue

            question_match = QUESTION_START.match(line)
            if question_match:
                finish_current()
                current = _QuestionBuilder(
                    number=int(question_match.group(1)),
                    page_number=page.page_number,
                    question_lines=(
                        [question_match.group(2).strip()]
                        if question_match.group(2).strip()
                        else []
                    ),
                    options=[],
                    correct_labels=[],
                    explanation_lines=[],
                )
                continue

            if current is None:
                global_warnings.append(
                    f"Page {page.page_number}: text before the first numbered "
                    "question was ignored."
                )
                continue

            option_match = OPTION_LINE.match(line)
            if option_match:
                label = next(
                    group for group in option_match.groups()[:3] if group is not None
                ).upper()
                current.options.append(
                    ParsedOption(label=label, text=option_match.group(4).strip())
                )
                current.in_explanation = False
                continue

            if current.in_explanation:
                current.explanation_lines.append(line)
            elif current.options:
                last_option = current.options[-1]
                current.options[-1] = ParsedOption(
                    label=last_option.label,
                    text=" ".join(part for part in (last_option.text, line) if part),
                )
            else:
                current.question_lines.append(line)

    finish_current()

    question_numbers: dict[int, list[_QuestionBuilder]] = {}
    for builder in builders:
        question_numbers.setdefault(builder.number, []).append(builder)

    for number, labels in answer_key.items():
        matching_questions = question_numbers.get(number, [])
        if not matching_questions:
            global_warnings.append(
                f"Answer key entry for question {number} did not match a parsed question."
            )
            continue
        for builder in matching_questions:
            builder.correct_labels = labels

    parsed_questions = tuple(_finalize_question(builder) for builder in builders)
    if not parsed_questions:
        global_warnings.append(
            "No numbered questions were detected. Check that the PDF contains "
            "numbered questions and lettered answer choices."
        )

    return QuestionParseResult(
        questions=parsed_questions,
        warnings=tuple(dict.fromkeys(global_warnings)),
    )


def _collect_answer_key(line: str, answer_key: dict[int, list[str]]) -> None:
    for match in ANSWER_KEY_ENTRY.finditer(line):
        labels = _parse_answer_labels(match.group(2))
        if labels:
            answer_key[int(match.group(1))] = list(labels)


def _parse_answer_labels(value: str) -> tuple[str, ...]:
    value = re.sub(
        r"^\s*(?:(?:correct\s+)?(?:answer|ans|option|choice)s?\s*)",
        "",
        value,
        flags=re.IGNORECASE,
    )
    normalized = re.sub(r"\s*(?:and|&)\s*", ",", value, flags=re.IGNORECASE)
    tokens = [
        token.strip().strip("()[] .:").upper()
        for token in normalized.split(",")
    ]
    if not tokens or any(not re.fullmatch(r"[A-Z]", token) for token in tokens):
        return ()
    return tuple(dict.fromkeys(tokens))


def _finalize_question(builder: _QuestionBuilder) -> ParsedQuestion:
    warnings = list(builder.warnings or [])
    question_text = " ".join(builder.question_lines).strip()

    if not question_text:
        warnings.append("Question text is missing.")
    if len(builder.options) < 2:
        warnings.append("Fewer than two answer choices were detected.")
    if not builder.options:
        warnings.append("No answer choices were detected.")

    labels = [option.label for option in builder.options]
    if len(set(labels)) != len(labels):
        warnings.append("Duplicate answer-choice labels were detected.")
    if not builder.correct_labels:
        warnings.append("No correct answer was detected.")
    elif any(label not in labels for label in builder.correct_labels):
        warnings.append("The answer key refers to a choice that was not detected.")

    return ParsedQuestion(
        number=builder.number,
        page_number=builder.page_number,
        question_text=question_text,
        options=tuple(builder.options),
        correct_labels=tuple(builder.correct_labels),
        explanation=" ".join(builder.explanation_lines).strip(),
        warnings=tuple(dict.fromkeys(warnings)),
    )

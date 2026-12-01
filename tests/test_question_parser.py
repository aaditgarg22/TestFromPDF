import unittest

from offline_quiz.data.models import ExtractedPage
from offline_quiz.services.question_parser import parse_multiple_choice_questions


class QuestionParserTests(unittest.TestCase):
    def test_parses_numbered_questions_and_inline_answers(self) -> None:
        pages = (
            ExtractedPage(
                1,
                "\n".join(
                    (
                        "1. Which number is even?",
                        "A) Three",
                        "B) Four",
                        "Answer: B",
                        "Explanation: Four is divisible by two.",
                    )
                ),
            ),
        )

        result = parse_multiple_choice_questions(pages)

        self.assertEqual(len(result.questions), 1)
        question = result.questions[0]
        self.assertEqual(question.number, 1)
        self.assertEqual(question.page_number, 1)
        self.assertEqual(question.question_text, "Which number is even?")
        self.assertEqual([option.label for option in question.options], ["A", "B"])
        self.assertEqual(question.correct_labels, ("B",))
        self.assertEqual(question.explanation, "Four is divisible by two.")
        self.assertEqual(question.warnings, ())

    def test_parses_questions_across_pages_and_answer_key_multiple_answers(self) -> None:
        pages = (
            ExtractedPage(
                1,
                "\n".join(
                    (
                        "Question 3: Select all prime numbers.",
                        "A. Two",
                        "B. Four",
                        "C. Five",
                        "Question 4: Select the first option.",
                        "A. First",
                    )
                ),
            ),
            ExtractedPage(
                2,
                "\n".join(
                    (
                        "B. Second",
                        "Answer Key:",
                        "3. A and C",
                        "4 - A",
                    )
                ),
            ),
        )

        result = parse_multiple_choice_questions(pages)

        self.assertEqual([question.number for question in result.questions], [3, 4])
        self.assertEqual(result.questions[1].page_number, 1)
        self.assertEqual(result.questions[0].correct_labels, ("A", "C"))
        self.assertEqual(result.questions[1].correct_labels, ("A",))
        self.assertNotIn("No correct answer was detected.", result.questions[0].warnings)
        self.assertEqual(result.warnings, ())

    def test_flags_questions_with_missing_choices_or_answers(self) -> None:
        pages = (
            ExtractedPage(
                1,
                "\n".join(
                    (
                        "Q8. An incomplete question",
                        "A. Only one choice",
                    )
                ),
            ),
        )

        question = parse_multiple_choice_questions(pages).questions[0]

        self.assertIn("Fewer than two answer choices were detected.", question.warnings)
        self.assertIn("No correct answer was detected.", question.warnings)

    def test_flags_unmatched_answer_key_and_unrecognized_question_layout(self) -> None:
        result = parse_multiple_choice_questions(
            (ExtractedPage(1, "1 Which answer is correct?\nAnswer Key:\n9. B"),)
        )

        self.assertEqual(result.questions, ())
        self.assertTrue(
            any("No numbered questions were detected" in item for item in result.warnings)
        )

    def test_does_not_guess_when_answer_key_label_is_missing(self) -> None:
        pages = (
            ExtractedPage(
                1,
                "\n".join(
                    (
                        "1. Select the correct answer.",
                        "A. First",
                        "B. Second",
                        "Answer: D",
                    )
                ),
            ),
        )

        question = parse_multiple_choice_questions(pages).questions[0]

        self.assertEqual(question.correct_labels, ("D",))
        self.assertIn(
            "The answer key refers to a choice that was not detected.",
            question.warnings,
        )


if __name__ == "__main__":
    unittest.main()

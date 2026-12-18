from __future__ import annotations

from collections import Counter
from pathlib import Path

from agent_checks.operational_coverage import (
    direct_search_coverage,
    operational_coverage_questions,
)
from ontario_civil_procedure.compiler import compile_release
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

SOURCE = Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"


def test_generated_operational_questions_are_publicly_retrievable(
    tmp_path: Path,
) -> None:
    artifacts = build_release(SOURCE, tmp_path / "release")
    questions = operational_coverage_questions(compile_release(SOURCE))

    assert len({question.question for question in questions}) == len(questions)
    surface_counts = Counter(question.surface for question in questions)
    assert surface_counts["question"] == surface_counts["search"]
    assert surface_counts["question"] >= 650
    assert set(
        Counter(question.expected_provision_id for question in questions).values()
    ) == {2}
    fee_questions = {
        question.expected_pinpoint: question.question
        for question in questions
        if question.expected_authority_id == "authority.oreg-293-92-superior-court-fees"
    }
    construction_question = fee_questions["section 3 (1), paragraphs 1 and 2 i"]
    assert "construction act" in construction_question.casefold()
    assert "$6,000" in construction_question
    assert (
        "repair and storage liens act"
        in fee_questions["section 4 (1), paragraph 1"].casefold()
    )

    with Registry.open(artifacts.directory) as registry:
        report = direct_search_coverage(registry, questions)

    assert report["question_count"] >= 1_300
    assert report["within_limit_rate"] >= 0.90

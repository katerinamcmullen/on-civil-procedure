from __future__ import annotations

from .mcp_web_comparison import McpWebComparison
from .operational_question_corpus import OperationalQuestion
from .operational_question_corpus_v2 import (
    OPERATIONAL_V2_CORPUS_VERSION,
    OPERATIONAL_V2_QUESTIONS,
    ReviewedOperationalQuestion,
)
from .operational_research_benchmark import (
    OPERATIONAL_SOURCE_TITLES,
    OperationalExpectedBenchmark,
    operational_page_snapshots,
)
from .reviewed_retrieval_suite import (
    ReviewedRetrievalQuestion,
    ReviewedRetrievalSuite,
)

OPERATIONAL_V2_BENCHMARK_VERSION = "operational-retrieval-v2.7"


def _question_spec(
    question: ReviewedOperationalQuestion,
) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.topic,
        audience=question.audience,
        stratum=question.stratum,
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=question.rationale,
        reviewed_on=question.reviewed_on,
        showcase=question.showcase,
    )


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=OPERATIONAL_V2_BENCHMARK_VERSION,
    corpus_version=OPERATIONAL_V2_CORPUS_VERSION,
    description=(
        "Compare MCP and live-web retrieval over the reviewed operational-v2 "
        "questions."
    ),
    temporary_prefix="ontario-operational-v2-",
    questions=tuple(_question_spec(question) for question in OPERATIONAL_V2_QUESTIONS),
    evaluator_files=(
        "benchmark_scoring.py",
        "mcp_web_comparison.py",
        "operational_question_corpus_v2.py",
        "operational_research_benchmark.py",
        "operational_research_benchmark_v2.py",
        "reporting.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
        "source_snapshots.py",
        "verified_source_snapshots.py",
    ),
    source_titles=OPERATIONAL_SOURCE_TITLES,
    page_snapshots=operational_page_snapshots,
)


def reviewed_operational_v2_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[ReviewedOperationalQuestion, ...]:
    selected_ids = (
        tuple(question.scenario_id for question in OPERATIONAL_V2_QUESTIONS)
        if case_ids is None
        else case_ids
    )
    by_id = {question.scenario_id: question for question in OPERATIONAL_V2_QUESTIONS}
    unknown = set(selected_ids) - by_id.keys()
    if unknown:
        raise ValueError(f"unknown operational question: {', '.join(sorted(unknown))}")
    return tuple(by_id[case_id] for case_id in selected_ids)


def operational_v2_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_operational_v2_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def operational_v2_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def operational_v2_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_operational_v2_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_operational_v2_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

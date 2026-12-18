from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import compile_profile

from .federal_question_corpus import FederalQuestion, load_federal_question_corpus
from .mcp_web_comparison import (
    McpWebComparison,
    OfficialPageSnapshot,
    OfficialRawSnapshot,
)
from .operational_question_corpus import OperationalQuestion
from .operational_research_benchmark import OperationalExpectedBenchmark
from .reviewed_retrieval_suite import (
    ReviewedRetrievalQuestion,
    ReviewedRetrievalSuite,
)
from .source_evaluation import has_source_url
from .verified_source_snapshots import (
    load_verified_source_snapshots,
    source_url_key,
)

ROOT = Path(__file__).parents[1]
FEDERAL_PROFILE = (
    ROOT
    / "data"
    / "profiles"
    / "canada-federal-court-immigration-procedure-v1.yaml"
)
FEDERAL_BENCHMARK_VERSION = "federal-courts-composed-retrieval-v2"
_PACKAGE_ROOT = ROOT / "data" / "canada" / "packages"
_PACKAGES = (
    _PACKAGE_ROOT / "federal-courts-core-v1",
    _PACKAGE_ROOT / "shared-federal-v1",
    _PACKAGE_ROOT / "federal-court-practice-v1",
    _PACKAGE_ROOT / "federal-court-specialized-practice-v1",
    _PACKAGE_ROOT / "federal-court-appeal-practice-v1",
    _PACKAGE_ROOT / "federal-court-immigration-practice-v1",
)
_MANIFESTS = tuple(
    sorted(
        path
        for package in _PACKAGES
        for path in (package / "manifests").glob("*.json")
    )
)

_COMPILED = compile_profile(FEDERAL_PROFILE)
_CORPUS = load_federal_question_corpus(_COMPILED)
_SNAPSHOTS = load_verified_source_snapshots(_MANIFESTS)


def _question_spec(question: FederalQuestion) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.lane,
        audience="practitioner",
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=(
            "Reviewed current official records identify the minimum law, "
            "practice, operational guidance, and forms needed to research "
            "the question."
        ),
        reviewed_on=_CORPUS.reviewed_on.isoformat(),
        research_lane=question.lane,
        partition=question.partition,
        citation_pinpoints=question.citation_pinpoints,
    )


def _page_snapshots_for_url(url: str) -> tuple[OfficialPageSnapshot, ...]:
    exact = _SNAPSHOTS.pages.get(source_url_key(url))
    if exact is not None:
        return (exact,)
    return tuple(
        snapshot
        for snapshot in _SNAPSHOTS.pages.values()
        if has_source_url([snapshot.url], url)
    )


def _raw_snapshots_for_url(url: str) -> tuple[OfficialRawSnapshot, ...]:
    exact = _SNAPSHOTS.raw.get(source_url_key(url))
    if exact is not None:
        return (exact,)
    return tuple(
        snapshot
        for snapshot in _SNAPSHOTS.raw.values()
        if has_source_url([snapshot.url], url)
    )


def federal_page_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialPageSnapshot, ...]:
    return tuple(
        dict.fromkeys(
            snapshot
            for url in question.official_source_urls
            if not _raw_snapshots_for_url(url)
            for snapshot in _page_snapshots_for_url(url)
        )
    )


def federal_raw_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialRawSnapshot, ...]:
    return tuple(
        dict.fromkeys(
            snapshot
            for url in question.official_source_urls
            for snapshot in _raw_snapshots_for_url(url)
        )
    )


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=FEDERAL_BENCHMARK_VERSION,
    corpus_version=_CORPUS.version,
    description=(
        "Compare MCP and live-web retrieval over the reviewed Federal Courts "
        "procedure question bank."
    ),
    temporary_prefix="federal-courts-composed-retrieval-",
    questions=tuple(_question_spec(question) for question in _CORPUS.questions),
    evaluator_files=(
        "benchmark_scoring.py",
        "federal_question_bank.yaml",
        "federal_question_corpus.py",
        "federal_research_benchmark.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "reviewed_question_bank.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
        "verified_source_snapshots.py",
    ),
    source=FEDERAL_PROFILE,
    rules_identity=None,
    rules_catalog_sha256=None,
    rules_content_sha256=None,
    page_snapshots=federal_page_snapshots,
    raw_snapshots=federal_raw_snapshots,
    source_references_are_exhaustive=False,
)


def _require_snapshot_coverage() -> None:
    for question in _SUITE.runtime_questions():
        page_snapshots = federal_page_snapshots(question)
        raw_snapshots = federal_raw_snapshots(question)
        missing = {
            url
            for url in question.official_source_urls
            if not any(
                has_source_url([snapshot.url], url) for snapshot in page_snapshots
            )
            and not any(
                has_source_url([snapshot.url], url) for snapshot in raw_snapshots
            )
        }
        if missing:
            raise ValueError(
                "federal benchmark has unbound official sources: "
                + ", ".join(sorted(missing))
            )


_require_snapshot_coverage()


def federal_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_federal_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def federal_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def federal_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_federal_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_federal_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

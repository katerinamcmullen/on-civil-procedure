from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from ontario_civil_procedure import compile_profile

from .criminal_question_corpus import (
    CriminalQuestion,
    load_criminal_question_corpus,
)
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
CRIMINAL_PROFILE = ROOT / "data" / "profiles" / "ontario-criminal-procedure-v1.yaml"
CRIMINAL_BENCHMARK_VERSION = "criminal-composed-retrieval-v4"
_PACKAGES = ROOT / "data" / "ontario" / "packages"
_FEDERAL_MANIFESTS = tuple(
    sorted(
        (
            *(
                ROOT
                / "data"
                / "canada"
                / "packages"
                / "criminal-procedure-v1"
            ).glob("manifests/*.json"),
            *(
                ROOT / "data" / "canada" / "packages" / "shared-federal-v1"
            ).glob("manifests/*.json"),
        )
    )
)
_BASE_LEGISLATION_REVIEW = (
    ROOT
    / "data"
    / "ontario"
    / "ontario-civil-procedure-v1"
    / "manifests"
    / "source-review-legislation-v1.json"
)
_SHARED_LEGISLATION_MANIFEST = (
    _PACKAGES
    / "shared-court-v1"
    / "manifests"
    / "shared-court-legislation-sources-v1.json"
)
_MANIFESTS = tuple(
    sorted(
        (
            *_PACKAGES.glob("criminal-*/manifests/*.json"),
            *_PACKAGES.glob("shared-court-v1/manifests/*.json"),
            *_FEDERAL_MANIFESTS,
        )
    )
)

_COMPILED = compile_profile(CRIMINAL_PROFILE)
_CORPUS = load_criminal_question_corpus(_COMPILED)
_SNAPSHOTS = load_verified_source_snapshots(_MANIFESTS)
_QUESTIONS_BY_RESPONSE_ID = {
    f"q{index:03d}": question
    for index, question in enumerate(_CORPUS.questions, start=1)
}


def _raw_snapshot(
    value: object,
    source: str,
    *,
    default_content_type: str | None = None,
) -> OfficialRawSnapshot:
    if not isinstance(value, dict):
        raise ValueError(f"criminal raw source snapshot is invalid: {source}")
    url = value.get("requested_url", value.get("url"))
    content_type = value.get("content_type", default_content_type)
    digest = value.get("raw_sha256")
    if not all(isinstance(item, str) for item in (url, content_type, digest)):
        raise ValueError(f"criminal raw source snapshot is incomplete: {source}")
    assert isinstance(url, str)
    assert isinstance(content_type, str)
    assert isinstance(digest, str)
    return OfficialRawSnapshot(url, content_type, digest)


def _authority_raw_snapshots() -> dict[str, OfficialRawSnapshot]:
    snapshots: dict[str, OfficialRawSnapshot] = {}
    for path in _FEDERAL_MANIFESTS:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        sources = manifest.get("sources") if isinstance(manifest, dict) else None
        if (
            not isinstance(manifest, dict)
            or manifest.get("verification_status") != "verified"
            or not isinstance(sources, list)
        ):
            raise ValueError(f"criminal federal manifest is invalid: {path.name}")
        for source in sources:
            authority_id = source.get("authority_id") if isinstance(source, dict) else None
            xml = source.get("xml") if isinstance(source, dict) else None
            if not isinstance(authority_id, str):
                raise ValueError(f"criminal federal source has no authority: {path.name}")
            snapshots[authority_id] = _raw_snapshot(xml, path.name)

    shared = json.loads(_SHARED_LEGISLATION_MANIFEST.read_text(encoding="utf-8"))
    shared_sources = shared.get("sources") if isinstance(shared, dict) else None
    if (
        not isinstance(shared, dict)
        or shared.get("verification_status") != "verified"
        or not isinstance(shared_sources, list)
    ):
        raise ValueError("criminal shared-court legislation manifest is invalid")
    for source in shared_sources:
        authority_id = source.get("authority_id") if isinstance(source, dict) else None
        if not isinstance(authority_id, str):
            raise ValueError("criminal shared legislation source has no authority")
        snapshots[authority_id] = _raw_snapshot(
            source,
            _SHARED_LEGISLATION_MANIFEST.name,
            default_content_type="application/json",
        )

    review = json.loads(_BASE_LEGISLATION_REVIEW.read_text(encoding="utf-8"))
    proposal = review.get("proposal") if isinstance(review, dict) else None
    values = proposal.get("source_snapshots") if isinstance(proposal, dict) else None
    if (
        not isinstance(proposal, dict)
        or proposal.get("verification_status") != "verified"
        or not isinstance(values, list)
    ):
        raise ValueError("criminal shared-legislation source review is invalid")
    for value in values:
        snapshot = _raw_snapshot(value, _BASE_LEGISLATION_REVIEW.name)
        url_path = urlsplit(snapshot.url).path
        if url_path.endswith("/doc-search/statute/90c43"):
            snapshots["authority.courts-of-justice-act"] = snapshot
    if "authority.courts-of-justice-act" not in snapshots:
        raise ValueError("Courts of Justice Act source snapshot is missing")
    return snapshots


_AUTHORITY_RAW_SNAPSHOTS = _authority_raw_snapshots()


def _question_spec(question: CriminalQuestion) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.lane,
        audience="practitioner",
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=(
            "Reviewed current official records identify the minimum rules, "
            "directions, protocols, and forms needed to research the question."
        ),
        reviewed_on=_CORPUS.reviewed_on.isoformat(),
        research_lane=question.lane,
        partition=question.partition,
        citation_pinpoints=question.citation_pinpoints,
    )


def _source_question(question: OperationalQuestion) -> CriminalQuestion:
    try:
        return _QUESTIONS_BY_RESPONSE_ID[question.scenario_id]
    except KeyError as error:
        raise ValueError(
            f"unknown criminal benchmark response id: {question.scenario_id}"
        ) from error


def criminal_page_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialPageSnapshot, ...]:
    _source_question(question)
    return tuple(
        dict.fromkeys(
            snapshot
            for url in question.official_source_urls
            if not _raw_snapshots_for_url(url)
            for snapshot in _page_snapshots_for_url(url)
        )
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
    return tuple(
        dict.fromkeys(
            snapshot
            for snapshot in (
                *_AUTHORITY_RAW_SNAPSHOTS.values(),
                *_SNAPSHOTS.raw.values(),
            )
            if has_source_url([snapshot.url], url)
        )
    )


def criminal_raw_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialRawSnapshot, ...]:
    _source_question(question)
    return tuple(
        dict.fromkeys(
            snapshot
            for url in question.official_source_urls
            for snapshot in _raw_snapshots_for_url(url)
        )
    )


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=CRIMINAL_BENCHMARK_VERSION,
    corpus_version=_CORPUS.version,
    description=(
        "Compare MCP and live-web retrieval over the reviewed Ontario criminal "
        "procedure question bank."
    ),
    temporary_prefix="ontario-criminal-composed-retrieval-",
    questions=tuple(_question_spec(question) for question in _CORPUS.questions),
    evaluator_files=(
        "benchmark_scoring.py",
        "criminal_question_bank.yaml",
        "criminal_question_corpus.py",
        "criminal_research_benchmark.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
        "verified_source_snapshots.py",
    ),
    source=CRIMINAL_PROFILE,
    rules_identity=None,
    rules_catalog_sha256=None,
    rules_content_sha256=None,
    page_snapshots=criminal_page_snapshots,
    raw_snapshots=criminal_raw_snapshots,
    source_references_are_exhaustive=False,
)


def _require_snapshot_coverage() -> None:
    for question in _SUITE.runtime_questions():
        page_snapshots = criminal_page_snapshots(question)
        raw_snapshots = criminal_raw_snapshots(question)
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
                "criminal benchmark has unbound official sources: "
                + ", ".join(sorted(missing))
            )


_require_snapshot_coverage()


def criminal_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_criminal_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def criminal_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def criminal_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_criminal_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_criminal_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

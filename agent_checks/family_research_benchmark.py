from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag

from ontario_civil_procedure import compile_release
from ontario_civil_procedure._elaws import ELAWS_FAMILY_RULES_IDENTITY

from .family_question_corpus import FamilyQuestion, load_family_question_corpus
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

ROOT = Path(__file__).parents[1]
FAMILY_SOURCE = ROOT / "data" / "ontario" / "ontario-family-procedure-v1"
FAMILY_BENCHMARK_VERSION = "family-retrieval-v1.2"

_RULES_MANIFEST = FAMILY_SOURCE / "manifests" / "family-rules-source-v1.json"
_GUIDANCE_MANIFEST = (
    FAMILY_SOURCE / "manifests" / "family-guidance-sources-v1.json"
)
_FORMS_MANIFEST = (
    FAMILY_SOURCE / "manifests" / "family-court-form-sources-v1.json"
)


def _manifest(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("verification_status") != "verified":
        raise ValueError(f"family source manifest is not verified: {path.name}")
    return value


def _rules_snapshot() -> tuple[str, str]:
    identity = _manifest(_RULES_MANIFEST).get("source_identity")
    if not isinstance(identity, dict):
        raise ValueError("family Rules source identity is missing")
    catalog = identity.get("catalog_sha256")
    content = identity.get("content_sha256")
    if not isinstance(catalog, str) or not isinstance(content, str):
        raise ValueError("family Rules source digests are missing")
    return catalog, content


def _guidance_snapshots() -> dict[str, OfficialPageSnapshot]:
    values = _manifest(_GUIDANCE_MANIFEST).get("sources")
    if not isinstance(values, list):
        raise ValueError("family guidance source snapshots are missing")
    snapshots: dict[str, OfficialPageSnapshot] = {}
    for value in values:
        if not isinstance(value, dict):
            raise ValueError("family guidance source snapshot is invalid")
        url = value.get("url")
        digest = value.get("visible_content_sha256")
        if not isinstance(url, str) or not isinstance(digest, str):
            raise ValueError("family guidance source snapshot is incomplete")
        key = _url_key(url)
        if key in snapshots:
            raise ValueError(f"family guidance source is repeated: {url}")
        snapshots[key] = OfficialPageSnapshot(url, digest)
    return snapshots


def _form_snapshots() -> dict[str, OfficialRawSnapshot]:
    sources = _manifest(_FORMS_MANIFEST).get("sources")
    if not isinstance(sources, list) or len(sources) != 1:
        raise ValueError("family form source manifest is invalid")
    source = sources[0]
    values = source.get("documents") if isinstance(source, dict) else None
    if not isinstance(values, list):
        raise ValueError("family form source snapshots are missing")
    snapshots: dict[str, OfficialRawSnapshot] = {}
    for value in values:
        if not isinstance(value, dict):
            raise ValueError("family form source snapshot is invalid")
        url = value.get("requested_url")
        content_type = value.get("content_type")
        digest = value.get("raw_sha256")
        if not all(isinstance(item, str) for item in (url, content_type, digest)):
            raise ValueError("family form source snapshot is incomplete")
        assert isinstance(url, str)
        assert isinstance(content_type, str)
        assert isinstance(digest, str)
        key = _url_key(url)
        if key in snapshots:
            raise ValueError(f"family form source is repeated: {url}")
        snapshots[key] = OfficialRawSnapshot(url, content_type, digest)
    return snapshots


def _url_key(url: str) -> str:
    return urldefrag(url).url.rstrip("/")


_COMPILED = compile_release(FAMILY_SOURCE)
_CORPUS = load_family_question_corpus(_COMPILED)
_RULES_CATALOG_SHA256, _RULES_CONTENT_SHA256 = _rules_snapshot()
_GUIDANCE_SNAPSHOTS = _guidance_snapshots()
_FORM_SNAPSHOTS = _form_snapshots()
_RULES_URL = f"https://www.ontario.ca/laws/{ELAWS_FAMILY_RULES_IDENTITY.alias}"


def _question_spec(question: FamilyQuestion) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.lane,
        audience="practitioner",
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=(
            "Reviewed current official records identify the minimum rules, "
            "guidance, and forms needed to research the question."
        ),
        reviewed_on=_CORPUS.reviewed_on.isoformat(),
        research_lane=question.lane,
    )


def family_page_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialPageSnapshot, ...]:
    return tuple(
        snapshot
        for url in question.official_source_urls
        if (snapshot := _GUIDANCE_SNAPSHOTS.get(_url_key(url))) is not None
    )


def family_raw_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialRawSnapshot, ...]:
    return tuple(
        snapshot
        for url in question.official_source_urls
        if (snapshot := _FORM_SNAPSHOTS.get(_url_key(url))) is not None
    )


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=FAMILY_BENCHMARK_VERSION,
    corpus_version=_CORPUS.version,
    description=(
        "Compare MCP and live-web retrieval over the reviewed family-procedure "
        "question bank."
    ),
    temporary_prefix="ontario-family-retrieval-",
    questions=tuple(_question_spec(question) for question in _CORPUS.questions),
    evaluator_files=(
        "benchmark_scoring.py",
        "family_question_bank.yaml",
        "family_question_corpus.py",
        "family_research_benchmark.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
    ),
    source=FAMILY_SOURCE,
    rules_identity=ELAWS_FAMILY_RULES_IDENTITY,
    rules_catalog_sha256=_RULES_CATALOG_SHA256,
    rules_content_sha256=_RULES_CONTENT_SHA256,
    page_snapshots=family_page_snapshots,
    raw_snapshots=family_raw_snapshots,
    source_references_are_exhaustive=False,
)


def _require_snapshot_coverage() -> None:
    for question in _SUITE.runtime_questions():
        missing = {
            url
            for url in question.official_source_urls
            if _url_key(url) != _url_key(_RULES_URL)
            and _url_key(url) not in _GUIDANCE_SNAPSHOTS
            and _url_key(url) not in _FORM_SNAPSHOTS
        }
        if missing:
            raise ValueError(
                "family benchmark has unbound official sources: "
                + ", ".join(sorted(missing))
            )


_require_snapshot_coverage()


def family_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_family_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def family_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def family_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_family_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_family_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

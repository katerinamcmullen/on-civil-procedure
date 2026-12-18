from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag, urlsplit

from ontario_civil_procedure import compile_profile
from ontario_civil_procedure._elaws import ELAWS_RULES_IDENTITY

from .civil_question_corpus import CivilQuestion, load_civil_question_corpus
from .civil_retrieval_coverage import CIVIL_PROFILE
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
from .source_snapshots import RULES_CATALOG_SHA256, RULES_CONTENT_SHA256

ROOT = Path(__file__).parents[1]
CIVIL_BENCHMARK_VERSION = "civil-composed-retrieval-v3"

_ONTARIO_SOURCE_MANIFESTS = (
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "shared-court-v1"
    / "manifests"
    / "shared-court-legislation-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "civil-shared-court-v1"
    / "manifests"
    / "civil-shared-court-legislation-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "civil-shared-court-v1"
    / "manifests"
    / "civil-supporting-legislation-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "civil-specialist-v1"
    / "manifests"
    / "civil-specialist-legislation-sources-v1.json",
)
_FORM_SOURCE_MANIFESTS = (
    ROOT
    / "data"
    / "ontario"
    / "ontario-civil-procedure-v1"
    / "manifests"
    / "court-form-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "shared-court-v1"
    / "manifests"
    / "shared-court-form-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "civil-shared-court-v1"
    / "manifests"
    / "civil-shared-court-form-sources-v1.json",
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "civil-specialist-v1"
    / "manifests"
    / "civil-specialist-form-sources-v1.json",
    ROOT
    / "data"
    / "canada"
    / "packages"
    / "insolvency-procedure-v1"
    / "manifests"
    / "insolvency-form-sources-v1.json",
)
_FEDERAL_SOURCE_MANIFEST = (
    ROOT
    / "data"
    / "canada"
    / "packages"
    / "insolvency-procedure-v1"
    / "manifests"
    / "federal-insolvency-legislation-sources-v1.json"
)
_BASE_SOURCE_REVIEW = (
    ROOT
    / "data"
    / "ontario"
    / "ontario-civil-procedure-v1"
    / "manifests"
    / "source-review-legislation-v1.json"
)
_COMMERCIAL_FORMS_AUTHORITY = (
    "authority.ontario-commercial-bankruptcy-form-content"
)
_CIVIL_FORMS_AUTHORITY = "authority.ontario-rules-civil-form-content"
_TORONTO_BANKRUPTCY_AUTHORITY = "authority.toronto-bankruptcy-practice-direction"


def _manifest(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("verification_status") != "verified":
        raise ValueError(f"civil source manifest is not verified: {path.name}")
    return value


def _source_values(manifest: dict[str, Any], label: str) -> list[dict[str, Any]]:
    values = manifest.get("sources")
    if not isinstance(values, list) or not all(isinstance(item, dict) for item in values):
        raise ValueError(f"civil {label} source snapshots are missing")
    return values


def _raw_snapshot(value: dict[str, Any]) -> OfficialRawSnapshot:
    url = value.get("requested_url", value.get("url"))
    content_type = value.get("content_type", "application/json")
    digest = value.get("raw_sha256")
    if not all(isinstance(item, str) for item in (url, content_type, digest)):
        raise ValueError("civil raw source snapshot is incomplete")
    assert isinstance(url, str)
    assert isinstance(content_type, str)
    assert isinstance(digest, str)
    return OfficialRawSnapshot(url, content_type, digest)


def _page_snapshot(value: dict[str, Any]) -> OfficialPageSnapshot:
    url = value.get("requested_url", value.get("url"))
    digest = value.get("official_page_sha256")
    if not isinstance(url, str) or not isinstance(digest, str):
        raise ValueError("civil page source snapshot is incomplete")
    return OfficialPageSnapshot(url, digest)


def _authority_snapshots() -> tuple[
    dict[str, OfficialRawSnapshot],
    dict[str, OfficialPageSnapshot],
]:
    raw: dict[str, OfficialRawSnapshot] = {}
    pages: dict[str, OfficialPageSnapshot] = {}
    review = json.loads(_BASE_SOURCE_REVIEW.read_text(encoding="utf-8"))
    proposal = review.get("proposal") if isinstance(review, dict) else None
    review_snapshots = (
        proposal.get("source_snapshots") if isinstance(proposal, dict) else None
    )
    if (
        not isinstance(proposal, dict)
        or proposal.get("verification_status") != "verified"
        or not isinstance(review_snapshots, list)
    ):
        raise ValueError("civil base legislation source review is not verified")
    authority_by_source_path = {
        "/".join(urlsplit(str(authority.official_url)).path.rstrip("/").split("/")[-2:]):
        authority.authority_id
        for authority in _COMPILED.authorities
        if str(authority.official_url).startswith("https://www.ontario.ca/laws/")
    }
    for value in review_snapshots:
        if not isinstance(value, dict):
            raise ValueError("civil base legislation snapshot is invalid")
        snapshot = _raw_snapshot(value)
        source_path = urlsplit(snapshot.url).path
        marker = "/doc-search/"
        if marker not in source_path:
            continue
        authority_id = authority_by_source_path.get(source_path.split(marker, 1)[1])
        if authority_id is not None:
            raw[authority_id] = snapshot

    for path in _ONTARIO_SOURCE_MANIFESTS:
        for source in _source_values(_manifest(path), path.name):
            authority_id = source.get("authority_id")
            if not isinstance(authority_id, str):
                raise ValueError("civil legislation snapshot has no authority id")
            raw[authority_id] = _raw_snapshot(source)

    for source in _source_values(
        _manifest(_FEDERAL_SOURCE_MANIFEST),
        _FEDERAL_SOURCE_MANIFEST.name,
    ):
        authority_id = source.get("authority_id")
        xml = source.get("xml")
        index = source.get("index")
        if (
            not isinstance(authority_id, str)
            or not isinstance(xml, dict)
            or not isinstance(index, dict)
        ):
            raise ValueError("civil federal source snapshot is incomplete")
        raw[authority_id] = _raw_snapshot(xml)
        pages[authority_id] = _page_snapshot(index)
    return raw, pages


def _document_snapshots() -> dict[str, OfficialRawSnapshot]:
    snapshots: dict[str, OfficialRawSnapshot] = {}
    for path in _FORM_SOURCE_MANIFESTS:
        manifest = _manifest(path)
        documents = manifest.get("documents", [])
        if not isinstance(documents, list):
            raise ValueError(f"civil form source is invalid: {path.name}")
        for source in _source_values(manifest, path.name) if "sources" in manifest else ():
            nested = source.get("documents", [])
            if not isinstance(nested, list):
                raise ValueError(f"civil form documents are invalid: {path.name}")
            documents.extend(nested)
        for document in documents:
            if not isinstance(document, dict):
                raise ValueError(f"civil form document is invalid: {path.name}")
            snapshot = _raw_snapshot(document)
            key = _url_key(snapshot.url)
            if key in snapshots:
                raise ValueError(f"civil form source is repeated: {snapshot.url}")
            snapshots[key] = snapshot
    return snapshots


def _civil_forms_catalog_snapshot() -> OfficialRawSnapshot:
    manifest = _manifest(_FORM_SOURCE_MANIFESTS[0])
    for source in _source_values(manifest, _FORM_SOURCE_MANIFESTS[0].name):
        if source.get("key") != "rules-civil":
            continue
        url = source.get("catalog_url")
        digest = source.get("catalog_sha256")
        if isinstance(url, str) and isinstance(digest, str):
            return OfficialRawSnapshot(url, "text/html", digest)
    raise ValueError("civil Rules forms catalogue snapshot is missing")


def _special_pages() -> dict[str, OfficialPageSnapshot]:
    manifest = _manifest(_FORM_SOURCE_MANIFESTS[-1])
    values = manifest.get("pages")
    if not isinstance(values, list):
        raise ValueError("civil insolvency page snapshots are missing")
    by_url = {
        _url_key(snapshot.url): snapshot
        for value in values
        if isinstance(value, dict)
        for snapshot in (_page_snapshot(value),)
    }
    required = {
        _COMMERCIAL_FORMS_AUTHORITY: (
            "https://www.ontariocourts.ca/scj/commercial-list-forms-and-model-orders/"
        ),
        _TORONTO_BANKRUPTCY_AUTHORITY: (
            "https://www.ontariocourts.ca/scj/practice_directions/"
            "consolidated-practice-direction-toronto-region/"
        ),
    }
    try:
        return {
            authority_id: by_url[_url_key(url)]
            for authority_id, url in required.items()
        }
    except KeyError as error:
        raise ValueError("civil commercial page snapshot is missing") from error


def _url_key(url: str) -> str:
    return urldefrag(url).url.rstrip("/")


_COMPILED = compile_profile(CIVIL_PROFILE)
_CORPUS = load_civil_question_corpus(_COMPILED)
_AUTHORITY_RAW_SNAPSHOTS, _AUTHORITY_PAGE_SNAPSHOTS = _authority_snapshots()
_AUTHORITY_PAGE_SNAPSHOTS.update(_special_pages())
_DOCUMENT_SNAPSHOTS = _document_snapshots()
_CIVIL_FORMS_CATALOG_SNAPSHOT = _civil_forms_catalog_snapshot()
_QUESTIONS_BY_RESPONSE_ID = {
    f"q{index:03d}": question
    for index, question in enumerate(_CORPUS.questions, start=1)
}


def _question_spec(question: CivilQuestion) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.lane,
        audience="practitioner",
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=(
            "Reviewed current official records identify the minimum legislation, "
            "rules, directions, and forms needed to research the question."
        ),
        reviewed_on=_CORPUS.reviewed_on.isoformat(),
        research_lane=question.lane,
        partition=question.partition,
        citation_pinpoints=question.citation_pinpoints,
    )


def _source_question(question: OperationalQuestion) -> CivilQuestion:
    try:
        return _QUESTIONS_BY_RESPONSE_ID[question.scenario_id]
    except KeyError as error:
        raise ValueError(f"unknown civil response id: {question.scenario_id}") from error


def civil_page_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialPageSnapshot, ...]:
    source = _source_question(question)
    return tuple(
        dict.fromkeys(
            _AUTHORITY_PAGE_SNAPSHOTS[authority_id]
            for authority_id in source.authority_ids
            if authority_id in _AUTHORITY_PAGE_SNAPSHOTS
        )
    )


def civil_raw_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialRawSnapshot, ...]:
    source = _source_question(question)
    authority_snapshots = (
        _AUTHORITY_RAW_SNAPSHOTS[authority_id]
        for authority_id in source.authority_ids
        if authority_id in _AUTHORITY_RAW_SNAPSHOTS
    )
    document_snapshots = (
        _DOCUMENT_SNAPSHOTS[key]
        for url in question.official_source_urls
        if (key := _url_key(url)) in _DOCUMENT_SNAPSHOTS
    )
    catalog_snapshots = (
        (_CIVIL_FORMS_CATALOG_SNAPSHOT,)
        if _CIVIL_FORMS_AUTHORITY in source.authority_ids
        else ()
    )
    return tuple(
        dict.fromkeys(
            (*authority_snapshots, *catalog_snapshots, *document_snapshots)
        )
    )


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=CIVIL_BENCHMARK_VERSION,
    corpus_version=_CORPUS.version,
    description=(
        "Compare MCP and live-web retrieval over the composed Ontario civil "
        "procedure question bank."
    ),
    temporary_prefix="ontario-civil-composed-retrieval-",
    questions=tuple(_question_spec(question) for question in _CORPUS.questions),
    evaluator_files=(
        "benchmark_scoring.py",
        "civil_question_bank.yaml",
        "civil_question_corpus.py",
        "civil_research_benchmark.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
    ),
    source=CIVIL_PROFILE,
    rules_identity=ELAWS_RULES_IDENTITY,
    rules_catalog_sha256=RULES_CATALOG_SHA256,
    rules_content_sha256=RULES_CONTENT_SHA256,
    page_snapshots=civil_page_snapshots,
    raw_snapshots=civil_raw_snapshots,
    source_references_are_exhaustive=False,
)


def civil_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_civil_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def civil_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def civil_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_civil_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_civil_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

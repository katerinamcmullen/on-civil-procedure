from __future__ import annotations

import re
from pathlib import Path

from ontario_civil_procedure._artifacts import (
    canonical_bytes,
    digest,
    read_canonical_json,
)
from ontario_civil_procedure._elaws import ELAWS_CURRENCY_URL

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
from .source_led_question_corpus import (
    SOURCE_LED_CORPUS_VERSION,
    SOURCE_LED_QUESTIONS,
    SourceLedQuestion,
)
from .source_snapshots import (
    CARRIAGE_MODEL_ORDER_RAW_SHA256,
    CARRIAGE_MODEL_ORDER_URL,
    DOCX_CONTENT_TYPE,
    FORM_76A_RAW_SHA256,
    FORM_76A_URL,
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_URL,
)

SOURCE_LED_BENCHMARK_VERSION = "source-led-retrieval-v3.9"
SOURCE_LED_REVIEWED_ON = "2026-08-29"
ROOT = Path(__file__).parents[1]
_LEGISLATION_REVIEW = (
    ROOT
    / "data"
    / "ontario"
    / "ontario-civil-procedure-v1"
    / "manifests"
    / "source-review-legislation-v1.json"
)


def _question_spec(question: SourceLedQuestion) -> ReviewedRetrievalQuestion:
    return ReviewedRetrievalQuestion(
        scenario_id=question.scenario_id,
        topic=question.task_family,
        audience="practitioner",
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        rationale=(
            "Reviewed current official sources identify the minimum records "
            "needed to research the scenario."
        ),
        reviewed_on=SOURCE_LED_REVIEWED_ON,
        research_lane=question.research_lane,
    )


def _legislation_raw_snapshots() -> tuple[OfficialRawSnapshot, ...]:
    approval = read_canonical_json(_LEGISLATION_REVIEW)
    if (
        approval.get("schema_version") != "source-review-approval-v1"
        or approval.get("record_kind") != "approval"
        or approval.get("family_id") != "legislation-catalogue"
    ):
        raise ValueError("retained legislation source review is invalid")
    proposal = approval.get("proposal")
    semantic_diff = approval.get("semantic_diff")
    if not isinstance(proposal, dict) or not isinstance(semantic_diff, dict):
        raise ValueError("retained legislation source review is incomplete")
    if approval.get("proposal_digest") != digest(
        canonical_bytes({"proposal": proposal, "semantic_diff": semantic_diff})
    ):
        raise ValueError("retained legislation source review digest differs")
    values = proposal.get("source_snapshots")
    if not isinstance(values, list) or len(values) != 11:
        raise ValueError("retained legislation source snapshots are incomplete")
    snapshots = tuple(
        snapshot
        for value in values
        if (snapshot := _raw_snapshot(value)).url != ELAWS_CURRENCY_URL
    )
    if len(snapshots) != 10:
        raise ValueError("retained substantive legislation snapshots are incomplete")
    if len({snapshot.url for snapshot in snapshots}) != len(snapshots):
        raise ValueError("retained legislation source snapshots are duplicated")
    return snapshots


def _raw_snapshot(value: object) -> OfficialRawSnapshot:
    if not isinstance(value, dict):
        raise ValueError("retained legislation source snapshot is invalid")
    requested_url = value.get("requested_url")
    final_url = value.get("final_url")
    redirects = value.get("redirect_urls")
    content_type = value.get("content_type")
    raw_sha256 = value.get("raw_sha256")
    raw_byte_length = value.get("raw_byte_length")
    if (
        not isinstance(requested_url, str)
        or not requested_url.startswith("https://www.ontario.ca/laws/api/v2/")
        or final_url != requested_url
        or redirects != []
        or content_type != "application/json"
        or not isinstance(raw_sha256, str)
        or re.fullmatch(r"[0-9a-f]{64}", raw_sha256) is None
        or not isinstance(raw_byte_length, int)
        or isinstance(raw_byte_length, bool)
        or raw_byte_length <= 0
    ):
        raise ValueError("retained legislation source snapshot is invalid")
    return OfficialRawSnapshot(requested_url, content_type, raw_sha256)


_OFFICIAL_RAW_SNAPSHOTS = (
    *_legislation_raw_snapshots(),
    OfficialRawSnapshot(FORM_76A_URL, DOCX_CONTENT_TYPE, FORM_76A_RAW_SHA256),
    OfficialRawSnapshot(
        CARRIAGE_MODEL_ORDER_URL,
        DOCX_CONTENT_TYPE,
        CARRIAGE_MODEL_ORDER_RAW_SHA256,
    ),
)


_SUITE = ReviewedRetrievalSuite(
    benchmark_version=SOURCE_LED_BENCHMARK_VERSION,
    corpus_version=SOURCE_LED_CORPUS_VERSION,
    description=(
        "Compare MCP and live-web retrieval over the source-led development "
        "questions."
    ),
    temporary_prefix="ontario-source-led-v3-9-",
    questions=tuple(_question_spec(question) for question in SOURCE_LED_QUESTIONS),
    evaluator_files=(
        "benchmark_scoring.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "reviewed_retrieval_suite.py",
        "source_evaluation.py",
        "source_led_question_corpus.py",
        "source_led_research_benchmark.py",
        "source_snapshots.py",
    ),
    static_page_snapshots=(
        OfficialPageSnapshot(
            PROVINCIAL_PRACTICE_DIRECTION_URL,
            PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
        ),
    ),
    official_raw_snapshots=_OFFICIAL_RAW_SNAPSHOTS,
    source_references_are_exhaustive=False,
)


def source_led_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    return _SUITE.runtime_questions(case_ids)


def expected_source_led_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    return _SUITE.expected(case_ids)


def source_led_comparison(case_id: str) -> McpWebComparison:
    return _SUITE.comparison(case_id)


def source_led_evaluator_metadata() -> dict[str, str]:
    return _SUITE.evaluator_metadata()


def run_source_led_comparison(argv: list[str] | None = None) -> int:
    return _SUITE.run(argv)


def main(argv: list[str] | None = None) -> int:
    return run_source_led_comparison(argv)


if __name__ == "__main__":
    raise SystemExit(main())

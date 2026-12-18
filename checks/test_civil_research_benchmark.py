from pathlib import Path
from urllib.parse import urldefrag

from agent_checks.civil_question_corpus import load_civil_question_corpus
from agent_checks.civil_research_benchmark import (
    civil_comparison,
    civil_questions,
    expected_civil_benchmark,
)
from agent_checks.civil_retrieval_coverage import CIVIL_PROFILE
from agent_checks.codex import McpResult
from agent_checks.operational_research_benchmark import operational_mcp_evidence
from ontario_civil_procedure import Registry, compile_profile, get_authority
from ontario_civil_procedure._elaws import ELAWS_RULES_IDENTITY


def _url_key(url: str) -> str:
    return urldefrag(url).url.rstrip("/")


def test_civil_benchmark_binds_questions_to_the_composed_release() -> None:
    corpus = load_civil_question_corpus(compile_profile(CIVIL_PROFILE))
    runtime_questions = civil_questions()
    expected = expected_civil_benchmark()

    assert len(corpus.questions) == len(runtime_questions) == 64
    assert len(expected.common.results) == 64

    page_urls: set[str] = set()
    raw_urls: set[str] = set()
    for source_question, runtime_question in zip(
        corpus.questions,
        runtime_questions,
        strict=True,
    ):
        comparison = civil_comparison(source_question.scenario_id)
        assert comparison.release_source == CIVIL_PROFILE
        assert comparison.rules_identity == ELAWS_RULES_IDENTITY
        page_urls.update(snapshot.url for snapshot in comparison.official_page_snapshots)
        raw_urls.update(snapshot.url for snapshot in comparison.official_raw_snapshots)

        direct_sources = {
            _url_key(url)
            for url in runtime_question.official_source_urls
            if "ontariocourtforms.on.ca/" in url
            or "ised-isde.canada.ca/" in url
            or "ontariocourts.ca/" in url
        }
        bound_sources = {
            _url_key(snapshot.url)
            for snapshot in comparison.official_page_snapshots
        } | {
            _url_key(snapshot.url)
            for snapshot in comparison.official_raw_snapshots
        }
        assert direct_sources <= bound_sources

    assert page_urls
    assert raw_urls


def test_civil_form_text_uses_the_public_rules_forms_source_name() -> None:
    expected = expected_civil_benchmark(("civil-core-01",))
    references = next(iter(expected.common.results.values())).source_references

    assert {
        reference.source for reference in references if reference.pinpoint.startswith("Form")
    } == {"Rules of Civil Procedure Forms"}
    assert {reference.pinpoint for reference in references if reference.pinpoint.startswith("Form")} == {
        "Form 14C",
        "Form 14D",
    }


def test_same_numbered_forms_resolve_within_their_source_catalogue() -> None:
    expected = expected_civil_benchmark(("civil-access-02",))

    assert expected.required_form_ids == frozenset(
        {"form.catalog-fee-waiver-4-2023-01-01"}
    )


def test_civil_bank_keeps_an_explicit_form_version_strict() -> None:
    expected = expected_civil_benchmark(("civil-core-05",))
    references = next(iter(expected.common.results.values())).source_references
    comparison = civil_comparison("civil-core-05")

    assert any(
        reference.pinpoint
        == "Form 53 — Acknowledgment of Expert's Duty — version 2026-06-01"
        for reference in references
    )
    assert any(
        snapshot.url
        == "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
        for snapshot in comparison.official_raw_snapshots
    )


def test_civil_evidence_accepts_a_parent_containing_the_exact_required_text(
    ontario_registry: Path,
) -> None:
    expected = expected_civil_benchmark(("civil-restructuring-02",))
    required_child = (
        "provision.companies-creditors-arrangement-act.section-23."
        "subsection-1.paragraph-f"
    )
    containing_parent = (
        "provision.companies-creditors-arrangement-act.section-23.subsection-1"
    )
    assert containing_parent in dict(expected.acceptable_evidence_ids)[required_child]

    with Registry.open(ontario_registry) as registry:
        results = (
            McpResult(
                get_authority(
                    registry,
                    "authority.companies-creditors-arrangement-act",
                    provision_ids=(
                        "provision.companies-creditors-arrangement-act."
                        "section-11-7.subsection-1",
                        containing_parent,
                    ),
                ).model_dump(mode="json")
            ),
            McpResult(
                get_authority(
                    registry,
                    "authority.companies-creditors-arrangement-regulations",
                    provision_ids=(
                        "provision.companies-creditors-arrangement-regulations."
                        "section-9",
                        "provision.companies-creditors-arrangement-regulations."
                        "schedule.form-1",
                    ),
                ).model_dump(mode="json")
            ),
        )

    evidence = operational_mcp_evidence(expected, results)
    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]
    assert containing_parent in evidence["satisfying_alternative_ids"][
        required_child
    ]


def test_civil_form_content_is_typed_evidence_for_its_reviewed_form(
    ontario_registry: Path,
) -> None:
    expected = expected_civil_benchmark(("civil-estates-02",))
    form_id = "form.catalog-rules-civil-estates-74p-2021-09-01"
    content_id = (
        "provision.ontario-rules-civil-estate-form-content."
        "74p-2021-09-01.part-001"
    )
    assert content_id in dict(expected.acceptable_evidence_ids)[form_id]

    with Registry.open(ontario_registry) as registry:
        results = (
            McpResult(
                get_authority(
                    registry,
                    "authority.rules-of-civil-procedure",
                    provision_ids=(
                        "provision.rules-74.03.subrule-1",
                        "provision.rules-74.03.subrule-3",
                    ),
                ).model_dump(mode="json")
            ),
            McpResult(
                get_authority(
                    registry,
                    "authority.ontario-rules-civil-estate-form-content",
                    provision_ids=(content_id,),
                ).model_dump(mode="json")
            ),
        )

    evidence = operational_mcp_evidence(expected, results)
    assert evidence["complete"] is True
    assert evidence["forms"]["found"] == 1
    assert evidence["required_records_found"] == evidence["required_records_total"]
    assert evidence["satisfying_alternative_ids"][form_id] == [content_id]

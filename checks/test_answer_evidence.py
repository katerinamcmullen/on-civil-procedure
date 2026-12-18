from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_checks.answer_evidence import AnswerEvidenceIndex
from agent_checks.answer_holdout import load_answer_holdout
from agent_checks.answer_quality import judge_prompt
from ontario_civil_procedure import compile_profile
from ontario_civil_procedure.model import CompiledRelease


@pytest.fixture(scope="module")
def release() -> CompiledRelease:
    return compile_profile(Path("data/profiles/ontario-civil-procedure-v1.yaml"))


def test_additional_primary_citation_supplies_fee_waiver_eligibility(
    release: CompiledRelease,
) -> None:
    holdout = load_answer_holdout(
        Path("agent_checks/ordinary_civil_questions.yaml"),
        Path("agent_checks/ordinary_civil_oracles.yaml"),
        releases={"ontario_civil": release},
    )
    case = next(case for case in holdout.cases if case.scenario_id == "ordinary-05")
    answer = {
        "sources": [
            {
                "title": "Fee Waiver, O. Reg. 2/05",
                "url": "https://www.ontario.ca/laws/regulation/050002",
                "pinpoint": "Section 2(1)(b)",
            }
        ]
    }
    evidence = AnswerEvidenceIndex(release).resolve(
        case.required_provision_ids, [answer]
    )
    prompt = judge_prompt(
        case,
        case,
        {"results": [{"answer": "An approved legal-aid application may qualify."}]},
        release=release,
        source_provision_ids=tuple(evidence["provision_ids"]),
    )
    material = json.loads(
        prompt.split("REVIEWED OFFICIAL PROVISIONS:\n", 1)[1].split("\n\n", 1)[0]
    )
    regulation = next(
        source for source in material if source["pinpoint"] == "section 2"
    )
    assert "Legal Aid Ontario has approved the application" in regulation["text"]
    assert regulation["official_url"] == answer["sources"][0]["url"]


def test_pair_evidence_is_symmetric_and_retains_wrong_pinpoint_context(
    release: CompiledRelease,
) -> None:
    index = AnswerEvidenceIndex(release)
    answers = [
        {
            "sources": [
                {
                    "title": "Rules of Civil Procedure",
                    "url": "https://www.ontario.ca/laws/regulation/900194",
                    "pinpoint": pinpoint,
                }
            ]
        }
        for pinpoint in ("Rules 63.01(4)–(5)", "Rule 63.03(1)")
    ]
    evidence = index.resolve([], answers)
    assert evidence == index.resolve([], reversed(answers))
    texts = "\n".join(
        index.provisions[value].text or "" for value in evidence["provision_ids"]
    )
    assert "co-operative" in texts
    assert "default judgment" in texts
    assert "sheriff" in texts
    assert any(
        "63.01(4)" in citation["pinpoint"]
        for citation in evidence["citation_resolution"]
    )


def test_claimed_title_cannot_resolve_a_foreign_url_to_ontario_text(
    release: CompiledRelease,
) -> None:
    evidence = AnswerEvidenceIndex(release).resolve(
        [],
        [
            {
                "sources": [
                    {
                        "title": "Rules of Civil Procedure",
                        "url": "https://www.vermontjudiciary.org/civil",
                        "pinpoint": "Rule 63.01",
                    }
                ]
            }
        ],
    )
    assert evidence["provision_ids"] == []
    assert evidence["citation_resolution"][0]["context_root_ids"] == []


def test_filing_context_includes_the_cross_referenced_portal_rule(
    release: CompiledRelease,
) -> None:
    index = AnswerEvidenceIndex(release)
    evidence = index.resolve(
        [],
        [
            {
                "sources": [
                    {
                        "title": "Rules of Civil Procedure",
                        "url": "https://www.ontario.ca/laws/regulation/900194",
                        "pinpoint": "Rule 4.05.2",
                    }
                ]
            }
        ],
    )
    texts = {
        index.provisions[value].pinpoint: index.provisions[value].text
        for value in evidence["provision_ids"]
    }
    assert "A statement of defence (Form 18A)" in (texts["rule 4.05.1"] or "")
    assert "do not apply" in (texts["rule 4.05.2"] or "")


def test_inline_citation_supplies_the_official_time_computation_rule(
    release: CompiledRelease,
) -> None:
    index = AnswerEvidenceIndex(release)
    evidence = index.resolve(
        [],
        [
            {
                "answer": (
                    "Check [Rule 3.01(1)]"
                    "(https://www.ontario.ca/laws/regulation/900194#BK29). "
                    "A claimed [Ontario rule 63.01]"
                    "(https://www.vermontjudiciary.org/civil) is not Ontario text."
                ),
                "sources": [],
            }
        ],
    )
    texts = "\n".join(
        index.provisions[value].text or "" for value in evidence["provision_ids"]
    )
    assert "excluding the day on which the first event happens" in texts
    assert "where the time for doing an act expires on a holiday" in texts
    assert any(
        citation["url"] == "https://www.vermontjudiciary.org/civil"
        and citation["context_root_ids"] == []
        for citation in evidence["citation_resolution"]
    )


@pytest.mark.parametrize(
    ("pinpoint", "expected_roots"),
    [
        (
            "Rules 1.03 (“timetable”), 3.02(1), 3.02(2), 3.02(4), and 3.04(1)–(3)",
            {"rule 1.03", "rule 3.02", "rule 3.04"},
        ),
        (
            'rr. 30.01 ("document, including 99.99"), 30.02(1)–(2), and r. 31.03',
            {"rule 30.01", "rule 30.02", "rule 31.03"},
        ),
        (
            "Rules 31.07 (‘answer after 20 days (see 99.99)’)–.09",
            {"rule 31.07", "rule 31.08", "rule 31.09"},
        ),
        (
            'Rules 1.03 ("99.99"), 3.01 ("1 and 2")',
            {"rule 1.03", "rule 3.01"},
        ),
    ],
)
def test_annotated_rule_groups_supply_each_named_root_without_annotation_numbers(
    release: CompiledRelease,
    pinpoint: str,
    expected_roots: set[str],
) -> None:
    index = AnswerEvidenceIndex(release)
    evidence = index.resolve(
        [],
        [
            {
                "sources": [
                    {
                        "title": "Rules of Civil Procedure",
                        "url": "https://www.ontario.ca/laws/regulation/900194",
                        "pinpoint": pinpoint,
                    }
                ]
            }
        ],
    )
    citation = evidence["citation_resolution"][0]
    assert {
        index.provisions[value].pinpoint for value in citation["context_root_ids"]
    } == expected_roots
    assert evidence["citations_needing_review"] == []


def test_incomplete_and_unknown_citations_remain_visible_for_source_review(
    release: CompiledRelease,
) -> None:
    index = AnswerEvidenceIndex(release)
    sources = [
        {
            "title": "Rules of Civil Procedure",
            "url": "https://www.ontario.ca/laws/regulation/900194",
            "pinpoint": pinpoint,
        }
        for pinpoint in ("Rules 3.01 and 99.99", "Rules 3.01 and unidentified 4.99")
    ]
    sources.append(
        {
            "title": "Rules of Civil Procedure",
            "url": "https://example.org/rules",
            "pinpoint": "Rule 3.01",
        }
    )
    evidence = index.resolve([], [{"sources": sources}])
    review = {c["pinpoint"]: c for c in evidence["citations_needing_review"]}
    assert len(review) == 3
    partial = review["Rules 3.01 and 99.99"]
    assert partial["unresolved_rule_members"] == ["99.99"]
    assert [
        index.provisions[value].pinpoint for value in partial["context_root_ids"]
    ] == ["rule 3.01"]
    assert (
        "rule_group_not_parsed"
        in review["Rules 3.01 and unidentified 4.99"]["review_reasons"]
    )
    assert review["Rule 3.01"]["review_reasons"] == ["authority_not_found"]

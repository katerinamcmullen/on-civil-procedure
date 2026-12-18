from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(issue_id=issue_id, query=query, max_adjacent_rooms=10),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_ids", "proposition_ids", "fragments"),
    (
        (
            "For Rule 43 interpleader, does property include a debt, who are "
            "claimants, and when may a neutral holder or Rule 60.13 claimant seek relief?",
            "issue.interpleader-property-claimants-and-availability",
            {"provision.rules-43.01", "provision.rules-43.02"},
            {
                "proposition.interpleader-property-means-personal-property-and-"
                "includes-debt",
                "proposition.interpleader-claimants-depend-on-ordinary-or-"
                "enforcement-route",
                "proposition.neutral-holder-interpleader-needs-adverse-claims-"
                "limited-interest-and-disposition-willingness",
                "proposition.eligible-rule-60-13-claimant-may-seek-interpleader-order",
            },
            ("includes a debt", "at least two", "every creditor"),
        ),
        (
            "When does interpleader use an application versus a motion, what "
            "must the notice and affidavit contain, and where is an enforcement "
            "claimant's motion brought?",
            "issue.interpleader-application-motion-and-evidence",
            {"provision.rules-43.03"},
            {
                "proposition.interpleader-uses-application-before-proceeding-"
                "and-motion-after-commencement",
                "proposition.interpleader-notice-requires-claimants-to-attend-"
                "and-substantiate",
                "proposition.general-interpleader-affidavit-identifies-property-"
                "claimants-neutrality-and-willingness",
                "proposition.enforcement-interpleader-uses-noticed-motion-in-"
                "writ-proceeding",
            },
            (
                "naming claimants as respondents",
                "lack of collusion",
                "where the writ issued",
            ),
        ),
    ),
)
def test_rule_43_foundation_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_ids: set[str],
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == provision_ids
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_43_01_to_43_03_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(
            confirm_rule(registry, f"43.0{number}") for number in range(1, 4)
        )

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)

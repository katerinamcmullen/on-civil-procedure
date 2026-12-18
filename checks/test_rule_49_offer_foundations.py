from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

SCOPE = "issue.settlement-offer-scope-and-claims"
TIMING = "issue.settlement-offer-timing-withdrawal-and-expiry"
DISCLOSURE = "issue.settlement-offer-without-prejudice-and-court-disclosure"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "Can an applicant offer a respondent settlement of one claim in an "
            "application, and how does Rule 49 reach motions and related claims?",
            SCOPE,
            {
                "provision.rules-49.01",
                "provision.rules-49.01.1",
                "provision.rules-49.02",
            },
            ("respondent", "necessary modifications", "one or more claims"),
        ),
        (
            "Can an offer be made less than seven days before hearing, withdrawn "
            "in writing, expire at a stated time, or be accepted after disposal?",
            TIMING,
            {"provision.rules-49.03", "provision.rules-49.04"},
            (
                "less than seven days",
                "written notice",
                "deemed withdrawn",
                "cannot be accepted",
            ),
        ),
        (
            "Is an offer without prejudice, may a pleading mention it, and when "
            "can an unaccepted offer be disclosed or filed with the court?",
            DISCLOSURE,
            {"provision.rules-49.05", "provision.rules-49.06"},
            ("without prejudice", "no pleading", "non-cost relief"),
        ),
    ),
)
def test_rule_49_foundation_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provisions: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == provisions
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.context
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_49_offer_foundation_journey_reaches_timing_disclosure_and_context(
    ontario_registry: Path,
) -> None:
    time = "issue.computation-and-extension-of-time"
    pleadings = "issue.pleading-material-facts-law-alternatives-and-notice"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SCOPE, max_depth=2)

    assert {SCOPE, TIMING, DISCLOSURE, time, pleadings} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (SCOPE, PalaceRelation.PREREQUISITE_FOR, TIMING) in edges
    assert (TIMING, PalaceRelation.PREREQUISITE_FOR, DISCLOSURE) in edges
    assert (TIMING, PalaceRelation.AFFECTS, time) in edges
    assert (DISCLOSURE, PalaceRelation.AFFECTS, pleadings) in edges
    assert {
        "provision.rules-3.01",
        "provision.rules-25.06",
        "provision.rules-49.01",
        "provision.rules-49.01.1",
        "provision.rules-49.02",
        "provision.rules-49.03",
        "provision.rules-49.04",
        "provision.rules-49.05",
        "provision.rules-49.06",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_49_offer_foundation_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("49.01", "49.01.1", "49.02", "49.03", "49.04", "49.05", "49.06")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.context
        for result in results.values()
    )

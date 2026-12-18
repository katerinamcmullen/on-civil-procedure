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

ELIGIBILITY = "issue.trial-set-down-eligibility"
CONTENT = "issue.trial-record-content-certificate-and-updates"
SERVICE = "issue.trial-record-service-filing-and-transfer"
PLACEMENT = "issue.trial-list-placement-readiness-and-progression"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "Who may set an action down after pleadings close when ready and "
            "not in default, including counterclaims and crossclaims?",
            ELIGIBILITY,
            {"provision.rules-48.01"},
            ("after pleadings close", "not in default", "counterclaims"),
        ),
        (
            "What ordered documents and lawyer certificate belong in a trial "
            "record, and what later material must be added before trial?",
            CONTENT,
            {"provision.rules-48.03"},
            (
                "lawyer certificate",
                "conference orders and reports",
                "undefended action",
            ),
        ),
        (
            "How is a defended or undefended action set down, what extra trial "
            "record service applies to a third-party claim, and how is the file "
            "sent to another trial place?",
            SERVICE,
            {"provision.rules-48.02"},
            (
                "forthwith filing",
                "main-action plaintiff",
                "transmission of the court file",
            ),
        ),
        (
            "What happens when the registrar places a set-down action on the "
            "appropriate list and the action is reached for trial?",
            PLACEMENT,
            {"provision.rules-48.05", "provision.rules-48.07"},
            (
                "appropriate trial list",
                "deemed ready",
                "unless a judge orders otherwise",
            ),
        ),
    ),
)
def test_rule_48_set_down_queries_retrieve_then_ground(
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
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_48_set_down_journey_reaches_consequences_and_existing_context(
    ontario_registry: Path,
) -> None:

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ELIGIBILITY, max_depth=3)

    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (ELIGIBILITY, PalaceRelation.PREREQUISITE_FOR, CONTENT) in edges
    assert (CONTENT, PalaceRelation.PREREQUISITE_FOR, SERVICE) in edges
    assert (SERVICE, PalaceRelation.PREREQUISITE_FOR, PLACEMENT) in edges
    assert {
        "provision.rules-25.05",
        "provision.rules-29.08",
        "provision.rules-46.01",
        "provision.rules-47.01",
        "provision.rules-48.01",
        "provision.rules-48.02",
        "provision.rules-48.03",
        "provision.rules-48.04-1",
        "provision.rules-48.05",
        "provision.rules-48.07",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_48_set_down_foundation_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("48.01", "48.02", "48.03", "48.04", "48.05", "48.07")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in results.values()
    )

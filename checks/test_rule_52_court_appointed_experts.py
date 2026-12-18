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

APPOINTMENT = "issue.court-appointed-expert-appointment-and-remuneration"
REPORT = "issue.court-appointed-expert-report-and-trial-use"


@pytest.mark.parametrize(
    ("query", "issue_id", "fragments"),
    (
        (
            "When may a judge appoint an independent expert on a party motion "
            "or on their own initiative, how is the expert selected and "
            "instructed, and who sets remuneration or security?",
            APPOINTMENT,
            ("at any time", "agreed on by the parties", "just security"),
        ),
        (
            "What must a court-appointed expert report contain, who receives "
            "it, is it trial evidence, may the expert be cross-examined, and "
            "how is final payment liability reconciled?",
            REPORT,
            ("registrar sends a copy", "filed as evidence", "indemnified"),
        ),
    ),
)
def test_rule_52_court_expert_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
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

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-52.03"
    }
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_52_court_expert_journey_reuses_property_report_and_reference_rooms(
    ontario_registry: Path,
) -> None:
    property_inspection = "issue.property-inspection-order"
    party_experts = "issue.expert-reports-and-testimony"
    reference = "issue.reference-evidence-and-reporting"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, APPOINTMENT, max_depth=1)

    assert {APPOINTMENT, REPORT, property_inspection, party_experts, reference} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (APPOINTMENT, PalaceRelation.PREREQUISITE_FOR, REPORT),
        (APPOINTMENT, PalaceRelation.AFFECTS, property_inspection),
        (REPORT, PalaceRelation.AFFECTS, party_experts),
        (REPORT, PalaceRelation.AFFECTS, reference),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-32.01",
        "provision.rules-52.03",
        "provision.rules-53.03",
        "provision.rules-55.02",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_52_03_has_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = confirm_rule(registry, "52.03")

    assert {APPOINTMENT, REPORT} <= set(result.issue_ids)
    assert result.propositions.governing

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

ATTENDANCE = "issue.pretrial-attendance-authority-and-agenda"
ORDERS = "issue.pretrial-orders-timetable-and-binding-effect"
REPORT = "issue.pretrial-report-certification-and-lawyer-undertaking"
CONFIDENTIALITY = "issue.pretrial-confidentiality-and-presiding-judge-separation"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "Who attends with settlement authority at pre-trial, and which settlement, "
            "admissions, expert, separate-hearing, and reference topics are considered?",
            ATTENDANCE,
            {"provision.rules-50.05", "provision.rules-50.06"},
            ("lawyers must appear", "reachable by telephone", "issue simplification"),
        ),
        (
            "If pre-trial does not settle, what timetable, adjournment, case "
            "conference, or conduct orders can be made and when do they bind?",
            ORDERS,
            {"provision.rules-50.07"},
            ("regional direction", "prevent injustice", "application record"),
        ),
        (
            "What goes in the pre-trial report, who certifies understanding and "
            "readiness, and what must the lawyer undertake to tell the client?",
            REPORT,
            {"provision.rules-50.08"},
            ("anticipated hearing length", "acknowledged", "undertake"),
        ),
        (
            "Can conference statements reach the hearing judge, can the pre-trial "
            "judge preside with consent, and can the hearing judge hold a conference?",
            CONFIDENTIALITY,
            {"provision.rules-50.09", "provision.rules-50.10"},
            ("rule 50.07 order", "written consent", "without becoming disqualified"),
        ),
    ),
)
def test_rule_50_conduct_queries_retrieve_then_ground(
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


def test_rule_50_conduct_journey_reaches_orders_report_and_reused_procedure(
    ontario_registry: Path,
) -> None:
    experts = "issue.expert-reports-and-testimony"
    separate = "issue.separate-issue-hearing"
    reference = "issue.directing-a-reference"
    timetable = "issue.timetable-amendment-and-noncompliance"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ATTENDANCE, max_depth=3)

    assert {
        ATTENDANCE,
        ORDERS,
        REPORT,
        CONFIDENTIALITY,
        experts,
        separate,
        reference,
        timetable,
        "issue.case-management-conferences",
        "issue.summary-judgment-trial-management-payment-and-security-directions",
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (ATTENDANCE, PalaceRelation.PREREQUISITE_FOR, ORDERS) in edges
    assert (ORDERS, PalaceRelation.PREREQUISITE_FOR, REPORT) in edges
    assert (REPORT, PalaceRelation.PREREQUISITE_FOR, CONFIDENTIALITY) in edges
    assert (ATTENDANCE, PalaceRelation.AFFECTS, reference) in edges
    assert (ORDERS, PalaceRelation.AFFECTS, timetable) in edges
    assert {
        "provision.rules-3.04",
        "provision.rules-6.1.01",
        "provision.rules-20.05",
        "provision.rules-50.05",
        "provision.rules-50.06",
        "provision.rules-50.07",
        "provision.rules-50.08",
        "provision.rules-50.09",
        "provision.rules-50.10",
        "provision.rules-53.03",
        "provision.rules-54.01",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_50_conduct_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("50.05", "50.06", "50.07", "50.08", "50.09", "50.10")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in results.values()
    )

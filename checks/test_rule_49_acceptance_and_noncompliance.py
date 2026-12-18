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

ACCEPTANCE = "issue.settlement-offer-acceptance-payment-and-costs"
DISABILITY = "issue.settlement-offer-disability-approval"
NONCOMPLIANCE = "issue.accepted-settlement-offer-noncompliance-remedies"


@pytest.mark.parametrize(
    ("query", "issue_id", "provision", "fragments"),
    (
        (
            "Can the original offer be accepted after rejection or a counteroffer, "
            "how do payment into court and silent costs work, and can terms enter judgment?",
            ACCEPTANCE,
            "provision.rules-49.07",
            (
                "unaccepted counter-offer",
                "payment into court",
                "does not dispose of costs",
                "judgment",
            ),
        ),
        (
            "May a party under disability make withdraw or accept an offer, and "
            "when is judge approval needed before acceptance is binding?",
            DISABILITY,
            "provision.rules-49.08",
            ("make, withdraw, and accept", "not binding", "rule 7.08 approval"),
        ),
        (
            "If a party breaches an accepted settlement offer, may the other "
            "party seek judgment from a judge or continue the proceeding?",
            NONCOMPLIANCE,
            "provision.rules-49.09",
            (
                "move to a judge",
                "continue the proceeding",
                "no offer had been accepted",
            ),
        ),
    ),
)
def test_rule_49_acceptance_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision: str,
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

    assert {item.provision_id for item in packet.provisions} == {provision}
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_49_acceptance_journey_reuses_payment_approval_costs_and_judgment(
    ontario_registry: Path,
) -> None:
    payment = "issue.payment-into-court-notice-receipts-and-legacy-transfer"
    approval = "issue.settlement-approval-for-party-under-disability"
    costs = "issue.motion-and-settlement-costs"
    judgment = "issue.judgment-orders-and-costs"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ACCEPTANCE, max_depth=1)

    assert {
        ACCEPTANCE,
        DISABILITY,
        NONCOMPLIANCE,
        payment,
        approval,
        costs,
        judgment,
        "issue.motions-and-applications",
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (DISABILITY, PalaceRelation.EXCEPTION_TO, ACCEPTANCE) in edges
    assert (ACCEPTANCE, PalaceRelation.PREREQUISITE_FOR, NONCOMPLIANCE) in edges
    assert (ACCEPTANCE, PalaceRelation.AFFECTS, payment) in edges
    assert (DISABILITY, PalaceRelation.AFFECTS, approval) in edges
    assert {
        "provision.rules-7.08",
        "provision.rules-49.07",
        "provision.rules-49.08",
        "provision.rules-49.09",
        "provision.rules-57.03",
        "provision.rules-57.04",
        "provision.rules-72.02",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_49_acceptance_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("49.07", "49.08", "49.09")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(result.propositions.governing for result in results.values())

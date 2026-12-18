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
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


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
    ("query", "issue_id", "proposition_ids", "fragments"),
    (
        (
            "Can an interpleader court deposit, sell, or pay property into "
            "court, extinguish stakeholder liability after compliance, and pay "
            "stakeholder costs from the proceeds?",
            "issue.interpleader-stakeholder-property-and-liability-relief",
            {
                "proposition.interpleader-court-may-order-property-deposit-"
                "sale-or-payment-into-court",
                "proposition.compliance-with-interpleader-property-order-may-"
                "extinguish-stakeholder-liability",
                "proposition.interpleader-stakeholder-costs-may-be-paid-from-"
                "property-or-proceeds",
            },
            ("specified proceeding", "extinguishes", "property or its proceeds"),
        ),
        (
            "How may an interpleader order add claimants, direct a trial, decide "
            "pure law or rights summarily, bar a nonattending claimant, stay a "
            "property proceeding, or transfer a genuine issue to a judge?",
            "issue.interpleader-claim-resolution-and-judge-route",
            {
                "proposition.interpleader-order-may-restructure-parties-or-"
                "direct-defined-issue-trial",
                "proposition.interpleader-court-may-decide-pure-law-or-requested-"
                "summary-rights-route",
                "proposition.absent-or-noncompliant-interpleader-claimant-may-"
                "be-barred-with-interclaimant-rights-preserved",
                "proposition.interpleader-court-may-stay-property-proceeding-"
                "or-make-other-just-order",
                "proposition.associate-judge-must-adjourn-genuine-interpleader-"
                "issue-to-judge",
            },
            ("without an issue trial", "without affecting rights", "associate judge"),
        ),
    ),
)
def test_rule_43_disposition_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-43.04"
    }
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_interpleader_journey_branches_through_disposition_and_existing_rules(
    ontario_registry: Path,
) -> None:
    availability = "issue.interpleader-property-claimants-and-availability"
    procedure = "issue.interpleader-application-motion-and-evidence"
    stakeholder = "issue.interpleader-stakeholder-property-and-liability-relief"
    resolution = "issue.interpleader-claim-resolution-and-judge-route"
    sheriff = "issue.sheriff-property-claim-interpleader-route"
    payment = "issue.payment-into-court-documents-direction-and-receipt"
    parties = "issue.parties-and-joinder"
    trial = "issue.trial-and-evidence"
    stay = "issue.stay-effect-and-enforcement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, availability, max_depth=2)

    assert {
        availability,
        procedure,
        stakeholder,
        resolution,
        sheriff,
        payment,
        parties,
        trial,
        stay,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (availability, PalaceRelation.PREREQUISITE_FOR, procedure),
        (availability, PalaceRelation.AFFECTS, sheriff),
        (procedure, PalaceRelation.PREREQUISITE_FOR, stakeholder),
        (procedure, PalaceRelation.PREREQUISITE_FOR, resolution),
        (stakeholder, PalaceRelation.AFFECTS, payment),
        (resolution, PalaceRelation.AFFECTS, parties),
        (resolution, PalaceRelation.AFFECTS, trial),
        (resolution, PalaceRelation.AFFECTS, stay),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-43.01",
        "provision.rules-43.02",
        "provision.rules-43.03",
        "provision.rules-43.04",
        "provision.rules-60.13",
        "provision.rules-63.03",
        "provision.rules-72.02",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_43_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("43")
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        )

    assert len(results) == 4
    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)

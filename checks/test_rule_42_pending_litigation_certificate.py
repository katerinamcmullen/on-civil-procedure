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
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "How is a certificate of pending litigation claimed and issued, "
            "what land description is needed, can the motion be without notice, "
            "and what must then be served forthwith?",
            "issue.pending-litigation-certificate-claim-order-and-service",
            "provision.rules-42.01",
            {
                "proposition.pending-litigation-certificate-registrar-issuance-"
                "needs-court-order",
                "proposition.pending-litigation-certificate-claim-and-land-"
                "description-belong-in-commencing-document",
                "proposition.pending-litigation-certificate-order-motion-may-"
                "proceed-without-notice",
                "proposition.pending-litigation-certificate-order-and-supporting-"
                "materials-require-forthwith-service",
            },
            ("only under a court order", "sufficient for registration", "forthwith"),
        ),
        (
            "How do I seek discharge of a certificate of pending litigation, "
            "when does consent remove the factum duty, and what are the seven- "
            "and four-day factum deadlines?",
            "issue.pending-litigation-certificate-discharge-and-factums",
            "provision.rules-42.02",
            {
                "proposition.pending-litigation-certificate-discharge-uses-"
                "motion-to-court",
                "proposition.contested-certificate-discharge-motion-requires-"
                "compliant-factums",
                "proposition.certificate-discharge-factums-follow-seven-and-"
                "four-day-sequence",
            },
            (
                "motion to the court",
                "unless the discharge motion is on consent",
                "four days",
            ),
        ),
    ),
)
def test_rule_42_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == {provision_id}
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    if provision_id == "provision.rules-42.02":
        deadline = next(
            item
            for item in propositions
            if item.proposition_id
            == "proposition.certificate-discharge-factums-follow-seven-and-four-day-sequence"
        )
        assert deadline.statement.startswith(
            "Unless the discharge motion is made on consent"
        )
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_certificate_journey_connects_commencement_disclosure_factums_and_time(
    ontario_registry: Path,
) -> None:
    claim = "issue.pending-litigation-certificate-claim-order-and-service"
    discharge = "issue.pending-litigation-certificate-discharge-and-factums"
    commencement = "issue.commencing-proceedings"
    disclosure = "issue.without-notice-full-disclosure-and-order-relief"
    factum = "issue.factum-argument-citations-and-electronic-format"
    materials = "issue.motion-material-service-filing-and-deadlines"
    time = "issue.computation-and-extension-of-time"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, claim, max_depth=1)

    assert {
        claim,
        discharge,
        commencement,
        disclosure,
        factum,
        materials,
        time,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (claim, PalaceRelation.PREREQUISITE_FOR, discharge),
        (claim, PalaceRelation.AFFECTS, commencement),
        (claim, PalaceRelation.AFFECTS, disclosure),
        (discharge, PalaceRelation.AFFECTS, factum),
        (discharge, PalaceRelation.AFFECTS, materials),
        (discharge, PalaceRelation.AFFECTS, time),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-3.01",
        "provision.rules-4.06.1",
        "provision.rules-37.10",
        "provision.rules-39.01",
        "provision.rules-42.01",
        "provision.rules-42.02",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_42_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("42")
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        )

    assert len(results) == 2
    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)

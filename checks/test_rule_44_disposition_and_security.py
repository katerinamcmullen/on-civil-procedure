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
    ("query", "issue_id", "provision_ids", "proposition_ids", "fragments"),
    (
        (
            "On noticed and without-notice interim property recovery motions, "
            "how may the court secure either party, move or leave the property, "
            "and require ten days of sheriff detention after service?",
            "issue.interim-personal-property-noticed-and-without-notice-disposition",
            {"provision.rules-44.03"},
            {
                "proposition.noticed-interim-recovery-may-secure-plaintiff-and-"
                "transfer-property",
                "proposition.noticed-interim-recovery-may-secure-defendant-and-"
                "leave-property",
                "proposition.without-notice-interim-recovery-requires-security-"
                "and-ten-day-detention",
                "proposition.interim-property-motion-allows-other-just-order",
            },
            (
                "twice the stated property value",
                "remain with the defendant",
                "ten days",
            ),
        ),
        (
            "What must interim recovery security cover, how long does a bond "
            "remain, when does a non-insurer need approval, and how is security released?",
            "issue.interim-personal-property-security-conditions-and-release",
            {"provision.rules-44.04", "provision.rules-44.06"},
            {
                "proposition.interim-recovery-security-covers-return-damages-and-costs",
                "proposition.interim-recovery-bond-remains-until-rule-44-06-release",
                "proposition.nonlicensed-interim-recovery-bond-provider-needs-"
                "court-approval",
                "proposition.interim-recovery-security-release-needs-filed-"
                "consent-or-court-order",
            },
            ("without delay", "remains in force", "written consent"),
        ),
        (
            "Can the court set aside or vary an interim personal-property "
            "recovery order or stay its enforcement on motion?",
            "issue.interim-personal-property-order-challenge",
            {"provision.rules-44.05"},
            {
                "proposition.interim-personal-property-order-may-be-set-aside-"
                "varied-or-stayed-on-motion"
            },
            ("set aside or vary", "stay its enforcement"),
        ),
    ),
)
def test_rule_44_disposition_queries_retrieve_then_ground(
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


def test_interim_recovery_journey_reaches_security_challenge_payment_and_time(
    ontario_registry: Path,
) -> None:
    motion = "issue.interim-personal-property-motion-evidence-and-order"
    disposition = (
        "issue.interim-personal-property-noticed-and-without-notice-disposition"
    )
    security = "issue.interim-personal-property-security-conditions-and-release"
    challenge = "issue.interim-personal-property-order-challenge"
    disclosure = "issue.without-notice-full-disclosure-and-order-relief"
    payment = "issue.payment-into-court-documents-direction-and-receipt"
    time = "issue.computation-and-extension-of-time"
    stay = "issue.stay-effect-and-enforcement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, motion, max_depth=2)

    assert {
        motion,
        disposition,
        security,
        challenge,
        disclosure,
        payment,
        time,
        stay,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (motion, PalaceRelation.PREREQUISITE_FOR, disposition),
        (motion, PalaceRelation.AFFECTS, disclosure),
        (disposition, PalaceRelation.PREREQUISITE_FOR, security),
        (disposition, PalaceRelation.PREREQUISITE_FOR, challenge),
        (disposition, PalaceRelation.AFFECTS, payment),
        (disposition, PalaceRelation.AFFECTS, time),
        (challenge, PalaceRelation.AFFECTS, stay),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-3.01",
        "provision.rules-39.01",
        "provision.rules-44.01",
        "provision.rules-44.02",
        "provision.rules-44.03",
        "provision.rules-44.04",
        "provision.rules-44.05",
        "provision.rules-44.06",
        "provision.rules-63.03",
        "provision.rules-72.02",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_44_03_to_44_06_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(
            confirm_rule(registry, f"44.0{number}") for number in range(3, 7)
        )

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)

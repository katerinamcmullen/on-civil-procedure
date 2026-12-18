from __future__ import annotations

from pathlib import Path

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

RULE_7_APPOINTMENT_ROOMS = {
    "issue.court-appointed-guardian-trigger-and-identification-request": {"7.03.1"},
    "issue.guardian-appointment-motion-service-and-confidentiality": {"7.03.1"},
    "issue.guardian-appointment-evidence-and-public-office-fallback": {"7.03.1"},
    "issue.guardian-appointment-order-directions-and-lawyer-status": {"7.03.1"},
    "issue.nonparty-under-disability-representation": {"7.04"},
}


def test_rule_7_appointment_packets_preserve_motion_and_nonparty_branches(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_7_APPOINTMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="court appointment or representation under Rule 7",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_7_APPOINTMENT_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "known or believed to be under disability" in statements
    assert "serving the affected party personally" in statements
    assert "at least 10 days have elapsed" in statements
    assert "every other party receives the notice of motion" in statements
    assert "solicitor-client privileged information" in statements
    assert "do not form part of the court file" in statements
    assert "cause-of-action and commencement dates" in statements
    assert "commitment to immediately retain and instruct a lawyer" in statements
    assert "no other proper person is willing and able" in statements
    assert "no party may take a further step" in statements
    assert "appropriate consenting person" in statements
    assert "lawyer remains lawyer of record" in statements
    assert "minor non-party's interests" in statements
    assert "mentally incapable non-party who is not a minor" in statements


def test_rule_7_appointment_journey_reaches_disposition_route(
    ontario_registry: Path,
) -> None:
    trigger = "issue.court-appointed-guardian-trigger-and-identification-request"
    service = "issue.guardian-appointment-motion-service-and-confidentiality"
    evidence = "issue.guardian-appointment-evidence-and-public-office-fallback"
    order = "issue.guardian-appointment-order-directions-and-lawyer-status"

    with Registry.open(ontario_registry) as registry:
        appointment_journey = explore_issue_journey(
            registry,
            trigger,
            max_depth=3,
        )

    assert {trigger, service, evidence, order} <= {
        room.issue.issue_id for room in appointment_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in appointment_journey.edges
    }
    assert (trigger, PalaceRelation.PREREQUISITE_FOR, service) in edges
    assert (service, PalaceRelation.PREREQUISITE_FOR, evidence) in edges
    assert (evidence, PalaceRelation.PREREQUISITE_FOR, order) in edges


def test_rule_7_appointment_and_nonparty_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"7.03.1", "7.04"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

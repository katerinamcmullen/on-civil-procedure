from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_74_APPOINTMENT_ROOMS = {
    "issue.estate-trustee-appointment-application-material": {"74.04"},
    "issue.estate-trustee-appointment-beneficiary-service": {"74.04"},
    "issue.foreign-estate-trustee-nominee-appointment": {"74.05.1"},
    "issue.succeeding-estate-trustee-appointment": {"74.06", "74.07"},
    "issue.foreign-estate-appointment-resealing-or-ancillary-certificate": {
        "74.08",
        "74.09",
    },
    "issue.estate-trustee-during-litigation-certificate": {"74.10"},
}


def test_rule_74_appointment_packets_ground_each_certificate_route(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_74_APPOINTMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 74 estate trustee appointment",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_74_APPOINTMENT_ROOMS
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

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in packet.propositions.governing
    ).casefold()
    assert "original wills and codicils" in statements
    assert "every person entitled to estate distribution" in statements
    assert "reasonably current sealed certificate" in statements
    assert "remaining-estate beneficiaries holding a majority" in statements
    assert "uses confirmation by resealing" in statements
    assert "estate-trustee-during-litigation certificate" in statements


def test_rule_74_general_appointment_exposes_service_and_alternative_routes(
    ontario_registry: Path,
) -> None:
    general = "issue.estate-trustee-appointment-application-material"
    service = "issue.estate-trustee-appointment-beneficiary-service"
    alternatives = {
        "issue.foreign-estate-trustee-nominee-appointment",
        "issue.succeeding-estate-trustee-appointment",
        "issue.foreign-estate-appointment-resealing-or-ancillary-certificate",
        "issue.estate-trustee-during-litigation-certificate",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, general, max_depth=1)

    assert {general, service, *alternatives} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (general, PalaceRelation.PREREQUISITE_FOR, service) in edges
    assert {
        (general, PalaceRelation.ALTERNATIVE_TO, alternative)
        for alternative in alternatives
    } <= edges
    assert (
        general,
        PalaceRelation.AFFECTS,
        "issue.estate-proceeding-request-for-notice",
    ) in edges


def test_rule_74_appointment_slice_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_74_APPOINTMENT_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }

    assert grounded == {
        "74.04",
        "74.05.1",
        "74.06",
        "74.07",
        "74.08",
        "74.09",
        "74.10",
    }
    assert "74.05" not in grounded

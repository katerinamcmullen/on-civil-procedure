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

RULE_73_ROOMS = {
    "issue.uk-judgment-registration-scope-and-evidence": {"73.01", "73.02"},
    "issue.registered-uk-judgment-enforcement": {"73.03"},
}


def test_rule_73_packets_ground_registration_and_enforcement(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_73_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 73 United Kingdom judgment",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_73_ROOMS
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
    assert "judgment to which that convention applies" in statements
    assert "entitlement to register and enforce" in statements
    assert "original proof of service" in statements
    assert "information's source" in statements
    assert "as though the ontario court had granted it" in statements


def test_rule_73_registration_traverses_into_ordinary_enforcement_context(
    ontario_registry: Path,
) -> None:
    registration = "issue.uk-judgment-registration-scope-and-evidence"
    enforcement = "issue.registered-uk-judgment-enforcement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, registration, max_depth=1)

    assert {
        registration,
        enforcement,
        "issue.money-order-enforcement-routes",
        "issue.non-monetary-order-enforcement",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (registration, PalaceRelation.PREREQUISITE_FOR, enforcement),
        (
            enforcement,
            PalaceRelation.AFFECTS,
            "issue.money-order-enforcement-routes",
        ),
        (
            enforcement,
            PalaceRelation.AFFECTS,
            "issue.non-monetary-order-enforcement",
        ),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_73_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_73_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("73").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live

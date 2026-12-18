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

RULE_67_ROOMS = {
    "issue.minor-estate-disposition-application-and-affidavit": {
        "67.01",
        "67.02",
    },
    "issue.minor-estate-consent-examination-and-inquiry": {"67.03"},
}


def test_rule_67_packets_ground_application_evidence_and_consent(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_67_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 67 minor estate property",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_67_ROOMS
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
        for proposition in (
            packet.propositions.governing + packet.propositions.exception
        )
    ).casefold()
    assert "notice to the children’s lawyer" in statements
    assert "nature and amount of all property" in statements
    assert "why resort to the property is necessary" in statements
    assert "minor over sixteen" in statements
    assert "direct an inquiry into consent" in statements


def test_rule_67_journey_orders_evidence_before_consent_review(
    ontario_registry: Path,
) -> None:
    application = "issue.minor-estate-disposition-application-and-affidavit"
    consent = "issue.minor-estate-consent-examination-and-inquiry"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, application, max_depth=1)

    assert {
        application,
        consent,
        "issue.proof-burdens-and-evidentiary-support",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (application, PalaceRelation.PREREQUISITE_FOR, consent),
        (
            application,
            PalaceRelation.AFFECTS,
            "issue.proof-burdens-and-evidentiary-support",
        ),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_67_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_67_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("67").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live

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

RULE_22_ROOMS = {
    "issue.special-case-party-agreement-and-efficiency-gate": {"22.01"},
    "issue.special-case-factums-and-service-times": {"22.02"},
    "issue.special-case-court-of-appeal-first-instance-leave": {
        "22.03",
        "61.01",
    },
    "issue.special-case-agreed-facts-documents-relief-and-signatures": {"22.04"},
    "issue.special-case-hearing-inferences-and-disposition": {"22.05"},
}


def test_rule_22_packets_preserve_agreement_record_appellate_and_hearing_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_22_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="special case procedure under Rule 22",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_22_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "parties concur in stating a question of law" in statements
    assert "dispose of all or part of the proceeding" in statements
    assert "substantially shorten the hearing" in statements
    assert "substantial saving of costs" in statements
    assert "factum meeting rule 4.06.1" in statements
    assert "at least seven days" in statements
    assert "at least four days" in statements
    assert "first-instance determination" in statements
    assert "conflicting ontario judge decisions" in statements
    assert "interprovincial appellate conflict" in statements
    assert "should not be followed" in statements
    assert "time and form for listing" in statements
    assert "with necessary modifications" in statements
    assert "agreed material facts" in statements
    assert "copy necessary documents" in statements
    assert "signed by the parties' lawyers" in statements
    assert "draw any reasonable inference" in statements
    assert "make an order or grant judgment" in statements


def test_rule_22_journey_traverses_record_factums_appellate_route_and_hearing(
    ontario_registry: Path,
) -> None:
    agreement = "issue.special-case-party-agreement-and-efficiency-gate"
    record = "issue.special-case-agreed-facts-documents-relief-and-signatures"
    factums = "issue.special-case-factums-and-service-times"
    appellate = "issue.special-case-court-of-appeal-first-instance-leave"
    hearing = "issue.special-case-hearing-inferences-and-disposition"
    appellate_scope = "issue.appellate-rule-scope-and-registrar"
    factum_content = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, agreement, max_depth=2)

    assert {
        agreement,
        record,
        factums,
        appellate,
        hearing,
        appellate_scope,
        factum_content,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (agreement, PalaceRelation.PREREQUISITE_FOR, record) in edges
    assert (agreement, PalaceRelation.PREREQUISITE_FOR, factums) in edges
    assert (agreement, PalaceRelation.PREREQUISITE_FOR, appellate) in edges
    assert (record, PalaceRelation.PREREQUISITE_FOR, hearing) in edges
    assert (factums, PalaceRelation.PREREQUISITE_FOR, hearing) in edges
    assert (appellate, PalaceRelation.AFFECTS, appellate_scope) in edges
    assert (factums, PalaceRelation.AFFECTS, factum_content) in edges


def test_every_live_rule_22_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("22")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    revoked = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None and provision.catalog.status.value == "revoked"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 5
    assert not revoked
    assert grounded == live

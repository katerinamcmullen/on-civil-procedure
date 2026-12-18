from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_16_LATER_ROOMS = {
    "issue.substituted-service-or-dispensation-and-effective-date": {"16.04"},
    "issue.lawyer-of-record-service-methods-and-effective-dates": {"16.05"},
    "issue.mail-service-method-effective-date-and-early-filing": {"16.06"},
    "issue.email-service-message-content": {"16.06.1"},
    "issue.courier-service-effective-date": {"16.06.2"},
    "issue.document-not-received-or-received-after-service-date": {"16.07"},
    "issue.validating-unauthorized-service": {"16.08"},
    "issue.proof-of-service-by-affidavit-lawyer-or-sheriff": {"4.02", "16.09"},
    "issue.proof-of-service-by-admission-or-exchange-record": {"16.09"},
}


def test_rule_16_later_packets_preserve_effect_relief_and_proof_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_16_LATER_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="service timing relief validation and proof under Rule 16",
                    max_adjacent_rooms=9,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_16_LATER_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert {
        form.form_number
        for form in packets[
            "issue.proof-of-service-by-affidavit-lawyer-or-sheriff"
        ].forms
    } == {"4A", "4B", "4C", "16B", "16B.1", "16C"}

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
    assert "impractical for any reason" in statements
    assert "necessary in the interest of justice" in statements
    assert "specify when service" in statements
    assert "deemed served on the date of the order" in statements
    assert "properly date-stamped document exchange" in statements
    assert "courier to the office" in statements
    assert "between 4 p.m. and midnight" in statements
    assert "next non-holiday" in statements
    assert "regular lettermail or registered mail" in statements
    assert "filed with proof of service before service becomes effective" in statements
    assert "transmission-problem contact" in statements
    assert "second day after the courier receives" in statements
    assert "never came to their notice" in statements
    assert "motion to set aside default consequences" in statements
    assert "recipient's own attempts to evade service" in statements
    assert "server's prescribed affidavit" in statements
    assert "lawyer's certificate of service" in statements
    assert "sheriff's prescribed certificate" in statements
    assert "requires no other verification" in statements
    assert "date stamp on the served document" in statements
    assert "total pages, server" in statements
    assert "stamp or sticker affixed" in statements


def test_rule_16_service_journeys_connect_methods_relief_effects_and_proof(
    ontario_registry: Path,
) -> None:
    service = "issue.service"
    originating = "issue.originating-process-personal-alternative-and-deemed-service"
    ordinary = "issue.ordinary-document-recipient-and-delivery-methods"
    lack_notice = "issue.document-not-received-or-received-after-service-date"
    validate = "issue.validating-unauthorized-service"
    proof = "issue.proof-of-service-by-affidavit-lawyer-or-sheriff"
    proof_alt = "issue.proof-of-service-by-admission-or-exchange-record"
    substitution = "issue.substituted-service-or-dispensation-and-effective-date"
    time = "issue.computation-and-extension-of-time"
    default = "issue.pleadings-and-default"

    with Registry.open(ontario_registry) as registry:
        overview = explore_issue(registry, service)
        substitution_journey = explore_issue_journey(
            registry,
            substitution,
            max_depth=1,
        )

    assert {
        service,
        originating,
        ordinary,
        lack_notice,
        validate,
        proof,
        proof_alt,
    } <= {
        overview.issue.issue_id,
        *(room.issue_id for room in overview.adjacent_issues),
    }
    with Registry.open(ontario_registry) as registry:
        notice_journey = explore_issue_journey(
            registry,
            lack_notice,
            max_depth=1,
        )
    assert {lack_notice, default, time} <= {
        room.issue.issue_id for room in notice_journey.rooms
    }
    assert {substitution, time} <= {
        room.issue.issue_id for room in substitution_journey.rooms
    }
    substitution_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in substitution_journey.edges
    }
    notice_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in notice_journey.edges
    }
    assert (lack_notice, PalaceRelation.AFFECTS, default) in notice_edges
    assert (lack_notice, PalaceRelation.AFFECTS, time) in notice_edges
    assert (substitution, PalaceRelation.AFFECTS, time) in substitution_edges


def test_every_live_rule_16_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("16")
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

    assert len(live) == 11
    assert not revoked
    assert grounded == live

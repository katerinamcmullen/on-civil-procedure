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

RULE_19_JUDGMENT_ROOMS = {
    "issue.registrar-default-judgment-claim-categories": {"19.04"},
    "issue.default-judgment-requisition-and-registrar-decision": {"19.04"},
    "issue.default-judgment-remainder-interest-and-costs": {"19.04"},
    "issue.default-judgment-motion-evidence-and-outcomes": {"19.05"},
    "issue.default-judgment-facts-must-support-entitlement": {"19.06"},
    "issue.default-judgment-does-not-bar-other-relief": {"19.07"},
    "issue.setting-aside-or-varying-default-judgment": {"19.08"},
    "issue.default-rules-for-counterclaims-crossclaims-and-third-party-claims": {
        "19.09"
    },
}


def test_rule_19_default_judgment_packets_preserve_every_route_and_safeguard(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_19_JUDGMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="default judgment lifecycle under Rules 19.04 to 19.09",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_19_JUDGMENT_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(not packet.forms for packet in packets.values())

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
    assert "debt or liquidated money demand" in statements
    assert "possession of land" in statements
    assert "possession of personal property" in statements
    assert "foreclosure, sale, or redemption" in statements
    assert "partial payment and its date and amount" in statements
    assert "prejudgment interest" in statements
    assert "otherwise applicable statutory rate" in statements
    assert "registrar-fixed and assessed costs" in statements
    assert "may decline to sign default judgment" in statements
    assert "unsatisfied remainder" in statements
    assert "tariff a" in statements
    assert "default judgment has not already been signed" in statements
    assert "unliquidated damages" in statements
    assert "dismiss the action" in statements
    assert "trial with oral evidence" in statements
    assert "does not itself entitle the plaintiff" in statements
    assert "proceeding against that defendant for other relief" in statements
    assert "registrar-signed judgment" in statements
    assert "may also set aside the underlying noting of default" in statements
    assert "counterclaims, crossclaims, and third party claims" in statements
    assert "rules 28.07 and 29.07" in statements


def test_rule_19_registrar_and_motion_journeys_traverse_the_judgment_lifecycle(
    ontario_registry: Path,
) -> None:
    registrar = "issue.registrar-default-judgment-claim-categories"
    requisition = "issue.default-judgment-requisition-and-registrar-decision"
    terms = "issue.default-judgment-remainder-interest-and-costs"
    motion = "issue.default-judgment-motion-evidence-and-outcomes"
    entitlement = "issue.default-judgment-facts-must-support-entitlement"
    other_relief = "issue.default-judgment-does-not-bar-other-relief"
    judgment_relief = "issue.setting-aside-or-varying-default-judgment"
    mortgage = "issue.mortgage-action-scope-and-default-reference"
    motions = "issue.motions-and-applications"

    with Registry.open(ontario_registry) as registry:
        registrar_journey = explore_issue_journey(
            registry,
            registrar,
            max_depth=2,
        )
        motion_journey = explore_issue_journey(registry, motion, max_depth=1)

    registrar_rooms = {room.issue.issue_id for room in registrar_journey.rooms}
    assert {
        registrar,
        requisition,
        terms,
        motion,
        entitlement,
        other_relief,
        judgment_relief,
        mortgage,
    } <= registrar_rooms
    motion_rooms = {room.issue.issue_id for room in motion_journey.rooms}
    assert {
        registrar,
        motion,
        entitlement,
        other_relief,
        judgment_relief,
        motions,
    } <= motion_rooms

    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in registrar_journey.edges
    }
    assert (
        registrar,
        PalaceRelation.PREREQUISITE_FOR,
        requisition,
    ) in edges
    assert (motion, PalaceRelation.ALTERNATIVE_TO, registrar) in edges
    assert (registrar, PalaceRelation.AFFECTS, mortgage) in edges
    assert (requisition, PalaceRelation.PREREQUISITE_FOR, terms) in edges
    assert (requisition, PalaceRelation.AFFECTS, motion) in edges
    assert (motion, PalaceRelation.PREREQUISITE_FOR, entitlement) in edges
    assert (motion, PalaceRelation.PREREQUISITE_FOR, other_relief) in edges
    assert (motion, PalaceRelation.PREREQUISITE_FOR, judgment_relief) in edges


def test_rule_19_relief_and_related_claim_journeys_reconnect_prior_branches(
    ontario_registry: Path,
) -> None:
    judgment_relief = "issue.setting-aside-or-varying-default-judgment"
    motion = "issue.default-judgment-motion-evidence-and-outcomes"
    terms = "issue.default-judgment-remainder-interest-and-costs"
    noting_relief = "issue.setting-aside-noting-default-and-consent-defence"
    related = "issue.default-rules-for-counterclaims-crossclaims-and-third-party-claims"
    consequences = "issue.default-admissions-step-bar-and-consent"
    pleading_exceptions = "issue.default-notice-service-rule-and-pleading-exceptions"
    specialized_exceptions = (
        "issue.default-notice-service-reference-and-mortgage-exceptions"
    )

    with Registry.open(ontario_registry) as registry:
        relief_journey = explore_issue_journey(
            registry,
            judgment_relief,
            max_depth=1,
        )
        related_journey = explore_issue_journey(registry, related, max_depth=2)
        consequences_journey = explore_issue_journey(
            registry,
            consequences,
            max_depth=1,
        )

    assert {judgment_relief, motion, terms, noting_relief} <= {
        room.issue.issue_id for room in relief_journey.rooms
    }
    relief_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in relief_journey.edges
    }
    assert (
        judgment_relief,
        PalaceRelation.REMEDY_FOR,
        motion,
    ) in relief_edges
    assert (
        judgment_relief,
        PalaceRelation.REMEDY_FOR,
        terms,
    ) in relief_edges
    assert (
        judgment_relief,
        PalaceRelation.AFFECTS,
        noting_relief,
    ) in relief_edges

    assert {related, consequences} <= {
        room.issue.issue_id for room in related_journey.rooms
    }
    assert {
        consequences,
        pleading_exceptions,
        specialized_exceptions,
        noting_relief,
    } <= {room.issue.issue_id for room in consequences_journey.rooms}
    related_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in related_journey.edges
    }
    assert (
        related,
        PalaceRelation.AFFECTS,
        consequences,
    ) in related_edges


def test_every_live_rule_19_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("19")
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

    assert len(live) == 9
    assert not revoked
    assert grounded == live

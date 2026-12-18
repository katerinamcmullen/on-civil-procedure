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

RULE_1_ROOMS = {
    "issue.rules-citation-and-numbering": {"1.01"},
    "issue.rules-application-and-combined-family-proceedings": {"1.02"},
    "issue.rules-defined-terms": {"1.03"},
    "issue.rules-interpretation-proportionality-and-just-terms": {
        "1.04",
        "1.05",
    },
    "issue.prescribed-form-use-and-reference": {"1.06"},
    "issue.practice-direction-authority-and-effective-date": {"1.07"},
    "issue.method-of-attendance-and-objections": {"1.08"},
    "issue.out-of-court-judicial-communications": {"1.09"},
}

PRACTICE_DIRECTION_PROVISIONS = {
    "issue.out-of-court-judicial-communications": {
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-17",
    }
}


def test_rule_1_packets_ground_foundational_behavior_without_form_records(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_1_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 1 application and interpretation",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
            if provision.authority_id == "authority.rules-of-civil-procedure"
        }
        for issue_id, packet in packets.items()
    } == RULE_1_ROOMS
    assert {
        issue_id: {
            provision.provision_id
            for provision in packet.provisions
            if provision.authority_id
            == "authority.scj-consolidated-civil-provincial-practice-direction"
        }
        for issue_id, packet in packets.items()
    } == {
        issue_id: PRACTICE_DIRECTION_PROVISIONS.get(issue_id, set())
        for issue_id in RULE_1_ROOMS
    }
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ).casefold()
    assert "rules of civil procedure" in statements
    assert "small claims court" in statements
    assert "serve and file with proof of service" in statements
    assert "unless the context requires otherwise" in statements
    assert "substantial indemnity costs are 1.5 times" in statements
    assert "most expeditious" in statements
    assert "determined by analogy" in statements
    assert "variations the circumstances require" in statements
    assert "cannot take effect before" in statements
    assert "earlier of 10 days" in statements
    assert "deemed to agree" in statements
    assert "every party consents in advance" in statements


def test_rule_1_journeys_connect_scope_definitions_interpretation_and_attendance(
    ontario_registry: Path,
) -> None:
    citation = "issue.rules-citation-and-numbering"
    application = "issue.rules-application-and-combined-family-proceedings"
    definitions = "issue.rules-defined-terms"
    interpretation = "issue.rules-interpretation-proportionality-and-just-terms"
    commencement = "issue.commencing-proceedings"
    timing = "issue.computation-and-extension-of-time"
    attendance = "issue.method-of-attendance-and-objections"
    conferences = "issue.case-management-conferences"
    estate_attendance = "issue.estate-mediation-attendance-and-settlement-authority"

    with Registry.open(ontario_registry) as registry:
        citation_room = explore_issue(registry, citation)
        foundations = explore_issue_journey(registry, application, max_depth=2)
        terms = explore_issue_journey(registry, definitions, max_depth=1)
        methods = explore_issue_journey(registry, attendance, max_depth=1)

    assert "provision.rules-1.01" in {
        provision.provision_id for provision in citation_room.provisions
    }
    assert {application, definitions, interpretation} <= {
        room.issue.issue_id for room in foundations.rooms
    }
    assert {
        (application, PalaceRelation.PREREQUISITE_FOR, definitions),
        (definitions, PalaceRelation.AFFECTS, interpretation),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in foundations.edges
    }
    assert {definitions, commencement, timing, interpretation} <= {
        room.issue.issue_id for room in terms.rooms
    }
    assert {attendance, conferences, estate_attendance} <= {
        room.issue.issue_id for room in methods.rooms
    }


def test_every_live_rule_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("1")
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
    assert revoked == {"1.08.1"}
    assert grounded == live

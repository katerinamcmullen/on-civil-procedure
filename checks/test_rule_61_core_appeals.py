from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.model import PalaceRelation

CORE_APPEAL_ROOMS = {
    "issue.appellate-rule-scope-and-registrar": {
        "22.03",
        "61.01",
        "61.02",
    },
    "issue.divisional-court-leave-motion": {"61.03"},
    "issue.court-of-appeal-leave-motion": {"61.03.1"},
    "issue.appeal-commencement-and-jurisdiction-notice": {"61.04"},
    "issue.appeal-evidence-and-transcripts": {"61.05", "61.09"},
    "issue.appellate-security-for-costs": {"61.06"},
    "issue.cross-appeal-and-notice-amendment": {"61.07", "61.08"},
}


def test_rule_61_core_rooms_ground_each_rule_basis(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packets = {
            issue_id: explore_issue(registry, issue_id)
            for issue_id in CORE_APPEAL_ROOMS
        }

    actual = {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
            if provision.authority_id == "authority.rules-of-civil-procedure"
        }
        for issue_id, packet in packets.items()
    }
    assert actual == CORE_APPEAL_ROOMS
    assert all(
        "authority.rules-of-civil-procedure"
        in {authority.authority_id for authority in packet.authorities}
        for packet in packets.values()
    )
    assert all(
        packet.issue.completeness_items and packet.issue.limits
        for packet in packets.values()
    )
    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    )
    statements = statements.casefold()
    assert "15 days after the order or decision" in statements
    assert "conditional 10-day reply" in statements
    assert "within 30 days after the order appealed from was made" in statements
    assert "within 30 days after filing the notice of appeal" in statements
    assert "vary the transcript requirements" in statements
    assert "may dismiss the appeal on motion" in statements
    assert "before perfection" in statements


def test_rule_61_core_journey_branches_through_leave_and_commencement(
    ontario_registry: Path,
) -> None:
    scope = "issue.appellate-rule-scope-and-registrar"
    divisional_leave = "issue.divisional-court-leave-motion"
    court_of_appeal_leave = "issue.court-of-appeal-leave-motion"
    commencement = "issue.appeal-commencement-and-jurisdiction-notice"
    evidence = "issue.appeal-evidence-and-transcripts"
    cross_appeal = "issue.cross-appeal-and-notice-amendment"
    security = "issue.appellate-security-for-costs"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)

    assert {
        scope,
        divisional_leave,
        court_of_appeal_leave,
        commencement,
        evidence,
        cross_appeal,
        security,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, divisional_leave),
        (scope, PalaceRelation.PREREQUISITE_FOR, court_of_appeal_leave),
        (scope, PalaceRelation.PREREQUISITE_FOR, commencement),
        (court_of_appeal_leave, PalaceRelation.ALTERNATIVE_TO, divisional_leave),
        (divisional_leave, PalaceRelation.PREREQUISITE_FOR, commencement),
        (court_of_appeal_leave, PalaceRelation.PREREQUISITE_FOR, commencement),
        (commencement, PalaceRelation.PREREQUISITE_FOR, evidence),
        (commencement, PalaceRelation.PREREQUISITE_FOR, cross_appeal),
        (commencement, PalaceRelation.AFFECTS, security),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    proposition_ids = {
        proposition.proposition_id
        for room in journey.rooms
        for proposition in (
            room.propositions.governing
            + room.propositions.limiting
            + room.propositions.exception
        )
    }
    assert {
        "proposition.rule-61-applies-to-appellate-appeals-and-three-modified-proceedings",
        (
            "proposition.court-of-appeal-leave-materials-use-thirty-twenty-five-"
            "and-conditional-ten-day-sequence"
        ),
        (
            "proposition.appeal-commencement-requires-notice-and-evidence-"
            "certificate-within-thirty-days"
        ),
        "proposition.appellate-security-noncompliance-permits-dismissal",
        "proposition.pre-perfection-appeal-notice-amendment-does-not-require-leave",
    } <= proposition_ids

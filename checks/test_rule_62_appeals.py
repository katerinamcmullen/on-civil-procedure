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

RULE_62_ROOMS = {
    "issue.judge-level-appeal-procedure": {"62.01"},
    "issue.divisional-court-panel-leave-under-rule-62": {"62.02"},
}


def test_rule_62_packets_ground_both_provisions_without_external_authorities(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_62_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 62 appeal procedure",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_62_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    ).casefold()
    assert "within seven days after the appealed order or certificate" in statements
    assert "at least four days before the hearing" in statements
    assert "conflicting decision" in statements
    assert "good reason to doubt" in statements
    assert "within seven days after the grant" in statements


def test_rule_62_panel_leave_routes_into_rule_61_after_grant(
    ontario_registry: Path,
) -> None:
    rule_62_leave = "issue.divisional-court-panel-leave-under-rule-62"
    rule_61_leave = "issue.divisional-court-leave-motion"
    commencement = "issue.appeal-commencement-and-jurisdiction-notice"
    evidence = "issue.appeal-evidence-and-transcripts"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, rule_62_leave, max_depth=2)

    assert {rule_62_leave, rule_61_leave, commencement, evidence} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (rule_62_leave, PalaceRelation.ALTERNATIVE_TO, rule_61_leave),
        (rule_62_leave, PalaceRelation.PREREQUISITE_FOR, commencement),
        (rule_61_leave, PalaceRelation.PREREQUISITE_FOR, commencement),
        (commencement, PalaceRelation.PREREQUISITE_FOR, evidence),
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
        "proposition.interlocutory-leave-needs-conflict-or-doubt-plus-importance",
        "proposition.rule-62-leave-grant-starts-seven-day-rule-61-appeal-route",
        "proposition.appeal-commencement-requires-notice-and-evidence-certificate-within-thirty-days",
    } <= proposition_ids


def test_every_live_rule_62_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_62_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("62").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live

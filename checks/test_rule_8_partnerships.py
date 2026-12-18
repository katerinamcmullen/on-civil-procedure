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

RULE_8_ROOMS = {
    "issue.partnership-and-sole-proprietorship-business-name-proceedings": {
        "8.01",
        "8.07",
    },
    "issue.firm-name-defence-and-separate-defender-status": {
        "8.02",
        "8.04",
    },
    "issue.alleged-partner-notice-and-deemed-status": {"8.03"},
    "issue.partnership-partner-disclosure-and-noncompliance": {"8.05"},
    "issue.partnership-order-enforcement-routes": {"8.06"},
}


def test_rule_8_packets_preserve_business_name_defence_and_enforcement_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_8_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="partnership or sole proprietor proceeding under Rule 8",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_8_ROOMS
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
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "using the partnership's firm name" in statements
    assert "rules 8.01 to 8.06 apply with necessary modifications" in statements
    assert "defence must be delivered in that name" in statements
    assert "becomes a defendant or respondent" in statements
    assert "notice stating the specified material time" in statements
    assert "is deemed to have been a partner" in statements
    assert "disclose forthwith in writing" in statements
    assert "claim may be dismissed" in statements
    assert "within fifteen days after the name is disclosed" in statements
    assert "enforced against the partnership's property" in statements
    assert "deemed, admitted, or adjudged" in statements
    assert "after liability is determined as the judge directs" in statements


def test_rule_8_journey_reaches_defence_disclosure_and_enforcement(
    ontario_registry: Path,
) -> None:
    root = "issue.partnership-and-sole-proprietorship-business-name-proceedings"
    defence = "issue.firm-name-defence-and-separate-defender-status"
    notice = "issue.alleged-partner-notice-and-deemed-status"
    disclosure = "issue.partnership-partner-disclosure-and-noncompliance"
    enforcement = "issue.partnership-order-enforcement-routes"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=2)

    assert {root, defence, notice, disclosure, enforcement} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (root, PalaceRelation.PREREQUISITE_FOR, defence) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, notice) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, disclosure) in edges
    assert (notice, PalaceRelation.PREREQUISITE_FOR, enforcement) in edges
    assert (disclosure, PalaceRelation.PREREQUISITE_FOR, enforcement) in edges


def test_every_live_rule_8_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("8")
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

    assert len(live) == 7
    assert len(group.provisions) == 7
    assert grounded == live

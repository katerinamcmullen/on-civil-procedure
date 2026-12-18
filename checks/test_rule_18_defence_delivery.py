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

RULE_18_ADDED_ROOMS = {
    "issue.defence-period-after-service-outside-ontario": {
        "4.02",
        "18.01",
        "18.02",
    },
    "issue.notice-of-intent-for-new-counterclaim-defendant-or-third-party": {
        "4.02",
        "18.02",
    },
}


def test_rule_18_packets_attach_defence_and_notice_forms_to_each_stage(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_18_ADDED_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="defence delivery time and notice of intent under Rule 18",
                    max_adjacent_rooms=4,
                ),
            )
        ontario_packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.statement-of-defence-after-service",
                query="Ontario defence period and notice of intent",
                max_adjacent_rooms=4,
            ),
        )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_18_ADDED_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert {
        issue_id: {form.form_number for form in packet.forms}
        for issue_id, packet in packets.items()
    } == {
        "issue.defence-period-after-service-outside-ontario": {
            "4A",
            "4C",
            "18A",
            "18B",
        },
        "issue.notice-of-intent-for-new-counterclaim-defendant-or-third-party": {
            "4A",
            "4C",
            "18B",
        },
    }

    propositions = [
        proposition
        for packet in (*packets.values(), ontario_packet)
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "within twenty days after service" in statements
    assert "within 40 days after service" in statements
    assert "within 60 days after service" in statements
    assert "notice-of-intent route" in statements
    assert "rule 19.01 late-defence route" in statements
    assert "rule 27.04 route" in statements
    assert "may deliver the prescribed notice of intent" in statements
    assert "timely delivery adds ten days" in statements
    assert "not already a main-action party" in statements
    assert "served with a defence and counterclaim" in statements
    assert "third party served with a third party claim" in statements


def test_rule_18_journeys_connect_added_branches_to_the_defence_lifecycle(
    ontario_registry: Path,
) -> None:
    root = "issue.statement-of-defence-after-service"
    outside = "issue.defence-period-after-service-outside-ontario"
    related = "issue.notice-of-intent-for-new-counterclaim-defendant-or-third-party"
    service_outside = "issue.service-outside-ontario-originating-process-scope"
    time = "issue.computation-and-extension-of-time"

    with Registry.open(ontario_registry) as registry:
        overview = explore_issue(registry, root)
        outside_journey = explore_issue_journey(registry, outside, max_depth=1)

    assert {outside, related} <= {room.issue_id for room in overview.adjacent_issues}
    assert {outside, service_outside, time} <= {
        room.issue.issue_id for room in outside_journey.rooms
    }
    outside_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in outside_journey.edges
    }
    assert (outside, PalaceRelation.AFFECTS, service_outside) in outside_edges
    assert (outside, PalaceRelation.AFFECTS, time) in outside_edges


def test_every_live_rule_18_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("18")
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

    assert len(live) == 2
    assert revoked == {"18.03"}
    assert grounded == live

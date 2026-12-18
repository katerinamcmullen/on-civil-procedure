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

RULE_75_ROOMS = {
    "issue.formal-proof-of-testamentary-instrument": {"75.01"},
    "issue.proof-of-lost-or-destroyed-will": {"75.02"},
    "issue.estate-certificate-objection-and-appearance": {"75.03"},
    "issue.revocation-of-estate-appointment-certificate": {"75.04"},
    "issue.return-and-suspension-of-estate-certificate": {"75.05"},
    "issue.contentious-estate-directions": {"75.06"},
    "issue.contentious-estate-pleadings-and-nonparticipation": {"75.07"},
    "issue.submission-of-estate-rights-to-court": {"75.07.1"},
    "issue.contested-claim-against-estate": {"75.08"},
    "issue.contentious-estate-lawyer-of-record": {"75.09"},
}


def test_rule_75_packets_ground_contentious_routes_without_form_records(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_75_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 75 contentious estate proceeding",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_75_ROOMS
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
            packet.propositions.governing + packet.propositions.limiting
        )
    ).casefold()
    assert "every person financially interested" in statements
    assert "expires three years" in statements
    assert "within 20 days" in statements
    assert "appointment has no further effect" in statements
    assert "at least 10 days before the hearing" in statements
    assert "estate trustee during litigation" in statements
    assert "consent is unnecessary" in statements
    assert "neither entitled to nor liable for costs" in statements
    assert "trial proceeds summarily" in statements
    assert "lawyer of record" in statements


def test_rule_75_journeys_connect_objection_return_and_pleading_routes(
    ontario_registry: Path,
) -> None:
    objection = "issue.estate-certificate-objection-and-appearance"
    returned = "issue.return-and-suspension-of-estate-certificate"
    directions = "issue.contentious-estate-directions"
    pleadings = "issue.contentious-estate-pleadings-and-nonparticipation"
    submission = "issue.submission-of-estate-rights-to-court"

    with Registry.open(ontario_registry) as registry:
        objection_route = explore_issue_journey(registry, objection, max_depth=3)
        return_route = explore_issue_journey(registry, returned, max_depth=3)
        pleadings_overview = explore_issue(registry, pleadings)

    assert submission in {room.issue_id for room in pleadings_overview.adjacent_issues}
    assert {objection, directions, pleadings} <= {
        room.issue.issue_id for room in objection_route.rooms
    }
    assert {
        (objection, PalaceRelation.PREREQUISITE_FOR, directions),
        (directions, PalaceRelation.PREREQUISITE_FOR, pleadings),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in objection_route.edges
    }
    assert {returned, directions, pleadings} <= {
        room.issue.issue_id for room in return_route.rooms
    }
    assert (
        returned,
        PalaceRelation.PREREQUISITE_FOR,
        directions,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in return_route.edges
    }
    assert {authority.authority_id for authority in return_route.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_75_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("75")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        provision_id
        for provision_id, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.context
        )
    }

    assert grounded == live
    assert confirmations["provision.rules-75.01.1"].issue_ids == ()

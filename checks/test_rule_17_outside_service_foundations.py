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

RULE_17_FOUNDATION_ROOMS = {
    "issue.service-outside-ontario-originating-process-scope": {"17.01"},
    "issue.service-outside-ontario-without-leave-claim-categories": {"17.02"},
    "issue.service-outside-ontario-with-leave-and-supporting-evidence": {"17.03"},
    "issue.service-outside-ontario-process-content-and-companion-materials": {"17.04"},
}


def test_rule_17_foundation_packets_preserve_no_leave_and_leave_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_17_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="service outside Ontario under Rules 17.01 to 17.04",
                    max_adjacent_rooms=6,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_17_FOUNDATION_ROOMS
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
    assert "counterclaim against only parties to the main action" in statements
    assert "without a court order" in statements
    assert "ontario-resident decedent" in statements
    assert "mortgage, charge, or lien" in statements
    assert "contract was made in ontario" in statements
    assert "tort committed in ontario" in statements
    assert "judgment of a court outside ontario" in statements
    assert "proper counterclaim, crossclaim" in statements
    assert "grant leave to serve" in statements
    assert "may be made without notice" in statements
    assert "place or country where the person is" in statements
    assert "specifically identify the relied-on rule 17.02 provision" in statements
    assert "leave order and every affidavit" in statements


def test_rule_17_foundation_journey_connects_authorization_and_materials(
    ontario_registry: Path,
) -> None:
    root = "issue.service-outside-ontario-originating-process-scope"
    no_leave = "issue.service-outside-ontario-without-leave-claim-categories"
    leave = "issue.service-outside-ontario-with-leave-and-supporting-evidence"
    materials = "issue.service-outside-ontario-process-content-and-companion-materials"
    forum = "issue.jurisdiction-and-forum"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=2)

    assert {root, no_leave, leave, materials, forum} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (root, PalaceRelation.AFFECTS, forum) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, no_leave) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, leave) in edges
    assert (no_leave, PalaceRelation.ALTERNATIVE_TO, leave) in edges
    assert (no_leave, PalaceRelation.PREREQUISITE_FOR, materials) in edges
    assert (leave, PalaceRelation.PREREQUISITE_FOR, materials) in edges


def test_rule_17_foundation_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"17.01", "17.02", "17.03", "17.04"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing or result.propositions.context
        for result in confirmations.values()
    )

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

RULE_15_FOUNDATION_ROOMS = {
    "issue.required-lawyer-self-representation-and-limited-scope": {"15.01"},
    "issue.acting-in-person-and-limited-scope-rule-interpretation": {"15.01.1"},
    "issue.lawyer-authority-to-commence-request-and-nonresponse": {"15.02"},
    "issue.unauthorized-commencement-stay-dismissal-and-leave": {"15.02"},
    "issue.party-changes-lawyer-or-elects-self-representation": {"15.03"},
    "issue.lawyer-lien-after-representation-change": {"15.03"},
}


def test_rule_15_foundation_packets_preserve_representation_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_15_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="representation status and authority under Rule 15",
                    max_adjacent_rooms=6,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_15_FOUNDATION_ROOMS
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
    assert "under disability or acting in a representative capacity" in statements
    assert "corporate party must be represented by a lawyer" in statements
    assert "limited-scope retainer does not by itself" in statements
    assert "performs anything the rules require" in statements
    assert "treated under the rules as acting in person" in statements
    assert "represented by the litigation guardian" in statements
    assert "served with originating process may request" in statements
    assert "fails to deliver the requested authority notice" in statements
    assert "motion without notice, stay or dismiss" in statements
    assert "without the client's authority" in statements
    assert "no further step may be taken" in statements
    assert "change lawyers of record" in statements
    assert "may appoint a lawyer of record" in statements
    assert "may elect to act in person" in statements
    assert "whether the lawyer has a lien" in statements
    assert "just terms concerning the lien" in statements


def test_rule_15_foundation_journeys_connect_related_representation_issues(
    ontario_registry: Path,
) -> None:
    required = "issue.required-lawyer-self-representation-and-limited-scope"
    interpretation = "issue.acting-in-person-and-limited-scope-rule-interpretation"
    change = "issue.party-changes-lawyer-or-elects-self-representation"
    lien = "issue.lawyer-lien-after-representation-change"
    authority = "issue.lawyer-authority-to-commence-request-and-nonresponse"
    unauthorized = "issue.unauthorized-commencement-stay-dismissal-and-leave"

    with Registry.open(ontario_registry) as registry:
        representation = explore_issue_journey(registry, required, max_depth=2)
        commencement = explore_issue_journey(registry, authority, max_depth=1)

    assert {required, interpretation, change, lien} <= {
        room.issue.issue_id for room in representation.rooms
    }
    assert {authority, unauthorized} <= {
        room.issue.issue_id for room in commencement.rooms
    }
    representation_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in representation.edges
    }
    commencement_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in commencement.edges
    }
    assert (
        required,
        PalaceRelation.PREREQUISITE_FOR,
        interpretation,
    ) in representation_edges
    assert (
        required,
        PalaceRelation.PREREQUISITE_FOR,
        change,
    ) in representation_edges
    assert (
        change,
        PalaceRelation.PREREQUISITE_FOR,
        lien,
    ) in representation_edges
    assert (
        authority,
        PalaceRelation.PREREQUISITE_FOR,
        unauthorized,
    ) in commencement_edges


def test_rule_15_foundation_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"15.01", "15.01.1", "15.02", "15.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

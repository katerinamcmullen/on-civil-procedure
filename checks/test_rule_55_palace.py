from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import Proposition

RULE_55_ROOMS = (
    "issue.reference-directions-and-participation",
    "issue.reference-evidence-and-reporting",
    "issue.reference-claims-and-accounts",
    "issue.reference-payments",
    "issue.reference-sales",
    "issue.reference-guardian-or-receiver",
)


def _packet_propositions(packet: GroundedPacket) -> tuple[Proposition, ...]:
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


def test_rule_55_rooms_form_a_traversable_reference_path(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        directions = explore_issue(
            registry,
            "issue.reference-directions-and-participation",
        )
        evidence = explore_issue(registry, "issue.reference-evidence-and-reporting")
        reports = explore_issue(
            registry,
            "issue.motions-and-reports-on-a-reference",
        )

    directions_adjacent = {room.issue_id for room in directions.adjacent_issues}
    assert {
        "issue.directing-a-reference",
        "issue.reference-evidence-and-reporting",
        "issue.reference-claims-and-accounts",
        "issue.reference-payments",
        "issue.reference-sales",
        "issue.reference-guardian-or-receiver",
    } <= directions_adjacent
    assert {
        "issue.reference-directions-and-participation",
        "issue.expert-reports-and-testimony",
        "issue.motions-and-reports-on-a-reference",
    } <= {room.issue_id for room in evidence.adjacent_issues}
    assert "issue.confirming-and-continuing-a-reference" in {
        room.issue_id for room in reports.adjacent_issues
    }


def test_rule_55_rooms_ground_every_provision_without_forms_or_deadlines(
    ontario_registry: Path,
) -> None:
    grounded_provision_ids: set[str] = set()

    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_55_ROOMS:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=issue_id,
                    max_adjacent_rooms=10,
                ),
            )
            propositions = _packet_propositions(packet)
            provision_ids = {provision.provision_id for provision in packet.provisions}
            grounded_provision_ids.update(provision_ids)

            assert propositions
            assert all(
                {
                    anchor.provision_id
                    for anchor in proposition.authority_refs
                    if anchor.provision_id is not None
                }
                <= provision_ids
                for proposition in propositions
            )
            assert packet.covered_items
            assert packet.coverage_limits
            assert not packet.forms
            assert not packet.deadline_results

    assert grounded_provision_ids == {
        f"provision.rules-55.{number:02d}" for number in range(1, 8)
    }

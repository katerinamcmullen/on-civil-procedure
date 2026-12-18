from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-east-consolidated-practice-direction"
MEMORANDA_ISSUE_ID = "issue.central-east-pretrial-memoranda-and-confirmation"
ISSUE_ID = "issue.central-east-virtual-pretrial-access-attendance-and-recording"
PROVISION_ID = "provision.scj-central-east-pd-132-to-134"
PROPOSITION_IDS = {
    "proposition.central-east-pretrial-zoom-link-appears-in-case-center-shortly-before",
    "proposition.central-east-pretrial-attendance-is-limited-to-four-groups",
    "proposition.central-east-pretrial-recording-is-court-controlled-and-release-needs-order",
}


def test_central_east_virtual_pretrial_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={PROVISION_ID},
        )

    propositions = room.propositions.governing + room.propositions.limiting
    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert {item.proposition_id for item in propositions} >= PROPOSITION_IDS
    attendance = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id.endswith("limited-to-four-groups")
    )
    for participant in (
        "counsel with carriage",
        "litigant with authority to settle",
        "self-represented party",
        "pre-trial judge",
    ):
        assert participant in attendance.statement
    recording = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id.endswith("release-needs-order")
    )
    assert "court staff may record" in recording.statement
    assert "without a judge's order" in recording.statement
    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_virtual_pretrial_traverses_attendance_confidentiality_and_case_center(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.pretrial-attendance-authority-and-agenda",
        "issue.pretrial-confidentiality-and-presiding-judge-separation",
        "issue.provincial-conference-and-scheduling-hearing-modes",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        virtual = explore_issue_journey(registry, ISSUE_ID, max_depth=0)
        memoranda = explore_issue_journey(registry, MEMORANDA_ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in virtual.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in virtual.edges
    }
    confidentiality = rooms[
        "issue.pretrial-confidentiality-and-presiding-judge-separation"
    ]
    assert {"provision.rules-50.09", "provision.rules-50.10"} <= set(
        confidentiality.provision_ids
    )
    assert (
        "provision.rules-4.05.3"
        in rooms["issue.case-center-scope-uploads-and-deadlines"].provision_ids
    )

    assert (
        MEMORANDA_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in memoranda.edges
    }

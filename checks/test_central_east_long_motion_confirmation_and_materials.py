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
TRIAGE_ISSUE_ID = "issue.central-east-long-motion-triage-and-readiness"
ADJOURNMENT_ISSUE_ID = "issue.central-east-long-motion-adjournment-and-cancellation"
ISSUE_ID = "issue.central-east-long-motion-confirmation-and-materials"
PROVISION_IDS = {
    "provision.scj-central-east-pd-85-to-87",
    "provision.scj-central-east-pd-88-to-90",
    "provision.scj-central-east-pd-91-to-94",
    "provision.scj-central-east-pd-95",
}
PROPOSITION_IDS = {
    "proposition.central-east-long-motion-confirmation-is-emailed-filed-and-uploaded",
    "proposition.central-east-long-motion-materials-have-two-express-triage-timing-instructions",
    "proposition.central-east-long-motion-materials-upload-after-calendly-invitation",
    "proposition.central-east-long-motion-factum-is-required-and-due-fourteen-days-before-hearing",
    "proposition.central-east-long-or-complex-motion-needs-linked-compendium",
}


def test_central_east_long_motion_materials_preserve_both_timing_instructions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {
        item.proposition_id
        for item in (
            room.propositions.governing
            + room.propositions.limiting
            + room.propositions.exception
        )
    } >= PROPOSITION_IDS
    assert {
        "proposition.provincial-motion-factum-cap-is-twenty-pages",
        "proposition.court-leave-permits-provincial-motion-factum-over-twenty-pages",
    } <= {
        item.proposition_id
        for item in (room.propositions.limiting + room.propositions.exception)
    }
    assert "provision.scj-civil-pd-41" in {
        item.provision_id for item in room.provisions
    }
    timing = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id.endswith("two-express-triage-timing-instructions")
    )
    assert "fourteen days before Triage Court" in timing.statement
    assert "within fourteen days after obtaining" in timing.statement
    assert room.issue.completeness_items and room.issue.limits

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions >= len(PROVISION_IDS)


def test_long_motion_route_combines_regional_materials_with_shared_rules(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.noticed-motion-confirmation-and-consequences",
        "issue.application-confirmation-and-no-hearing-consequence",
        "issue.motion-material-service-filing-and-deadlines",
        "issue.application-material-service-filing-and-dispensation",
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        triage = explore_issue_journey(registry, TRIAGE_ISSUE_ID, max_depth=1)
        materials = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    assert {TRIAGE_ISSUE_ID, ADJOURNMENT_ISSUE_ID, ISSUE_ID} <= {
        room.issue.issue_id for room in triage.rooms
    }
    triage_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in triage.edges
    }
    assert (
        TRIAGE_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in triage_edges
    assert (ADJOURNMENT_ISSUE_ID, PalaceRelation.AFFECTS, ISSUE_ID) in triage_edges

    rooms = {room.issue.issue_id: room for room in materials.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in materials.edges
    }
    assert set(rooms[ISSUE_ID].provision_ids) >= PROVISION_IDS
    assert (
        "provision.rules-37.10.1"
        in rooms["issue.noticed-motion-confirmation-and-consequences"].provision_ids
    )
    assert (
        "provision.rules-38.09.1"
        in rooms[
            "issue.application-confirmation-and-no-hearing-consequence"
        ].provision_ids
    )
    shared_factum_propositions = {
        item.proposition_id
        for item in (
            rooms[
                "issue.provincial-motion-factum-requirement-and-page-cap"
            ].propositions.limiting
            + rooms[
                "issue.provincial-motion-factum-requirement-and-page-cap"
            ].propositions.exception
        )
    }
    assert {
        "proposition.provincial-motion-factum-cap-is-twenty-pages",
        "proposition.court-leave-permits-provincial-motion-factum-over-twenty-pages",
    } <= shared_factum_propositions
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    } <= {item.authority_id for item in materials.authorities}

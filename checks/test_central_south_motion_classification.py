from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-south-consolidated-practice-direction"
ISSUE_ID = "issue.central-south-short-and-long-motion-classification"
PROVISIONS = {
    "provision.scj-central-south-pd-scope",
    "provision.scj-central-south-pd-129",
    "provision.scj-central-south-pd-135",
    "provision.scj-central-south-pd-136",
}


def test_central_south_motion_classification_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISIONS,
        )

    assert {provision.provision_id for provision in room.provisions} == PROVISIONS
    assert {item.authority_id for item in room.authorities} == {AUTHORITY_ID}
    assert {
        proposition.proposition_id for proposition in room.propositions.governing
    } == {
        "proposition.central-south-direction-applies-with-provincial-direction",
        "proposition.central-south-motion-duration-classifies-short-and-long",
    }
    assert {
        proposition.proposition_id for proposition in room.propositions.context
    } == {"proposition.central-south-long-matters-use-specified-week"}
    assert {provision.provision_id for provision in authority.provisions} == PROVISIONS


def test_central_south_journey_crosses_regional_provincial_and_rules_layers(
    ontario_registry: Path,
) -> None:
    provincial = "issue.provincial-motion-factum-requirement-and-page-cap"
    hearing_mode = "issue.provincial-motion-and-application-hearing-modes"
    factum = "issue.factum-argument-citations-and-electronic-format"
    motion_scheduling = "issue.motion-county-and-hearing-date"
    application_scheduling = "issue.application-place-date-and-counterapplication"
    estimate = "issue.provincial-hearing-time-estimate-consequences"
    attendance = "issue.method-of-attendance-and-objections"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=4)
        attendance_room = explore_issue(registry, attendance)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISIONS,
        )

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {
        ISSUE_ID,
        provincial,
        hearing_mode,
        factum,
        motion_scheduling,
        application_scheduling,
        estimate,
    } <= room_ids
    if attendance not in room_ids:
        assert journey.truncated
        assert attendance in journey.continuation_issue_ids
    assert {
        (ISSUE_ID, PalaceRelation.PREREQUISITE_FOR, provincial),
        (ISSUE_ID, PalaceRelation.PREREQUISITE_FOR, hearing_mode),
        (ISSUE_ID, PalaceRelation.AFFECTS, motion_scheduling),
        (ISSUE_ID, PalaceRelation.AFFECTS, application_scheduling),
        (ISSUE_ID, PalaceRelation.AFFECTS, estimate),
        (provincial, PalaceRelation.PREREQUISITE_FOR, factum),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        *PROVISIONS,
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-40",
        "provision.scj-civil-pd-41",
        "provision.scj-civil-pd-50",
        "provision.scj-civil-pd-55",
        "provision.scj-civil-pd-56-5",
        "provision.scj-civil-pd-56-6",
        "provision.scj-civil-pd-56-7",
        "provision.scj-civil-pd-56-11",
        "provision.scj-civil-pd-85",
        "provision.rules-4.06.1",
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.10",
        "provision.rules-38.03",
    } <= {provision.provision_id for provision in journey.provisions}
    assert "provision.rules-1.08" in {
        provision.provision_id for provision in attendance_room.provisions
    }
    assert {
        AUTHORITY_ID,
        "authority.scj-consolidated-civil-provincial-practice-direction",
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == PROVISIONS

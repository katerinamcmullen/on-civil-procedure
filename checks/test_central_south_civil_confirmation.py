from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    IssueExplorationResult,
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-south-consolidated-practice-direction"
ISSUE_ID = "issue.central-south-civil-confirmation"
PROVISION_IDS = {
    "provision.scj-central-south-pd-148-confirmations-required",
    "provision.scj-central-south-pd-149-confirmation-deadlines",
    "provision.scj-central-south-pd-150-pre-filing-consultation",
    "provision.scj-central-south-pd-151-unconfirmed-motion",
    "provision.scj-central-south-pd-152-to-153-confirmation-content",
    "provision.scj-central-south-pd-154-to-156-confirmation-delivery",
    "provision.scj-central-south-pd-157-revised-confirmation",
}


def _proposition_ids(result: IssueExplorationResult) -> set[str]:
    groups = result.propositions
    return {
        proposition.proposition_id
        for role in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in role
    }


def test_central_south_confirmation_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)

    assert {item.provision_id for item in result.provisions} == {
        "provision.scj-central-south-pd-scope",
        *PROVISION_IDS,
    }
    assert _proposition_ids(result) == {
        "proposition.central-south-direction-applies-with-provincial-direction",
        "proposition.central-south-all-civil-motions-and-applications-require-confirmation",
        "proposition.central-south-confirmation-has-moving-responding-and-joint-routes",
        "proposition.central-south-parties-should-consult-before-confirming-unless-contact-is-prohibited",
        "proposition.central-south-unconfirmed-motion-may-not-proceed",
        "proposition.central-south-confirmation-identifies-issues-materials-and-time-estimate",
        "proposition.central-south-omitted-submission-may-be-treated-as-abandoned",
        "proposition.central-south-confirmation-uses-regional-address-and-case-center",
        "proposition.central-south-resolved-or-adjourned-motion-requires-revised-confirmation",
        "proposition.central-south-revision-failure-leaves-consequences-to-motion-judge",
    }
    assert {item.authority_id for item in result.authorities} == {AUTHORITY_ID}


def test_central_south_confirmation_journey_keeps_regional_and_general_grounding(
    ontario_registry: Path,
) -> None:
    motion_confirmation = "issue.noticed-motion-confirmation-and-consequences"
    application_confirmation = (
        "issue.application-confirmation-and-no-hearing-consequence"
    )
    time = "issue.computation-and-extension-of-time"
    estimate = "issue.provincial-hearing-time-estimate-consequences"
    case_center = "issue.case-center-scope-uploads-and-deadlines"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=3)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {room.issue.issue_id for room in journey.rooms} == {
        ISSUE_ID,
        motion_confirmation,
        application_confirmation,
        time,
        estimate,
        case_center,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (ISSUE_ID, PalaceRelation.AFFECTS, motion_confirmation),
        (ISSUE_ID, PalaceRelation.AFFECTS, application_confirmation),
        (ISSUE_ID, PalaceRelation.AFFECTS, time),
        (ISSUE_ID, PalaceRelation.AFFECTS, estimate),
        (ISSUE_ID, PalaceRelation.AFFECTS, case_center),
    }
    assert {room.issue.issue_id: set(room.provision_ids) for room in journey.rooms} == {
        ISSUE_ID: {"provision.scj-central-south-pd-scope", *PROVISION_IDS},
        motion_confirmation: {
            "provision.rules-4.02",
            "provision.rules-37.10.1",
        },
        application_confirmation: {
            "provision.rules-4.02",
            "provision.rules-38.09.1",
        },
        time: {"provision.rules-3.01", "provision.rules-3.02"},
        estimate: {
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-85",
        },
        case_center: {
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-2",
            "provision.scj-civil-pd-22",
            "provision.scj-civil-pd-25",
            "provision.scj-civil-pd-26",
        },
    }
    assert {form.form_number for form in journey.forms} == {
        "4A",
        "4B",
        "4C",
        "37B",
        "38B",
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.truncated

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
TIMETABLE_ID = "issue.central-east-construction-lien-timetable-pretrial"
FIRST_ID = "issue.central-east-construction-lien-first-substantive-pretrial"
LATER_ID = "issue.central-east-construction-lien-subsequent-pretrials"
LOW_VALUE_ID = "issue.central-east-construction-lien-under-two-hundred-thousand"
PROVISION_IDS = {
    "provision.scj-central-east-pd-171-to-172",
    "provision.scj-central-east-pd-173-to-178",
    "provision.scj-central-east-pd-179",
}
FIRST_PROPOSITIONS = {
    (
        "proposition.central-east-construction-lien-first-pretrial-requires-"
        "trial-team-and-resolution-attendance"
    ),
    (
        "proposition.central-east-construction-lien-first-pretrial-completes-"
        "discovery-and-motion-planning"
    ),
    (
        "proposition.central-east-construction-lien-first-pretrial-needs-"
        "current-land-action-and-lien-record"
    ),
    (
        "proposition.central-east-construction-lien-pretrial-memorandum-and-"
        "service-proof-are-due-seven-days"
    ),
    (
        "proposition.central-east-construction-lien-first-pretrial-needs-"
        "experts-order-and-trial-estimate"
    ),
}
LATER_PROPOSITIONS = {
    "proposition.central-east-construction-lien-subsequent-pretrial-requires-trial-team",
    (
        "proposition.central-east-construction-lien-later-pretrial-assesses-"
        "progress-and-order-compliance"
    ),
    (
        "proposition.central-east-construction-lien-pretrial-memorandum-and-"
        "service-proof-are-due-seven-days"
    ),
    (
        "proposition.central-east-construction-lien-later-pretrial-orders-"
        "become-formal-order"
    ),
    (
        "proposition.central-east-construction-lien-pretrial-promotes-"
        "summary-readiness-with-costs"
    ),
    "proposition.central-east-construction-lien-ready-action-gets-trial-or-triage",
}
LOW_VALUE_PROPOSITION = (
    "proposition.central-east-under-two-hundred-thousand-construction-lien-"
    "has-two-pretrial-cap"
)


def _proposition_ids(room) -> set[str]:
    groups = room.propositions
    return {
        proposition.proposition_id
        for proposition in (
            groups.governing
            + groups.supporting
            + groups.limiting
            + groups.contrary
            + groups.exception
            + groups.context
        )
    }


def test_construction_lien_substantive_pretrials_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        first = explore_issue(registry, FIRST_ID)
        later = explore_issue(registry, LATER_ID)
        low_value = explore_issue(registry, LOW_VALUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert _proposition_ids(first) >= FIRST_PROPOSITIONS
    assert _proposition_ids(later) >= LATER_PROPOSITIONS
    assert LOW_VALUE_PROPOSITION in _proposition_ids(low_value)

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_lien_timetable_journey_retrieves_three_stage_readiness_and_shared_law(
    ontario_registry: Path,
) -> None:
    documents = "issue.affidavit-of-documents-and-continuing-disclosure"
    examinations = "issue.oral-examination-reexamination-and-objections"
    experts = "issue.expert-reports-and-testimony"
    memoranda = "issue.central-east-pretrial-memoranda-and-confirmation"
    time = "issue.computation-and-extension-of-time"
    costs = "issue.costs-discretion-and-factors"
    trial_list = "issue.trial-list-placement-readiness-and-progression"
    triage = "issue.central-east-triage-court-scope-and-location"
    contexts = {
        documents,
        examinations,
        experts,
        memoranda,
        time,
        costs,
        trial_list,
        triage,
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, TIMETABLE_ID, max_depth=3)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {TIMETABLE_ID, FIRST_ID, LATER_ID, LOW_VALUE_ID, *contexts} <= set(rooms)
    assert {
        (TIMETABLE_ID, PalaceRelation.PREREQUISITE_FOR, FIRST_ID),
        (FIRST_ID, PalaceRelation.PREREQUISITE_FOR, LATER_ID),
        (LATER_ID, PalaceRelation.AFFECTS, LOW_VALUE_ID),
        (FIRST_ID, PalaceRelation.AFFECTS, documents),
        (FIRST_ID, PalaceRelation.AFFECTS, examinations),
        (FIRST_ID, PalaceRelation.AFFECTS, experts),
        (FIRST_ID, PalaceRelation.AFFECTS, memoranda),
        (FIRST_ID, PalaceRelation.AFFECTS, time),
        (LATER_ID, PalaceRelation.AFFECTS, costs),
        (LATER_ID, PalaceRelation.AFFECTS, memoranda),
        (LATER_ID, PalaceRelation.AFFECTS, trial_list),
        (LATER_ID, PalaceRelation.AFFECTS, triage),
    } <= edges

    assert _proposition_ids(rooms[FIRST_ID]) >= FIRST_PROPOSITIONS
    assert _proposition_ids(rooms[LATER_ID]) >= LATER_PROPOSITIONS
    assert LOW_VALUE_PROPOSITION in _proposition_ids(rooms[LOW_VALUE_ID])
    assert "provision.rules-30.03-1-to-3" in rooms[documents].provision_ids
    assert "provision.rules-34.12" in rooms[examinations].provision_ids
    assert "provision.rules-53.03" in rooms[experts].provision_ids
    assert "provision.scj-central-east-pd-127-to-131" in rooms[memoranda].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
    assert "provision.rules-57.01" in rooms[costs].provision_ids
    assert "provision.rules-48.05" in rooms[trial_list].provision_ids
    assert "provision.scj-central-east-pd-142-to-144" in rooms[triage].provision_ids

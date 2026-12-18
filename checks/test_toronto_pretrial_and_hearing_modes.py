from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue_journey, get_authority
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
READINESS_ID = "issue.toronto-pretrial-mode-eligibility-and-readiness"
MATERIALS_ID = "issue.toronto-pretrial-materials-and-case-center-routing"
MANAGEMENT_ID = "issue.toronto-pretrial-trial-management"
DATE_CHANGE_ID = "issue.toronto-pretrial-date-change"
IN_COURT_ID = "issue.toronto-in-court-hearing-mode-agreement-and-objection"
OUT_OF_COURT_ID = "issue.toronto-out-of-court-examination-and-mediation-modes"
D4_D5_PROVISIONS = {
    "provision.scj-toronto-pd-civil-52-to-54-pretrial-mode-and-readiness",
    "provision.scj-toronto-pd-civil-55-pretrial-trial-management",
    "provision.scj-toronto-pd-civil-56-pretrial-date-change",
    "provision.scj-toronto-pd-civil-57-to-62-pretrial-materials",
    "provision.scj-toronto-pd-civil-63-to-64-in-court-modes",
    "provision.scj-toronto-pd-civil-65-out-of-court-modes",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _proposition_ids(room) -> set[str]:
    groups = room.propositions
    return {
        proposition.proposition_id
        for propositions in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in propositions
    }


def test_toronto_pretrial_and_mode_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=D4_D5_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == D4_D5_PROVISIONS


def test_toronto_pretrial_journey_crosses_regional_rules_and_provincial_layers(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, READINESS_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        READINESS_ID,
        MATERIALS_ID,
        MANAGEMENT_ID,
        DATE_CHANGE_ID,
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.pretrial-attendance-authority-and-agenda",
        "issue.pretrial-report-certification-and-lawyer-undertaking",
        "issue.simplified-pretrial-materials-and-trial-planning",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.method-of-attendance-and-objections",
        "issue.provincial-conference-and-scheduling-hearing-modes",
    } <= set(rooms)
    assert {
        (READINESS_ID, PalaceRelation.PREREQUISITE_FOR, MATERIALS_ID),
        (MATERIALS_ID, PalaceRelation.PREREQUISITE_FOR, MANAGEMENT_ID),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "proposition.toronto-pretrial-is-presumptively-remote-subject-to-rule1-08-and-discretion",
        "proposition.toronto-pretrial-requires-fixed-trial-date-settlement-authority-and-no-readiness-impediment",
        "proposition.toronto-pretrial-readiness-certificate-is-due-thirty-days-through-portal",
    } <= _proposition_ids(rooms[READINESS_ID])
    assert {
        "proposition.toronto-pretrial-briefs-reports-and-simplified-materials-have-five-day-routes",
        "proposition.toronto-pretrial-evidence-links-and-voluminous-records-use-distinct-routes",
        "proposition.toronto-pretrial-material-guidelines-remain-discretionary",
        "proposition.toronto-pretrial-briefs-and-reports-use-case-center-not-portal-or-email",
    } <= _proposition_ids(rooms[MATERIALS_ID])
    provision_ids = {item.provision_id for item in journey.provisions}
    assert {
        "provision.scj-toronto-pd-civil-52-to-54-pretrial-mode-and-readiness",
        "provision.scj-toronto-pd-civil-55-pretrial-trial-management",
        "provision.scj-toronto-pd-civil-56-pretrial-date-change",
        "provision.scj-toronto-pd-civil-57-to-62-pretrial-materials",
        "provision.rules-1.08",
        "provision.rules-50.03.1",
        "provision.rules-50.04",
        "provision.rules-50.08",
        "provision.rules-50.13",
        "provision.rules-76.10",
        "provision.scj-civil-pd-56-1-to-4",
    } <= provision_ids
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_toronto_pretrial_date_change_retrieves_scheduling_remedy_and_conference(
    ontario_registry: Path,
) -> None:
    scheduling = "issue.action-pretrial-conference-scheduling"
    conference = "issue.rule-50-case-conference-route-agenda-and-powers"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DATE_CHANGE_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {DATE_CHANGE_ID, scheduling, conference} <= set(rooms)
    assert (
        DATE_CHANGE_ID,
        PalaceRelation.REMEDY_FOR,
        scheduling,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert "provision.rules-50.13" in rooms[conference].provision_ids


def test_toronto_in_court_mode_retrieves_every_provincial_event_branch_and_rule_route(
    ontario_registry: Path,
) -> None:
    framework = "issue.provincial-civil-hearing-mode-framework"
    conferences = "issue.provincial-conference-and-scheduling-hearing-modes"
    motions = "issue.provincial-motion-and-application-hearing-modes"
    trials = "issue.provincial-trial-and-assessment-hearing-modes"
    attendance = "issue.method-of-attendance-and-objections"
    case_conference = "issue.rule-50-case-conference-route-agenda-and-powers"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, IN_COURT_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        IN_COURT_ID,
        framework,
        conferences,
        motions,
        trials,
        attendance,
        case_conference,
    } <= set(rooms)
    assert "provision.rules-1.08" in rooms[attendance].provision_ids
    assert "provision.rules-50.13" in rooms[case_conference].provision_ids
    assert "provision.scj-civil-pd-56-1-to-4" in rooms[conferences].provision_ids
    assert "provision.scj-civil-pd-56-5" in rooms[motions].provision_ids
    assert "provision.scj-civil-pd-56-8-to-9" in rooms[trials].provision_ids


def test_toronto_out_of_court_modes_retrieve_each_rules_disagreement_route(
    ontario_registry: Path,
) -> None:
    attendance = "issue.method-of-attendance-and-objections"
    examination = "issue.oral-examination-reexamination-and-objections"
    action_mediation = "issue.mandatory-action-mediation-geographic-and-transfer-scope"
    mandatory_estate = "issue.mandatory-estate-mediation-directions"
    ordered_estate = "issue.court-ordered-estate-mediation-directions"
    case_conference = "issue.rule-50-case-conference-route-agenda-and-powers"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, OUT_OF_COURT_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        OUT_OF_COURT_ID,
        attendance,
        examination,
        action_mediation,
        mandatory_estate,
        ordered_estate,
        case_conference,
    } <= set(rooms)
    assert "provision.rules-1.08" in rooms[attendance].provision_ids
    assert "provision.rules-34.12" in rooms[examination].provision_ids
    assert "provision.rules-24.1.04" in rooms[action_mediation].provision_ids
    assert "provision.rules-75.1.05" in rooms[mandatory_estate].provision_ids
    assert "provision.rules-75.2.03" in rooms[ordered_estate].provision_ids
    assert "provision.rules-50.13" in rooms[case_conference].provision_ids

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-southwest-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
MODE_ID = "issue.southwest-civil-mode-and-deviation"
FILING_ID = "issue.southwest-civil-filing-and-compendium"
CASE_CENTER_ID = "issue.southwest-case-center-and-authority-links"
SHORT_ID = "issue.southwest-short-motion-adjournment-and-confirmation"
SPECIAL_ID = "issue.southwest-special-appointment-readiness"
SPECIAL_CONTROL_ID = "issue.southwest-special-appointment-factum-and-date-control"
PRETRIAL_ID = "issue.southwest-pretrial-brief-and-readiness"
ADJOURNMENT_ID = "issue.southwest-london-trial-and-pretrial-adjournment"
LONG_TRIAL_ID = "issue.southwest-long-trial-sittings"
MORTGAGE_ID = "issue.southwest-mortgage-commencement"
COMMERCIAL_GATE_ID = "issue.southwest-london-commercial-time-sensitive-routing"
COMMERCIAL_ROUTE_ID = (
    "issue.southwest-london-commercial-ordinary-and-single-judge-route"
)
ESTATE_GATE_ID = "issue.southwest-contested-estate-directions-gate"
ESTATE_DIRECTIONS_ID = (
    "issue.southwest-contested-estate-directions-content-and-scheduling"
)
ESTATE_ESTIMATE_ID = "issue.southwest-contested-estate-hearing-estimate"
PROVISION_IDS = {
    "provision.scj-southwest-pd-scope",
    "provision.scj-southwest-pd-1-to-8-and-16-civil-mode",
    "provision.scj-southwest-pd-17-to-19-civil-filing-compendium",
    "provision.scj-southwest-pd-20-to-26-civil-case-center",
    "provision.scj-southwest-pd-27-to-29-civil-part-scope",
    "provision.scj-southwest-pd-30-to-35-short-motion-confirmation",
    "provision.scj-southwest-pd-36-to-37-special-appointment-readiness",
    "provision.scj-southwest-pd-38-to-40-special-factum-date-control",
    "provision.scj-southwest-pd-41-pretrial-material-and-readiness",
    "provision.scj-southwest-pd-42-and-44-london-trial-pretrial-adjournment",
    "provision.scj-southwest-pd-43-long-trial-sittings",
    "provision.scj-southwest-pd-44-mortgage-commencement",
    "provision.scj-southwest-pd-45-46-47a-c-e-j-commercial-scope",
    "provision.scj-southwest-pd-48-to-50-commercial-procedure",
    "provision.scj-southwest-pd-51-to-53-estate-directions-gate",
    "provision.scj-southwest-pd-54-estate-directions-subjects",
    "provision.scj-southwest-pd-55-estate-directions-scheduling",
    "provision.scj-southwest-pd-56-estate-hearing-estimate",
}
ANSWER_READY_DETAILS = {
    MODE_ID: ("strictly enforced", "sound reasons", "gowning requirements"),
    FILING_ID: ("not accepted or uploaded", "only material they intend"),
    CASE_CENTER_ID: ("unfiled document", "prevent the hearing"),
    SHORT_ID: (
        "two consent adjournments",
        "four days' notice",
        "2 p.m. five business days",
        "one-week adjournment",
        "abandonment",
    ),
    SPECIAL_ID: (
        "certificate of readiness of special appointment",
        "presiding judge resolves",
    ),
    SPECIAL_CONTROL_ID: (
        "at least seven days",
        "at least four days",
        "certificate of readiness of special appointment",
        "local administrative judge",
    ),
    PRETRIAL_ID: ("rule 50 requires", "electronically during the conference"),
    COMMERCIAL_GATE_ID: ("secured-transactions", "incidental matters"),
    ESTATE_DIRECTIONS_ID: (
        "through the trial coordinator",
        "15 minutes at 9:30",
        "30 minutes at 9:30",
        "each party files",
    ),
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _edges(journey):
    return {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_southwest_civil_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert authority.authority.currency_date.isoformat() == "2026-05-01"
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_southwest_direct_packets_preserve_operational_details(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        statements = {}
        for issue_id in ANSWER_READY_DETAILS:
            groups = explore_issue(registry, issue_id).propositions
            statements[issue_id] = " ".join(
                proposition.statement
                for propositions in (
                    groups.governing,
                    groups.supporting,
                    groups.limiting,
                    groups.contrary,
                    groups.exception,
                    groups.context,
                )
                for proposition in propositions
            ).casefold()

    for issue_id, expected_phrases in ANSWER_READY_DETAILS.items():
        assert all(phrase in statements[issue_id] for phrase in expected_phrases)


def test_southwest_mode_reaches_provincial_and_rule_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MODE_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        MODE_ID,
        "issue.provincial-civil-hearing-mode-framework",
        "issue.method-of-attendance-and-objections",
        "issue.provincial-motion-and-application-hearing-modes",
    } <= set(rooms)
    assert (
        "provision.rules-1.08"
        in rooms["issue.method-of-attendance-and-objections"].provision_ids
    )
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        not in rooms[MODE_ID].provision_ids
    )


def test_southwest_filing_traverses_case_center_portals_and_authorities(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, FILING_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        FILING_ID,
        CASE_CENTER_ID,
        "issue.civil-claims-online-portal",
        "issue.civil-submissions-online-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.provincial-authority-book-source-and-content",
        "issue.book-of-authorities-requirement-and-content",
    } <= set(rooms)
    assert (
        FILING_ID,
        PalaceRelation.PREREQUISITE_FOR,
        CASE_CENTER_ID,
    ) in _edges(journey)
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_southwest_motion_journey_branches_then_reaches_factum_control(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SHORT_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        SHORT_ID,
        SPECIAL_ID,
        SPECIAL_CONTROL_ID,
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.application-material-service-filing-and-dispensation",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.noticed-motion-confirmation-and-consequences",
        "issue.application-confirmation-and-no-hearing-consequence",
        "issue.method-of-attendance-and-objections",
    } <= set(rooms)
    assert {
        (SHORT_ID, PalaceRelation.ALTERNATIVE_TO, SPECIAL_ID),
        (SPECIAL_ID, PalaceRelation.PREREQUISITE_FOR, SPECIAL_CONTROL_ID),
    } <= _edges(journey)
    assert (
        "provision.rules-37.10"
        in rooms[
            "issue.provincial-motion-factum-requirement-and-page-cap"
        ].provision_ids
    )
    assert (
        "provision.rules-38.09"
        in rooms[
            "issue.application-material-service-filing-and-dispensation"
        ].provision_ids
    )


def test_southwest_pretrial_journey_grounds_readiness_without_false_trial_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, PRETRIAL_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        PRETRIAL_ID,
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.pretrial-report-certification-and-lawyer-undertaking",
        "issue.pretrial-documents-and-costs",
        "issue.expert-reports-and-testimony",
        "issue.case-center-scope-uploads-and-deadlines",
    } <= set(rooms)
    assert ADJOURNMENT_ID not in rooms
    assert LONG_TRIAL_ID not in rooms
    assert not {
        edge
        for edge in _edges(journey)
        if edge[0] == PRETRIAL_ID and edge[1] == PalaceRelation.PREREQUISITE_FOR
    }
    assert (
        "provision.rules-50.04"
        in rooms["issue.pretrial-readiness-certificate-and-brief"].provision_ids
    )
    assert (
        "provision.rules-53.03"
        in rooms["issue.expert-reports-and-testimony"].provision_ids
    )


def test_southwest_trial_adjournment_reuses_trial_and_pretrial_rules(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ADJOURNMENT_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        ADJOURNMENT_ID,
        "issue.trial-attendance-and-adjournment",
        "issue.action-pretrial-conference-scheduling",
    } <= set(rooms)
    assert (
        "provision.rules-52.02"
        in rooms["issue.trial-attendance-and-adjournment"].provision_ids
    )
    assert (
        "provision.rules-50.02"
        in rooms["issue.action-pretrial-conference-scheduling"].provision_ids
    )
    assert "issue.motion-record-contents-and-supplemental-materials" not in rooms
    assert "issue.trial-list-placement-readiness-and-progression" not in rooms


def test_southwest_mortgage_route_reuses_commencement_and_mortgage_rules(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MORTGAGE_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        MORTGAGE_ID,
        "issue.place-of-commencement-and-mortgage-county",
        "issue.mortgage-action-scope-and-default-reference",
    } <= set(rooms)
    assert (
        "provision.rules-13.1.01"
        in rooms["issue.place-of-commencement-and-mortgage-county"].provision_ids
    )
    assert (
        "provision.rules-64.01"
        in rooms["issue.mortgage-action-scope-and-default-reference"].provision_ids
    )
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        in rooms[MORTGAGE_ID].provision_ids
    )


def test_southwest_commercial_journey_keeps_time_and_duration_branches_distinct(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, COMMERCIAL_GATE_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        COMMERCIAL_GATE_ID,
        COMMERCIAL_ROUTE_ID,
        SHORT_ID,
        SPECIAL_ID,
        "issue.complicated-proceeding-motion-assignment",
    } <= set(rooms)
    assert {
        (
            COMMERCIAL_ROUTE_ID,
            PalaceRelation.ALTERNATIVE_TO,
            COMMERCIAL_GATE_ID,
        ),
        (COMMERCIAL_ROUTE_ID, PalaceRelation.AFFECTS, SHORT_ID),
        (COMMERCIAL_ROUTE_ID, PalaceRelation.AFFECTS, SPECIAL_ID),
    } <= _edges(journey)
    assert SPECIAL_CONTROL_ID not in rooms
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        not in rooms[COMMERCIAL_GATE_ID].provision_ids
    )
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        in rooms[COMMERCIAL_ROUTE_ID].provision_ids
    )
    assert (
        "provision.rules-37.15"
        in rooms["issue.complicated-proceeding-motion-assignment"].provision_ids
    )


def test_southwest_estate_journey_reaches_directions_evidence_and_estimate(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ESTATE_GATE_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        ESTATE_GATE_ID,
        ESTATE_DIRECTIONS_ID,
        ESTATE_ESTIMATE_ID,
        "issue.contentious-estate-directions",
        "issue.passing-accounts-filing-service-and-representation",
        "issue.estate-trustee-during-litigation-certificate",
        "issue.documentary-discovery-scope",
        "issue.oral-discovery-question-scope",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.expert-reports-and-testimony",
        "issue.provincial-hearing-time-estimate-consequences",
    } <= set(rooms)
    assert {
        (
            ESTATE_GATE_ID,
            PalaceRelation.PREREQUISITE_FOR,
            ESTATE_DIRECTIONS_ID,
        ),
        (
            ESTATE_GATE_ID,
            PalaceRelation.AFFECTS,
            ESTATE_ESTIMATE_ID,
        ),
    } <= _edges(journey)
    assert (
        "provision.rules-75.06"
        in rooms["issue.contentious-estate-directions"].provision_ids
    )
    assert (
        "provision.rules-74.18"
        in rooms[
            "issue.passing-accounts-filing-service-and-representation"
        ].provision_ids
    )
    assert (
        "provision.rules-30.02"
        in rooms["issue.documentary-discovery-scope"].provision_ids
    )
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        in rooms[ESTATE_DIRECTIONS_ID].provision_ids
    )
    assert (
        "provision.scj-southwest-pd-27-to-29-civil-part-scope"
        in rooms[ESTATE_ESTIMATE_ID].provision_ids
    )

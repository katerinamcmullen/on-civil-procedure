from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-west-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
MODE_ID = "issue.central-west-civil-mode-and-change"
FILING_ID = "issue.central-west-civil-filing-channels-and-format"
CASE_CENTER_ID = "issue.central-west-case-center-lifecycle-and-release"
CALENDLY_ID = "issue.central-west-calendly-civil-scheduling"
SHORT_CLASSIFICATION_ID = "issue.central-west-short-motion-classification-and-estimate"
SHORT_MATERIALS_ID = "issue.central-west-short-motion-materials-and-scheduling"
SHORT_CONFIRMATION_ID = "issue.central-west-short-motion-confirmation-and-resolution"
LONG_TRIAGE_ID = "issue.central-west-long-motion-timetable-and-triage"
LONG_ADJOURNMENT_ID = "issue.central-west-long-motion-adjournment-and-settlement"
LONG_CONFIRMATION_ID = (
    "issue.central-west-long-motion-factum-compendium-and-confirmation"
)
BASKET_ID = "issue.central-west-basket-motion-route"
TRANSFER_ID = "issue.central-west-civil-transfer-and-mortgage-commencement"
URGENT_ID = "issue.central-west-urgent-motion-and-receivership-routing"
TRIAL_LIST_ID = "issue.central-west-trial-list-assignment-and-restoration"
PRETRIAL_ID = "issue.central-west-pretrial-scheduling-report-and-experts"
TRIAL_ADJOURNMENT_ID = "issue.central-west-trial-adjournment"
PROVISION_IDS = {
    "provision.scj-central-west-pd-scope",
    "provision.scj-central-west-pd-civil-modes-and-change",
    "provision.scj-central-west-pd-2-to-10-civil-filing",
    "provision.scj-central-west-pd-13-to-18-civil-case-center",
    "provision.scj-central-west-pd-19-to-22-civil-protected-and-release",
    "provision.scj-central-west-pd-23-to-25-civil-calendly",
    "provision.scj-central-west-pd-26-to-29-short-classification",
    "provision.scj-central-west-pd-30-to-34-short-materials",
    "provision.scj-central-west-pd-35-to-43-civil-short-scheduling",
    "provision.scj-central-west-pd-44-to-52-civil-short-confirmation",
    "provision.scj-central-west-pd-53-to-67-long-initiation-triage",
    "provision.scj-central-west-pd-68-to-83-long-adjournment-settlement",
    "provision.scj-central-west-pd-84-to-88-long-factum-confirmation",
    "provision.scj-central-west-pd-89-to-91-basket-motion",
    "provision.scj-central-west-pd-97-to-98-civil-transfer-mortgage",
    "provision.scj-central-west-pd-100-to-107-civil-urgent-receivership",
    "provision.scj-central-west-pd-111-to-114-trial-list",
    "provision.scj-central-west-pd-115-to-120-pretrial",
    "provision.scj-central-west-pd-121-trial-adjournment",
}
ANSWER_READY_DETAILS = {
    CALENDLY_ID: (
        "brampton, milton, orangeville",
        "walkerton each list civil regular motions",
        "brampton pre-trials are scheduled at assignment court",
    ),
    FILING_ID: (
        "12-point-font",
        "fewer than five business days",
        "accessibility-related alternate filing",
        "fee-bearing document is submitted",
        "location-specific trial office",
    ),
    MODE_ID: (
        "short or long motions and applications",
        "urgent-motion requests",
        "inside 14 days requires an emergency",
    ),
    BASKET_ID: (
        "hyperlinks and bookmarks",
        "viva voce hearing",
        "may attract costs",
    ),
    CASE_CENTER_ID: (
        "replacement counsel",
        "advised at the start of the hearing",
        "unredacted rule 7",
    ),
    TRANSFER_ID: ("peel at brampton", "grey or bruce at owen sound"),
    LONG_ADJOURNMENT_ID: (
        "at least 21 days",
        "bill of costs",
        "costs outlines",
    ),
    LONG_CONFIRMATION_ID: (
        "over 20 pages",
        "unless a judge directs otherwise",
        "2 p.m. seven days",
    ),
    LONG_TRIAGE_ID: ("within 45 days", "where necessary"),
    PRETRIAL_ID: ("within 120 days", "at least 90 days", "trial rescheduling"),
    SHORT_CONFIRMATION_ID: (
        "2 p.m. five business days",
        "10 a.m. three business days",
        "court order prohibits",
    ),
    SHORT_CLASSIFICATION_ID: (
        "pace required to review documents and authorities",
        "both motions may be adjourned to triage court",
        "adjournment before or during the hearing",
    ),
    SHORT_MATERIALS_ID: (
        "exceptional circumstances",
        "scheduling and confirmation",
        "inside five days",
    ),
    TRIAL_LIST_ID: (
        "where the registrar provides",
        "granted rarely",
        "without another attendance",
    ),
    URGENT_ID: (
        "unnecessary, inappropriate, or not reasonably possible",
        "regional senior justice",
    ),
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _edges(journey):
    return {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def _proposition_ids(exploration) -> set[str]:
    groups = exploration.propositions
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


def test_central_west_civil_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert authority.authority.currency_date.isoformat() == "2026-06-01"
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_central_west_direct_packets_preserve_operational_details(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for issue_id, expected_phrases in ANSWER_READY_DETAILS.items():
            groups = explore_issue(registry, issue_id).propositions
            statement = " ".join(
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
            assert all(phrase in statement for phrase in expected_phrases)


def test_central_west_filing_traverses_portals_case_center_and_release(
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
        "issue.provincial-case-center-upload-controls",
        "issue.order-issuance-and-delivery",
    } <= set(rooms)
    assert (
        FILING_ID,
        PalaceRelation.PREREQUISITE_FOR,
        CASE_CENTER_ID,
    ) in _edges(journey)
    assert (
        "provision.rules-4.05.1"
        in rooms["issue.civil-claims-online-portal"].provision_ids
    )
    assert (
        "provision.rules-4.05.2"
        in rooms["issue.civil-submissions-online-portal"].provision_ids
    )


def test_central_west_calendly_branches_to_motion_and_pretrial_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CALENDLY_ID, max_depth=1)

    assert {
        CALENDLY_ID,
        SHORT_MATERIALS_ID,
        PRETRIAL_ID,
    } <= set(_rooms(journey))
    assert {
        (
            CALENDLY_ID,
            PalaceRelation.PREREQUISITE_FOR,
            SHORT_MATERIALS_ID,
        ),
        (
            CALENDLY_ID,
            PalaceRelation.PREREQUISITE_FOR,
            PRETRIAL_ID,
        ),
    } <= _edges(journey)
    assert {
        "provision.scj-central-west-pd-23-to-25-civil-calendly",
        "provision.scj-central-west-pd-115-to-120-pretrial",
    } <= set(_rooms(journey)[CALENDLY_ID].provision_ids)


def test_central_west_short_motion_traverses_classification_to_confirmation(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, SHORT_CONFIRMATION_ID)
        journey = explore_issue_journey(
            registry,
            SHORT_CLASSIFICATION_ID,
            max_depth=3,
        )

    rooms = _rooms(journey)
    assert {
        SHORT_CLASSIFICATION_ID,
        SHORT_MATERIALS_ID,
        SHORT_CONFIRMATION_ID,
        LONG_TRIAGE_ID,
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.noticed-motion-confirmation-and-consequences",
        "issue.application-confirmation-and-no-hearing-consequence",
        "issue.case-center-scope-uploads-and-deadlines",
    } <= set(rooms)
    assert {
        (
            SHORT_CLASSIFICATION_ID,
            PalaceRelation.PREREQUISITE_FOR,
            SHORT_MATERIALS_ID,
        ),
        (
            SHORT_MATERIALS_ID,
            PalaceRelation.PREREQUISITE_FOR,
            SHORT_CONFIRMATION_ID,
        ),
        (
            LONG_TRIAGE_ID,
            PalaceRelation.ALTERNATIVE_TO,
            SHORT_CLASSIFICATION_ID,
        ),
    } <= _edges(journey)
    assert (
        "proposition.central-west-short-motion-confirmation-preserves-and-scopes-hearing"
        in _proposition_ids(exploration)
    )
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_central_west_long_motion_traverses_readiness_adjournment_and_argument(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, LONG_TRIAGE_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        LONG_TRIAGE_ID,
        LONG_ADJOURNMENT_ID,
        LONG_CONFIRMATION_ID,
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.noticed-motion-confirmation-and-consequences",
    } <= set(rooms)
    assert {
        (
            LONG_TRIAGE_ID,
            PalaceRelation.PREREQUISITE_FOR,
            LONG_ADJOURNMENT_ID,
        ),
        (
            LONG_TRIAGE_ID,
            PalaceRelation.PREREQUISITE_FOR,
            LONG_CONFIRMATION_ID,
        ),
    } <= _edges(journey)


def test_central_west_urgent_route_branches_to_notice_short_and_long_paths(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, URGENT_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        URGENT_ID,
        SHORT_MATERIALS_ID,
        LONG_TRIAGE_ID,
        SHORT_CONFIRMATION_ID,
        LONG_ADJOURNMENT_ID,
        LONG_CONFIRMATION_ID,
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.draft-order-preparation-and-content",
    } <= set(rooms)
    assert (
        "provision.rules-37.07"
        in rooms["issue.motion-notice-service-and-without-notice-orders"].provision_ids
    )


def test_central_west_basket_route_reuses_notice_order_and_format_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, BASKET_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        BASKET_ID,
        SHORT_CLASSIFICATION_ID,
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.draft-order-preparation-and-content",
        "issue.case-center-format-compendium-and-file-distinction",
    } <= set(rooms)


def test_central_west_transfer_route_reuses_rules_transfer_and_mortgage_rooms(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, TRANSFER_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        TRANSFER_ID,
        "issue.transfer-motion-location-and-in-person-hearing",
        "issue.party-motion-to-transfer-county",
        "issue.interest-of-justice-county-transfer-factors",
        "issue.mortgage-action-scope-and-default-reference",
    } <= set(rooms)
    assert (
        "provision.rules-13.1.02"
        in rooms["issue.transfer-motion-location-and-in-person-hearing"].provision_ids
    )
    assert (
        "provision.rules-64.01"
        in rooms["issue.mortgage-action-scope-and-default-reference"].provision_ids
    )


def test_central_west_trial_journey_connects_set_down_pretrial_and_adjournment(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, TRIAL_LIST_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        TRIAL_LIST_ID,
        PRETRIAL_ID,
        TRIAL_ADJOURNMENT_ID,
        "issue.discovery-after-setting-down",
        "issue.trial-list-placement-readiness-and-progression",
        "issue.trial-list-carryover-and-relisting-after-strike",
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-report-certification-and-lawyer-undertaking",
        "issue.expert-reports-and-testimony",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.motion-record-contents-and-supplemental-materials",
    } <= set(rooms)
    assert {
        (
            TRIAL_LIST_ID,
            PalaceRelation.PREREQUISITE_FOR,
            PRETRIAL_ID,
        ),
        (
            PRETRIAL_ID,
            PalaceRelation.PREREQUISITE_FOR,
            TRIAL_ADJOURNMENT_ID,
        ),
    } <= _edges(journey)
    assert (
        "provision.rules-48.04-1"
        in rooms["issue.discovery-after-setting-down"].provision_ids
    )
    assert (
        "provision.rules-48.11"
        in rooms["issue.trial-list-carryover-and-relisting-after-strike"].provision_ids
    )
    assert (
        "provision.rules-50.08"
        in rooms[
            "issue.pretrial-report-certification-and-lawyer-undertaking"
        ].provision_ids
    )
    assert (
        "provision.rules-53.03"
        in rooms["issue.expert-reports-and-testimony"].provision_ids
    )


def test_central_west_mode_route_reuses_rules_and_provincial_mode_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MODE_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        MODE_ID,
        "issue.method-of-attendance-and-objections",
        "issue.provincial-civil-hearing-mode-framework",
    } <= set(rooms)
    assert (
        "provision.rules-1.08"
        in rooms["issue.method-of-attendance-and-objections"].provision_ids
    )

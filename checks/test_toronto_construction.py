from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
ROUTING_ID = "issue.toronto-construction-judge-and-associate-judge-routing"
APPEARANCE_ID = "issue.toronto-construction-appearance-and-seized-associate-judge"
SHORT_ID = "issue.toronto-construction-short-motion-booking"
LONG_ID = "issue.toronto-construction-long-and-urgent-motion-booking"
TRIAL_MANAGEMENT_ID = "issue.toronto-construction-trial-management-and-reference-trial"
SETTLEMENT_ID = "issue.toronto-construction-settlement-conference"
WRITTEN_ID = "issue.toronto-construction-written-motion-and-filing-route"
URGENT_ORDER_ID = "issue.toronto-construction-urgent-order-issuance"
VACATING_MATERIAL_ID = "issue.toronto-construction-vacating-lien-security-materials"
VACATING_POSTING_ID = "issue.toronto-construction-vacating-order-posting-and-service"
CHANGE_SECURITY_ID = "issue.toronto-construction-substitute-reduce-and-discharge"
ORDER_FOR_TRIAL_ID = "issue.toronto-construction-order-for-trial"
MATERIALS_ID = "issue.toronto-construction-motion-and-hearing-materials"
PROVISION_IDS = {
    "provision.scj-toronto-pd-construction-1-to-2-judge-routing",
    "provision.scj-toronto-pd-construction-3-associate-judge-routing",
    "provision.scj-toronto-pd-construction-4-to-6-appearance-and-seized-routing",
    "provision.scj-toronto-pd-construction-7-1-to-7-2-short-motion-booking",
    "provision.scj-toronto-pd-construction-7-3-to-7-4-long-and-urgent-motion-booking",
    "provision.scj-toronto-pd-construction-8-trial-management",
    "provision.scj-toronto-pd-construction-9-settlement-conference",
    "provision.scj-toronto-pd-construction-10-reference-trial",
    "provision.scj-toronto-pd-construction-11-to-13-written-motion-route",
    "provision.scj-toronto-pd-construction-14-urgent-and-nontoronto-orders",
    "provision.scj-toronto-pd-construction-16-1-to-16-4-vacating-material-and-security",
    "provision.scj-toronto-pd-construction-16-5-to-16-8-vacating-posting-and-service",
    "provision.scj-toronto-pd-construction-17-to-19-substitute-reduce-and-discharge",
    "provision.scj-toronto-pd-construction-20-order-for-trial",
    "provision.scj-toronto-pd-construction-21-to-22-filing-channels",
    "provision.scj-toronto-pd-construction-23-to-26-format-email-participants-and-case-center",
}
ANSWER_READY_DETAILS = {
    SHORT_ID: (
        "before using calendly",
        "not guaranteed until the court confirms",
        "reviewed for sufficient available motion time",
    ),
    LONG_ID: (
        "proposed dates",
        "including through an existing reference",
        "duration, timetable, and return date",
    ),
    TRIAL_MANAGEMENT_ID: (
        "assigned in that order",
        "constituted at that first hearing",
    ),
    VACATING_POSTING_ID: ("but not a cheque or draft", "non-toronto route"),
    VACATING_MATERIAL_ID: (
        "authority-to-bind information",
        "existing lien file",
        "time-sensitive submission",
    ),
    SETTLEMENT_ID: (
        "timeframes rather than dates",
        "trial-ready or already scheduled",
        "reference associate judge and court scheduling produce directions",
    ),
    ORDER_FOR_TRIAL_ID: ("failure to preselect a date may cause rejection",),
    CHANGE_SECURITY_ID: (
        "transfers the lien charge",
        "satisfied, released, discharged, or vacated",
        "section 47 motion",
        "may be required on another motion",
    ),
    MATERIALS_ID: (
        "also supplied in word",
        "filing party",
        "assigned or seized associate judge",
        "participant sheet",
        "all anticipated participants",
        "including email addresses",
        "not confirmed as filed",
    ),
    WRITTEN_ID: (
        "only the stated construction email",
        "motion material and any endorsement",
        "explains the urgency and pending dates",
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


def test_toronto_construction_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_toronto_construction_packets_preserve_operational_details(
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


def test_construction_routing_traverses_booking_reference_security_and_materials(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ROUTING_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        ROUTING_ID,
        APPEARANCE_ID,
        SHORT_ID,
        LONG_ID,
        TRIAL_MANAGEMENT_ID,
        SETTLEMENT_ID,
        WRITTEN_ID,
        ORDER_FOR_TRIAL_ID,
        MATERIALS_ID,
        "issue.directing-a-reference",
        "issue.motion-adjudicator-jurisdiction",
        "issue.method-of-attendance-and-objections",
        "issue.toronto-associate-judge-reference-proceedings",
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.ontario-courts-public-portal",
    } <= set(rooms)
    assert {
        (ROUTING_ID, PalaceRelation.PREREQUISITE_FOR, APPEARANCE_ID),
        (ROUTING_ID, PalaceRelation.PREREQUISITE_FOR, WRITTEN_ID),
        (ROUTING_ID, PalaceRelation.PREREQUISITE_FOR, ORDER_FOR_TRIAL_ID),
        (APPEARANCE_ID, PalaceRelation.PREREQUISITE_FOR, SHORT_ID),
        (APPEARANCE_ID, PalaceRelation.PREREQUISITE_FOR, LONG_ID),
        (APPEARANCE_ID, PalaceRelation.PREREQUISITE_FOR, TRIAL_MANAGEMENT_ID),
    } <= _edges(journey)
    assert "provision.rules-54.01" in rooms["issue.directing-a-reference"].provision_ids
    assert (
        "provision.rules-1.08"
        in rooms["issue.method-of-attendance-and-objections"].provision_ids
    )
    assert (
        "provision.rules-37.07"
        in rooms["issue.motion-notice-service-and-without-notice-orders"].provision_ids
    )
    assert (
        "provision.rules-4.05.2.1"
        in rooms["issue.ontario-courts-public-portal"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_short_and_long_booking_converge_on_shared_hearing_materials(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        short = explore_issue_journey(registry, SHORT_ID, max_depth=2)
        long = explore_issue_journey(registry, LONG_ID, max_depth=2)

    expected = {
        MATERIALS_ID,
        "issue.ontario-courts-public-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.draft-order-preparation-and-content",
    }
    assert {SHORT_ID, *expected} <= set(_rooms(short))
    assert {LONG_ID, *expected} <= set(_rooms(long))


def test_reference_and_settlement_routes_reuse_mode_and_reference_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        trial = explore_issue_journey(registry, TRIAL_MANAGEMENT_ID, max_depth=1)
        settlement = explore_issue_journey(registry, SETTLEMENT_ID, max_depth=1)

    trial_rooms = _rooms(trial)
    assert {
        TRIAL_MANAGEMENT_ID,
        "issue.directing-a-reference",
        "issue.toronto-associate-judge-reference-proceedings",
        "issue.method-of-attendance-and-objections",
    } <= set(trial_rooms)
    assert (
        "provision.rules-54.04"
        in trial_rooms["issue.directing-a-reference"].provision_ids
    )
    assert {SETTLEMENT_ID, "issue.method-of-attendance-and-objections"} <= set(
        _rooms(settlement)
    )


def test_written_motion_traverses_its_filing_and_material_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, WRITTEN_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        WRITTEN_ID,
        MATERIALS_ID,
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.ontario-courts-public-portal",
    } <= set(rooms)
    assert (
        "provision.rules-37.07"
        in rooms["issue.motion-notice-service-and-without-notice-orders"].provision_ids
    )


def test_vacating_security_journey_retrieves_record_order_and_payment_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, VACATING_MATERIAL_ID)
        journey = explore_issue_journey(registry, VACATING_MATERIAL_ID, max_depth=2)

    assert (
        "proposition.toronto-construction-vacating-material-distinguishes-security-and-ebond-requirements"
        in _proposition_ids(exploration)
    )
    assert {
        VACATING_MATERIAL_ID,
        VACATING_POSTING_ID,
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.draft-order-preparation-and-content",
        "issue.order-issuance-and-delivery",
        "issue.payment-into-court-documents-direction-and-receipt",
    } <= set(_rooms(journey))


def test_security_change_retrieves_reused_vacating_requirements(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CHANGE_SECURITY_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        CHANGE_SECURITY_ID,
        VACATING_MATERIAL_ID,
        VACATING_POSTING_ID,
        "issue.draft-order-preparation-and-content",
    } <= set(rooms)
    assert (
        "provision.scj-toronto-pd-construction-16-1-to-16-4-vacating-material-and-security"
        in rooms[VACATING_MATERIAL_ID].provision_ids
    )


def test_order_for_trial_connects_reference_readiness_to_materials_and_management(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ORDER_FOR_TRIAL_ID, max_depth=2)

    assert {
        ORDER_FOR_TRIAL_ID,
        TRIAL_MANAGEMENT_ID,
        MATERIALS_ID,
        "issue.directing-a-reference",
        "issue.toronto-associate-judge-reference-proceedings",
        "issue.motion-record-contents-and-supplemental-materials",
    } <= set(_rooms(journey))


def test_construction_materials_return_regional_rules_and_provincial_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MATERIALS_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        MATERIALS_ID,
        "issue.ontario-courts-public-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.draft-order-preparation-and-content",
    } <= set(rooms)
    assert "provision.rules-4.05.3" in rooms[MATERIALS_ID].provision_ids
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}

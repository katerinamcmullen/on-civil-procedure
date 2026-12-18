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
CONFIRMATION_ID = "issue.toronto-estates-contested-confirmation-and-urgency"
DIRECTIONS_ID = "issue.toronto-estates-contested-directions"
MEDIATION_ID = "issue.toronto-estates-mandatory-mediation-directions"
PRETRIAL_ID = "issue.toronto-estates-pretrial-and-trial-readiness"
MATERIALS_ID = "issue.toronto-estates-hearing-materials-and-compendia"
FACTUMS_ID = "issue.toronto-estates-factums-and-aide-memoires"
CONFIDENTIAL_ID = "issue.toronto-estates-confidential-materials-and-sealing"
WITNESS_ID = "issue.toronto-estates-trial-witness-statements"
WRITTEN_ID = "issue.toronto-estates-written-matters-and-bond-requests"
COSTS_ID = "issue.toronto-estates-costs"
DISABILITY_ID = "issue.toronto-estates-disability-settlement-and-guardian-routing"
SUPPORT_ID = "issue.toronto-estates-dependant-support-and-election-routing"
ESTATES_PROVISIONS = {
    "provision.scj-toronto-pd-estates-42-confirmation-and-case-center",
    "provision.scj-toronto-pd-estates-43-to-44-urgent-matters",
    "provision.scj-toronto-pd-estates-45-to-48-contested-directions",
    "provision.scj-toronto-pd-estates-50-to-51-support-and-election",
    "provision.scj-toronto-pd-estates-52-to-55-mandatory-mediation",
    "provision.scj-toronto-pd-estates-56-to-58-pretrial-and-trial",
    "provision.scj-toronto-pd-estates-59-to-64-hearing-materials",
    "provision.scj-toronto-pd-estates-65-to-66-factums-and-aide-memoires",
    "provision.scj-toronto-pd-estates-67-to-69-confidential-and-sealing",
    "provision.scj-toronto-pd-estates-70-sworn-witness-statements",
    "provision.scj-toronto-pd-estates-71-to-73-written-matters-and-bonds",
    "provision.scj-toronto-pd-estates-74-to-75-costs",
    "provision.scj-toronto-pd-estates-76-to-79-disability-settlement-and-guardianship",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _edges(journey):
    return {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def _proposition_text(exploration) -> str:
    groups = exploration.propositions
    return " ".join(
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


def test_remaining_toronto_estates_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=ESTATES_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == ESTATES_PROVISIONS


def test_contested_estates_journey_reaches_mediation_pretrial_and_hearing_materials(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DIRECTIONS_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {DIRECTIONS_ID, MEDIATION_ID, PRETRIAL_ID, MATERIALS_ID} <= set(rooms)
    assert {
        (DIRECTIONS_ID, PalaceRelation.PREREQUISITE_FOR, MEDIATION_ID),
        (MEDIATION_ID, PalaceRelation.PREREQUISITE_FOR, PRETRIAL_ID),
        (PRETRIAL_ID, PalaceRelation.PREREQUISITE_FOR, MATERIALS_ID),
    } <= _edges(journey)
    assert "provision.rules-75.06" in rooms[DIRECTIONS_ID].provision_ids
    assert {
        "provision.rules-75.1.02",
        "provision.rules-75.1.05",
    } <= set(rooms[MEDIATION_ID].provision_ids)
    assert (
        "provision.scj-toronto-pd-estates-56-to-58-pretrial-and-trial"
        in rooms[PRETRIAL_ID].provision_ids
    )
    assert (
        "provision.scj-toronto-pd-estates-59-to-64-hearing-materials"
        in rooms[MATERIALS_ID].provision_ids
    )
    assert {AUTHORITY_ID, RULES_AUTHORITY_ID} <= {
        item.authority_id for item in journey.authorities
    }

    mediation_ids = {
        proposition.proposition_id
        for propositions in (
            rooms[MEDIATION_ID].propositions.governing,
            rooms[MEDIATION_ID].propositions.supporting,
            rooms[MEDIATION_ID].propositions.limiting,
            rooms[MEDIATION_ID].propositions.contrary,
            rooms[MEDIATION_ID].propositions.exception,
            rooms[MEDIATION_ID].propositions.context,
        )
        for proposition in propositions
    }
    assert {
        "proposition.mandatory-estate-mediation-requires-listed-place-date-and-proceeding-category",
        "proposition.court-may-exempt-proceeding-from-mandatory-estate-mediation",
    } <= mediation_ids
    assert "issue.mandatory-estate-mediation-exemption" in rooms


def test_estates_confirmation_and_urgency_cross_regional_rules_and_case_center(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CONFIRMATION_ID, max_depth=1)

    rooms = _rooms(journey)
    application_confirmation = (
        "issue.application-confirmation-and-no-hearing-consequence"
    )
    motion_confirmation = "issue.noticed-motion-confirmation-and-consequences"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    urgent = "issue.toronto-time-sensitive-filing-and-urgent-judge-request"
    assert {
        CONFIRMATION_ID,
        application_confirmation,
        motion_confirmation,
        case_center,
        urgent,
    } <= set(rooms)
    assert "provision.rules-38.09.1" in rooms[application_confirmation].provision_ids
    assert "provision.rules-37.10.1" in rooms[motion_confirmation].provision_ids
    assert "provision.scj-civil-pd-25" in rooms[case_center].provision_ids
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_estates_hearing_materials_branch_into_argument_confidentiality_and_evidence(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MATERIALS_ID, max_depth=1)
        witness_text = _proposition_text(explore_issue(registry, WITNESS_ID))

    rooms = _rooms(journey)
    record = "issue.motion-record-contents-and-supplemental-materials"
    compendium = "issue.case-center-format-compendium-and-file-distinction"
    authorities = "issue.provincial-authority-book-source-and-content"
    assert {
        MATERIALS_ID,
        FACTUMS_ID,
        CONFIDENTIAL_ID,
        WITNESS_ID,
        record,
        compendium,
        authorities,
    } <= set(rooms)
    assert "provision.rules-37.10" in rooms[record].provision_ids
    assert "provision.rules-4.05.3" in rooms[compendium].provision_ids
    assert "provision.scj-civil-pd-94" in rooms[authorities].provision_ids
    assert (
        "provision.scj-toronto-pd-estates-65-to-66-factums-and-aide-memoires"
        in rooms[FACTUMS_ID].provision_ids
    )
    assert (
        "provision.scj-toronto-pd-estates-67-to-69-confidential-and-sealing"
        in rooms[CONFIDENTIAL_ID].provision_ids
    )
    assert (
        "provision.scj-toronto-pd-estates-70-sworn-witness-statements"
        in rooms[WITNESS_ID].provision_ids
    )
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}
    assert "all parties and counsel" in witness_text
    assert "available for cross-examination at trial" in witness_text


def test_estates_written_route_reuses_motion_passing_bond_and_order_rooms(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = _rooms(explore_issue_journey(registry, WRITTEN_ID, max_depth=1))
        proposition_text = _proposition_text(explore_issue(registry, WRITTEN_ID))

    written_motion = "issue.written-motion-routes-and-response"
    passing = "issue.passing-accounts-without-hearing-and-costs"
    bond = "issue.estate-appointment-bond-motions-and-consent-request"
    order = "issue.order-issuance-and-delivery"
    assert {WRITTEN_ID, written_motion, passing, bond, order} <= set(rooms)
    assert "provision.rules-37.12.1" in rooms[written_motion].provision_ids
    assert "provision.rules-74.18" in rooms[passing].provision_ids
    assert "provision.rules-74.11" in rooms[bond].provision_ids
    assert "provision.rules-59.04" in rooms[order].provision_ids
    assert "requests to dispense with administration bonds" in proposition_text
    assert "re henderson estate, 2008 canlii 69136 (onsc)" in proposition_text
    assert "two copies" in proposition_text


def test_estates_support_and_election_route_reuses_application_evidence_rooms(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = _rooms(explore_issue_journey(registry, SUPPORT_ID, max_depth=1))

    commencement = "issue.application-originating-process-and-statutory-route"
    evidence = "issue.motion-application-affidavit-evidence-and-content"
    assert {SUPPORT_ID, commencement, evidence} <= set(rooms)
    assert "provision.rules-14.05" in rooms[commencement].provision_ids
    assert "provision.rules-39.01" in rooms[evidence].provision_ids


def test_estates_costs_route_reuses_rule_57_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = _rooms(explore_issue_journey(registry, COSTS_ID, max_depth=1))

    discretion = "issue.costs-discretion-and-factors"
    materials = "issue.costs-materials-and-assessment-directions"
    assert {COSTS_ID, discretion, materials} <= set(rooms)
    assert "provision.rules-57.01" in rooms[COSTS_ID].provision_ids
    assert "provision.rules-57.01" in rooms[discretion].provision_ids
    assert "provision.rules-57.02" in rooms[materials].provision_ids


def test_estates_disability_route_reuses_approval_and_application_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        direct = explore_issue(registry, DISABILITY_ID)
        rooms = _rooms(explore_issue_journey(registry, DISABILITY_ID, max_depth=1))

    approval = "issue.settlement-approval-for-party-under-disability"
    written = "issue.disability-settlement-written-hearing-and-public-office-report"
    application = "issue.application-rule-scope-and-judge"
    assert {DISABILITY_ID, approval, written, application} <= set(rooms)
    assert "provision.rules-7.08" in rooms[DISABILITY_ID].provision_ids
    assert "provision.rules-7.08" in rooms[approval].provision_ids
    assert "provision.rules-7.08" in rooms[written].provision_ids
    assert "provision.rules-38.02" in rooms[application].provision_ids
    direct_ids = {
        proposition.proposition_id
        for propositions in (
            direct.propositions.governing,
            direct.propositions.supporting,
            direct.propositions.limiting,
            direct.propositions.contrary,
            direct.propositions.exception,
            direct.propositions.context,
        )
        for proposition in propositions
    }
    assert {
        "proposition.disability-settlement-or-consent-judgment-requires-judge-approval",
        "proposition.rule-7-08-excludes-stated-external-guardianship-appointment-settlement",
    } <= direct_ids

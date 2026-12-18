from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-east-region-practice-direction"
MEDIATION_ID = "issue.east-region-civil-and-estate-mediation-routing"
OTTAWA_MEDIATION_ID = "issue.east-region-ottawa-action-mediation-timing-and-assignment"
MORTGAGE_ID = "issue.east-region-mortgage-commencement"
INTERREGIONAL_ID = "issue.east-region-interregional-transfer"
INTRAREGIONAL_ID = "issue.east-region-intraregional-transfer"
CLASS_ID = "issue.east-region-class-proceeding-administration"
COMMERCIAL_ID = "issue.east-region-commercial-list-eligibility-and-urgent-routing"
PROVISION_IDS = {
    "provision.scj-east-pd-36-to-37-mediation-scope",
    "provision.scj-east-pd-38-ottawa-mediation-timing",
    "provision.scj-east-pd-39-to-40-ottawa-roster-mediator",
    "provision.scj-east-pd-41-mortgage-commencement",
    "provision.scj-east-pd-42-to-43-interregional-transfer",
    "provision.scj-east-pd-44-intraregional-transfer",
    "provision.scj-east-pd-52-commercial-list-title",
    "provision.scj-east-pd-56-to-59-class-proceedings",
}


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


def test_east_mediation_overlay_reaches_action_estate_set_down_and_case_conference(
    ontario_registry: Path,
) -> None:
    action_scope = "issue.mandatory-action-mediation-geographic-and-transfer-scope"
    action_exclusions = (
        "issue.mandatory-action-mediation-exclusions-and-special-participation"
    )
    action_exemption = "issue.mandatory-action-mediation-exemption-order"
    estate_scope = "issue.mandatory-estate-mediation-scope-and-definitions"
    estate_exemption = "issue.mandatory-estate-mediation-exemption"
    ordered_estate = "issue.court-ordered-estate-mediation-scope-and-designated-parties"
    session = "issue.mandatory-action-mediation-session-timing-and-adjustment"
    assignment = "issue.mandatory-action-mediator-selection-filing-and-assignment"
    set_down = "issue.trial-set-down-eligibility"
    conference = "issue.rule-50-case-conference-route-agenda-and-powers"

    with Registry.open(ontario_registry) as registry:
        direct = explore_issue(registry, MEDIATION_ID)
        journey = explore_issue_journey(registry, MEDIATION_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        MEDIATION_ID,
        OTTAWA_MEDIATION_ID,
        action_scope,
        action_exclusions,
        action_exemption,
        estate_scope,
        estate_exemption,
        ordered_estate,
        session,
        assignment,
        set_down,
        conference,
    } <= set(rooms)
    assert {
        (
            MEDIATION_ID,
            PalaceRelation.PREREQUISITE_FOR,
            OTTAWA_MEDIATION_ID,
        ),
        (MEDIATION_ID, PalaceRelation.AFFECTS, action_scope),
        (MEDIATION_ID, PalaceRelation.AFFECTS, action_exclusions),
        (MEDIATION_ID, PalaceRelation.AFFECTS, action_exemption),
        (MEDIATION_ID, PalaceRelation.AFFECTS, estate_scope),
        (MEDIATION_ID, PalaceRelation.AFFECTS, estate_exemption),
        (MEDIATION_ID, PalaceRelation.AFFECTS, ordered_estate),
        (OTTAWA_MEDIATION_ID, PalaceRelation.AFFECTS, session),
        (OTTAWA_MEDIATION_ID, PalaceRelation.AFFECTS, assignment),
        (OTTAWA_MEDIATION_ID, PalaceRelation.AFFECTS, set_down),
        (OTTAWA_MEDIATION_ID, PalaceRelation.AFFECTS, conference),
    } <= edges
    assert "provision.rules-24.1.09" in rooms[session].provision_ids
    assert "provision.rules-75.1.02" in rooms[estate_scope].provision_ids
    assert "provision.rules-75.2.01" in rooms[ordered_estate].provision_ids
    assert "provision.rules-48.01" in rooms[set_down].provision_ids
    assert {
        "proposition.rule-24-1-applies-through-continuing-listed-county-or-transfer-route",
        "proposition.rule-24-1-has-six-categorical-or-recent-mediation-exclusions",
        "proposition.class-certification-status-controls-rule-24-1-application",
        "proposition.court-may-exempt-action-from-rule-24-1-on-party-motion",
        "proposition.mandatory-estate-mediation-requires-listed-place-date-and-proceeding-category",
        "proposition.court-may-exempt-proceeding-from-mandatory-estate-mediation",
    } <= _proposition_ids(direct)


def test_east_mortgage_and_transfer_routes_reuse_rule_13_1_lifecycle(
    ontario_registry: Path,
) -> None:
    commencement = "issue.place-of-commencement-and-mortgage-county"
    transfer = "issue.party-motion-to-transfer-county"
    hearing = "issue.transfer-motion-location-and-in-person-hearing"
    file = "issue.transferred-court-file-and-future-filings"

    with Registry.open(ontario_registry) as registry:
        mortgage = explore_issue_journey(registry, MORTGAGE_ID, max_depth=1)
        interregional = explore_issue_journey(registry, INTERREGIONAL_ID, max_depth=1)
        intraregional = explore_issue_journey(registry, INTRAREGIONAL_ID, max_depth=1)

    mortgage_rooms = {room.issue.issue_id: room for room in mortgage.rooms}
    incoming_rooms = {room.issue.issue_id: room for room in interregional.rooms}
    internal_rooms = {room.issue.issue_id: room for room in intraregional.rooms}
    assert {MORTGAGE_ID, commencement} <= set(mortgage_rooms)
    assert {INTERREGIONAL_ID, INTRAREGIONAL_ID, transfer, hearing, file} <= set(
        incoming_rooms
    )
    assert {INTERREGIONAL_ID, INTRAREGIONAL_ID, transfer, hearing, file} <= set(
        internal_rooms
    )
    assert "provision.rules-13.1.01" in mortgage_rooms[commencement].provision_ids
    assert "provision.rules-13.1.02" in incoming_rooms[transfer].provision_ids
    assert "provision.rules-13.1.02" in internal_rooms[file].provision_ids


def test_east_commercial_title_and_class_administration_are_grounded_and_linked(
    ontario_registry: Path,
) -> None:
    class_title = "issue.class-proceeding-defined-terms-and-title"
    class_orders = "issue.class-judgment-settlement-and-certification-directions"
    case_management = "issue.case-management-conferences"

    with Registry.open(ontario_registry) as registry:
        commercial = explore_issue(registry, COMMERCIAL_ID)
        class_room = explore_issue(registry, CLASS_ID)
        journey = explore_issue_journey(registry, CLASS_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {
        "proposition.east-commercial-list-title-preserves-file-number-and-location"
    } <= _proposition_ids(commercial)
    assert {
        "proposition.east-class-proceeding-follows-legislation-and-provincial-direction",
        (
            "proposition.east-class-judge-and-hearing-date-request-use-"
            "commercial-list-address"
        ),
        "proposition.east-class-proceeding-uses-commercial-list-style-case-management",
    } <= _proposition_ids(class_room)
    assert {
        CLASS_ID,
        COMMERCIAL_ID,
        class_title,
        class_orders,
        case_management,
    } <= set(rooms)
    assert "provision.rules-12.02" in rooms[class_title].provision_ids
    assert "provision.rules-12.05" in rooms[class_orders].provision_ids
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS

from __future__ import annotations

from pathlib import Path

import pytest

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
CASE_MANAGEMENT_ID = "issue.toronto-commercial-list-case-management-and-discovery-plan"
ASSOCIATE_JUDGE_ID = (
    "issue.toronto-commercial-list-associate-judge-referral-and-scheduling"
)
SUMMARY_ID = "issue.toronto-commercial-list-summary-judgment-and-application-management"
ADR_ID = "issue.toronto-commercial-list-adr-pretrial-and-trial-management"
BUNDLE_ID = "issue.toronto-commercial-list-current-bundle-and-compendium"
ARGUMENT_ID = "issue.toronto-commercial-list-written-argument-and-authorities"
EVIDENCE_ID = "issue.toronto-commercial-list-written-record-and-oral-evidence"
DECISION_ID = "issue.toronto-commercial-list-decision-draft-assistance"
COSTS_ID = "issue.toronto-commercial-list-costs"
LATER_PROVISIONS = {
    "provision.scj-toronto-pd-commercial-38-to-43-adjournment-settlement-and-continuity",
    "provision.scj-toronto-pd-commercial-44-to-47-case-management",
    "provision.scj-toronto-pd-commercial-48-to-49-associate-judge-civil-referral",
    "provision.scj-toronto-pd-commercial-50-to-52-summary-judgment-and-applications",
    "provision.scj-toronto-pd-commercial-53-to-58-adr-pretrial-and-trial-management",
    "provision.scj-toronto-pd-commercial-59-to-61-current-bundle-and-compendium",
    "provision.scj-toronto-pd-commercial-62-to-70-written-argument-and-authorities",
    "provision.scj-toronto-pd-commercial-72-written-record-and-oral-evidence",
    "provision.scj-toronto-pd-commercial-73-to-75-confidential-and-sealing",
    "provision.scj-toronto-pd-commercial-76-expert-witnesses",
    "provision.scj-toronto-pd-commercial-77-decision-draft-assistance",
    "provision.scj-toronto-pd-commercial-78-to-80-costs",
    "provision.scj-toronto-pd-commercial-84-scheduling-enquiries",
    "provision.scj-toronto-pd-commercial-86-to-88-authorities-book",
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


def test_later_commercial_list_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=LATER_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == LATER_PROVISIONS


@pytest.mark.parametrize(
    ("issue_id", "expected_phrases"),
    [
        (
            ADR_ID,
            (
                "counsel have an obligation",
                "commercial list actions",
                "current settlement position",
                "trial hearing requirements checklist",
            ),
        ),
        (
            BUNDLE_ID,
            (
                "early filing is recommended",
                "mag.csd.to.scjcom@ontario.ca",
                "every responding party and known stakeholder",
                "contacts the other parties and the court for help",
                "current bundle",
            ),
        ),
        (
            EVIDENCE_ID,
            ("some or all viva voce witnesses", "virtually or in person"),
        ),
    ],
)
def test_commercial_list_direct_packets_preserve_operational_details(
    ontario_registry: Path,
    issue_id: str,
    expected_phrases: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        statement = _proposition_text(explore_issue(registry, issue_id))

    assert all(phrase in statement for phrase in expected_phrases)


def test_case_management_traverses_three_procedural_layers_and_two_hearing_branches(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CASE_MANAGEMENT_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        CASE_MANAGEMENT_ID,
        SUMMARY_ID,
        ADR_ID,
        BUNDLE_ID,
        ARGUMENT_ID,
        EVIDENCE_ID,
        "issue.discovery-plan-requirements",
        "issue.discovery-plan-written-contents-and-updates",
        "issue.rule-50-case-conference-route-agenda-and-powers",
        ASSOCIATE_JUDGE_ID,
        "issue.summary-judgment-genuine-issue-and-agreed-determination",
        "issue.mandatory-action-mediation-exclusions-and-special-participation",
        "issue.pretrial-readiness-certificate-and-brief",
    } <= set(rooms)
    assert {
        (CASE_MANAGEMENT_ID, PalaceRelation.PREREQUISITE_FOR, SUMMARY_ID),
        (CASE_MANAGEMENT_ID, PalaceRelation.PREREQUISITE_FOR, ADR_ID),
        (SUMMARY_ID, PalaceRelation.PREREQUISITE_FOR, BUNDLE_ID),
        (ADR_ID, PalaceRelation.AFFECTS, BUNDLE_ID),
        (BUNDLE_ID, PalaceRelation.PREREQUISITE_FOR, ARGUMENT_ID),
        (BUNDLE_ID, PalaceRelation.PREREQUISITE_FOR, EVIDENCE_ID),
    } <= _edges(journey)
    assert "provision.rules-29.1.03" in rooms[CASE_MANAGEMENT_ID].provision_ids
    assert "provision.rules-20.04" in rooms[SUMMARY_ID].provision_ids
    assert "provision.rules-24.1.04" in rooms[ADR_ID].provision_ids
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_commercial_associate_judge_referral_reuses_toronto_motion_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, ASSOCIATE_JUDGE_ID)
        journey = explore_issue_journey(registry, ASSOCIATE_JUDGE_ID, max_depth=1)

    assert (
        "proposition.toronto-specialist-list-associate-judge-motion-needs-list-judge-direction"
        in _proposition_ids(exploration)
    )
    assert {
        ASSOCIATE_JUDGE_ID,
        "issue.toronto-specialist-and-managed-associate-judge-motions",
        "issue.toronto-associate-judge-short-motions",
        "issue.toronto-associate-judge-long-and-status-motions",
    } <= set(_rooms(journey))


def test_commercial_adjournment_reaches_timetable_case_conference_and_trial_routes(
    ontario_registry: Path,
) -> None:
    issue_id = "issue.toronto-commercial-list-adjournment-settlement-and-continuity"
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, issue_id, max_depth=1)

    assert {
        issue_id,
        "issue.toronto-commercial-list-dates-urgency-and-time-estimates",
        "issue.rule-50-case-conference-route-agenda-and-powers",
        "issue.trial-attendance-and-adjournment",
    } <= set(_rooms(journey))


def test_current_bundle_branches_into_argument_evidence_and_shared_case_center_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, BUNDLE_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        BUNDLE_ID,
        ARGUMENT_ID,
        EVIDENCE_ID,
        DECISION_ID,
        COSTS_ID,
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.provincial-case-center-bundle-placement",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.provincial-authority-book-source-and-content",
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.application-trial-treatment-and-estate-exception",
        "issue.evidence-by-witnesses-and-affidavit",
        "issue.method-of-attendance-and-objections",
    } <= set(rooms)
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


@pytest.mark.parametrize(
    ("issue_id", "expected_rooms", "expected_provisions"),
    [
        (
            EVIDENCE_ID,
            {
                "issue.application-trial-treatment-and-estate-exception",
                "issue.evidence-by-witnesses-and-affidavit",
                "issue.method-of-attendance-and-objections",
            },
            {
                "provision.scj-toronto-pd-commercial-72-written-record-and-oral-evidence",
            },
        ),
        (
            "issue.toronto-commercial-list-confidential-materials-and-sealing",
            {
                "issue.provincial-case-center-confidential-material-routing",
                "issue.motion-public-access-and-private-hearing-routes",
            },
            {
                "provision.scj-toronto-pd-commercial-73-to-75-confidential-and-sealing",
            },
        ),
        (
            "issue.toronto-commercial-list-expert-witnesses",
            {
                "issue.expert-evidence-duty",
                "issue.expert-reports-and-testimony",
            },
            {
                "provision.scj-toronto-pd-commercial-76-expert-witnesses",
                "provision.rules-4.1.01",
                "provision.rules-53.03",
            },
        ),
    ],
)
def test_evidence_confidentiality_and_expert_routes_retrieve_shared_grounding(
    ontario_registry: Path,
    issue_id: str,
    expected_rooms: set[str],
    expected_provisions: set[str],
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, issue_id, max_depth=1)

    rooms = _rooms(journey)
    assert {issue_id, *expected_rooms} <= set(rooms)
    assert expected_provisions <= {
        provision_id for room in rooms.values() for provision_id in room.provision_ids
    }


@pytest.mark.parametrize(
    ("issue_id", "expected_rooms"),
    [
        (
            DECISION_ID,
            {
                "issue.order-effect-and-endorsement",
                "issue.order-issuance-and-delivery",
            },
        ),
        (
            COSTS_ID,
            {
                "issue.costs-discretion-and-factors",
                "issue.costs-materials-and-assessment-directions",
            },
        ),
        (
            "issue.toronto-commercial-list-scheduling-enquiries",
            {
                "issue.toronto-commercial-list-dates-urgency-and-time-estimates",
                "issue.toronto-commercial-list-scheduling-record-and-timetable",
            },
        ),
        (
            "issue.toronto-commercial-list-frequently-cited-authorities",
            {
                ARGUMENT_ID,
                "issue.provincial-authority-book-source-and-content",
            },
        ),
    ],
)
def test_later_commercial_routes_reach_reused_procedure(
    ontario_registry: Path,
    issue_id: str,
    expected_rooms: set[str],
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, issue_id, max_depth=1)

    assert {issue_id, *expected_rooms} <= set(_rooms(journey))

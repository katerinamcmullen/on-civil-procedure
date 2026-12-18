from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-northeast-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
CALENDLY_ID = "issue.northeast-calendly-civil-pretrial"
SHORT_ID = "issue.northeast-short-motion-and-sudbury-adjudicator"
LONG_ID = "issue.northeast-long-motion-timetable-and-date"
ARGUMENT_ID = "issue.northeast-motion-factum-authorities-and-page-limits"
CASE_CONFERENCE_ID = "issue.northeast-civil-case-conference-authorization"
MORTGAGE_ID = "issue.northeast-mortgage-commencement"
CONSTRUCTION_ROUTING_ID = "issue.northeast-construction-motion-and-reference-routing"
CONSTRUCTION_FIRST_ID = (
    "issue.northeast-construction-first-pretrial-and-readiness-order"
)
CONSTRUCTION_LATER_ID = "issue.northeast-construction-later-pretrial-and-trial-date"
COSTS_INITIATION_ID = "issue.northeast-solicitor-client-preassessment-initiation"
COSTS_OUTCOMES_ID = "issue.northeast-solicitor-client-preassessment-outcomes"
DISMISSAL_ID = "issue.northeast-administrative-dismissal-routing"
PROVISION_IDS = {
    "provision.scj-northeast-pd-scope",
    "provision.scj-northeast-pd-5-to-7-civil-calendly",
    "provision.scj-northeast-pd-8-to-9-short-motion-and-adjudicator",
    "provision.scj-northeast-pd-10-long-motion-protocol",
    "provision.scj-northeast-pd-11-to-12-motion-factums-and-authorities",
    "provision.scj-northeast-pd-13-civil-case-conferences",
    "provision.scj-northeast-pd-14-civil-page-limits",
    "provision.scj-northeast-pd-15-mortgage-commencement",
    "provision.scj-northeast-pd-16-to-17-construction-routing",
    "provision.scj-northeast-pd-18-construction-first-pretrial",
    "provision.scj-northeast-pd-19-to-22-construction-later-pretrials",
    "provision.scj-northeast-pd-23-to-26-costs-preassessment-initiation",
    "provision.scj-northeast-pd-27-to-31-costs-preassessment-outcomes",
    "provision.scj-northeast-pd-32-to-33-administrative-dismissal",
}
ANSWER_READY_DETAILS = {
    CALENDLY_ID: (
        "calendly.com/cochrane-scj",
        "calendly.com/saultstemarie-scj",
        "calendly.com/timmins-scj",
    ),
    SHORT_ID: (
        "service and filing timelines",
        "unless the relief is judge-exclusive",
        "separate associate-judge and judge",
    ),
    DISMISSAL_ID: ("confirmed-unopposed", "in sudbury", "one-hour regular"),
    CONSTRUCTION_LATER_ID: ("first appearance order may attract costs",),
    CONSTRUCTION_FIRST_ID: (
        "trial counsel and clients are preferably present",
        "only if settlement is not reached",
    ),
    CONSTRUCTION_ROUTING_ID: (
        "vacate a lien by payment into court",
        "every motion and hearing",
    ),
    LONG_ID: (
        "week before the next return date",
        "contact the trial coordinator",
        "changes only by court order",
        "exceptional circumstances",
    ),
    MORTGAGE_ID: ("north bay", "sault ste. marie", "gore bay"),
    ARGUMENT_ID: ("noncompliance may prevent the hearing",),
    COSTS_INITIATION_ID: (
        "intended first to mediate",
        "documents needed for form 58a",
        "files proof immediately after service",
    ),
    COSTS_OUTCOMES_ID: (
        "verifies proof of service",
        "determines the hearing time",
        "after it receives the endorsement",
        "without notice to",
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


def test_northeast_civil_direction_is_exactly_retrievable(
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


def test_northeast_direct_packets_preserve_operational_details(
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


def test_northeast_motion_journey_connects_estimate_date_and_argument(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SHORT_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        SHORT_ID,
        LONG_ID,
        ARGUMENT_ID,
        "issue.motion-adjudicator-jurisdiction",
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.provincial-authority-book-source-and-content",
        "issue.book-of-authorities-requirement-and-content",
    } <= set(rooms)
    assert {
        (SHORT_ID, PalaceRelation.ALTERNATIVE_TO, LONG_ID),
        (LONG_ID, PalaceRelation.PREREQUISITE_FOR, ARGUMENT_ID),
    } <= _edges(journey)
    assert (
        "provision.rules-37.02"
        in rooms["issue.motion-adjudicator-jurisdiction"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_northeast_calendly_reuses_civil_pretrial_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CALENDLY_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        CALENDLY_ID,
        "issue.action-pretrial-conference-scheduling",
    } <= set(rooms)


def test_northeast_case_conference_reuses_rule_50_and_case_management(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CASE_CONFERENCE_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        CASE_CONFERENCE_ID,
        "issue.rule-50-case-conference-route-agenda-and-powers",
        "issue.case-management-conferences",
        "issue.motion-adjudicator-jurisdiction",
    } <= set(rooms)
    assert (
        "provision.rules-50.13"
        in rooms["issue.rule-50-case-conference-route-agenda-and-powers"].provision_ids
    )


def test_northeast_mortgage_route_reuses_commencement_and_mortgage_rules(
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


def test_northeast_construction_journey_reaches_readiness_and_trial_date(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            CONSTRUCTION_ROUTING_ID,
            max_depth=3,
        )

    rooms = _rooms(journey)
    assert {
        CONSTRUCTION_ROUTING_ID,
        CONSTRUCTION_FIRST_ID,
        CONSTRUCTION_LATER_ID,
        "issue.motion-adjudicator-jurisdiction",
        "issue.directing-a-reference",
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.payment-into-court-documents-direction-and-receipt",
        "issue.affidavit-of-documents-and-continuing-disclosure",
        "issue.discovery-initiation-and-examination-order",
        "issue.discovery-answer-follow-up",
        "issue.pretrial-orders-timetable-and-binding-effect",
        "issue.pretrial-attendance-authority-and-agenda",
        "issue.pretrial-documents-and-costs",
        "issue.trial-list-placement-readiness-and-progression",
    } <= set(rooms)
    assert {
        (
            CONSTRUCTION_ROUTING_ID,
            PalaceRelation.PREREQUISITE_FOR,
            CONSTRUCTION_FIRST_ID,
        ),
        (
            CONSTRUCTION_FIRST_ID,
            PalaceRelation.PREREQUISITE_FOR,
            CONSTRUCTION_LATER_ID,
        ),
    } <= _edges(journey)
    assert "provision.rules-54.01" in rooms["issue.directing-a-reference"].provision_ids


def test_northeast_costs_journey_branches_after_preassessment(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, COSTS_OUTCOMES_ID)
        journey = explore_issue_journey(
            registry,
            COSTS_INITIATION_ID,
            max_depth=2,
        )

    rooms = _rooms(journey)
    assert {
        COSTS_INITIATION_ID,
        COSTS_OUTCOMES_ID,
        "issue.costs-assessment-initiation",
        "issue.costs-materials-and-assessment-directions",
        "issue.costs-assessment-allowances-and-factors",
        "issue.assessment-certificate-objections-and-appeal",
        "issue.special-costs-assessments",
    } <= set(rooms)
    assert (
        COSTS_INITIATION_ID,
        PalaceRelation.PREREQUISITE_FOR,
        COSTS_OUTCOMES_ID,
    ) in _edges(journey)
    assert (
        "provision.rules-58.01"
        in rooms["issue.costs-assessment-initiation"].provision_ids
    )
    assert (
        "proposition.northeast-preassessment-settlement-and-readiness-have-distinct-outcomes"
        in _proposition_ids(exploration)
    )


def test_northeast_administrative_dismissal_branches_by_procedure(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DISMISSAL_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        DISMISSAL_ID,
        SHORT_ID,
        LONG_ID,
        "issue.delay-dismissal-consent-timetable-and-status-hearing",
        "issue.registrar-delay-dismissal-thresholds-and-exceptions",
        "issue.written-motion-routes-and-response",
        "issue.motion-adjudicator-jurisdiction",
    } <= set(rooms)
    assert (
        "provision.rules-48.14"
        in rooms[
            "issue.delay-dismissal-consent-timetable-and-status-hearing"
        ].provision_ids
    )

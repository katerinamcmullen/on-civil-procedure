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
SCOPE_ID = "issue.toronto-estates-list-scope-and-transfer"
SCHEDULING_ID = "issue.toronto-estates-hearing-mode-and-scheduling"
ACCOUNTS_ID = "issue.toronto-estates-passing-accounts-intake-and-objection-route"
WILLS_ID = "issue.toronto-estates-will-objection-directions"
GUARDIANSHIP_ID = "issue.toronto-estates-guardianship-routing"
OTHER_ID = "issue.toronto-estates-other-matters-and-case-conferences"
ADJOURNMENT_ID = "issue.toronto-estates-adjournment-routing"
ESTATES_PROVISIONS = {
    "provision.scj-toronto-pd-estates-scope-office-and-principles",
    "provision.scj-toronto-pd-estates-3-to-6-list-scope-and-transfer",
    "provision.scj-toronto-pd-estates-7-to-8-mode-location-and-gowning",
    "provision.scj-toronto-pd-estates-10-to-14-scheduling-appointments",
    "provision.scj-toronto-pd-estates-15-to-23-passing-accounts-routing",
    "provision.scj-toronto-pd-estates-24-to-26-will-directions",
    "provision.scj-toronto-pd-estates-27-to-32-guardianship-routing",
    "provision.scj-toronto-pd-estates-33-to-36-other-matters-and-conferences",
    "provision.scj-toronto-pd-estates-37-to-41-adjournments",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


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


def test_toronto_estates_scheduling_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=ESTATES_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == ESTATES_PROVISIONS


def test_toronto_estates_journey_branches_from_scope_through_scheduling_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SCOPE_ID, max_depth=2)
        scheduling_text = _proposition_text(explore_issue(registry, SCHEDULING_ID))

    rooms = _rooms(journey)
    assert {
        SCOPE_ID,
        SCHEDULING_ID,
        ACCOUNTS_ID,
        WILLS_ID,
        GUARDIANSHIP_ID,
        OTHER_ID,
        ADJOURNMENT_ID,
    } <= set(rooms)
    assert {
        (SCOPE_ID, PalaceRelation.PREREQUISITE_FOR, SCHEDULING_ID),
        (SCHEDULING_ID, PalaceRelation.PREREQUISITE_FOR, ACCOUNTS_ID),
        (SCHEDULING_ID, PalaceRelation.PREREQUISITE_FOR, WILLS_ID),
        (SCHEDULING_ID, PalaceRelation.PREREQUISITE_FOR, GUARDIANSHIP_ID),
        (SCHEDULING_ID, PalaceRelation.PREREQUISITE_FOR, OTHER_ID),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}
    assert "forwards every automated calendly confirmation" in scheduling_text
    assert "set a timetable and hearing date" in scheduling_text
    assert "in that party's absence" in scheduling_text


def test_toronto_estates_passing_and_will_routes_reuse_complete_rules_grounding(
    ontario_registry: Path,
) -> None:
    passing_filing = "issue.passing-accounts-filing-service-and-representation"
    passing_response = "issue.passing-accounts-responses-and-participation"
    passing_written = "issue.passing-accounts-without-hearing-and-costs"
    passing_trial = "issue.contested-passing-accounts-hearing-and-trial"
    objection = "issue.estate-certificate-objection-and-appearance"
    directions = "issue.contentious-estate-directions"

    with Registry.open(ontario_registry) as registry:
        passing = _rooms(explore_issue_journey(registry, ACCOUNTS_ID, max_depth=1))
        wills = _rooms(explore_issue_journey(registry, WILLS_ID, max_depth=1))
        passing_text = _proposition_text(explore_issue(registry, ACCOUNTS_ID))

    assert {
        ACCOUNTS_ID,
        passing_filing,
        passing_response,
        passing_written,
        passing_trial,
        directions,
    } <= set(passing)
    assert "provision.rules-74.18" in passing[passing_filing].provision_ids
    assert "provision.rules-74.18" in passing[passing_response].provision_ids
    assert "provision.rules-74.18" in passing[passing_written].provision_ids
    assert "provision.rules-74.18" in passing[passing_trial].provision_ids
    assert "every affected party" in passing_text
    assert "contingent or vested interest" in passing_text
    assert "may schedule a costs hearing" in passing_text
    assert "to be fixed by the trial coordinator" in passing_text
    assert "portal respondent selects the existing proceeding" in passing_text
    assert "14-digit file number" in passing_text

    assert {WILLS_ID, objection, directions} <= set(wills)
    assert "provision.rules-75.03" in wills[objection].provision_ids
    assert "provision.rules-75.06" in wills[directions].provision_ids


def test_toronto_estates_guardianship_route_keeps_estates_and_civil_paths_distinct(
    ontario_registry: Path,
) -> None:
    applications = "issue.application-rule-scope-and-judge"
    settlement = "issue.settlement-approval-for-party-under-disability"
    written_settlement = (
        "issue.disability-settlement-written-hearing-and-public-office-report"
    )
    passing = "issue.passing-accounts-applicability-and-accounting-scope"

    with Registry.open(ontario_registry) as registry:
        rooms = _rooms(explore_issue_journey(registry, GUARDIANSHIP_ID, max_depth=1))
        proposition_text = _proposition_text(explore_issue(registry, GUARDIANSHIP_ID))

    assert {
        GUARDIANSHIP_ID,
        applications,
        settlement,
        written_settlement,
        passing,
    } <= set(rooms)
    assert "provision.rules-38.02" in rooms[applications].provision_ids
    assert "provision.rules-7.08" in rooms[settlement].provision_ids
    assert "provision.rules-74.16" in rooms[passing].provision_ids
    assert "estimate of at least 30 minutes" in proposition_text
    assert "part iii of the substitute decisions act" in proposition_text
    assert "part iii of the children's law reform act" in proposition_text
    assert "rule 38's general application requirements" in proposition_text
    assert "screening letter from the public guardian and trustee" in proposition_text
    assert "advice and directions" in proposition_text
    assert "application to pass accounts" in proposition_text


def test_toronto_estates_other_matter_conference_and_adjournment_routes_are_grounded(
    ontario_registry: Path,
) -> None:
    applications = "issue.application-rule-scope-and-judge"
    motions = "issue.motion-county-and-hearing-date"
    conferences = "issue.case-management-conferences"

    with Registry.open(ontario_registry) as registry:
        other = _rooms(explore_issue_journey(registry, OTHER_ID, max_depth=1))
        adjournment = _rooms(
            explore_issue_journey(registry, ADJOURNMENT_ID, max_depth=1)
        )
        adjournment_text = _proposition_text(
            explore_issue(registry, ADJOURNMENT_ID)
        )

    assert {OTHER_ID, applications, motions, conferences} <= set(other)
    assert "provision.rules-38.02" in other[applications].provision_ids
    assert "provision.rules-37.05" in other[motions].provision_ids
    assert "provision.rules-77.08" in other[conferences].provision_ids
    assert {ADJOURNMENT_ID, SCHEDULING_ID} <= set(adjournment)
    assert "conscientiously tried to resolve most adjournments" in adjournment_text
    assert "minimizes inconvenience" in adjournment_text
    assert "expected to retain counsel promptly" in adjournment_text

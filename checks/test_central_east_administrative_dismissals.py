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
ROUTING_ID = "issue.central-east-administrative-dismissal-motion-routing"
READINESS_ID = "issue.central-east-administrative-dismissal-triage-readiness"
PROVISION_IDS = {
    "provision.scj-central-east-pd-136",
    "provision.scj-central-east-pd-137-to-138",
}
ROUTING_PROPOSITIONS = {
    "proposition.central-east-rule-48-14-consent-matters-use-basket-route",
    "proposition.central-east-contested-status-motion-goes-through-triage",
    "proposition.timely-all-party-timetable-and-draft-order-prevent-delay-dismissal",
    "proposition.absent-timetable-consent-any-party-may-seek-status-hearing-before-expiry",
    "proposition.status-hearing-places-show-cause-burden-on-plaintiff-and-allows-listed-orders",
}
READINESS_PROPOSITIONS = {
    "proposition.central-east-administrative-timetable-is-emailed-not-filed",
    "proposition.central-east-administrative-triage-is-bounded-weekly-and-virtual",
    "proposition.central-east-administrative-triage-booking-notifies-all-parties",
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


def test_administrative_dismissal_routes_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        routing = explore_issue(registry, ROUTING_ID)
        readiness = explore_issue(registry, READINESS_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert _proposition_ids(routing) >= ROUTING_PROPOSITIONS
    assert _proposition_ids(readiness) >= READINESS_PROPOSITIONS
    assert "provision.scj-central-east-pd-136" in {
        item.provision_id for item in routing.provisions
    }
    assert "provision.rules-48.14" in {
        item.provision_id for item in routing.provisions
    }
    assert "provision.scj-central-east-pd-137-to-138" in {
        item.provision_id for item in readiness.provisions
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_administrative_dismissal_journey_retrieves_rule_48_and_hearing_routes(
    ontario_registry: Path,
) -> None:
    rule_48 = "issue.delay-dismissal-consent-timetable-and-status-hearing"
    basket = "issue.central-east-basket-motion-eligibility-and-filing"
    written = "issue.written-motion-routes-and-response"
    short = "issue.central-east-short-motion-and-application"
    long = "issue.central-east-long-motion-triage-and-readiness"
    calendly = "issue.central-east-calendly-civil-scheduling"
    filing = "issue.provincial-civil-practice-direction-filing-boundary"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    time = "issue.computation-and-extension-of-time"
    contexts = {
        rule_48,
        basket,
        written,
        short,
        long,
        calendly,
        filing,
        case_center,
        time,
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ROUTING_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {ROUTING_ID, READINESS_ID, *contexts} <= set(rooms)
    assert (
        ROUTING_ID,
        PalaceRelation.PREREQUISITE_FOR,
        READINESS_ID,
    ) in edges
    assert {
        (ROUTING_ID, PalaceRelation.AFFECTS, issue_id)
        for issue_id in {rule_48, basket, written, short, long}
    } <= edges
    assert {
        (READINESS_ID, PalaceRelation.AFFECTS, issue_id)
        for issue_id in {calendly, filing, case_center, time}
    } <= edges

    assert _proposition_ids(rooms[ROUTING_ID]) >= ROUTING_PROPOSITIONS
    assert _proposition_ids(rooms[READINESS_ID]) >= READINESS_PROPOSITIONS
    assert "provision.rules-48.14" in rooms[rule_48].provision_ids
    assert "provision.scj-central-east-pd-34-to-39" in rooms[basket].provision_ids
    assert "provision.rules-37.12.1" in rooms[written].provision_ids
    assert "provision.scj-central-east-pd-43-to-47" in rooms[short].provision_ids
    assert "provision.scj-central-east-pd-60" in rooms[long].provision_ids
    assert (
        "provision.scj-central-east-pd-21-to-24-civil" in rooms[calendly].provision_ids
    )
    assert "provision.scj-civil-pd-2" in rooms[filing].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids

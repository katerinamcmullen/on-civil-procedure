from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(issue_id=issue_id, query=query, max_adjacent_rooms=10),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "What damages undertaking must a moving party give on an "
            "interlocutory injunction or mandatory order motion if the relief "
            "ultimately causes compensable damage to the respondent?",
            "issue.interlocutory-order-damages-undertaking",
            "provision.rules-40.03",
            {
                "proposition.interlocutory-relief-mover-ordinarily-gives-"
                "damages-undertaking",
                "proposition.interlocutory-undertaking-reaches-caused-"
                "compensable-respondent-damage",
            },
            ("unless the court orders otherwise", "ought to compensate"),
        ),
        (
            "Which factums are required on a Rule 40.01 injunction motion, and "
            "when do the moving and responding parties serve and file them?",
            "issue.injunction-motion-factums-and-deadlines",
            "provision.rules-40.04",
            {
                "proposition.every-injunction-motion-party-must-serve-compliant-factum",
                "proposition.injunction-moving-factum-has-seven-day-service-"
                "and-filing-sequence",
                "proposition.injunction-responding-factum-has-four-day-service-"
                "and-filing-sequence",
            },
            ("every other party", "seven days", "four days"),
        ),
    ),
)
def test_rule_40_completion_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == {provision_id}
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_40_journey_branches_into_existing_evidence_and_motion_paths(
    ontario_registry: Path,
) -> None:
    route = "issue.interlocutory-injunction-or-mandatory-order-motion-route"
    without_notice = "issue.without-notice-interlocutory-order-duration-and-extension"
    undertaking = "issue.interlocutory-order-damages-undertaking"
    factums = "issue.injunction-motion-factums-and-deadlines"
    disclosure = "issue.without-notice-full-disclosure-and-order-relief"
    time = "issue.computation-and-extension-of-time"
    remedies = "issue.remedies-and-discretionary-relief"
    content = "issue.factum-argument-citations-and-electronic-format"
    materials = "issue.motion-material-service-filing-and-deadlines"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, route, max_depth=1)

    assert {
        route,
        without_notice,
        undertaking,
        factums,
        disclosure,
        time,
        remedies,
        content,
        materials,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (route, PalaceRelation.PREREQUISITE_FOR, without_notice),
        (route, PalaceRelation.PREREQUISITE_FOR, undertaking),
        (route, PalaceRelation.PREREQUISITE_FOR, factums),
        (without_notice, PalaceRelation.AFFECTS, disclosure),
        (without_notice, PalaceRelation.AFFECTS, time),
        (undertaking, PalaceRelation.AFFECTS, remedies),
        (factums, PalaceRelation.AFFECTS, content),
        (factums, PalaceRelation.AFFECTS, materials),
        (factums, PalaceRelation.AFFECTS, time),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-3.01",
        "provision.rules-4.06.1",
        "provision.rules-37.10",
        "provision.rules-39.01",
        "provision.rules-40.01",
        "provision.rules-40.02",
        "provision.rules-40.03",
        "provision.rules-40.04",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_40_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("40")
        live = {
            item.provision_id
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.provision_id in live
        )

    assert len(live) == 4
    assert all(result.issue_ids for result in results)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in results
    )

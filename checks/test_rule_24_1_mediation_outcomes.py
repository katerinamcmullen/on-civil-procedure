from __future__ import annotations

from pathlib import Path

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

OUTCOME_CASES = (
    (
        (
            "Are Rule 24.1 mediation communications and mediator notes treated "
            "as without-prejudice settlement discussions?"
        ),
        "issue.mandatory-action-mediation-confidentiality",
        {"24.1.14", "75.1.11", "75.2.08"},
        ("mediator's notes and records", "without-prejudice"),
    ),
    (
        (
            "Within ten days after Rule 24.1 mediation, who gets the mediator "
            "report and can a non-reporting mediator be removed?"
        ),
        "issue.mandatory-action-mediation-report-agreement-and-settlement-notice",
        {"24.1.15", "75.1.12", "75.2.09"},
        ("parties required by the applicable route", "may remove"),
    ),
    (
        (
            "The signed Rule 24.1 mediation agreement was not performed. Can "
            "another party seek judgment or continue the action?"
        ),
        "issue.mandatory-action-mediation-agreement-nonperformance",
        {"24.1.15", "75.1.12", "75.2.09"},
        ("seek judgment", "continue the proceeding"),
    ),
    (
        (
            "Can the court order another Rule 24.1 mediation session at any "
            "stage with party consent and reuse the later rules?"
        ),
        "issue.additional-mandatory-action-mediation-session",
        {"24.1.16", "75.1.13", "75.2.10"},
        ("additional mediation session", "necessary modifications"),
    ),
)


def _proposition_text(packet: GroundedPacket) -> str:
    propositions = packet.propositions
    ordered = (
        propositions.governing
        + propositions.supporting
        + propositions.limiting
        + propositions.contrary
        + propositions.exception
        + propositions.context
    )
    return " ".join(item.statement for item in ordered).casefold()


def test_rule_24_1_outcomes_retrieve_then_ground_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_numbers, fragments in OUTCOME_CASES:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=query,
                    max_adjacent_rooms=10,
                ),
            )

            assert packet.issue_matches[0].issue.issue_id == issue_id
            assert {
                provision.provision_id.removeprefix("provision.rules-")
                for provision in packet.provisions
            } == provision_numbers
            statements = _proposition_text(packet)
            assert all(fragment in statements for fragment in fragments)
            assert packet.covered_items and packet.coverage_limits
            assert not packet.forms and not packet.deadline_results


def test_rule_24_1_outcome_journey_cycles_to_remedy_and_reaches_context(
    ontario_registry: Path,
) -> None:
    report = "issue.mandatory-action-mediation-report-agreement-and-settlement-notice"
    nonperformance = "issue.mandatory-action-mediation-agreement-nonperformance"
    settlement = "issue.settlement-and-offers"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, report, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} == {
        report,
        nonperformance,
        settlement,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (report, PalaceRelation.PREREQUISITE_FOR, nonperformance),
        (report, PalaceRelation.AFFECTS, settlement),
        (nonperformance, PalaceRelation.REMEDY_FOR, report),
    }
    assert {
        "provision.rules-24.1.15",
        "provision.rules-75.1.12",
        "provision.rules-75.2.09",
    } == {provision.provision_id for provision in journey.provisions}


def test_additional_rule_24_1_mediation_reenters_the_session_route(
    ontario_registry: Path,
) -> None:
    additional = "issue.additional-mandatory-action-mediation-session"
    timing = "issue.mandatory-action-mediation-session-timing-and-adjustment"
    selection = "issue.mandatory-action-mediator-selection-filing-and-assignment"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, additional, max_depth=1)

    assert {additional, timing} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        additional,
        PalaceRelation.PREREQUISITE_FOR,
        timing,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert selection in journey.continuation_issue_ids
    assert {
        "provision.rules-24.1.09",
        "provision.rules-24.1.16",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_24_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("24.1")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        provision_id
        for provision_id, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 16
    assert grounded == live
    assert confirmations["provision.rules-24.1.09.1"].issue_ids == ()
    assert confirmations["provision.rules-24.1.17"].issue_ids == ()

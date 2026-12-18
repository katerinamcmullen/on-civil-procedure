from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_24_COMPLETION_CASES = (
    (
        (
            "The action was dismissed for delay against a defendant with a "
            "counterclaim. Is there a thirty-day election to continue it?"
        ),
        "issue.counterclaim-election-after-action-delay-dismissal",
        {"23.02", "24.03"},
        ("without the election", "deemed discontinued without costs"),
    ),
    (
        (
            "After delay dismissal, a crossclaim against that defendant was "
            "still alive when the dismissal order was served. When is it "
            "deemed dismissed?"
        ),
        "issue.crossclaim-and-third-party-effect-after-action-delay-dismissal",
        {"24.04"},
        ("thirty days after the dismissal order is served",),
    ),
    (
        (
            "My old action was dismissed for delay with costs and I brought "
            "the same dispute again before paying. Can the later action be stayed?"
        ),
        "issue.delay-dismissal-subsequent-action-and-unpaid-costs-stay",
        {"23.04", "24.05"},
        ("same subject matter", "stay the later action until"),
    ),
    (
        (
            "After an action was dismissed for delay, can a party move for "
            "costs within thirty days?"
        ),
        "issue.costs-motion-after-delay-dismissal-or-related-claim-dismissal",
        {"23.05", "24.05.1"},
        ("within thirty days after that event",),
    ),
    (
        (
            "Do Rules 24.01 through 24.05.1 apply with necessary modifications "
            "to counterclaims, crossclaims, and third party claims?"
        ),
        "issue.rule-24-application-to-related-claims",
        {"24.06"},
        ("with necessary modifications",),
    ),
)


def test_rule_24_completion_retrieves_then_grounds_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_numbers, fragments in RULE_24_COMPLETION_CASES:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=query,
                    max_adjacent_rooms=10,
                ),
            )
            propositions = (
                packet.propositions.governing
                + packet.propositions.supporting
                + packet.propositions.limiting
                + packet.propositions.contrary
                + packet.propositions.exception
                + packet.propositions.context
            )
            statements = " ".join(
                proposition.statement for proposition in propositions
            ).casefold()

            assert packet.issue_matches[0].issue.issue_id == issue_id
            assert {
                provision.provision_id.removeprefix("provision.rules-")
                for provision in packet.provisions
            } == provision_numbers
            assert {item.authority_id for item in packet.authorities} == {
                "authority.rules-of-civil-procedure"
            }
            assert all(fragment in statements for fragment in fragments)
            assert packet.covered_items and packet.coverage_limits
            assert not packet.forms and not packet.deadline_results


def test_rule_24_related_claim_journey_reaches_costs_with_shared_grounding(
    ontario_registry: Path,
) -> None:
    order_service = "issue.delay-dismissal-order-service-on-crossclaiming-defendants"
    crossclaim = "issue.crossclaim-and-third-party-effect-after-action-delay-dismissal"
    costs_motion = "issue.costs-motion-after-delay-dismissal-or-related-claim-dismissal"
    costs_context = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, order_service, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} >= {
        order_service,
        crossclaim,
        costs_motion,
        costs_context,
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        (order_service, PalaceRelation.PREREQUISITE_FOR, crossclaim),
        (crossclaim, PalaceRelation.PREREQUISITE_FOR, costs_motion),
        (costs_motion, PalaceRelation.AFFECTS, costs_context),
    } <= edges
    assert {
        "provision.rules-23.05",
        "provision.rules-24.02.1",
        "provision.rules-24.04",
        "provision.rules-24.05.1",
        "provision.rules-57.01",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_24_later_action_journey_reaches_stay_and_costs_context(
    ontario_registry: Path,
) -> None:
    later_action = "issue.delay-dismissal-subsequent-action-and-unpaid-costs-stay"
    stay_context = "issue.stay-effect-and-enforcement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, later_action, max_depth=1)

    assert {room.issue.issue_id for room in journey.rooms} == {
        later_action,
        stay_context,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (later_action, PalaceRelation.AFFECTS, stay_context),
    }


def test_every_live_rule_24_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("24")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 8
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations.values()
    )

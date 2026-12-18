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

RULE_24_1_FOUNDATION_CASES = (
    (
        (
            "What does Rule 24.1 mediation do, and does a jurisdiction motion "
            "count as the first defence?"
        ),
        "issue.mandatory-action-mediation-purpose-nature-and-definitions",
        {"24.1.01", "24.1.02", "24.1.03"},
        ("mutually acceptable resolution", "challenging the court's jurisdiction"),
    ),
    (
        (
            "Action commenced in Toronto after January 1 2010 or transferred "
            "there after 2014: does mandatory mediation apply?"
        ),
        "issue.mandatory-action-mediation-geographic-and-transfer-scope",
        {"24.1.04", "24.1.05"},
        (
            "ottawa, toronto, or essex",
            "unless the court orders otherwise",
            "commercial list actions",
            "construction act except trust claims",
            "bankruptcy and insolvency act",
            "on a party's motion",
        ),
    ),
    (
        (
            "Is a certified class action or a mortgage action excluded from "
            "Rule 24.1 mandatory mediation?"
        ),
        "issue.mandatory-action-mediation-exclusions-and-special-participation",
        {"24.1.04"},
        ("rule 64 actions", "if certified as a class proceeding"),
    ),
    (
        "Can a party ask the court to exempt an action from Rule 24.1 mediation?",
        "issue.mandatory-action-mediation-exemption-order",
        {"24.1.05"},
        ("on a party's motion",),
    ),
)


def test_rule_24_1_foundations_retrieve_then_ground_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_numbers, fragments in RULE_24_1_FOUNDATION_CASES:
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


def test_rule_24_1_scope_journey_reaches_exclusions_and_exemption(
    ontario_registry: Path,
) -> None:
    purpose = "issue.mandatory-action-mediation-purpose-nature-and-definitions"
    scope = "issue.mandatory-action-mediation-geographic-and-transfer-scope"
    exclusions = "issue.mandatory-action-mediation-exclusions-and-special-participation"
    exemption = "issue.mandatory-action-mediation-exemption-order"
    administration = "issue.mandatory-action-mediation-county-administration"
    estate_scope = "issue.mandatory-estate-mediation-scope-and-definitions"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, purpose, max_depth=2)

    assert {room.issue.issue_id for room in journey.rooms} == {
        purpose,
        scope,
        exclusions,
        exemption,
        administration,
        estate_scope,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (purpose, PalaceRelation.PREREQUISITE_FOR, scope),
        (scope, PalaceRelation.PREREQUISITE_FOR, exclusions),
        (scope, PalaceRelation.PREREQUISITE_FOR, exemption),
        (scope, PalaceRelation.PREREQUISITE_FOR, administration),
        (exclusions, PalaceRelation.EXCEPTION_TO, scope),
        (exemption, PalaceRelation.EXCEPTION_TO, scope),
        (exclusions, PalaceRelation.AFFECTS, estate_scope),
    }
    assert {f"provision.rules-24.1.0{number}" for number in range(1, 6)} <= {
        provision.provision_id for provision in journey.provisions
    }
    assert {item.authority_id for item in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_24_1_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {f"24.1.0{number}" for number in range(1, 6)}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.exception
        or result.propositions.context
        for result in confirmations.values()
    )

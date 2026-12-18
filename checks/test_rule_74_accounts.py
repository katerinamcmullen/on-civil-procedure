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

RULE_74_ACCOUNT_ROOMS = {
    "issue.estate-orders-for-assistance": {"74.15"},
    "issue.passing-accounts-applicability-and-accounting-scope": {"74.16"},
    "issue.estate-account-records-and-format": {"74.17"},
    "issue.passing-accounts-filing-service-and-representation": {"74.18"},
    "issue.passing-accounts-responses-and-participation": {"74.18"},
    "issue.passing-accounts-without-hearing-and-costs": {"74.18"},
    "issue.contested-passing-accounts-hearing-and-trial": {"74.18"},
}


def test_rule_74_account_packets_are_grounded_without_forms_or_calculations(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_74_ACCOUNT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 74 estate assistance and passing accounts",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_74_ACCOUNT_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.limiting
        )
    ).casefold()
    assert "requires 10 days notice" in statements
    assert "with necessary modifications" in statements
    assert "accurate asset and transaction records" in statements
    assert "at least 75 days" in statements
    assert "at least 35 days" in statements
    assert "at least 15 days" in statements
    assert "at least three days" in statements
    assert "unless the court orders otherwise" in statements


def test_rule_74_account_journeys_follow_preparation_and_disposition_forks(
    ontario_registry: Path,
) -> None:
    scope = "issue.passing-accounts-applicability-and-accounting-scope"
    account_format = "issue.estate-account-records-and-format"
    filing = "issue.passing-accounts-filing-service-and-representation"
    response = "issue.passing-accounts-responses-and-participation"
    unopposed = "issue.passing-accounts-without-hearing-and-costs"
    contested = "issue.contested-passing-accounts-hearing-and-trial"

    with Registry.open(ontario_registry) as registry:
        preparation = explore_issue_journey(registry, scope, max_depth=3)
        disposition = explore_issue_journey(registry, response, max_depth=2)

    assert {scope, account_format, filing, response} <= {
        room.issue.issue_id for room in preparation.rooms
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, account_format),
        (account_format, PalaceRelation.PREREQUISITE_FOR, filing),
        (filing, PalaceRelation.PREREQUISITE_FOR, response),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in preparation.edges
    }
    assert {response, unopposed, contested} <= {
        room.issue.issue_id for room in disposition.rooms
    }
    assert {
        (response, PalaceRelation.PREREQUISITE_FOR, unopposed),
        (response, PalaceRelation.PREREQUISITE_FOR, contested),
        (unopposed, PalaceRelation.ALTERNATIVE_TO, contested),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in disposition.edges
    }
    assert {authority.authority_id for authority in preparation.authorities} == {
        "authority.rules-of-civil-procedure"
    }
    assert {authority.authority_id for authority in disposition.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_74_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("74")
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
        and any(
            (
                result.propositions.governing,
                result.propositions.supporting,
                result.propositions.limiting,
                result.propositions.contrary,
                result.propositions.exception,
                result.propositions.context,
            )
        )
    }

    assert grounded == live
    assert confirmations["provision.rules-74.05"].issue_ids == ()

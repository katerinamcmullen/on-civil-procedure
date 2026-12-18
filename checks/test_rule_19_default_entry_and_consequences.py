from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_19_ENTRY_ROOMS = {
    "issue.noting-default-after-struck-defence-codefendant-or-disability": {
        "7.07",
        "19.01",
    },
    "issue.default-admissions-step-bar-and-consent": {"19.02"},
    "issue.default-notice-service-rule-and-pleading-exceptions": {"19.02"},
    "issue.default-notice-service-reference-and-mortgage-exceptions": {"19.02"},
    "issue.setting-aside-noting-default-and-consent-defence": {"19.03"},
}


def test_rule_19_entry_packets_preserve_default_routes_and_exceptions(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_19_ENTRY_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="noting default and its immediate Rule 19 consequences",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_19_ENTRY_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(not packet.forms for packet in packets.values())

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "struck without leave to deliver another" in statements
    assert "replacement leave was given" in statements
    assert "move on notice to the plaintiff" in statements
    assert "only with leave of a judge" in statements
    assert "admit the truth of every factual allegation" in statements
    assert "may not deliver a defence or take another step" in statements
    assert "without the consent of a defendant noted in default" in statements
    assert "no right to notice of later steps" in statements
    assert "contrary court order" in statements
    assert "personal attendance" in statements
    assert "amended pleading, counterclaim, crossclaim" in statements
    assert "confirmation motion, the report" in statements
    assert "notices of taking accounts" in statements
    assert "set aside a noting of default on terms that are just" in statements
    assert "defence with the plaintiff's consent" in statements


def test_rule_19_entry_journeys_connect_consequences_exceptions_and_relief(
    ontario_registry: Path,
) -> None:
    root = "issue.pleadings-and-default"
    noting = "issue.noting-default-after-struck-defence-codefendant-or-disability"
    ordinary = "issue.statement-of-defence-after-service"
    disability = "issue.judge-leave-for-default-or-discontinuance-under-disability"
    consequences = "issue.default-admissions-step-bar-and-consent"
    pleading_exceptions = "issue.default-notice-service-rule-and-pleading-exceptions"
    specialized_exceptions = (
        "issue.default-notice-service-reference-and-mortgage-exceptions"
    )
    relief = "issue.setting-aside-noting-default-and-consent-defence"

    with Registry.open(ontario_registry) as registry:
        root_overview = explore_issue(registry, root)
        consequence_journey = explore_issue_journey(
            registry,
            consequences,
            max_depth=1,
        )
        noting_journey = explore_issue_journey(registry, noting, max_depth=1)

    root_rooms = {
        root_overview.issue.issue_id,
        *(room.issue_id for room in root_overview.adjacent_issues),
    }
    assert {
        root,
        noting,
        consequences,
        relief,
    } <= root_rooms
    noting_rooms = {room.issue.issue_id for room in noting_journey.rooms}
    assert {noting, ordinary, disability} <= noting_rooms
    assert {
        consequences,
        pleading_exceptions,
        specialized_exceptions,
        relief,
    } <= {room.issue.issue_id for room in consequence_journey.rooms}

    consequence_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in consequence_journey.edges
    }
    noting_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in noting_journey.edges
    }
    assert (
        consequences,
        PalaceRelation.PREREQUISITE_FOR,
        pleading_exceptions,
    ) in consequence_edges
    assert (
        consequences,
        PalaceRelation.PREREQUISITE_FOR,
        specialized_exceptions,
    ) in consequence_edges
    assert (
        relief,
        PalaceRelation.REMEDY_FOR,
        consequences,
    ) in consequence_edges
    assert (noting, PalaceRelation.ALTERNATIVE_TO, ordinary) in noting_edges
    assert (noting, PalaceRelation.AFFECTS, disability) in noting_edges


def test_rule_19_entry_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"19.01", "19.02", "19.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

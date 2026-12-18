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


def test_rule_39_discovery_evidence_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "At a motion hearing, can I use an adverse party's discovery under "
        "modified Rule 31.11 or my own discovery evidence without consent?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.discovery-evidence-on-motion",
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-39.04"
    }
    assert {item.proposition_id for item in packet.propositions.governing} == {
        "proposition.adverse-party-discovery-may-be-used-on-motion-with-"
        "rule-31-11-modifications"
    }
    assert {item.proposition_id for item in packet.propositions.limiting} == {
        "proposition.own-discovery-evidence-on-motion-needs-other-party-consent"
    }
    text = " ".join(
        item.statement
        for item in packet.propositions.governing + packet.propositions.limiting
    ).casefold()
    assert "necessary modifications" in text
    assert "unless the other parties consent" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_39_discovery_evidence_journey_reuses_discovery_limits(
    ontario_registry: Path,
) -> None:
    motion = "issue.discovery-evidence-on-motion"
    trial = "issue.discovery-evidence-at-trial"
    undertaking = "issue.deemed-undertaking-discovery-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, motion, max_depth=1)

    assert {motion, trial, undertaking} == {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (motion, PalaceRelation.AFFECTS, trial),
        (motion, PalaceRelation.AFFECTS, undertaking),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-30.1.01-1-and-2",
        "provision.rules-30.1.01-3",
        "provision.rules-30.1.01-4-to-7",
        "provision.rules-30.1.01-8",
        "provision.rules-31.11",
        "provision.rules-39.04",
    } == {item.provision_id for item in journey.provisions}


def test_every_live_rule_39_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("39")
        live = {
            item.provision_id
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }
        confirmations = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.provision_id in live
        }

    assert len(live) == 4
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations.values()
    )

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


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(
            issue_id=issue_id,
            query=query,
            max_adjacent_rooms=10,
        ),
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


def test_rule_30_1_deemed_undertaking_retrieves_and_confirms(
    ontario_registry: Path,
) -> None:
    query = (
        "Which discovery evidence is subject to the deemed undertaking, what "
        "uses are permitted, and when may the court lift the restriction?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.deemed-undertaking-discovery-use",
        )
        confirmation = confirm_rule(registry, "30.1.01")

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.1.01-1-and-2",
        "provision.rules-30.1.01-3",
        "provision.rules-30.1.01-4-to-7",
        "provision.rules-30.1.01-8",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.deemed-undertaking-restricts-discovery-use",
        "proposition.deemed-undertaking-has-bounded-application",
        "proposition.deemed-undertaking-enumerated-exceptions",
        "proposition.court-may-lift-deemed-undertaking",
    }
    assert confirmation.issue_ids == ("issue.deemed-undertaking-discovery-use",)
    assert confirmation.propositions.governing
    assert confirmation.propositions.limiting
    assert confirmation.propositions.exception
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_uses_one_shared_discovery_document_definition(
    ontario_registry: Path,
) -> None:
    query = (
        "What does document mean in Rules 29.1, 29.2, and 31, and which "
        "Rule 30.01 definition do they incorporate?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-document-definition",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.02",
        "provision.rules-29.2.01",
        "provision.rules-31.01",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.rules-29-1-and-29-2-document-uses-rule-30-01-meaning",
        "proposition.rule-31-document-uses-rule-30-01-meaning",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "same meaning as in clause 30.01 (1) (a)" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_examination_form_and_election_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "May an examining party choose oral discovery or written questions, "
        "use both without leave, or choose written questions when several "
        "parties are entitled to examine the same person?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-examination-form-and-election",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.02"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.examining-party-elects-oral-or-written-discovery",
        "proposition.multiple-examining-parties-ordinarily-require-oral-discovery",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "not entitled to subject the person to both forms" in text
    assert "unless all parties entitled to examine agree otherwise" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_initiation_order_and_shared_examination_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When can discovery of a plaintiff or defendant begin, who examines "
        "first after serving examination materials, and is there one shared "
        "oral examination when several parties may examine?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-initiation-and-examination-order",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.04",
        "provision.rules-31.05",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.discovery-initiation-depends-on-defence-and-document-disclosure",
        "proposition.first-examination-notice-can-set-examination-order",
        "proposition.multiple-entitled-parties-share-one-oral-examination",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "after the defendant is noted in default" in text
    assert "complete that examination before being examined" in text
    assert "only one oral examination" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_foundation_journey_selects_form_examinee_and_sequence(
    ontario_registry: Path,
) -> None:
    form = "issue.discovery-examination-form-and-election"
    examinees = "issue.oral-discovery-examinees-and-duration"
    initiation = "issue.discovery-initiation-and-examination-order"
    definition = "issue.discovery-document-definition"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, form, max_depth=2)

    assert {form, examinees, initiation, definition} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (form, PalaceRelation.PREREQUISITE_FOR, examinees),
        (form, PalaceRelation.AFFECTS, definition),
        (examinees, PalaceRelation.PREREQUISITE_FOR, initiation),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-31.01",
        "provision.rules-31.02",
        "provision.rules-31.03",
        "provision.rules-31.04",
        "provision.rules-31.05",
        "provision.rules-31.05.1",
    } <= {provision.provision_id for provision in journey.provisions}

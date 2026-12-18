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


def _ground(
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


def test_rule_36_examination_procedure_is_isolated_and_grounded(
    ontario_registry: Path,
) -> None:
    query = (
        "How is a Rule 36 witness examined before trial under Rule 34, and "
        "how do a commission and letter of request work for a witness outside Ontario?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _ground(
            registry,
            query,
            "issue.evidence-before-trial-examination-procedure",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-36.02",
        "provision.rules-36.03",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.rule-34-ordinarily-governs-rule-36-examination",
        "proposition.outside-ontario-rule-36-examination-uses-commission-route",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "rule 34 applies" in text
    assert "examined, cross-examined, and re-examined" in text
    assert "commission and letter of request" in text
    assert "prescribed order" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_36_trial_use_is_isolated_and_grounded(
    ontario_registry: Path,
) -> None:
    query = (
        "How may party and nonparty evidence taken before trial be used at "
        "trial, when is leave required, and does admissibility still need a ruling?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _ground(
            registry,
            query,
            "issue.evidence-before-trial-use-at-trial",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-36.04"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.rule-36-party-definition-includes-specified-representatives",
        "proposition.nonparty-rule-36-evidence-is-ordinarily-usable-at-trial",
        "proposition.examined-rule-36-nonparty-needs-leave-to-testify-at-trial",
        "proposition.party-rule-36-evidence-needs-trial-leave-or-consent",
        "proposition.rule-36-evidence-remains-subject-to-admissibility",
        "proposition.rule-36-recording-may-be-filed-without-being-played",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "non-party" in text and "unless the court orders otherwise" in text
    assert "leave of the trial judge or the parties' consent" in text
    assert "ruling by the trial judge respecting its admissibility" in text
    assert "need not be read or played" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_36_availability_to_trial_use_journey_reaches_rule_34_contexts(
    ontario_registry: Path,
) -> None:
    availability = "issue.evidence-taken-before-trial"
    procedure = "issue.evidence-before-trial-examination-procedure"
    trial_use = "issue.evidence-before-trial-use-at-trial"
    contexts = {
        "issue.oral-examination-rule-scope",
        "issue.outside-ontario-oral-examination",
        "issue.oral-examination-transcript-and-recording-court-use",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, availability, max_depth=2)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {availability, procedure, trial_use} | contexts == room_ids
    assert {
        (availability, PalaceRelation.PREREQUISITE_FOR, procedure),
        (procedure, PalaceRelation.PREREQUISITE_FOR, trial_use),
        (procedure, PalaceRelation.AFFECTS, "issue.oral-examination-rule-scope"),
        (procedure, PalaceRelation.AFFECTS, "issue.outside-ontario-oral-examination"),
        (
            trial_use,
            PalaceRelation.AFFECTS,
            "issue.oral-examination-transcript-and-recording-court-use",
        ),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-34.01",
        "provision.rules-34.07",
        "provision.rules-34.18",
        "provision.rules-34.19",
        "provision.rules-36.01",
        "provision.rules-36.01-2-to-5",
        "provision.rules-36.02",
        "provision.rules-36.03",
        "provision.rules-36.04",
    } == {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_36_provision_has_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    rule_numbers = tuple(f"36.{number:02d}" for number in range(1, 5))

    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(confirm_rule(registry, number) for number in rule_numbers)

    assert all(result.issue_ids for result in confirmations)
    assert all(
        any(
            (
                result.propositions.governing,
                result.propositions.supporting,
                result.propositions.limiting,
                result.propositions.exception,
                result.propositions.context,
            )
        )
        for result in confirmations
    )

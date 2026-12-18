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
            "After serving all my affidavits, when may I cross-examine an "
            "adverse affidavit deponent, add later evidence, seek an adjournment, "
            "and who bears transcript and cross-examination costs?",
            "issue.affidavit-cross-examination-sequence-and-consequences",
            "provision.rules-39.02",
            {
                "proposition.affidavit-cross-examination-follows-own-evidence-"
                "completion",
                "proposition.rule-39-02-cross-examination-route-excludes-"
                "section-140-3-applications",
                "proposition.cross-examining-party-needs-leave-or-consent-for-"
                "later-evidence",
                "proposition.affidavit-cross-examination-must-proceed-with-"
                "reasonable-diligence",
                "proposition.ordinary-motion-cross-examination-adds-transcript-"
                "and-costs-duties",
            },
            (
                "adverse affidavit deponent",
                "subsection 140 (3)",
                "consent or leave",
                "partial-indemnity",
            ),
        ),
        (
            "How can a witness be examined before or at a pending motion or "
            "application hearing, who may cross-examine and re-examine, and how "
            "can attendance be compelled?",
            "issue.motion-application-witness-examination",
            "provision.rules-39.03",
            {
                "proposition.pending-motion-application-witness-may-be-examined-"
                "for-hearing-transcript",
                "proposition.rule-39-03-witness-questioning-sequence-includes-"
                "cross-and-reexamination",
                "proposition.rule-39-03-pre-hearing-witness-route-excludes-"
                "section-140-3-applications",
                "proposition.motion-application-witness-examination-must-"
                "proceed-with-reasonable-diligence",
                "proposition.hearing-witness-examination-needs-leave-and-"
                "follows-trial-manner",
                "proposition.hearing-witness-attendance-may-be-compelled-through-"
                "rule-53",
            },
            (
                "available for the hearing",
                "every other party",
                "subsection 140 (3)",
                "same manner as at a trial",
            ),
        ),
    ),
)
def test_rule_39_examination_queries_retrieve_then_ground(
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


def test_rule_39_examination_journeys_reuse_rule_34_and_rule_53_paths(
    ontario_registry: Path,
) -> None:
    cross = "issue.affidavit-cross-examination-sequence-and-consequences"
    witness = "issue.motion-application-witness-examination"
    transcript = "issue.oral-examination-recording-and-transcript"
    objections = "issue.oral-examination-reexamination-and-objections"
    attendance = "issue.trial-witness-attendance"
    costs = "issue.motion-and-settlement-costs"

    with Registry.open(ontario_registry) as registry:
        cross_journey = explore_issue_journey(registry, cross, max_depth=1)
        witness_journey = explore_issue_journey(registry, witness, max_depth=1)

    assert {cross, witness, transcript, costs} <= {
        room.issue.issue_id for room in cross_journey.rooms
    }
    assert {witness, objections, transcript, attendance} <= {
        room.issue.issue_id for room in witness_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (cross_journey, witness_journey)
        for edge in journey.edges
    }
    assert {
        (cross, PalaceRelation.AFFECTS, witness),
        (cross, PalaceRelation.AFFECTS, transcript),
        (cross, PalaceRelation.AFFECTS, costs),
        (witness, PalaceRelation.AFFECTS, objections),
        (witness, PalaceRelation.AFFECTS, transcript),
        (witness, PalaceRelation.AFFECTS, attendance),
    } <= edges
    assert {
        "provision.rules-34.11",
        "provision.rules-34.12",
        "provision.rules-34.17",
        "provision.rules-39.02",
        "provision.rules-39.03",
        "provision.rules-53.04",
    } <= {
        provision.provision_id
        for journey in (cross_journey, witness_journey)
        for provision in journey.provisions
    }


def test_rule_39_02_and_39_03_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(confirm_rule(registry, number) for number in ("39.02", "39.03"))

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
    assert results[0].propositions.limiting

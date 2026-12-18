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


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "Can a judge grant, dismiss, or adjourn an application in whole or "
            "part on terms, or direct the whole application or an issue to trial?",
            "issue.application-disposition-and-trial-direction",
            "provision.rules-38.10",
            {
                "proposition.application-may-be-granted-dismissed-or-adjourned-"
                "in-whole-or-part-on-terms",
                "proposition.judge-may-direct-whole-application-or-issue-to-trial",
            },
            (
                "with or without terms",
                "whole application or any issue",
                "directions that are just",
            ),
        ),
        (
            "After an application or issue is directed to trial, when is it "
            "treated as an action and adjourned to the trial judge, and which "
            "estate applications are excluded?",
            "issue.application-trial-treatment-and-estate-exception",
            "provision.rules-38.10",
            {
                "proposition.whole-application-trial-is-thereafter-treated-as-action",
                "proposition.issue-trial-may-use-action-treatment-and-must-"
                "adjourn-application",
                "proposition.estate-applications-exclude-rule-38-10-trial-"
                "route-subject-to-rule-74-18",
            },
            ("thereafter treated as an action", "trial judge", "except rule 74.18"),
        ),
        (
            "How can a judgment on an application without notice or after a "
            "missed appearance be set aside or varied, when is notice served, "
            "and which judge or court hears it?",
            "issue.application-judgment-challenge",
            "provision.rules-38.11",
            {
                "proposition.two-circumstances-open-application-judgment-"
                "challenge-route",
                "proposition.application-judgment-challenge-requires-forthwith-"
                "service-and-three-day-date",
                "proposition.application-judgment-challenge-forum-depends-on-"
                "original-court-or-judge",
                "proposition.application-judgment-may-be-set-aside-or-varied-"
                "on-just-terms",
            },
            ("insufficient notice", "first available hearing date", "divisional court"),
        ),
        (
            "Can Rule 25.11 strike or expunge a document filed on an "
            "application under Rule 38.12?",
            "issue.application-document-striking",
            "provision.rules-38.12",
            {
                "proposition.rule-25-11-applies-to-every-filed-application-"
                "document-with-modifications"
            },
            ("necessary modifications", "every document filed"),
        ),
    ),
)
def test_rule_38_outcome_queries_retrieve_then_ground(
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


def test_application_disposition_journey_branches_to_trial_and_relief(
    ontario_registry: Path,
) -> None:
    disposition = "issue.application-disposition-and-trial-direction"
    trial = "issue.application-trial-treatment-and-estate-exception"
    challenge = "issue.application-judgment-challenge"
    motion_conversion = "issue.motion-conversion-and-trial-of-issue"
    county = "issue.motion-county-and-hearing-date"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, disposition, max_depth=2)

    assert {disposition, trial, challenge, motion_conversion, county} == {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (disposition, PalaceRelation.PREREQUISITE_FOR, trial),
        (disposition, PalaceRelation.PREREQUISITE_FOR, challenge),
        (trial, PalaceRelation.AFFECTS, motion_conversion),
        (challenge, PalaceRelation.AFFECTS, county),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.13",
        "provision.rules-38.10",
        "provision.rules-38.11",
    } == {provision.provision_id for provision in journey.provisions}


def test_application_document_striking_reuses_rule_25_11_and_record_context(
    ontario_registry: Path,
) -> None:
    striking = "issue.application-document-striking"
    record = "issue.application-record-contents-and-exceptions"
    rule_25 = "issue.striking-pleading-or-document-for-prejudice-scandal-or-abuse"
    factum = "issue.factum-argument-citations-and-electronic-format"
    transcript = "issue.oral-examination-transcript-and-recording-court-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, striking, max_depth=1)

    assert {striking, record, rule_25, factum, transcript} == {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (striking, PalaceRelation.REMEDY_FOR, record),
        (striking, PalaceRelation.AFFECTS, rule_25),
        (record, PalaceRelation.AFFECTS, factum),
        (record, PalaceRelation.AFFECTS, transcript),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.06.1",
        "provision.rules-25.11",
        "provision.rules-34.18",
        "provision.rules-34.19",
        "provision.rules-38.09",
        "provision.rules-38.12",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_38_10_to_38_12_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(
            confirm_rule(registry, f"38.{number}") for number in range(10, 13)
        )

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

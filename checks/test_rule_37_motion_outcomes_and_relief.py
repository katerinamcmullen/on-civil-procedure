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
            "What may the motion adjudicator grant, dismiss, or adjourn in "
            "whole or part, and can an action get speedy trial or an "
            "application a hearing time and place?",
            "issue.motion-disposition-and-expedited-proceeding",
            "provision.rules-37.13",
            {
                "proposition.motion-may-be-granted-dismissed-or-adjourned-"
                "in-whole-or-part-on-terms",
                "proposition.motion-adjudicator-may-accelerate-action-or-"
                "set-application-hearing",
            },
            ("with or without terms", "speedy-trial list", "time and place"),
        ),
        (
            "Can a judge convert a motion to judgment or direct trial of an "
            "issue, how does Rule 38.10 apply, and are estate motions excluded?",
            "issue.motion-conversion-and-trial-of-issue",
            "provision.rules-37.13",
            {
                "proposition.judge-may-convert-motion-to-judgment-or-direct-"
                "trial-of-issue",
                "proposition.directed-trial-of-issue-imports-rule-38-10-treatment",
                "proposition.estate-motions-exclude-trial-of-issue-route",
            },
            ("proper case", "rule 38.10", "rule 74, 74.1, or 75"),
        ),
        (
            "Can an order made without notice or after a missed appearance be "
            "set aside or varied, when is notice served, and what hearing date "
            "and just terms are required?",
            "issue.motion-order-challenge-eligibility-and-timing",
            "provision.rules-37.14",
            {
                "proposition.three-circumstances-open-motion-order-challenge-route",
                "proposition.motion-order-challenge-requires-forthwith-"
                "service-and-three-day-hearing-date",
                "proposition.court-may-set-aside-or-vary-challenged-order-"
                "on-just-terms",
            },
            (
                "insufficient notice",
                "first available hearing date",
                "terms that are just",
            ),
        ),
        (
            "Who hears a challenge to an order made by a registrar, judge, "
            "associate judge, appellate judge, or panel and where is it brought?",
            "issue.motion-order-challenge-forum",
            "provision.rules-37.14",
            {
                "proposition.registrar-order-challenge-goes-to-judge-or-"
                "associate-judge-in-rule-37-03-place",
                "proposition.judge-or-associate-order-challenge-forum-depends-"
                "on-original-maker",
                "proposition.appellate-or-divisional-order-challenge-goes-to-"
                "judge-or-panel-of-that-court",
            },
            ("at any place", "rule 37.03", "another panel"),
        ),
        (
            "Can all motions in complicated or similar proceedings go to one "
            "judge, be referred to an associate judge, and may that judge later "
            "hear the trial?",
            "issue.complicated-proceeding-motion-assignment",
            "provision.rules-37.15",
            {
                "proposition.designated-judge-may-assign-all-motions-in-"
                "complicated-or-similar-proceedings",
                "proposition.assigned-motion-judge-may-refer-within-associate-"
                "judge-jurisdiction",
                "proposition.assigned-motion-adjudicator-may-direct-"
                "expeditious-least-expensive-procedure",
                "proposition.assigned-motion-judge-cannot-hear-merits-without-"
                "written-all-party-consent",
            },
            (
                "rule 37.03 does not apply",
                "most expeditious and least expensive",
                "all parties consent in writing",
            ),
        ),
        (
            "When can a party seek an order prohibiting further motions "
            "without leave because repeated frivolous or vexatious motions "
            "delay, add cost, or abuse process?",
            "issue.repetitive-abusive-motion-leave-restriction",
            "provision.rules-37.16",
            {
                "proposition.multiplicity-of-frivolous-or-vexatious-motions-"
                "may-trigger-leave-restriction"
            },
            ("multiplicity", "delay", "without leave"),
        ),
        (
            "Can an urgent motion be made before the proceeding begins on an "
            "undertaking to commence it forthwith?",
            "issue.urgent-motion-before-proceeding-commencement",
            "provision.rules-37.17",
            {
                "proposition.urgent-motion-may-precede-proceeding-on-"
                "forthwith-commencement-undertaking"
            },
            ("urgent case", "before commencing", "forthwith"),
        ),
    ),
)
def test_rule_37_outcome_and_relief_queries_retrieve_then_ground(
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


def test_order_challenge_journey_branches_through_remedies_and_context(
    ontario_registry: Path,
) -> None:
    eligibility = "issue.motion-order-challenge-eligibility-and-timing"
    forum = "issue.motion-order-challenge-forum"
    service = "issue.motion-notice-service-and-without-notice-orders"
    filing = "issue.motion-notice-filing-and-abandonment"
    contents = "issue.motion-record-contents-and-supplemental-materials"
    disposition = "issue.motion-disposition-and-expedited-proceeding"
    conversion = "issue.motion-conversion-and-trial-of-issue"
    county = "issue.motion-county-and-hearing-date"
    factum = "issue.factum-argument-citations-and-electronic-format"
    transcript = "issue.oral-examination-transcript-and-recording-court-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, eligibility, max_depth=3)

    assert {
        eligibility,
        forum,
        service,
        filing,
        contents,
        disposition,
        conversion,
        county,
        factum,
        transcript,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (eligibility, PalaceRelation.PREREQUISITE_FOR, forum),
        (eligibility, PalaceRelation.REMEDY_FOR, service),
        (eligibility, PalaceRelation.REMEDY_FOR, disposition),
        (service, PalaceRelation.PREREQUISITE_FOR, filing),
        (filing, PalaceRelation.PREREQUISITE_FOR, contents),
        (disposition, PalaceRelation.PREREQUISITE_FOR, conversion),
        (forum, PalaceRelation.AFFECTS, county),
        (contents, PalaceRelation.AFFECTS, factum),
        (contents, PalaceRelation.AFFECTS, transcript),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.06.1",
        "provision.rules-34.18",
        "provision.rules-34.19",
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.07",
        "provision.rules-37.08",
        "provision.rules-37.09",
        "provision.rules-37.10",
        "provision.rules-37.13",
        "provision.rules-37.14",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-41",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_37_13_to_37_17_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(
            confirm_rule(registry, f"37.{number}") for number in range(13, 18)
        )

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

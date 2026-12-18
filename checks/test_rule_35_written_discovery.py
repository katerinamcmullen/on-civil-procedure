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


def test_written_discovery_questions_and_answers_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How are written discovery questions served, when must the examinee "
        "answer by affidavit, and who receives the answers forthwith?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.written-discovery-questions-and-answers",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-35.01",
        "provision.rules-35.02",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.written-discovery-begins-by-serving-prescribed-question-list",
        "proposition.written-discovery-answers-use-affidavit-and-fifteen-day-service",
        "proposition.examining-party-serves-written-discovery-answers-forthwith",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "person to be examined and every other party" in text
    assert "within fifteen days" in text
    assert "every other party forthwith" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_written_discovery_objection_and_follow_up_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How does the examinee object in the written discovery affidavit, "
        "when can follow-up questions be served, and can the court order an "
        "affidavit or oral answer?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.written-discovery-objections-and-follow-up",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-35.03",
        "provision.rules-35.04",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.written-discovery-objection-belongs-in-answer-affidavit-with-reason",
        "proposition.written-discovery-follow-up-has-ten-and-fifteen-day-periods",
        "proposition.court-may-order-written-or-oral-answer-to-written-discovery-defect",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "brief statement of the reason" in text
    assert "within ten days" in text and "within fifteen days" in text
    assert "either by affidavit or on oral examination" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_written_discovery_oral_order_and_sanctions_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When can evasive or unresponsive written discovery answers lead to "
        "oral examination, dismissal, defence or evidence striking, or "
        "another just order?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.written-discovery-oral-order-and-sanctions",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-35.04"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.unsatisfactory-written-answers-may-produce-oral-examination-order",
        "proposition.written-discovery-refusal-or-production-failure-has-additional-sanctions",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "evasive, unresponsive, or otherwise unsatisfactory" in text
    assert "oral examination on just terms" in text
    assert "dismiss the action or strike the defence" in text
    assert "strike all or part of the person's evidence" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_improper_written_discovery_conduct_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "When may the court terminate written discovery or limit its scope "
        "for excessive improper questions, bad faith, or unreasonable oppression?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.improper-written-discovery-conduct",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-35.05"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {"proposition.court-may-terminate-or-limit-improper-written-discovery"}
    statement = packet.propositions.limiting[0].statement.casefold()
    assert "excessive improper questions" in statement
    assert "bad faith" in statement
    assert "annoy, embarrass, or oppress" in statement
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_written_discovery_court_use_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "How are written discovery questions and answers filed for court use "
        "under the modified Rule 34.18 procedure?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.written-discovery-court-use",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-35.06"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {"proposition.written-discovery-court-filing-follows-modified-rule-34-18"}
    statement = packet.propositions.governing[0].statement.casefold()
    assert "rule 34.18 applies with necessary modifications" in statement
    assert "filed for court use" in statement
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_35_remedy_to_court_use_journey_is_grounded_and_branched(
    ontario_registry: Path,
) -> None:
    improper = "issue.improper-written-discovery-conduct"
    questions = "issue.written-discovery-questions-and-answers"
    objections = "issue.written-discovery-objections-and-follow-up"
    sanctions = "issue.written-discovery-oral-order-and-sanctions"
    court_use = "issue.written-discovery-court-use"
    contexts = {
        "issue.deemed-undertaking-discovery-use",
        "issue.discovery-answer-follow-up",
        "issue.oral-discovery-question-scope",
        "issue.oral-examination-transcript-and-recording-court-use",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, improper, max_depth=3)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {improper, questions, objections, sanctions, court_use} | contexts <= (
        room_ids
    )
    assert {
        (improper, PalaceRelation.REMEDY_FOR, questions),
        (questions, PalaceRelation.PREREQUISITE_FOR, objections),
        (questions, PalaceRelation.PREREQUISITE_FOR, court_use),
        (objections, PalaceRelation.PREREQUISITE_FOR, sanctions),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {f"provision.rules-35.{number:02d}" for number in range(1, 7)} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_every_live_rule_35_provision_has_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    rule_numbers = tuple(f"35.{number:02d}" for number in range(1, 7))

    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(confirm_rule(registry, number) for number in rule_numbers)

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations
    )

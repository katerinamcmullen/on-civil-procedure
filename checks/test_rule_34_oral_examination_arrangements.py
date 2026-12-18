from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
    search_palace,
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


def _proposition_ids(packet: GroundedPacket) -> set[str]:
    groups = packet.propositions
    return {
        proposition.proposition_id
        for proposition in (
            groups.governing
            + groups.supporting
            + groups.limiting
            + groups.contrary
            + groups.exception
            + groups.context
        )
    }


def test_rule_34_scope_retrieves_and_grounds_five_examination_contexts(
    ontario_registry: Path,
) -> None:
    query = (
        "Which Rule 34 oral-examination procedure applies to discovery, "
        "evidence before trial, affidavit cross-examination, a witness before "
        "a pending motion, and examination in aid of execution?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-rule-scope",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.01"
    }
    assert _proposition_ids(packet) == {
        "proposition.rule-34-applies-to-five-oral-examination-contexts"
    }
    statement = packet.propositions.governing[0].statement.casefold()
    assert "examination for discovery" in statement
    assert "cross-examination on an affidavit" in statement
    assert "examination in aid of execution" in statement
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_ontario_examination_examiner_place_and_objection_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "For an Ontario oral examination, who assigns the examiner, where "
        "does an Ontario resident attend, and what motion and costs follow an "
        "objection that the time place or assigned person is unsuitable?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.ontario-oral-examination-examiner-and-place",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.02",
        "provision.rules-34.03",
    }
    assert _proposition_ids(packet) == {
        "proposition.ontario-oral-examination-uses-assigned-examiner",
        "proposition.unsuitable-oral-examination-arrangement-has-motion-and-cost-route",
        "proposition.ontario-resident-examination-ordinarily-occurs-in-home-county",
    }
    text = " ".join(
        proposition.statement
        for proposition in packet.propositions.governing + packet.propositions.exception
    ).casefold()
    assert "official examiner" in text and "reporting service" in text
    assert "county where the person resides" in text
    assert "substantial-indemnity basis" in text
    assert "nevertheless reasonable" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_attendance_notice_and_consent_routes_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How is oral-examination attendance required for a party, affidavit "
        "deponent, or other Ontario witness, when is attendance money given, "
        "what is the two-day notice rule, and what may everyone consent to?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-attendance-notice-and-consent",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.04",
        "provision.rules-34.05",
        "provision.rules-34.06",
    }
    assert _proposition_ids(packet) == {
        "proposition.oral-examination-notice-service-depends-on-examinee-role",
        "proposition.other-ontario-examinee-receives-personal-summons-and-attendance-money",
        "proposition.outside-or-custody-examinee-uses-rule-53-attendance-route",
        "proposition.ontario-oral-examination-has-two-day-notice-rules",
        "proposition.examinee-and-all-parties-may-vary-or-dispense-with-notice-by-consent",
    }
    text = " ".join(
        proposition.statement
        for proposition in packet.propositions.governing + packet.propositions.exception
    ).casefold()
    assert "personally" in text and "without an alternative method" in text
    assert "attendance money" in text
    assert "at least two days' notice" in text
    assert "dispense with notice" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_outside_ontario_examination_route_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "For an examinee residing outside Ontario, what may the court set, "
        "when are a commission and letter of request used, how does the "
        "commissioner conduct the examination, and who returns and serves the transcript?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.outside-ontario-oral-examination",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.07"
    }
    assert _proposition_ids(packet) == {
        "proposition.court-controls-outside-ontario-examination-arrangements",
        "proposition.outside-ontario-examination-may-use-commission-and-letter-of-request",
        "proposition.outside-ontario-nonparty-examinee-receives-ordered-attendance-money",
        "proposition.outside-ontario-commissioner-follows-oral-question-and-answer-route",
        "proposition.outside-ontario-transcript-is-returned-notified-and-served",
    }
    text = " ".join(
        proposition.statement for proposition in packet.propositions.governing
    ).casefold()
    assert "commission" in text and "letter" in text
    assert "oral questions and answers" in text
    assert "original transcript" in text and "every other party" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_oath_and_interpreter_requirements_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Before an oral examination, who administers the oath or affirmation, "
        "when must an interpreter be competent independent and sworn, and "
        "which party supplies that interpreter?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-oath-and-interpreter",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.08",
        "provision.rules-34.09",
        "provision.rules-57.01",
        "provision.rules-tariff-a-part-ii-item-29",
    }
    assert _proposition_ids(packet) == {
        "proposition.oral-examinee-must-take-oath-or-affirmation",
        "proposition.oral-examination-interpreter-must-be-competent-independent-and-sworn",
        "proposition.oral-examination-interpreter-provider-depends-on-examinee-role",
        "proposition.interpreter-supply-and-cost-recovery-are-distinct",
    }
    text = " ".join(
        proposition.statement for proposition in packet.propositions.governing
    ).casefold()
    assert "before examination" in text
    assert "competent and independent interpreter" in text
    assert "english and french" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_interpreter_search_exposes_supply_and_cost_sources(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "oral examination interpreter who supplies costs Tariff A",
            limit=5,
        )

    assert "issue.oral-examination-oath-and-interpreter" in {
        hit.issue_id for hit in result.hits[:3]
    }
    provision_ids = {
        provision.provision_id
        for source in result.grounded_sources
        for provision in source.provisions
    } | {hit.provision.provision_id for hit in result.source_hits}
    assert {
        "provision.rules-34.09",
        "provision.rules-57.01",
        "provision.rules-tariff-a-part-ii-item-29",
    } <= provision_ids


def test_rule_34_arrangement_journey_crosses_procedural_contexts(
    ontario_registry: Path,
) -> None:
    scope = "issue.oral-examination-rule-scope"
    ontario = "issue.ontario-oral-examination-examiner-and-place"
    outside = "issue.outside-ontario-oral-examination"
    notice = "issue.oral-examination-attendance-notice-and-consent"
    oath = "issue.oral-examination-oath-and-interpreter"
    context = {
        "issue.discovery-examination-form-and-election",
        "issue.evidence-taken-before-trial",
        "issue.motions-and-applications",
        "issue.examination-in-aid-debtor-scope-and-frequency",
        "issue.method-of-attendance-and-objections",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {scope, ontario, outside, notice, oath} | context <= room_ids
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, ontario),
        (scope, PalaceRelation.PREREQUISITE_FOR, outside),
        (ontario, PalaceRelation.ALTERNATIVE_TO, outside),
        (ontario, PalaceRelation.PREREQUISITE_FOR, notice),
        (outside, PalaceRelation.PREREQUISITE_FOR, oath),
        (notice, PalaceRelation.PREREQUISITE_FOR, oath),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {f"provision.rules-34.{number:02d}" for number in range(1, 10)} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_rule_34_01_to_34_09_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    rule_numbers = tuple(f"34.{number:02d}" for number in range(1, 10))

    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(confirm_rule(registry, number) for number in rule_numbers)

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing or result.propositions.exception
        for result in confirmations
    )

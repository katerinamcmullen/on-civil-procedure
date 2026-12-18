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


def test_rule_31_question_scope_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "Which proper discovery questions must be answered, can I identify "
        "people with knowledge and obtain an expert's findings and identity, "
        "and when may seriously prejudicial information be withheld?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-discovery-question-scope",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.06"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.proper-discovery-questions-must-be-answered",
        "proposition.discovery-may-identify-people-with-knowledge",
        "proposition.discovery-reaches-relevant-expert-findings-and-identity",
        "proposition.litigation-only-expert-information-may-be-withheld",
        "proposition.court-may-permit-divided-oral-discovery",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "best of the person's knowledge, information and belief" in text
    assert "names and addresses" in text
    assert "findings, opinions and conclusions" in text
    assert "undertakes not to call the expert" in text
    assert "seriously prejudice" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rules_30_and_31_share_one_responding_insurance_room(
    ontario_registry: Path,
) -> None:
    query = (
        "Must a responding insurance policy be disclosed and produced, may "
        "discovery ask about its contents, available limits and conditions, "
        "and does that make the policy information admissible?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.responding-insurance-disclosure-and-discovery",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.02",
        "provision.rules-31.06-4-and-5",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.responding-insurance-policy-must-be-disclosed",
        "proposition.responding-insurance-coverage-and-limits-are-discoverable",
        "proposition.insurance-disclosure-does-not-establish-admissibility",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "may be liable" in text
    assert "amount of money available under the policy" in text
    assert "conditions affecting its availability" in text
    assert "not admissible in evidence unless it is relevant" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_lawyer_answer_and_follow_up_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What happens if a lawyer answers an oral discovery question without "
        "objection, the examinee later repudiates it, or another answer is "
        "refused, left on advisement, undertaken, or found incorrect?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-answer-follow-up",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.07",
        "provision.rules-31.08",
        "provision.rules-31.09",
    }
    proposition_ids = {
        proposition.proposition_id for proposition in _all_propositions(packet)
    }
    assert "proposition.unobjected-lawyer-answer-is-deemed-the-examinees" in (
        proposition_ids
    )
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "answered by the person being examined" in text
    assert "repudiates, contradicts, or qualifies" in text
    assert "within 60 days after that response" in text
    assert "forthwith provide the information in writing to every other party" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_nonparty_examination_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "When may a non-party with material information be examined for "
        "discovery, what findings are required, who gets a free transcript, "
        "who bears the costs, and can the evidence be read in at trial?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.nonparty-examination-for-discovery-with-leave",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.10"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.nonparty-discovery-examination-requires-leave",
        "proposition.nonparty-discovery-leave-requires-three-findings",
        "proposition.oral-nonparty-examiner-must-provide-free-transcript",
        "proposition.nonparty-examination-costs-require-express-recovery-order",
        "proposition.nonparty-discovery-evidence-cannot-be-read-in-under-rule-31-11",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "reason to believe" in text and "material issue" in text
    assert "unable to obtain the information" in text
    assert "free of charge" in text
    assert "not entitled to recover" in text
    assert "may not be read into evidence at trial" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_31_journeys_branch_and_continue_to_trial_use(
    ontario_registry: Path,
) -> None:
    examinees = "issue.oral-discovery-examinees-and-duration"
    initiation = "issue.discovery-initiation-and-examination-order"
    scope = "issue.oral-discovery-question-scope"
    answers = "issue.discovery-answer-follow-up"
    trial = "issue.discovery-evidence-at-trial"
    nonparty = "issue.nonparty-examination-for-discovery-with-leave"
    insurance = "issue.responding-insurance-disclosure-and-discovery"
    undertaking = "issue.deemed-undertaking-discovery-use"

    with Registry.open(ontario_registry) as registry:
        foundation = explore_issue_journey(registry, examinees, max_depth=2)
        use = explore_issue_journey(registry, scope, max_depth=2)

    assert {examinees, initiation, scope, nonparty} <= {
        room.issue.issue_id for room in foundation.rooms
    }
    assert {
        (examinees, PalaceRelation.PREREQUISITE_FOR, initiation),
        (initiation, PalaceRelation.PREREQUISITE_FOR, scope),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in foundation.edges
    }
    assert {scope, answers, trial, insurance, undertaking} <= {
        room.issue.issue_id for room in use.rooms
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, answers),
        (scope, PalaceRelation.AFFECTS, insurance),
        (answers, PalaceRelation.PREREQUISITE_FOR, trial),
        (trial, PalaceRelation.AFFECTS, undertaking),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in use.edges
    }


def test_every_live_rule_31_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("31")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert len(confirmations) == 12
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations.values()
    )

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

RULE_24_1_SESSION_CASES = (
    (
        (
            "Seven days before Rule 24.1 mediation, what must each statement "
            "contain and must the plaintiff give pleadings to the mediator?"
        ),
        "issue.mandatory-action-mediation-statements-and-preparation",
        {"24.1.10", "75.1.08", "75.2.05"},
        ("at least seven days", "copy of the pleadings"),
    ),
    (
        (
            "At Rule 24.1 mediation, must lawyers and an insurer representative "
            "attend, and how is outside settlement approval reached?"
        ),
        (
            "issue.mandatory-action-mediation-attendance-insurer-and-"
            "settlement-authority"
        ),
        {"24.1.11", "75.1.09", "75.2.06"},
        ("insurer representative must attend", "ready telephone access"),
    ),
    (
        (
            "A party was absent for the first thirty minutes and the mediation "
            "became impractical. Must the mediator cancel and file a certificate?"
        ),
        "issue.mandatory-action-mediation-failure-to-attend",
        {"24.1.12"},
        ("must cancel it and immediately file",),
    ),
    (
        (
            "After a Rule 24.1 non-compliance certificate, can a judge dismiss "
            "the action, strike the defence, order costs, or set a timetable?"
        ),
        "issue.mandatory-action-mediation-noncompliance-referral-and-remedies",
        {"24.1.13"},
        ("dismiss the action", "strike the defence", "order costs"),
    ),
)


def test_rule_24_1_session_retrieves_then_grounds_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_numbers, fragments in RULE_24_1_SESSION_CASES:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=query,
                    max_adjacent_rooms=10,
                ),
            )
            propositions = (
                packet.propositions.governing
                + packet.propositions.supporting
                + packet.propositions.limiting
                + packet.propositions.contrary
                + packet.propositions.exception
                + packet.propositions.context
            )
            statements = " ".join(
                proposition.statement for proposition in propositions
            ).casefold()

            assert packet.issue_matches[0].issue.issue_id == issue_id
            assert {
                provision.provision_id.removeprefix("provision.rules-")
                for provision in packet.provisions
            } == provision_numbers
            assert {item.authority_id for item in packet.authorities} == {
                "authority.rules-of-civil-procedure"
            }
            assert all(fragment in statements for fragment in fragments)
            assert packet.covered_items and packet.coverage_limits
            assert not packet.forms and not packet.deadline_results


def test_rule_24_1_session_journey_reaches_failures_remedies_and_context(
    ontario_registry: Path,
) -> None:
    statements = "issue.mandatory-action-mediation-statements-and-preparation"
    attendance = (
        "issue.mandatory-action-mediation-attendance-insurer-and-settlement-authority"
    )
    absence = "issue.mandatory-action-mediation-failure-to-attend"
    remedies = "issue.mandatory-action-mediation-noncompliance-referral-and-remedies"
    report = "issue.mandatory-action-mediation-report-agreement-and-settlement-notice"
    nonperformance = "issue.mandatory-action-mediation-agreement-nonperformance"
    confidentiality = "issue.mandatory-action-mediation-confidentiality"
    conference = "issue.case-management-conferences"
    default = "issue.default-admissions-step-bar-and-consent"
    settlement = "issue.settlement-and-offers"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, statements, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} == {
        statements,
        attendance,
        absence,
        remedies,
        report,
        nonperformance,
        confidentiality,
        conference,
        default,
        settlement,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (statements, PalaceRelation.PREREQUISITE_FOR, attendance),
        (statements, PalaceRelation.PREREQUISITE_FOR, remedies),
        (attendance, PalaceRelation.AFFECTS, confidentiality),
        (attendance, PalaceRelation.PREREQUISITE_FOR, absence),
        (attendance, PalaceRelation.PREREQUISITE_FOR, report),
        (absence, PalaceRelation.PREREQUISITE_FOR, remedies),
        (report, PalaceRelation.PREREQUISITE_FOR, nonperformance),
        (report, PalaceRelation.AFFECTS, settlement),
        (nonperformance, PalaceRelation.REMEDY_FOR, report),
        (remedies, PalaceRelation.AFFECTS, conference),
        (remedies, PalaceRelation.AFFECTS, default),
    }
    assert {
        "provision.rules-19.02",
        "provision.rules-24.1.10",
        "provision.rules-24.1.11",
        "provision.rules-24.1.12",
        "provision.rules-24.1.13",
        "provision.rules-24.1.14",
        "provision.rules-24.1.15",
        "provision.rules-75.1.08",
        "provision.rules-75.1.09",
        "provision.rules-75.1.11",
        "provision.rules-75.1.12",
        "provision.rules-75.2.05",
        "provision.rules-75.2.06",
        "provision.rules-75.2.08",
        "provision.rules-75.2.09",
        "provision.rules-77.08",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_24_1_session_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"24.1.10", "24.1.11", "24.1.12", "24.1.13"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

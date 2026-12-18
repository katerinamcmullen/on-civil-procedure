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

RULE_24_1_ADMINISTRATION_CASES = (
    (
        (
            "Who designates the Rule 24.1 mediation coordinator, and what does "
            "the local committee do with its mediator list and complaints?"
        ),
        "issue.mandatory-action-mediation-county-administration",
        {"24.1.06", "24.1.07"},
        ("receives and responds to complaints", "add or remove mediators"),
    ),
    (
        (
            "May parties agree on a mediator not on the county list, and must "
            "every Rule 24.1 mediator file a report?"
        ),
        "issue.mandatory-action-mediator-eligibility-and-compliance",
        {"24.1.08"},
        ("non-list person", "including the mediator-report duty"),
    ),
    (
        (
            "Can the 180-day mediation period after the first defence be "
            "extended for discovery or a summary judgment motion?"
        ),
        "issue.mandatory-action-mediation-session-timing-and-adjustment",
        {"24.1.09"},
        ("within 180 days", "rules 20 to 22 motions"),
    ),
    (
        (
            "Before setting the action down, what mediator notice or report is "
            "filed, and when does the coordinator assign someone?"
        ),
        "issue.mandatory-action-mediator-selection-filing-and-assignment",
        {"24.1.09"},
        ("before setting the action down", "immediately assigns"),
    ),
    (
        (
            "After a mediator is assigned, how much notice is required and must "
            "the session occur within ninety days?"
        ),
        "issue.assigned-mandatory-action-mediator-session-notice-and-timing",
        {"24.1.09"},
        ("at least twenty days", "within ninety days"),
    ),
)


def test_rule_24_1_administration_retrieves_then_grounds_fact_patterns(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for (
            query,
            issue_id,
            provision_numbers,
            fragments,
        ) in RULE_24_1_ADMINISTRATION_CASES:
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


def test_rule_24_1_session_journey_traverses_timing_assignment_and_context(
    ontario_registry: Path,
) -> None:
    eligibility = "issue.mandatory-action-mediator-eligibility-and-compliance"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, eligibility, max_depth=3)

    assert {
        "provision.rules-20.01",
        "provision.rules-24.1.08",
        "provision.rules-24.1.09",
    } <= {provision.provision_id for provision in journey.provisions}
    assert {item.authority_id for item in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_24_1_administration_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"24.1.06", "24.1.07", "24.1.08", "24.1.09"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

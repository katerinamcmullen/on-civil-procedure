from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)


def test_rule_56_traversal_reaches_both_security_stages(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        entitlement = explore_issue(
            registry,
            "issue.security-for-costs-entitlement-and-motion",
        )
        compliance = explore_issue(
            registry,
            "issue.security-for-costs-order-and-compliance",
        )

    assert {
        "issue.judgment-orders-and-costs",
        "issue.motions-and-applications",
        "issue.security-for-costs-order-and-compliance",
    } <= {room.issue_id for room in entitlement.adjacent_issues}
    assert {
        "issue.security-for-costs-entitlement-and-motion",
        "issue.appeals-and-review",
        "issue.remedies-and-discretionary-relief",
    } <= {room.issue_id for room in compliance.adjacent_issues}


def test_rule_56_analysis_grounds_all_provisions_and_six_thresholds(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        entitlement = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.security-for-costs-entitlement-and-motion",
                query="Rule 56 security for costs grounds and motion",
                max_adjacent_rooms=10,
            ),
        )
        compliance = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.security-for-costs-order-and-compliance",
                query="Rule 56 security order compliance and default",
                max_adjacent_rooms=10,
            ),
        )

    assert {
        provision.provision_id
        for provision in entitlement.provisions + compliance.provisions
    } == {f"provision.rules-56.{number:02d}" for number in range(1, 10)}

    grounds = next(
        proposition.statement
        for proposition in entitlement.propositions.governing
        if proposition.proposition_id
        == "proposition.security-for-costs-has-six-enumerated-grounds"
    )
    for required in (
        "ordinarily resident outside Ontario",
        "same relief",
        "unpaid costs order",
        "corporation or nominal claimant",
        "frivolous and vexatious",
        "statute entitles the moving party",
    ):
        assert required in grounds

    for packet in (entitlement, compliance):
        assert packet.covered_items
        assert packet.coverage_limits
        assert not packet.forms
        assert not packet.deadline_results

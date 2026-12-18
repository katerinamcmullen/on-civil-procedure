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

WRIT_ADMINISTRATION_ROOMS = (
    "issue.sheriff-writ-execution-report",
    "issue.writ-lifecycle-and-filer-withdrawal",
    "issue.writ-bankruptcy-discharge-withdrawal",
    "issue.writ-payment-and-satisfaction-duties",
    "issue.sheriff-enforcement-directions-motion",
)


def test_satisfaction_links_to_filer_and_bankruptcy_withdrawal_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        satisfaction = explore_issue(registry, WRIT_ADMINISTRATION_ROOMS[3])
        lifecycle = explore_issue(registry, WRIT_ADMINISTRATION_ROOMS[1])

    assert WRIT_ADMINISTRATION_ROOMS[1] in {
        room.issue_id for room in satisfaction.adjacent_issues
    }
    assert WRIT_ADMINISTRATION_ROOMS[2] in {
        room.issue_id for room in lifecycle.adjacent_issues
    }


def test_rules_60_14_to_60_17_analysis_preserves_admin_paths_and_conditions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packets = [
            analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rules 60.14 to 60.17 writ administration",
                    max_adjacent_rooms=10,
                ),
            )
            for issue_id in WRIT_ADMINISTRATION_ROOMS
        ]

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {f"provision.rules-60.{number}" for number in range(14, 18)}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    report_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "report forthwith by mail or email" in report_text
    assert "within a reasonable time" in report_text

    lifecycle_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "fully executed or has expired" in lifecycle_text
    assert "withdrawal date and time" in lifecycle_text
    assert "against one or more named debtors" in lifecycle_text

    bankruptcy_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "certified copy of the discharge order" in bankruptcy_text
    assert "within thirty days after the notice date" in bankruptcy_text
    assert "unless the court orders otherwise" in bankruptcy_text

    duties_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "creditor must forthwith notify the sheriff" in duties_text
    assert "from every sheriff's office" in duties_text
    assert "No later than ten days" in duties_text
    assert "details of the interest calculation" in duties_text

    directions_text = " ".join(
        proposition.statement for proposition in packets[4].propositions.governing
    )
    assert "order, writ of execution, or notice of garnishment" in directions_text
    assert "original judge or officer at any place" in directions_text
    assert "sheriff's county despite Rule 37.03" in directions_text
    assert "appellate court at any place" in directions_text

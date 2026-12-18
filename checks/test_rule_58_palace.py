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

RULE_58_ROOMS = (
    "issue.costs-assessment-initiation",
    "issue.costs-assessment-allowances-and-factors",
    "issue.special-costs-assessments",
    "issue.assessment-certificate-objections-and-appeal",
    "issue.sheriff-costs-and-registrar-fixing",
)


def test_rule_57_to_rule_58_path_traverses_assessment_and_appeal(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        costs = explore_issue(registry, "issue.costs-discretion-and-factors")
        initiation = explore_issue(registry, RULE_58_ROOMS[0])
        allowances = explore_issue(registry, RULE_58_ROOMS[1])
        certificate = explore_issue(registry, RULE_58_ROOMS[3])

    assert RULE_58_ROOMS[0] in {room.issue_id for room in costs.adjacent_issues}
    assert {
        RULE_58_ROOMS[1],
        RULE_58_ROOMS[2],
        RULE_58_ROOMS[3],
        RULE_58_ROOMS[4],
    } <= {room.issue_id for room in initiation.adjacent_issues}
    assert RULE_58_ROOMS[3] in {room.issue_id for room in allowances.adjacent_issues}
    assert "issue.appeals-and-review" in {
        room.issue_id for room in certificate.adjacent_issues
    }


def test_rule_58_analysis_grounds_all_assessment_provisions_and_limits(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_58_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rule 58 assessment of costs",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } >= {f"provision.rules-58.{number:02d}" for number in range(1, 14)}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)
    initiation_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "at least seven days" in initiation_text
    assert "at least twenty-one days" in initiation_text

    objection_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "withhold the certificate" in objection_text
    assert "further evidence" in objection_text
    assert "must do so when requested" in objection_text

    registrar_text = " ".join(
        proposition.statement for proposition in packets[4].propositions.governing
    )
    assert "$2,000 exclusive of HST" in registrar_text
    assert "$750 plus disbursements" in registrar_text

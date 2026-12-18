from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

COERCIVE_ENFORCEMENT_ROOMS = (
    "issue.sequestration-leave-scope-and-variation",
    "issue.possession-writ-leave-and-duration",
    "issue.contempt-motion-evidence-and-attendance",
    "issue.contempt-orders-and-substitute-performance",
    "issue.interlocutory-order-noncompliance",
)


def test_non_monetary_enforcement_traverses_from_order_to_motion_and_remedies(
    ontario_registry: Path,
) -> None:
    start = "issue.non-monetary-order-enforcement"
    motion = COERCIVE_ENFORCEMENT_ROOMS[2]
    remedies = COERCIVE_ENFORCEMENT_ROOMS[3]

    with Registry.open(ontario_registry) as registry:
        journey = registry.issue_neighborhood(
            start,
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=3,
            max_issues=10,
            max_linked_records=100,
            max_edges=200,
        )

    assert {issue.issue_id for issue in journey.issues} == {start, motion, remedies}
    assert {(edge.source_issue_id, edge.target_id) for edge in journey.issue_edges} == {
        (start, motion),
        (motion, remedies),
    }
    linked_ids = {attachment.edge.target_id for attachment in journey.attachments}
    assert {
        "provision.rules-60.05",
        "provision.rules-60.11",
        "proposition.non-monetary-act-or-abstention-order-routes-to-contempt",
        "proposition.contempt-motion-notice-needs-personal-service-unless-otherwise-ordered",
        "proposition.contempt-finding-opens-six-orders-and-sequestration-leave",
        "proposition.non-monetary-act-may-be-done-by-another-at-disobedient-persons-expense",
    } <= linked_ids


def test_rules_60_09_to_60_12_analysis_preserves_relief_and_safeguards(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in COERCIVE_ENFORCEMENT_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rules 60.09 to 60.12 enforcement",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {f"provision.rules-60.{number:02d}" for number in range(9, 13)}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    sequestration_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "other enforcement measures are ineffective" in sequestration_text
    assert "all or part of the person's real and personal property" in (
        sequestration_text
    )
    assert "vary or discharge" in sequestration_text

    possession_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "motion without notice" in possession_text
    assert "every person actually possessing" in possession_text
    assert "one year from the order authorizing" in possession_text
    assert "Residential Tenancies Act, 2006" in possession_text

    motion_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "only by motion to a judge" in motion_text
    assert "served personally" in motion_text
    assert "only for non-contentious facts" in motion_text
    assert "necessary in the interest of justice" in motion_text

    remedy_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "unconditional or conditional imprisonment" in remedy_text
    assert "officer or director" in remedy_text
    assert "warrant of committal" in remedy_text
    assert "instead of or in addition to contempt" in remedy_text
    assert "assessed by an assessment officer under Rule 58" in remedy_text

    noncompliance_text = " ".join(
        proposition.statement for proposition in packets[4].propositions.governing
    )
    assert "stay that party's proceeding" in noncompliance_text
    assert "dismiss it or strike that party's defence" in noncompliance_text
    assert "another just order" in noncompliance_text

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

OUTCOME_AND_MOTION_ROOMS = {
    "issue.appeal-delay-dismissal": {"61.13", "61.13.0.1", "61.13.1"},
    "issue.appeal-abandonment": {"61.14"},
    "issue.cross-appeal-after-main-appeal-ends": {"61.15"},
    "issue.appellate-motions-and-order-review": {"61.16"},
}

ALL_RULE_61_ROOMS = (
    "issue.appellate-rule-scope-and-registrar",
    "issue.divisional-court-leave-motion",
    "issue.court-of-appeal-leave-motion",
    "issue.appeal-commencement-and-jurisdiction-notice",
    "issue.appeal-evidence-and-transcripts",
    "issue.appellate-security-for-costs",
    "issue.cross-appeal-and-notice-amendment",
    "issue.appeal-records-and-appellant-factum",
    "issue.appeal-perfection-and-listing",
    "issue.respondent-factum-compendium-and-cross-appeal-response",
    *OUTCOME_AND_MOTION_ROOMS,
)


def test_rule_61_outcome_packets_preserve_defaults_exceptions_and_review_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in OUTCOME_AND_MOTION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 61 appeal outcome or motion",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == OUTCOME_AND_MOTION_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    ).casefold()
    assert "costs fixed at $750" in statements
    assert "fifth anniversary" in statements
    assert "under a disability" in statements
    assert "not filed within 10 days" in statements
    assert "election to proceed within 15 days" in statements
    assert "single-judge order uses a notice served and filed within seven days" in statements
    assert "uneven panel of at least three judges" in statements


def test_rule_61_delay_and_abandonment_converge_on_surviving_cross_appeal(
    ontario_registry: Path,
) -> None:
    delay = "issue.appeal-delay-dismissal"
    abandonment = "issue.appeal-abandonment"
    surviving_cross_appeal = "issue.cross-appeal-after-main-appeal-ends"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, delay, max_depth=2)

    assert {room.issue.issue_id for room in journey.rooms} == {
        delay,
        abandonment,
        surviving_cross_appeal,
    }
    assert {
        (abandonment, PalaceRelation.ALTERNATIVE_TO, delay),
        (delay, PalaceRelation.PREREQUISITE_FOR, surviving_cross_appeal),
        (abandonment, PalaceRelation.PREREQUISITE_FOR, surviving_cross_appeal),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_61_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in ALL_RULE_61_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
            if provision.provision_id.startswith("provision.rules-61.")
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("61").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
    assert "61.12.1" not in grounded

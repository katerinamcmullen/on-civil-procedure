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

RULE_68_ROOMS = {
    "issue.judicial-review-statutory-leave-motion": {"68.01"},
    "issue.judicial-review-commencement-and-regional-filing": {"68.01"},
    "issue.judicial-review-applicable-procedure-and-hearing-date": {
        "68.02",
        "68.03",
    },
    "issue.judicial-review-applicant-record-and-factum": {"68.04"},
    "issue.judicial-review-respondent-materials-and-transcripts": {"68.04"},
    "issue.judicial-review-perfection-and-listing": {"68.05"},
    "issue.judicial-review-delay-dismissal-for-perfection-default": {"68.06"},
    "issue.judicial-review-automatic-long-delay-dismissal": {"68.07"},
}


def test_rule_68_preserves_the_current_upstream_wording_defect(
    ontario_registry: Path,
) -> None:
    # The current e-Laws consolidation omits "copy" after "typed" in
    # 68.04 (2) (b.1), although O. Reg. 275/26 contains "typed copy". Keep the
    # canonical source exact and keep the malformed phrase out of derived text.
    upstream = "with a further typed if the reasons are handwritten"
    with Registry.open(ontario_registry) as registry:
        provision = registry.provision(
            "provision.rules-68.04.subrule-2.clause-b-1"
        )
        proposition = registry.proposition(
            "proposition.judicial-review-applicant-record-has-six-ordered-content-categories"
        )

    assert upstream in (provision.text or "")
    assert upstream not in proposition.statement


def test_rule_68_packets_ground_the_judicial_review_sequence(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_68_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 68 judicial review",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_68_ROOMS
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
            packet.propositions.governing + packet.propositions.exception
        )
    ).casefold()
    assert "heard in writing without attendance" in statements
    assert "within seven days after leave is granted" in statements
    assert "all later documents are filed" in statements
    assert "thirty days after the underlying proceeding record" in statements
    assert "all applicant hearing material is filed" in statements
    assert "costs fixed at $750" in statements
    assert "later of the fifth anniversary" in statements
    assert "under a disability" in statements


def test_rule_68_leave_route_traverses_into_applicant_materials(
    ontario_registry: Path,
) -> None:
    leave = "issue.judicial-review-statutory-leave-motion"
    commencement = "issue.judicial-review-commencement-and-regional-filing"
    procedure = "issue.judicial-review-applicable-procedure-and-hearing-date"
    applicant = "issue.judicial-review-applicant-record-and-factum"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, leave, max_depth=3)

    assert {
        leave,
        commencement,
        procedure,
        applicant,
        "issue.court-of-appeal-leave-motion",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (leave, PalaceRelation.PREREQUISITE_FOR, commencement),
        (leave, PalaceRelation.AFFECTS, "issue.court-of-appeal-leave-motion"),
        (commencement, PalaceRelation.PREREQUISITE_FOR, procedure),
        (procedure, PalaceRelation.PREREQUISITE_FOR, applicant),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_rule_68_materials_traverse_through_perfection_and_both_delay_routes(
    ontario_registry: Path,
) -> None:
    applicant = "issue.judicial-review-applicant-record-and-factum"
    respondent = "issue.judicial-review-respondent-materials-and-transcripts"
    perfection = "issue.judicial-review-perfection-and-listing"
    default = "issue.judicial-review-delay-dismissal-for-perfection-default"
    automatic = "issue.judicial-review-automatic-long-delay-dismissal"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, applicant, max_depth=3)
        delay_journey = explore_issue_journey(registry, default, max_depth=1)

    assert {applicant, respondent, perfection, default} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {default, automatic} <= {room.issue.issue_id for room in delay_journey.rooms}
    assert {
        (applicant, PalaceRelation.PREREQUISITE_FOR, respondent),
        (applicant, PalaceRelation.PREREQUISITE_FOR, perfection),
        (respondent, PalaceRelation.AFFECTS, perfection),
        (perfection, PalaceRelation.AFFECTS, default),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (automatic, PalaceRelation.ALTERNATIVE_TO, default) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in delay_journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_68_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_68_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("68").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live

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
from ontario_civil_procedure.model import PalaceRelation, Proposition
from ontario_civil_procedure.packets import PropositionGroups

RULE_23_COMPLETION_CASES = (
    (
        (
            "I discontinued my first case and started another about the same "
            "dispute before paying costs; can it be stayed?"
        ),
        "issue.discontinuance-subsequent-action-and-unpaid-costs-stay",
        {"23.04", "24.05"},
        ("same subject matter", "stay the later action until"),
    ),
    (
        (
            "The action was discontinued and our crossclaim was deemed "
            "dismissed; when can we ask for its costs?"
        ),
        "issue.costs-motion-after-discontinuance-or-deemed-dismissal",
        {"23.05", "24.05.1"},
        ("within thirty days after the deemed dismissal",),
    ),
    (
        (
            "Can a defendant withdraw the entire defence after making a third "
            "party claim and what happens next?"
        ),
        "issue.defence-withdrawal-route-leave-and-default-effect",
        {"23.06"},
        (
            "crossclaimed or made a third party claim",
            "deemed to be noted in default",
        ),
    ),
    (
        (
            "Under Rule 51.05, a defendant seeks to withdraw an admission in "
            "its statement of defence without consent; is court leave required?"
        ),
        "issue.admission-withdrawal-by-consent-or-court-leave",
        {"23.06", "51.05"},
        ("only on consent or with court leave",),
    ),
    (
        (
            "Do the discontinuance rules also apply to a counterclaim or third "
            "party claim?"
        ),
        "issue.rule-23-application-to-related-claims",
        {"23.07"},
        ("with necessary modifications",),
    ),
)


def _propositions(groups: PropositionGroups) -> tuple[Proposition, ...]:
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


def _statements(packet: GroundedPacket) -> str:
    return " ".join(
        proposition.statement for proposition in _propositions(packet.propositions)
    ).casefold()


def test_rule_23_completion_retrieves_then_grounds_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_numbers, fragments in RULE_23_COMPLETION_CASES:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=query,
                    max_adjacent_rooms=10,
                ),
            )
            assert packet.issue_matches[0].issue.issue_id == issue_id
            assert {
                provision.provision_id.removeprefix("provision.rules-")
                for provision in packet.provisions
            } == provision_numbers
            assert {item.authority_id for item in packet.authorities} == {
                "authority.rules-of-civil-procedure"
            }
            assert all(fragment in _statements(packet) for fragment in fragments)
            assert packet.covered_items and packet.coverage_limits
            assert not packet.forms and not packet.deadline_results


def test_rule_23_journey_traverses_forks_consequences_and_context(
    ontario_registry: Path,
) -> None:
    root = "issue.plaintiff-discontinuance-routes-and-disability-leave"
    counterclaim = "issue.counterclaim-election-after-action-discontinuance"
    crossclaim = "issue.crossclaim-and-third-party-effect-after-action-discontinuance"
    later_action = "issue.discontinuance-subsequent-action-and-unpaid-costs-stay"
    costs_motion = "issue.costs-motion-after-discontinuance-or-deemed-dismissal"
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=2)

    assert {
        root,
        counterclaim,
        crossclaim,
        later_action,
        costs_motion,
        "issue.judge-leave-for-default-or-discontinuance-under-disability",
        "issue.stay-effect-and-enforcement",
        "issue.costs-discretion-and-factors",
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        (root, PalaceRelation.PREREQUISITE_FOR, counterclaim),
        (root, PalaceRelation.AFFECTS, crossclaim),
        (root, PalaceRelation.PREREQUISITE_FOR, later_action),
        (root, PalaceRelation.PREREQUISITE_FOR, costs_motion),
        (
            later_action,
            PalaceRelation.AFFECTS,
            "issue.stay-effect-and-enforcement",
        ),
        (
            costs_motion,
            PalaceRelation.AFFECTS,
            "issue.costs-discretion-and-factors",
        ),
    } <= edges
    required_rooms = {
        room.issue.issue_id: room
        for room in journey.rooms
        if room.issue.issue_id in {root, counterclaim, crossclaim, costs_motion}
    }
    assert all(
        room.provision_ids and _propositions(room.propositions)
        for room in required_rooms.values()
    )
    assert {item.authority_id for item in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }
    assert {f"provision.rules-23.{number:02d}" for number in range(1, 6)} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_defence_withdrawal_retrieves_admission_and_default_context(
    ontario_registry: Path,
) -> None:
    withdrawal = "issue.defence-withdrawal-route-leave-and-default-effect"
    admission = "issue.admission-withdrawal-by-consent-or-court-leave"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, withdrawal, max_depth=1)

    assert {
        withdrawal,
        admission,
        "issue.default-admissions-step-bar-and-consent",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {"provision.rules-23.06", "provision.rules-51.05"} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_every_live_rule_23_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("23")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 7
    assert all(result.issue_ids for result in confirmations.values())
    assert all(_propositions(result.propositions) for result in confirmations.values())

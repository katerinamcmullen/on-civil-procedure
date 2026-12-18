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

RULE_14_COMMENCEMENT_ROOMS = {
    "issue.originating-process-commencement-exceptions-and-later-facts": {"14.01"},
    "issue.leave-required-before-commencement": {"14.01.1"},
    "issue.action-default-and-ordinary-or-simplified-procedure": {
        "14.02",
        "14.03.1",
    },
    "issue.statement-of-claim-and-notice-of-action-route": {"4.02", "14.03"},
    "issue.originating-process-information-for-court-use": {
        "4.02",
        "14.03",
        "14.05",
    },
    "issue.application-originating-process-and-statutory-route": {
        "4.02",
        "14.05",
        "38.04",
    },
    "issue.rule-authorized-application-relief-categories": {"14.05"},
}


def test_rule_14_commencement_packets_preserve_action_and_application_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_14_COMMENCEMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="commencing an Ontario civil proceeding under Rule 14",
                    max_adjacent_rooms=7,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_14_COMMENCEMENT_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert {
        form.form_number
        for form in packets[
            "issue.statement-of-claim-and-notice-of-action-route"
        ].forms
    } == {"4A", "4C", "14A", "14C", "14D"}
    assert {
        form.form_number
        for form in packets["issue.originating-process-information-for-court-use"].forms
    } == {"4A", "4B", "4C", "14F"}
    assert {
        form.form_number
        for form in packets[
            "issue.application-originating-process-and-statutory-route"
        ].forms
    } == {"4B", "4C", "14E"}

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "commenced by issuance of an originating process" in statements
    assert "counterclaim solely against existing main-action parties" in statements
    assert "fact arising after commencement" in statements
    assert "must be obtained by motion" in statements
    assert "within small-claims jurisdiction" in statements
    assert "every proceeding in the court is by action" in statements
    assert "ordinary procedure applies to every other proceeding" in statements
    assert "insufficient time to prepare a statement of claim" in statements
    assert "within thirty days" in statements
    assert "may not be served separately" in statements
    assert "civil claims online portal" in statements
    assert "prescribed notice of application" in statements
    assert "opinion, advice, or direction" in statements
    assert "disputed material facts requiring trial" in statements


def test_rule_14_commencement_journey_connects_leave_actions_and_applications(
    ontario_registry: Path,
) -> None:
    leave = "issue.leave-required-before-commencement"
    root = "issue.originating-process-commencement-exceptions-and-later-facts"
    action = "issue.action-default-and-ordinary-or-simplified-procedure"
    claim = "issue.statement-of-claim-and-notice-of-action-route"
    application = "issue.application-originating-process-and-statutory-route"
    categories = "issue.rule-authorized-application-relief-categories"
    information = "issue.originating-process-information-for-court-use"

    with Registry.open(ontario_registry) as registry:
        leave_journey = explore_issue_journey(registry, leave, max_depth=1)
        root_journey = explore_issue_journey(registry, root, max_depth=3)
        application_journey = explore_issue_journey(
            registry,
            application,
            max_depth=1,
        )

    assert {leave, root} <= {room.issue.issue_id for room in leave_journey.rooms}
    assert {root, action, claim, application, information} <= {
        room.issue.issue_id for room in root_journey.rooms
    }
    assert {application, categories} <= {
        room.issue.issue_id for room in application_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in root_journey.edges
    }
    assert (root, PalaceRelation.PREREQUISITE_FOR, action) in edges
    assert (root, PalaceRelation.AFFECTS, application) in edges
    assert (action, PalaceRelation.PREREQUISITE_FOR, claim) in edges
    assert (
        application,
        PalaceRelation.PREREQUISITE_FOR,
        categories,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in application_journey.edges
    }


def test_rule_14_commencement_slice_is_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"14.01", "14.01.1", "14.02", "14.03", "14.03.1", "14.05"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())

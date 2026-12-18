from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

RULE_59_ROOMS = (
    "issue.order-effect-and-endorsement",
    "issue.draft-order-preparation-and-content",
    "issue.order-issuance-and-delivery",
    "issue.order-settlement-and-signing",
    "issue.order-entry-and-appellate-records",
    "issue.order-amendment-variation-and-satisfaction",
    "issue.limited-scope-order-responsibility",
)

RULES_AUTHORITY = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY = "authority.scj-consolidated-civil-provincial-practice-direction"
DIVISIONAL_AUTHORITY = "authority.scj-divisional-court-consolidated-practice-direction"
ORDER_DIRECTION_PROVISIONS = {
    "provision.scj-civil-pd-39",
    "provision.scj-civil-pd-118",
    "provision.scj-civil-pd-119",
    "provision.scj-civil-pd-120",
}
DIVISIONAL_ORDER_PROVISIONS = {
    "provision.scj-divisional-pd-149",
    "provision.scj-divisional-pd-150",
    "provision.scj-divisional-pd-151",
}

RULES_ORDER_PROVISIONS = {
    "provision.rules-59.01",
    "provision.rules-59.04",
    "provision.rules-59.05",
    "provision.rules-61.04",
    "provision.rules-61.10",
}


def test_rule_59_three_hop_lifecycle_recovers_grounding_from_each_stage(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        lifecycle = registry.issue_neighborhood(
            RULE_59_ROOMS[0],
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=3,
            max_issues=10,
            max_linked_records=100,
            max_edges=100,
        )

    assert {issue.issue_id for issue in lifecycle.issues} == {
        RULE_59_ROOMS[0],
        RULE_59_ROOMS[1],
        RULE_59_ROOMS[2],
        RULE_59_ROOMS[3],
        RULE_59_ROOMS[4],
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_id)
        for edge in lifecycle.issue_edges
    } == {
        (RULE_59_ROOMS[0], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[1]),
        (RULE_59_ROOMS[1], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[2]),
        (RULE_59_ROOMS[1], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[3]),
        (RULE_59_ROOMS[2], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[4]),
        (RULE_59_ROOMS[3], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[2]),
    }

    linked_ids = {attachment.edge.target_id for attachment in lifecycle.attachments}
    assert {f"provision.rules-59.{number:02d}" for number in range(1, 6)} <= (
        linked_ids
    )
    assert {
        "proposition.order-effective-when-made-unless-order-provides-otherwise",
        "proposition.approved-draft-issuance-request-needs-draft-and-approval-evidence",
        "proposition.order-issuance-requires-signing-dating-and-sealing",
        "proposition.registrar-settlement-objection-may-be-taken-to-order-maker",
        "proposition.order-entry-uses-electronic-copy-and-case-tracking-details",
    } <= linked_ids


def test_rule_59_rooms_ground_every_order_provision_and_material_branch(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packets = {
            issue_id: explore_issue(registry, issue_id) for issue_id in RULE_59_ROOMS
        }

    assert {
        provision.provision_id
        for packet in packets.values()
        for provision in packet.provisions
    } == {
        *(f"provision.rules-59.{number:02d}" for number in range(1, 9)),
        "provision.rules-61.04",
        "provision.rules-61.10",
        "provision.scj-civil-pd-scope",
        *ORDER_DIRECTION_PROVISIONS,
        *DIVISIONAL_ORDER_PROVISIONS,
    }
    for issue_id, packet in packets.items():
        expected_authorities = {RULES_AUTHORITY}
        if issue_id in {RULE_59_ROOMS[0], RULE_59_ROOMS[2], RULE_59_ROOMS[4]}:
            expected_authorities.update({PROVINCIAL_AUTHORITY, DIVISIONAL_AUTHORITY})
        assert {
            authority.authority_id for authority in packet.authorities
        } == expected_authorities
    assert all(
        packet.issue.completeness_items and packet.issue.limits
        for packet in packets.values()
    )

    endorsement_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[0]].propositions.governing
    )
    assert "takes effect on the date it is made" in endorsement_text
    assert "orders and endorsements bundle instead of by email" in endorsement_text
    assert "participating and non-participating parties and lawyers" in (
        endorsement_text
    )

    draft_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[1]].propositions.governing
    )
    assert "postjudgment interest" in draft_text
    assert "Children's Lawyer" in draft_text
    assert "not to that party's lawyer" in draft_text

    settlement_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[3]].propositions.governing
    )
    assert "at least seven days" in settlement_text
    assert "urgent case" in settlement_text
    assert "another associate judge or a judge" in settlement_text

    relief_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[5]].propositions.governing
    )
    assert "fraud or facts arising or discovered after" in relief_text
    assert "suspend it, carry it into operation" in relief_text
    assert "signs before a witness" in relief_text

    limited_scope_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[6]].propositions.governing
    )
    assert "acts in the party's place for all purposes of Rule 59" in (
        limited_scope_text
    )
    assert "retainer agreement provides otherwise" in limited_scope_text
    assert "other parties and the registrar" in limited_scope_text

    issuance_text = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[2]].propositions.governing
    )
    assert "electronically issued by the registrar and emailed" in issuance_text
    assert "not recommended unless there is urgency" in issuance_text

    entry_limits = " ".join(
        proposition.statement
        for proposition in packets[RULE_59_ROOMS[4]].propositions.limiting
    )
    assert "issued and entered order for an appeal" in entry_limits
    assert "does not move Rule 61.04" in entry_limits


def test_order_lifecycle_rag_workflow_traverses_and_retrieves_three_sources(
    ontario_registry: Path,
) -> None:
    appeal_records = "issue.appeal-records-and-appellant-factum"
    appeal_perfection = "issue.appeal-perfection-and-listing"
    appeal_response = "issue.respondent-factum-compendium-and-cross-appeal-response"

    with Registry.open(ontario_registry) as registry:
        lifecycle = explore_issue_journey(
            registry,
            RULE_59_ROOMS[0],
            max_depth=3,
        )
        perfection = explore_issue_journey(
            registry,
            appeal_records,
            max_depth=2,
        )
        authorities = {
            authority_id: get_authority(
                registry,
                authority_id,
                provision_ids=provision_ids,
            )
            for authority_id, provision_ids in {
                RULES_AUTHORITY: RULES_ORDER_PROVISIONS,
                PROVINCIAL_AUTHORITY: ORDER_DIRECTION_PROVISIONS,
                DIVISIONAL_AUTHORITY: DIVISIONAL_ORDER_PROVISIONS,
            }.items()
        }

    assert {
        *RULE_59_ROOMS[:5],
        "issue.appeal-commencement-and-jurisdiction-notice",
        appeal_records,
    } <= {room.issue.issue_id for room in lifecycle.rooms}
    assert {
        (RULE_59_ROOMS[0], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[1]),
        (RULE_59_ROOMS[1], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[2]),
        (RULE_59_ROOMS[2], PalaceRelation.PREREQUISITE_FOR, RULE_59_ROOMS[4]),
        (RULE_59_ROOMS[4], PalaceRelation.AFFECTS, appeal_records),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in lifecycle.edges
    }
    assert {
        *(f"provision.rules-59.{number:02d}" for number in range(1, 6)),
        "provision.rules-61.04",
        "provision.rules-61.10",
        *ORDER_DIRECTION_PROVISIONS,
        *DIVISIONAL_ORDER_PROVISIONS,
    } <= {provision.provision_id for provision in lifecycle.provisions}
    assert {
        RULES_AUTHORITY,
        PROVINCIAL_AUTHORITY,
        DIVISIONAL_AUTHORITY,
    } <= {item.authority_id for item in lifecycle.authorities}

    assert {
        appeal_records,
        appeal_perfection,
        appeal_response,
        "issue.appeal-commencement-and-jurisdiction-notice",
        "issue.appeal-delay-dismissal",
    } <= {room.issue.issue_id for room in perfection.rooms}
    assert {
        (appeal_records, PalaceRelation.PREREQUISITE_FOR, appeal_perfection),
        (appeal_perfection, PalaceRelation.PREREQUISITE_FOR, appeal_response),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in perfection.edges
    }

    assert {
        authority_id: {item.provision_id for item in result.provisions}
        for authority_id, result in authorities.items()
    } == {
        RULES_AUTHORITY: RULES_ORDER_PROVISIONS,
        PROVINCIAL_AUTHORITY: ORDER_DIRECTION_PROVISIONS,
        DIVISIONAL_AUTHORITY: DIVISIONAL_ORDER_PROVISIONS,
    }
    assert all(result.truncated for result in authorities.values())

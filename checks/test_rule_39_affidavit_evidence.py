from __future__ import annotations

from pathlib import Path

import pytest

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
from ontario_civil_procedure.model import PalaceRelation


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(
            issue_id=issue_id,
            query=query,
            max_adjacent_rooms=10,
        ),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


@pytest.mark.parametrize(
    ("query", "issue_id", "proposition_ids", "fragments"),
    (
        (
            "For Rule 39.01 affidavit evidence, how do information and belief "
            "differ on motions and applications, and what must an expert include?",
            "issue.motion-application-affidavit-evidence-and-content",
            {
                "proposition.motion-application-evidence-may-be-given-by-affidavit",
                "proposition.motion-affidavit-information-and-belief-requires-"
                "source-and-belief",
                "proposition.application-affidavit-belief-evidence-is-limited-"
                "to-noncontentious-facts",
                "proposition.motion-application-expert-opinion-needs-rule-53-03-"
                "information",
            },
            ("source of the information", "not contentious", "53.03 (2.1)"),
        ),
        (
            "When are founding, opposing, and reply affidavits served and filed "
            "with proof for a noticed motion or application?",
            "issue.motion-application-affidavit-service-and-filing",
            {
                "proposition.founding-affidavits-are-served-with-notice-and-"
                "filed-seven-days-before",
                "proposition.opposition-and-reply-affidavits-are-served-and-"
                "filed-four-days-before",
            },
            ("served with the notice", "seven days", "four days"),
        ),
        (
            "What full and fair disclosure is required without notice, and can "
            "material nondisclosure itself support setting aside the order?",
            "issue.without-notice-full-disclosure-and-order-relief",
            {
                "proposition.without-notice-request-requires-full-and-fair-"
                "material-fact-disclosure",
                "proposition.without-notice-nondisclosure-alone-supports-"
                "setting-aside-order",
            },
            ("all material facts", "itself sufficient", "setting aside"),
        ),
    ),
)
def test_rule_39_affidavit_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    expected_provisions = {"provision.rules-39.01"}
    if issue_id == "issue.motion-application-affidavit-evidence-and-content":
        expected_provisions.update(
            {"provision.rules-4.02", "provision.rules-4.06"}
        )
    assert {item.provision_id for item in packet.provisions} == expected_provisions
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    expected_forms = (
        {"4A", "4B", "4C", "4D"}
        if issue_id == "issue.motion-application-affidavit-evidence-and-content"
        else set()
    )
    assert {form.form_number for form in packet.forms} == expected_forms
    assert not packet.deadline_results


def test_rule_39_affidavit_journey_reaches_material_and_relief_context(
    ontario_registry: Path,
) -> None:
    evidence = "issue.motion-application-affidavit-evidence-and-content"
    service = "issue.motion-application-affidavit-service-and-filing"
    disclosure = "issue.without-notice-full-disclosure-and-order-relief"
    motion_material = "issue.motion-material-service-filing-and-deadlines"
    application_material = "issue.application-material-service-filing-and-dispensation"
    time = "issue.computation-and-extension-of-time"
    expert = "issue.expert-reports-and-testimony"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, evidence, max_depth=1)

    assert {
        evidence,
        service,
        disclosure,
        motion_material,
        application_material,
        time,
        expert,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (evidence, PalaceRelation.PREREQUISITE_FOR, service),
        (evidence, PalaceRelation.AFFECTS, disclosure),
        (evidence, PalaceRelation.AFFECTS, expert),
        (service, PalaceRelation.AFFECTS, motion_material),
        (service, PalaceRelation.AFFECTS, application_material),
        (service, PalaceRelation.AFFECTS, time),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-37.10",
        "provision.rules-38.09",
        "provision.rules-39.01",
        "provision.rules-53.03",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_39_01_has_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = confirm_rule(registry, "39.01")

    assert {
        "issue.motion-application-affidavit-evidence-and-content",
        "issue.motion-application-affidavit-service-and-filing",
        "issue.without-notice-full-disclosure-and-order-relief",
    } <= set(result.issue_ids)
    assert result.propositions.governing
    assert result.propositions.limiting

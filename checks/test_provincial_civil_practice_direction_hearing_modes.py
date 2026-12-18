from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
FRAMEWORK = "issue.provincial-civil-hearing-mode-framework"
CONFERENCES = "issue.provincial-conference-and-scheduling-hearing-modes"
MOTIONS = "issue.provincial-motion-and-application-hearing-modes"
TRIALS = "issue.provincial-trial-and-assessment-hearing-modes"
COMMON_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-50",
    "provision.scj-civil-pd-51-to-54",
    "provision.scj-civil-pd-55",
    "provision.scj-civil-pd-56-framework",
}
SCOPE_PROPOSITION = (
    "proposition.provincial-civil-practice-direction-scope-excludes-"
    "divisional-and-small-claims"
)
DISCRETION_PROPOSITION = (
    "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion"
)
TERMS_PROPOSITION = "proposition.provincial-hearing-mode-terms-and-regional-overlay"


@pytest.mark.parametrize(
    ("issue_id", "specific_provisions", "specific_propositions"),
    (
        (
            CONFERENCES,
            {"provision.scj-civil-pd-56-1-to-4"},
            {
                "proposition.provincial-conferences-and-scheduling-"
                "appearances-default-to-virtual"
            },
        ),
        (
            MOTIONS,
            {
                "provision.scj-civil-pd-56-5",
                "provision.scj-civil-pd-56-6",
                "provision.scj-civil-pd-56-7",
                "provision.scj-civil-pd-56-11",
            },
            {
                "proposition.provincial-consent-without-notice-and-unopposed-"
                "motions-default-to-writing",
                "proposition.provincial-contested-short-motions-default-to-"
                "virtual-with-in-person-route",
                "proposition.provincial-short-motion-in-person-direction-"
                "uses-listed-factors",
                "proposition.provincial-contested-long-motions-and-"
                "applications-default-to-in-person",
                "proposition.provincial-costs-motions-default-to-writing",
            },
        ),
        (
            TRIALS,
            {
                "provision.scj-civil-pd-56-8-to-9",
                "provision.scj-civil-pd-56-10",
            },
            {
                "proposition.provincial-judge-alone-and-jury-trials-default-"
                "to-in-person",
                "proposition.virtual-judge-alone-trial-needs-consent-and-"
                "court-approval",
                "proposition.hybrid-or-virtual-witness-options-remain-for-"
                "provincial-trials",
                "proposition.provincial-assessment-hearings-default-to-virtual",
            },
        ),
    ),
)
def test_hearing_mode_packets_are_exactly_grounded_and_qualified(
    ontario_registry: Path,
    issue_id: str,
    specific_provisions: set[str],
    specific_propositions: set[str],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query="provincial civil hearing mode",
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        *COMMON_PROVISIONS,
        *specific_provisions,
    }
    propositions = {
        item.proposition_id
        for group in (
            packet.propositions.governing,
            packet.propositions.limiting,
            packet.propositions.exception,
            packet.propositions.context,
        )
        for item in group
    }
    assert {SCOPE_PROPOSITION, DISCRETION_PROPOSITION, TERMS_PROPOSITION} <= (
        propositions
    )
    assert specific_propositions <= propositions
    assert {item.proposition_id for item in packet.propositions.limiting} == {
        DISCRETION_PROPOSITION
    }
    assert not packet.forms and not packet.deadline_results


def test_part_e_authority_supports_caller_selected_retrieval(
    ontario_registry: Path,
) -> None:
    selected = {
        "provision.scj-civil-pd-50",
        "provision.scj-civil-pd-55",
        "provision.scj-civil-pd-56-6",
        "provision.scj-civil-pd-56-8-to-9",
    }

    with Registry.open(ontario_registry) as registry:
        result = get_authority(registry, AUTHORITY_ID, provision_ids=selected)

    assert {item.provision_id for item in result.provisions} == selected
    assert result.truncated


def test_part_e_authority_returns_the_reviewed_source_text(
    ontario_registry: Path,
) -> None:
    selected = {
        "provision.scj-civil-pd-50",
        "provision.scj-civil-pd-51-to-54",
        "provision.scj-civil-pd-55",
        "provision.scj-civil-pd-56-framework",
        "provision.scj-civil-pd-56-6",
        "provision.scj-civil-pd-56-8-to-9",
    }

    with Registry.open(ontario_registry) as registry:
        result = get_authority(registry, AUTHORITY_ID, provision_ids=selected)

    provisions = {item.provision_id: item for item in result.provisions}
    assert set(provisions) == selected
    assert all(item.text for item in provisions.values())
    part_e_text = "\n".join(item.text or "" for item in provisions.values())
    assert "self-represented persons" in part_e_text
    assert "summary judgement" in part_e_text
    assert "All civil jury trials shall be held in-person" in part_e_text


def test_hearing_mode_framework_traverses_each_event_branch_and_rules_context(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, FRAMEWORK, max_depth=2)

    rooms = {room.issue.issue_id for room in journey.rooms}
    assert {
        FRAMEWORK,
        CONFERENCES,
        MOTIONS,
        TRIALS,
        "issue.method-of-attendance-and-objections",
        "issue.rule-50-case-conference-route-agenda-and-powers",
        "issue.action-pretrial-conference-scheduling",
        "issue.motion-county-and-hearing-date",
        "issue.application-place-date-and-counterapplication",
        "issue.costs-discretion-and-factors",
        "issue.trial-attendance-and-adjournment",
        "issue.trial-witness-attendance",
        "issue.costs-assessment-initiation",
    } <= rooms
    assert {
        (FRAMEWORK, PalaceRelation.PREREQUISITE_FOR, CONFERENCES),
        (FRAMEWORK, PalaceRelation.PREREQUISITE_FOR, MOTIONS),
        (FRAMEWORK, PalaceRelation.PREREQUISITE_FOR, TRIALS),
        (
            MOTIONS,
            PalaceRelation.AFFECTS,
            "issue.method-of-attendance-and-objections",
        ),
        (
            TRIALS,
            PalaceRelation.AFFECTS,
            "issue.trial-witness-attendance",
        ),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        *COMMON_PROVISIONS,
        "provision.scj-civil-pd-56-1-to-4",
        "provision.scj-civil-pd-56-5",
        "provision.scj-civil-pd-56-6",
        "provision.scj-civil-pd-56-7",
        "provision.scj-civil-pd-56-8-to-9",
        "provision.scj-civil-pd-56-10",
        "provision.scj-civil-pd-56-11",
        "provision.rules-1.08",
        "provision.rules-50.02",
        "provision.rules-50.13",
        "provision.rules-52.01",
        "provision.rules-58.01",
    } <= {item.provision_id for item in journey.provisions}
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }

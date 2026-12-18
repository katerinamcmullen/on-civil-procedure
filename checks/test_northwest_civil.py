from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-northwest-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
CALENDAR_ID = "issue.northwest-regional-calendar-and-mode-baseline"
FILING_ID = "issue.northwest-civil-electronic-filing"
CASE_CENTER_ID = "issue.northwest-case-center-document-navigation"
SHORT_ID = "issue.northwest-short-motion-upload-and-auto-adjournment"
LONG_ID = "issue.northwest-long-motion-direct-scheduling"
CONFIRMATION_ID = "issue.northwest-motion-confirmation-and-date-security"
READINESS_ID = "issue.northwest-pretrial-readiness-and-running-list-window"
EARLY_ID = "issue.northwest-early-resolution-conference-route"
MATERIALS_ID = "issue.northwest-pretrial-and-early-resolution-materials"
TRIAL_DATE_ID = "issue.northwest-trial-date-placement-and-management"
RUNNING_LIST_ID = "issue.northwest-running-list-readiness-and-confirmation"
PROVISION_IDS = {
    "provision.scj-northwest-pd-scope",
    "provision.scj-northwest-pd-1-to-2-regional-calendar",
    "provision.scj-northwest-pd-7-to-8-civil-filing",
    "provision.scj-northwest-pd-9-to-11-civil-case-center",
    "provision.scj-northwest-pd-12-to-15-short-motion-upload",
    "provision.scj-northwest-pd-16-long-motion-scheduling",
    "provision.scj-northwest-pd-17-to-22-civil-confirmation",
    "provision.scj-northwest-pd-23-to-24-pretrial-readiness-window",
    "provision.scj-northwest-pd-25-to-26-early-resolution",
    "provision.scj-northwest-pd-27-to-29-pretrial-materials",
    "provision.scj-northwest-pd-30-trial-date-at-pretrial",
    "provision.scj-northwest-pd-31-to-33-running-list-readiness",
}
ANSWER_READY_DETAILS = {
    CALENDAR_ID: (
        "thunder bay, kenora, and fort frances",
        "earliest available date across the region",
    ),
    CASE_CENTER_ID: (
        "service affidavits need not be uploaded unless",
        "draft order or consent order",
        "prevent the hearing",
        "terms or sanctions",
    ),
    FILING_ID: ("strict compliance", "neither accepted nor uploaded"),
    CONFIRMATION_ID: (
        "genuinely confer",
        "do not upload or forward",
        "special-date upload",
    ),
    READINESS_ID: (
        "30 days before the pre-trial",
        "30 to 120 days",
        "immediately payable costs",
    ),
    RUNNING_LIST_ID: (
        "where possible",
        "wednesday before the list begins",
        "thunder bay trial coordinator",
        "kenora.scj@ontario.ca",
        "fortfrances.scj@ontario.ca",
    ),
    SHORT_ID: ("late filing alone", "do not guarantee", "within three days"),
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _edges(journey):
    return {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_northwest_civil_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert authority.authority.currency_date.isoformat() == "2025-09-29"
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_northwest_direct_packets_preserve_operational_details(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for issue_id, expected_phrases in ANSWER_READY_DETAILS.items():
            groups = explore_issue(registry, issue_id).propositions
            statement = " ".join(
                proposition.statement
                for propositions in (
                    groups.governing,
                    groups.supporting,
                    groups.limiting,
                    groups.contrary,
                    groups.exception,
                    groups.context,
                )
                for proposition in propositions
            ).casefold()
            assert all(phrase in statement for phrase in expected_phrases)


def test_northwest_calendar_reuses_provincial_and_rules_mode_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CALENDAR_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        CALENDAR_ID,
        "issue.provincial-civil-hearing-mode-framework",
        "issue.method-of-attendance-and-objections",
    } <= set(rooms)
    assert (
        "provision.rules-1.08"
        in rooms["issue.method-of-attendance-and-objections"].provision_ids
    )


def test_northwest_filing_traverses_case_center_navigation_and_portals(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, FILING_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        FILING_ID,
        CASE_CENTER_ID,
        SHORT_ID,
        "issue.civil-claims-online-portal",
        "issue.civil-submissions-online-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.provincial-authority-book-source-and-content",
        "issue.draft-order-preparation-and-content",
    } <= set(rooms)
    assert (
        FILING_ID,
        PalaceRelation.PREREQUISITE_FOR,
        CASE_CENTER_ID,
    ) in _edges(journey)
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_northwest_short_motion_traverses_upload_confirmation_and_long_branch(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SHORT_ID, max_depth=2)

    rooms = _rooms(journey)
    assert {
        SHORT_ID,
        LONG_ID,
        CONFIRMATION_ID,
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.noticed-motion-confirmation-and-consequences",
        "issue.application-confirmation-and-no-hearing-consequence",
    } <= set(rooms)
    assert {
        (SHORT_ID, PalaceRelation.ALTERNATIVE_TO, LONG_ID),
        (SHORT_ID, PalaceRelation.PREREQUISITE_FOR, CONFIRMATION_ID),
        (LONG_ID, PalaceRelation.PREREQUISITE_FOR, CONFIRMATION_ID),
    } <= _edges(journey)


def test_northwest_pretrial_journey_reaches_materials_and_trial_list(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, READINESS_ID, max_depth=4)

    rooms = _rooms(journey)
    assert {
        READINESS_ID,
        MATERIALS_ID,
        TRIAL_DATE_ID,
        RUNNING_LIST_ID,
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.expert-reports-and-testimony",
        "issue.pretrial-documents-and-costs",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
        "issue.trial-list-placement-readiness-and-progression",
    } <= set(rooms)
    assert {
        (READINESS_ID, PalaceRelation.PREREQUISITE_FOR, MATERIALS_ID),
        (MATERIALS_ID, PalaceRelation.PREREQUISITE_FOR, TRIAL_DATE_ID),
        (TRIAL_DATE_ID, PalaceRelation.PREREQUISITE_FOR, RUNNING_LIST_ID),
    } <= _edges(journey)
    assert (
        "provision.rules-53.03"
        in rooms["issue.expert-reports-and-testimony"].provision_ids
    )


def test_northwest_early_resolution_reuses_rule_50_pretrial_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, EARLY_ID, max_depth=1)

    rooms = _rooms(journey)
    assert {
        EARLY_ID,
        MATERIALS_ID,
        "issue.rule-50-purpose-and-application-pretrial-direction",
        "issue.pretrial-documents-and-costs",
    } <= set(rooms)
    statement = " ".join(
        proposition.statement
        for propositions in (
            rooms[EARLY_ID].propositions.governing,
            rooms[EARLY_ID].propositions.supporting,
            rooms[EARLY_ID].propositions.limiting,
            rooms[EARLY_ID].propositions.contrary,
            rooms[EARLY_ID].propositions.exception,
            rooms[EARLY_ID].propositions.context,
        )
        for proposition in propositions
    ).casefold()
    assert "usual pre-trial conference form" in statement
    assert '"pre-resolution conference"' in statement

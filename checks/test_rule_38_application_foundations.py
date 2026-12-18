from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    IssueExplorationResult,
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.model import PalaceRelation


def _explore_grounded_room(
    registry: Registry,
    issue_id: str,
) -> IssueExplorationResult:
    return explore_issue(registry, issue_id)


def _all_propositions(packet: IssueExplorationResult):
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
    ("issue_id", "provision_ids", "proposition_ids", "fragments"),
    (
        (
            "issue.application-rule-scope-and-judge",
            {"provision.rules-38.01", "provision.rules-38.02"},
            {
                "proposition.rule-38-generally-governs-rule-14-05-notice-applications",
                "proposition.divisional-and-rule-2-2-03-applications-have-"
                "stated-rule-38-exclusions",
                "proposition.application-must-be-made-to-judge",
            },
            (
                "notice of application under rule 14.05",
                "divisional court",
                "made to a judge",
            ),
        ),
        (
            "issue.application-place-date-and-counterapplication",
            {"provision.rules-38.03"},
            {
                "proposition.application-notice-names-rule-13-1-01-place-and-"
                "in-person-county",
                "proposition.application-scheduling-without-direction-follows-"
                "judge-application-days",
                "proposition.lengthy-application-needs-registrar-date-with-"
                "urgent-exception",
                "proposition.counterapplication-ordinarily-uses-same-place-"
                "time-and-judge",
            },
            ("exceed two hours", "urgent application", "same judge"),
        ),
        (
            "issue.application-notice-content-and-issuance",
            {
                "provision.rules-4.02",
                "provision.rules-14.05",
                "provision.rules-38.04",
                "provision.rules-38.05",
            },
            {
                "proposition.application-notice-states-relief-grounds-law-and-"
                "documentary-evidence",
                "proposition.application-notice-must-be-issued-under-rule-14-07-"
                "before-service",
            },
            ("precise relief sought", "documentary evidence", "before it is served"),
        ),
        (
            "issue.application-notice-service-directions-and-timing",
            {"provision.rules-38.06"},
            {
                "proposition.application-serves-all-parties-and-allows-"
                "uncertain-recipient-directions",
                "proposition.omitted-application-service-permits-three-"
                "judicial-responses",
                "proposition.application-notice-period-is-ten-days-or-twenty-"
                "outside-ontario",
                "proposition.application-service-proof-is-due-seven-days-"
                "before-hearing",
            },
            ("move without notice", "at least twenty days", "at least seven days"),
        ),
            (
                "issue.application-appearance-and-participation",
                {"provision.rules-4.02", "provision.rules-38.07"},
            {
                "proposition.served-application-respondent-forthwith-delivers-"
                "prescribed-appearance-notice",
                "proposition.nonappearing-application-respondent-loses-stated-"
                "notice-evidence-and-hearing-rights",
                "proposition.outside-ontario-respondent-may-challenge-before-"
                "appearance-and-receive-response-material",
                "proposition.passing-accounts-applications-exclude-rule-38-07-"
                "appearance-regime",
            },
            ("forthwith", "cross-examine", "rule 17.06 (1)"),
        ),
        (
            "issue.application-abandonment-and-costs",
            {"provision.rules-38.08"},
            {
                "proposition.application-may-be-expressly-or-deemed-abandoned",
                "proposition.abandoned-application-ordinarily-gives-served-"
                "respondent-costs",
                "proposition.disability-application-abandonment-needs-judge-"
                "leave-and-guardian-notice",
                "proposition.nonpublic-guardian-requires-additional-disability-"
                "specific-notice",
            },
            (
                "fails to appear",
                "entitled to the application's costs",
                "party under disability",
            ),
        ),
    ),
)
def test_rule_38_foundation_rooms_return_complete_grounding(
    ontario_registry: Path,
    issue_id: str,
    provision_ids: set[str],
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _explore_grounded_room(registry, issue_id)

    assert {item.provision_id for item in packet.provisions} == provision_ids
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.issue.completeness_items and packet.issue.limits
    expected_forms = {
        "issue.application-notice-content-and-issuance": {"4B", "4C", "14E"},
        "issue.application-appearance-and-participation": {"4B", "4C", "38A"},
    }.get(issue_id, set())
    assert {form.form_number for form in packet.forms} == expected_forms


def test_application_setup_journey_reuses_place_issuance_service_and_time(
    ontario_registry: Path,
) -> None:
    scope = "issue.application-rule-scope-and-judge"
    place = "issue.application-place-date-and-counterapplication"
    notice = "issue.application-notice-content-and-issuance"
    service = "issue.application-notice-service-directions-and-timing"
    origin = "issue.application-originating-process-and-statutory-route"
    commencement_place = "issue.place-of-commencement-and-mortgage-county"
    regional = "issue.regional-practice"
    issuance = "issue.registrar-originating-process-issuance"
    timing = "issue.computation-and-extension-of-time"
    service_context = "issue.service"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)

    assert {
        scope,
        place,
        notice,
        service,
        origin,
        commencement_place,
        regional,
        issuance,
        timing,
        service_context,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, place),
        (place, PalaceRelation.PREREQUISITE_FOR, notice),
        (notice, PalaceRelation.PREREQUISITE_FOR, service),
        (scope, PalaceRelation.AFFECTS, origin),
        (place, PalaceRelation.AFFECTS, commencement_place),
        (place, PalaceRelation.AFFECTS, regional),
        (notice, PalaceRelation.AFFECTS, issuance),
        (service, PalaceRelation.AFFECTS, timing),
        (service, PalaceRelation.AFFECTS, service_context),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-3.01",
        "provision.rules-3.02",
        "provision.rules-4.02",
        "provision.rules-13.1.01",
        "provision.rules-14.05",
        "provision.rules-14.07",
        "provision.rules-38.01",
        "provision.rules-38.02",
        "provision.rules-38.03",
        "provision.rules-38.04",
        "provision.rules-38.05",
        "provision.rules-38.06",
    } == {provision.provision_id for provision in journey.provisions}
    assert {form.form_number for form in journey.forms} >= {"4B", "4C", "14E"}


def test_rule_38_01_to_38_08_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(
            confirm_rule(registry, f"38.{number:02d}") for number in range(1, 9)
        )

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

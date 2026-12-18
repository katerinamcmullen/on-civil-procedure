from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    IssueExplorationResult,
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
TRIAL_ID = "issue.toronto-trial-scheduling-and-timetable"
WRITTEN_ID = "issue.toronto-written-judge-motions-and-applications"
CONFERENCE_ID = "issue.toronto-judge-case-conference-scheduling"
SHORT_ID = "issue.toronto-short-judge-motion-and-application-review"
CPC_ID = "issue.toronto-civil-practice-court-and-long-matter-readiness"
RULE7_ID = "issue.toronto-rule7-and-consent-written-matters"
MANAGEMENT_ID = "issue.toronto-light-touch-case-management"
MEDIATION_ID = "issue.toronto-mandatory-mediation-readiness-gate"
FACTUM_ID = "issue.toronto-judge-factum-page-limit"
D2_PROVISIONS = {
    "provision.scj-toronto-pd-civil-22-to-23-trial-scheduling",
    "provision.scj-toronto-pd-civil-25-written-judge-matters",
    "provision.scj-toronto-pd-civil-26-case-conferences",
    "provision.scj-toronto-pd-civil-27-and-29-short-matters",
    "provision.scj-toronto-pd-civil-30-to-31-cpc-and-long-matters",
    "provision.scj-toronto-pd-civil-33-rule7-and-consent-writing",
    "provision.scj-toronto-pd-civil-36-case-management",
    "provision.scj-toronto-pd-civil-37-mandatory-mediation",
    "provision.scj-toronto-pd-civil-38-factum-limit",
}


def _proposition_ids(result: IssueExplorationResult) -> set[str]:
    groups = result.propositions
    return {
        proposition.proposition_id
        for role in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in role
    }


def test_toronto_judge_civil_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=D2_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == D2_PROVISIONS


def test_toronto_trial_scheduling_reaches_trial_record_and_timetable_rules(
    ontario_registry: Path,
) -> None:
    record = "issue.trial-record-service-filing-and-transfer"
    content = "issue.trial-record-content-certificate-and-updates"
    set_down = "issue.trial-set-down-eligibility"
    timetable = "issue.timetable-amendment-and-noncompliance"

    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, TRIAL_ID)
        journey = explore_issue_journey(registry, TRIAL_ID, max_depth=1)

    assert {
        "proposition.toronto-trial-scheduling-court-follows-ten-day-estimate-and-filed-record",
        "proposition.toronto-approved-trial-timetable-needs-court-order-to-vary",
    } <= _proposition_ids(room)
    rooms = {item.issue.issue_id: item for item in journey.rooms}
    assert {TRIAL_ID, record, content, set_down, timetable} <= set(rooms)
    assert "provision.rules-48.02" in rooms[record].provision_ids
    assert "provision.rules-48.03" in rooms[content].provision_ids
    assert "provision.rules-48.01" in rooms[set_down].provision_ids
    assert "provision.rules-3.04" in rooms[timetable].provision_ids


def test_toronto_written_conference_and_short_routes_reuse_shared_rules(
    ontario_registry: Path,
) -> None:
    written_motion = "issue.written-motion-routes-and-response"
    application = "issue.application-rule-scope-and-judge"
    rule50 = "issue.rule-50-case-conference-route-agenda-and-powers"
    summary_judgment = "issue.summary-judgment-movants-timing-and-scope"

    with Registry.open(ontario_registry) as registry:
        written_room = explore_issue(registry, WRITTEN_ID)
        written = explore_issue_journey(registry, WRITTEN_ID, max_depth=1)
        conference = explore_issue(registry, CONFERENCE_ID)
        conference_journey = explore_issue_journey(
            registry,
            CONFERENCE_ID,
            max_depth=1,
        )
        short = explore_issue_journey(registry, SHORT_ID, max_depth=1)

    written_rooms = {item.issue.issue_id: item for item in written.rooms}
    assert {
        "proposition.toronto-without-notice-consent-and-unopposed-judge-matters-are-written",
        "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion",
    } <= _proposition_ids(written_room)
    assert {WRITTEN_ID, RULE7_ID, written_motion, application} <= set(written_rooms)
    assert "provision.rules-37.12.1" in written_rooms[written_motion].provision_ids
    assert "provision.rules-38.02" in written_rooms[application].provision_ids

    assert {
        "proposition.toronto-judge-case-conference-uses-consulted-calendly-and-portal-route",
        "proposition.toronto-rule50-case-conference-route-excludes-construction-actions",
    } <= _proposition_ids(conference)
    conference_rooms = {item.issue.issue_id: item for item in conference_journey.rooms}
    assert "provision.rules-50.13" in conference_rooms[rule50].provision_ids

    short_rooms = {item.issue.issue_id: item for item in short.rooms}
    assert {SHORT_ID, rule50, summary_judgment} <= set(short_rooms)
    assert "provision.rules-20.01" in short_rooms[summary_judgment].provision_ids


def test_toronto_cpc_and_factum_routes_reach_readiness_and_shared_factum_rules(
    ontario_registry: Path,
) -> None:
    confirmation = "issue.toronto-motion-confirmation-timing"
    urgent = "issue.toronto-time-sensitive-filing-and-urgent-judge-request"
    summary_judgment = "issue.summary-judgment-movants-timing-and-scope"
    provincial_factum = "issue.provincial-motion-factum-requirement-and-page-cap"
    factum_format = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        cpc = explore_issue(registry, CPC_ID)
        cpc_journey = explore_issue_journey(registry, CPC_ID, max_depth=1)
        factum = explore_issue_journey(registry, FACTUM_ID, max_depth=1)

    assert {
        "proposition.toronto-long-summary-judgment-and-urgent-judge-matters-use-cpc",
        "proposition.toronto-cpc-date-follows-completion-of-preceding-steps",
        "proposition.toronto-long-matter-status-and-confirmation-have-earlier-deadlines",
    } <= _proposition_ids(cpc)
    cpc_rooms = {item.issue.issue_id: item for item in cpc_journey.rooms}
    assert {CPC_ID, confirmation, urgent, summary_judgment} <= set(cpc_rooms)

    factum_rooms = {item.issue.issue_id: item for item in factum.rooms}
    assert {FACTUM_ID, provincial_factum, factum_format} <= set(factum_rooms)
    assert "provision.rules-4.06.1" in factum_rooms[factum_format].provision_ids
    assert (
        "provision.scj-civil-pd-41"
        in factum_rooms[provincial_factum].provision_ids
    )


def test_toronto_rule7_case_management_and_mediation_cross_rules_layers(
    ontario_registry: Path,
) -> None:
    disability = "issue.disability-settlement-written-hearing-and-public-office-report"
    confidential = "issue.provincial-case-center-confidential-material-routing"
    individual = "issue.individual-judicial-case-management"
    case_motions = "issue.case-managed-motions"
    mediation_scope = "issue.mandatory-action-mediation-geographic-and-transfer-scope"
    mediation_time = "issue.mandatory-action-mediation-session-timing-and-adjustment"
    exemption = "issue.mandatory-action-mediation-exemption-order"
    simplified = "issue.simplified-procedure-trial-readiness"

    with Registry.open(ontario_registry) as registry:
        rule7 = explore_issue_journey(registry, RULE7_ID, max_depth=1)
        management = explore_issue_journey(registry, MANAGEMENT_ID, max_depth=1)
        mediation = explore_issue_journey(registry, MEDIATION_ID, max_depth=1)

    rule7_rooms = {item.issue.issue_id: item for item in rule7.rooms}
    assert {RULE7_ID, disability, confidential} <= set(rule7_rooms)
    assert "provision.rules-7.08" in rule7_rooms[disability].provision_ids

    management_rooms = {item.issue.issue_id: item for item in management.rooms}
    assert {MANAGEMENT_ID, individual, case_motions} <= set(management_rooms)
    assert "provision.rules-77.06" in management_rooms[individual].provision_ids
    assert "provision.rules-77.07" in management_rooms[case_motions].provision_ids

    mediation_rooms = {item.issue.issue_id: item for item in mediation.rooms}
    assert {
        MEDIATION_ID,
        mediation_scope,
        mediation_time,
        exemption,
        simplified,
    } <= set(mediation_rooms)
    assert "provision.rules-24.1.04" in mediation_rooms[mediation_scope].provision_ids
    assert "provision.rules-24.1.09" in mediation_rooms[mediation_time].provision_ids
    assert "provision.rules-24.1.05" in mediation_rooms[exemption].provision_ids
    assert "provision.rules-76.09" in mediation_rooms[simplified].provision_ids

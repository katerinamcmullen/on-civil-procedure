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
    ("query", "issue_id", "provision_ids", "proposition_ids", "fragments"),
    (
        (
            "What belongs in a motion record, can served material be filed "
            "inside it, and how do a transcript, optional factum, and refusals "
            "and undertakings chart fit?",
            "issue.motion-record-contents-and-supplemental-materials",
            {
                "provision.rules-37.10",
                "provision.scj-civil-pd-scope",
                "provision.scj-civil-pd-41",
            },
            {
                "proposition.motion-record-has-five-ordered-content-categories",
                "proposition.served-motion-material-may-be-filed-inside-record-with-proof",
                "proposition.motion-transcript-use-follows-rule-34-18",
                "proposition.motion-factum-is-optional-and-must-meet-rule-4-06-1",
                "proposition.compulsion-motion-needs-prescribed-refusals-and-undertakings-chart",
                "proposition.provincial-direction-qualifies-optional-motion-factum-baseline",
                "proposition.provincial-motion-factum-cap-is-twenty-pages",
                "proposition.court-leave-permits-provincial-motion-factum-over-twenty-pages",
                "proposition.provincial-civil-practice-direction-scope-excludes-"
                "divisional-and-small-claims",
            },
            ("chronological list", "rule 34.18", "exact words"),
        ),
        (
            "When must moving and responding motion records, optional factums, "
            "and compulsion charts be served and filed, and when does the "
            "motion adjudicator receive the court file?",
            "issue.motion-material-service-filing-and-deadlines",
            {
                "provision.rules-37.10",
                "provision.scj-civil-pd-scope",
                "provision.scj-civil-pd-41",
            },
            {
                "proposition.moving-motion-record-is-due-seven-days-before-hearing",
                "proposition.court-file-is-withheld-from-motion-adjudicator-"
                "unless-requested-or-requisitioned",
                "proposition.incomplete-moving-record-permits-four-day-responding-record",
                "proposition.optional-motion-factums-have-seven-and-four-day-deadlines",
                "proposition.compulsion-chart-has-seven-day-moving-and-four-day-response-sequence",
                "proposition.provincial-direction-qualifies-optional-motion-factum-baseline",
                "proposition.provincial-civil-practice-direction-scope-excludes-"
                "divisional-and-small-claims",
            },
            ("at least seven days", "at least four days", "requisitions it"),
        ),
        (
            "How does a moving party confirm a noticed motion after conferring, "
            "what can the respondent do if no copy arrives, and what happens "
            "when no confirmation is given or it becomes incorrect?",
            "issue.noticed-motion-confirmation-and-consequences",
            {"provision.rules-37.10.1"},
            {
                "proposition.noticed-motion-confirmation-follows-confer-and-five-day-sequence",
                "proposition.respondent-may-confirm-by-four-day-deadline-when-copy-omitted",
                "proposition.incorrect-motion-confirmation-must-be-corrected-immediately",
                "proposition.unconfirmed-motion-is-unheard-and-deemed-abandoned",
                "proposition.respondent-who-confirmed-may-seek-costs-on-abandoned-hearing-date",
            },
            ("2 p.m. five days", "10 a.m. four days", "deemed abandoned"),
        ),
        (
            "When may a written, urgent, remote, conference, or single-judge "
            "appellate motion be heard without the public, and when must other "
            "motions remain open with leave recorded by endorsement?",
            "issue.motion-public-access-and-private-hearing-routes",
            {"provision.rules-37.11"},
            {
                "proposition.five-motion-categories-may-be-heard-without-public",
                "proposition.other-motions-are-open-subject-to-external-exception-and-endorsement",
            },
            ("single appellate judge", "open to the public", "rule 59.02"),
        ),
        (
            "How can consent, unopposed, without-notice, or opposed motions be "
            "heard in writing, what are the respondent's four choices within "
            "ten days, and what happens if oral argument is elected?",
            "issue.written-motion-routes-and-response",
            {"provision.rules-37.12.1"},
            {
                "proposition.consent-unopposed-and-without-notice-motions-may-proceed-in-writing",
                "proposition.consent-and-unopposed-written-motions-have-"
                "distinct-supporting-filings",
                "proposition.opposed-written-motion-proposal-requires-"
                "fourteen-days-and-immediate-material-filing",
                "proposition.written-motion-respondent-has-four-options-within-ten-days",
                "proposition.oral-election-leaves-moving-party-choice-to-"
                "attend-or-rely-on-written-material",
            },
            ("at least fourteen days", "within ten days", "may not attend"),
        ),
    ),
)
def test_rule_37_material_and_hearing_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_ids: set[str],
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    if issue_id == "issue.noticed-motion-confirmation-and-consequences":
        provision_ids = {*provision_ids, "provision.rules-4.02"}
    assert {item.provision_id for item in packet.provisions} == provision_ids
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    expected_forms = (
        {"4A", "4B", "4C", "37B"}
        if issue_id == "issue.noticed-motion-confirmation-and-consequences"
        else set()
    )
    assert {form.form_number for form in packet.forms} == expected_forms
    assert not packet.deadline_results


def test_rule_37_material_journey_branches_and_reuses_reviewed_context(
    ontario_registry: Path,
) -> None:
    contents = "issue.motion-record-contents-and-supplemental-materials"
    service = "issue.motion-material-service-filing-and-deadlines"
    confirmation = "issue.noticed-motion-confirmation-and-consequences"
    access = "issue.motion-public-access-and-private-hearing-routes"
    written = "issue.written-motion-routes-and-response"
    disposition = "issue.motion-disposition-and-expedited-proceeding"
    transcript = "issue.oral-examination-transcript-and-recording-court-use"
    factum = "issue.factum-argument-citations-and-electronic-format"
    provincial_factum = "issue.provincial-motion-factum-requirement-and-page-cap"
    timing = "issue.computation-and-extension-of-time"
    endorsement = "issue.order-effect-and-endorsement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, contents, max_depth=3)

    assert {
        contents,
        service,
        confirmation,
        access,
        written,
        disposition,
        transcript,
        factum,
        provincial_factum,
        timing,
        endorsement,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (contents, PalaceRelation.PREREQUISITE_FOR, service),
        (contents, PalaceRelation.PREREQUISITE_FOR, provincial_factum),
        (contents, PalaceRelation.AFFECTS, transcript),
        (contents, PalaceRelation.AFFECTS, factum),
        (service, PalaceRelation.PREREQUISITE_FOR, confirmation),
        (service, PalaceRelation.PREREQUISITE_FOR, written),
        (service, PalaceRelation.AFFECTS, timing),
        (confirmation, PalaceRelation.PREREQUISITE_FOR, access),
        (access, PalaceRelation.AFFECTS, written),
        (access, PalaceRelation.PREREQUISITE_FOR, disposition),
        (access, PalaceRelation.AFFECTS, endorsement),
        (written, PalaceRelation.PREREQUISITE_FOR, disposition),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-3.01",
        "provision.rules-3.02",
        "provision.rules-4.06.1",
        "provision.rules-34.18",
        "provision.rules-34.19",
        "provision.rules-37.10",
        "provision.rules-37.10.1",
        "provision.rules-37.11",
        "provision.rules-37.12.1",
        "provision.rules-37.13",
        "provision.rules-59.01",
        "provision.rules-59.02",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-40",
        "provision.scj-civil-pd-41",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_37_10_to_37_12_1_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(
            confirm_rule(registry, number)
            for number in ("37.10", "37.10.1", "37.11", "37.12.1")
        )

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

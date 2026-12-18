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


def test_application_record_contents_and_estate_exceptions_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What goes in an application record, can served material be filed "
        "inside it, how is a transcript used, and what changes for Rule 74, "
        "74.1, or 75 estates?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.application-record-contents-and-exceptions",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-38.09"
    }
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == {
        "proposition.application-record-has-five-ordered-content-categories",
        "proposition.served-application-material-may-be-filed-inside-timely-record",
        "proposition.application-transcript-use-follows-rule-34-18",
        "proposition.estate-applications-have-two-rule-38-09-exception-routes",
    }
    text = " ".join(item.statement for item in propositions).casefold()
    assert "chronological list" in text and "court-file material" in text
    assert "rule 34.18" in text
    assert "rule 74 or 74.1" in text
    assert "rule 75" in text and "neither side must serve a factum" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_application_material_deadlines_and_dispensation_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When do applicant and respondent application records and factums need "
        "service and filing, what if the applicant record is incomplete, and "
        "can a judge dispense with compliance?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.application-material-service-filing-and-dispensation",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-38.09"
    }
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == {
        "proposition.applicant-record-and-factum-have-seven-day-service-and-filing-sequence",
        "proposition.estate-applications-have-two-rule-38-09-exception-routes",
        "proposition.respondent-factum-and-optional-record-have-four-day-sequence",
        "proposition.judge-may-dispense-with-rule-38-09-wholly-or-partly",
    }
    text = " ".join(item.statement for item in propositions).casefold()
    assert "every respondent that served an appearance notice" in text
    assert "at least seven days" in text and "at least four days" in text
    assert "applicant's record is incomplete" in text
    assert "in whole or in part" in text
    assert "rule 74 or 74.1" in text
    assert "rule 75" in text and "neither side must serve a factum" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_application_confirmation_retrieves_distinct_no_hearing_consequence(
    ontario_registry: Path,
) -> None:
    query = (
        "How is an application confirmed after conferring by 2 p.m. five days "
        "before, what if none is given, and when must a wrong confirmation be "
        "corrected?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.application-confirmation-and-no-hearing-consequence",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-4.02",
        "provision.rules-38.09.1"
    }
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == {
        "proposition.noticed-application-confirmation-follows-confer-and-five-day-sequence",
        "proposition.unconfirmed-application-is-not-heard-unless-court-orders",
        "proposition.incorrect-application-confirmation-must-be-corrected-immediately",
    }
    text = " ".join(item.statement for item in propositions).casefold()
    assert "2 p.m. five days" in text
    assert "not heard unless the court orders otherwise" in text
    assert "corrected prescribed confirmation" in text
    assert "deemed abandoned" not in text
    assert packet.covered_items and packet.coverage_limits
    assert {form.form_number for form in packet.forms} == {"4B", "4C", "38B"}
    assert not packet.deadline_results


def test_application_material_journey_reaches_confirmation_and_context(
    ontario_registry: Path,
) -> None:
    contents = "issue.application-record-contents-and-exceptions"
    materials = "issue.application-material-service-filing-and-dispensation"
    confirmation = "issue.application-confirmation-and-no-hearing-consequence"
    factum = "issue.factum-argument-citations-and-electronic-format"
    transcript = "issue.oral-examination-transcript-and-recording-court-use"
    timing = "issue.computation-and-extension-of-time"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, contents, max_depth=2)

    assert {contents, materials, confirmation, factum, transcript, timing} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (contents, PalaceRelation.PREREQUISITE_FOR, materials),
        (materials, PalaceRelation.PREREQUISITE_FOR, confirmation),
        (contents, PalaceRelation.AFFECTS, factum),
        (contents, PalaceRelation.AFFECTS, transcript),
        (materials, PalaceRelation.AFFECTS, timing),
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
        "provision.rules-38.09",
        "provision.rules-38.09.1",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_38_09_and_38_09_1_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(
            confirm_rule(registry, number) for number in ("38.09", "38.09.1")
        )

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

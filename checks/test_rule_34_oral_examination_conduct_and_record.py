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


def test_oral_examination_document_production_retrieves_and_reuses_grounding(
    ontario_registry: Path,
) -> None:
    query = (
        "Which documents and things must an oral examinee produce for "
        "inspection under the notice or summons, and when must another "
        "admitted document be produced?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-document-production",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.10",
        "provision.rules-34.10-4",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.rule-34-10-uses-rule-30-document-and-power-meanings",
        "proposition.oral-examinee-must-produce-required-documents-and-things",
        "proposition.oral-examination-notice-may-require-relevant-nonprivileged-material",
        "proposition.admitted-document-must-be-produced-forthwith-or-within-two-days",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "documents and things" in text
    assert "notice or summons" in text
    assert "forthwith" in text and "within two days" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_reexamination_and_objection_routes_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Who may re-examine after discovery or affidavit cross-examination, "
        "when must it happen, and how are objected questions recorded, "
        "answered by consent, and ruled on?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-reexamination-and-objections",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.11",
        "provision.rules-34.12",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.oral-reexamination-entitlement-depends-on-examination-type",
        "proposition.oral-reexamination-is-immediate-and-not-cross-examination",
        "proposition.motion-and-pretrial-reexamination-follows-specific-rules",
        "proposition.oral-examination-objection-and-reason-are-recorded",
        "proposition.unanswered-oral-examination-objection-has-motion-route",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "immediately after" in text and "must not take the form" in text
    assert "objector's consent" in text
    assert "before the answer is used at a hearing" in text
    assert "motion to the court" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_improper_conduct_default_and_order_enforcement_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When may an oral examination be adjourned for improper questions, "
        "bad faith, evasive answers, or refused documents, and what personal "
        "costs, reattendance, dismissal, striking, or contempt may follow?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-improper-conduct-and-default",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.14",
        "provision.rules-34.15",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.improper-oral-examination-conduct-permits-adjournment-for-directions",
        "proposition.improper-conduct-or-adjournment-may-produce-personal-costs",
        "proposition.oral-examination-default-exposes-person-to-stated-orders",
        "proposition.noncompliance-with-oral-examination-order-may-lead-to-contempt",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "annoy, embarrass, or oppress" in text
    assert "pay personally and forthwith" in text
    assert "dismiss a party's proceeding or strike a defence" in text
    assert "contempt order" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_complete_record_and_requested_transcript_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How must the entire oral examination be recorded, and when must a "
        "requested certified typed transcript be completed and sent without "
        "the examinee reading or signing it?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-recording-and-transcript",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.16",
        "provision.rules-34.17",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.oral-examination-is-entirely-recorded-in-question-and-answer-form",
        (
            "proposition.requested-oral-examination-transcript-has-"
            "preparation-certification-and-delivery-duties"
        ),
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "recorded in full in question-and-answer form" in text
    assert "within four weeks" in text and "certify it as correct" in text
    assert "without requiring the examinee to read or sign it" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_transcript_and_video_court_use_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is an examination transcript filed for a motion or at trial, "
        "which portions may the trial judge read, and when can a video or "
        "similar recording be made and filed?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.oral-examination-transcript-and-recording-court-use",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-34.18",
        "provision.rules-34.19",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.transcript-user-is-responsible-for-court-copy-and-motion-filing",
        "proposition.trial-transcript-is-filed-only-after-reference-and-read-only-as-referred",
        "proposition.video-or-similar-examination-recording-needs-consent-or-order",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "at least four days before the hearing" in text
    assert "must not be filed until a party refers to it at trial" in text
    assert "may read only the portions" in text
    assert "parties' consent or a court order" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_34_conduct_to_court_use_journey_is_grounded_and_branched(
    ontario_registry: Path,
) -> None:
    production = "issue.oral-examination-document-production"
    reexamination = "issue.oral-examination-reexamination-and-objections"
    misconduct = "issue.oral-examination-improper-conduct-and-default"
    recording = "issue.oral-examination-recording-and-transcript"
    court_use = "issue.oral-examination-transcript-and-recording-court-use"
    contexts = {
        "issue.document-production-and-court-control",
        "issue.discovery-answer-follow-up",
        "issue.motions-and-applications",
        "issue.trial-and-evidence",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, production, max_depth=3)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {production, reexamination, misconduct, recording, court_use} | contexts <= (
        room_ids
    )
    assert {
        (production, PalaceRelation.PREREQUISITE_FOR, reexamination),
        (reexamination, PalaceRelation.PREREQUISITE_FOR, misconduct),
        (reexamination, PalaceRelation.PREREQUISITE_FOR, recording),
        (recording, PalaceRelation.PREREQUISITE_FOR, court_use),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    expected_numbers = ("10", "11", "12", "14", "15", "16", "17", "18", "19")
    assert {f"provision.rules-34.{number}" for number in expected_numbers} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_rule_34_10_to_34_19_live_provisions_have_exact_grounding(
    ontario_registry: Path,
) -> None:
    rule_numbers = (
        "34.10",
        "34.11",
        "34.12",
        "34.14",
        "34.15",
        "34.16",
        "34.17",
        "34.18",
        "34.19",
    )

    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(confirm_rule(registry, number) for number in rule_numbers)

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations
    )

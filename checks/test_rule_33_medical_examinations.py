from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
    search_palace,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation, Proposition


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


def _all_propositions(packet: GroundedPacket) -> tuple[Proposition, ...]:
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


def test_rule_33_medical_examination_order_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "What notice is required for an adverse-party physical or mental "
        "examination motion, what must the order name and may it specify, can "
        "further examinations be ordered, and who resolves a scope dispute?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.medical-examination-motion-order-and-scope",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.courts-of-justice-act-105",
        "provision.rules-33.01",
        "provision.rules-33.02",
        "provision.rules-33.03",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.medical-examination-motion-requires-adverse-party-and-notice",
        "proposition.medical-examination-order-names-practitioner-and-may-set-arrangements",
        "proposition.court-may-order-further-medical-examinations-on-just-terms",
        "proposition.court-may-determine-medical-examination-scope-dispute",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "physical or mental condition is in question" in text
    assert "notice to every other party" in text
    assert "time, place, and purpose" in text
    assert "must name the health practitioner" in text
    assert "second or further examination" in text
    assert "dispute about the scope" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_33_pre_examination_information_and_attendance_retrieve(
    ontario_registry: Path,
) -> None:
    query = (
        "What health-practitioner reports, hospital records, and medical "
        "documents must the examined party provide seven days before the "
        "examination, what litigation-only material is excluded, and who may attend?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.medical-examination-information-and-attendance",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-33.04",
        "provision.rules-33.05",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.rule-33-04-incorporates-document-and-power-meanings",
        "proposition.examined-party-must-provide-medical-material-seven-days-before",
        "proposition.medical-examination-attendance-is-ordinarily-limited",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "document and power meanings" in text
    assert "at least seven days before the examination" in text
    assert "hospital record or other medical document" in text
    assert "no other purpose" in text and "undertakes not to call" in text
    assert "assistants the practitioner requires" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_33_report_service_and_noncompliance_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "After the medical examination, what must the practitioner's written "
        "report contain, who receives it forthwith, and what pleading "
        "consequences may follow noncompliance?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.medical-examination-report-service-and-noncompliance",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-33.06",
        "provision.rules-33.07",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.examining-practitioner-prepares-and-provides-medical-report",
        "proposition.ordering-party-serves-medical-report-on-every-other-party",
        "proposition.medical-examination-noncompliance-risks-dismissal-or-striking",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "observations" in text
    assert "diagnosis" in text and "prognosis" in text
    assert "forthwith provide the report" in text
    assert "forthwith serve" in text and "every other party" in text
    assert "proceeding dismissed" in text
    assert "statement of defence or affidavit in response" in text
    assert "struck out" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_33_written_consent_route_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "Which Rule 33 requirements apply when the parties consent in writing "
        "to a physical or mental examination, and what may the consent waive?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.medical-examination-by-written-consent",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-33.08"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {"proposition.written-consent-medical-examination-uses-rule-33-unless-waived"}
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "rules 33.01 to 33.07 apply" in text
    assert "except to the extent waived by the written consent" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_33_journey_traverses_order_and_consent_routes(
    ontario_registry: Path,
) -> None:
    order = "issue.medical-examination-motion-order-and-scope"
    consent = "issue.medical-examination-by-written-consent"
    information = "issue.medical-examination-information-and-attendance"
    report = "issue.medical-examination-report-service-and-noncompliance"
    undertaking = "issue.deemed-undertaking-discovery-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, consent, max_depth=2)

    assert {order, consent, information, report, undertaking} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (consent, PalaceRelation.AFFECTS, order),
        (consent, PalaceRelation.PREREQUISITE_FOR, information),
        (information, PalaceRelation.PREREQUISITE_FOR, report),
        (report, PalaceRelation.AFFECTS, undertaking),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.courts-of-justice-act-105",
        "provision.rules-33.01",
        "provision.rules-33.02",
        "provision.rules-33.03",
        "provision.rules-33.04",
        "provision.rules-33.05",
        "provision.rules-33.06",
        "provision.rules-33.07",
        "provision.rules-33.08",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_33_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("33")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert len(confirmations) == 8
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations.values()
    )


def test_medical_examination_search_keeps_the_statutory_power_with_the_motion(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "The defendant asks the court to order a second medical examination, "
            "but the claimant says her physical condition is not in question.",
            limit=5,
        )
        room = explore_issue(
            registry,
            "issue.medical-examination-motion-order-and-scope",
        )

    assert "issue.medical-examination-motion-order-and-scope" in {
        hit.issue_id for hit in result.hits[:3]
    }
    assert {provision.provision_id for provision in room.provisions} == {
        "provision.courts-of-justice-act-105",
        "provision.rules-33.01",
        "provision.rules-33.02",
        "provision.rules-33.03",
    }

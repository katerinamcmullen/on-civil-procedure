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


def test_motion_adjudicator_jurisdiction_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "Can a judge, associate judge, or registrar hear this motion, what "
        "are the associate-judge exclusions, and which consent orders must a "
        "registrar grant?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.motion-adjudicator-jurisdiction",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-37.02",
        "provision.rules-37.04",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.judge-may-hear-any-motion-in-proceeding",
        "proposition.associate-judge-motion-jurisdiction-has-seven-exclusions",
        "proposition.registrar-must-grant-enumerated-consent-motion-relief",
        "proposition.motion-is-made-to-court-or-judge-based-on-jurisdiction",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "judge has jurisdiction to hear any motion" in text
    assert "liberty of the subject" in text and "or an appeal" in text
    assert "no affected party is under disability" in text
    assert "fulfilment of examination undertakings" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_motion_county_and_hearing_date_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "In which county is an in-person motion brought, and how is a hearing "
        "date obtained for a motion over two hours or an urgent motion when no "
        "scheduling direction applies?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.motion-county-and-hearing-date",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-37.03",
        "provision.rules-37.05",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.motion-ordinarily-belongs-in-proceeding-county",
        "proposition.motion-scheduling-without-direction-follows-scheduled-motion-days",
        "proposition.lengthy-motion-needs-registrar-date-before-notice",
        "proposition.urgent-motion-may-use-scheduled-motion-day-despite-length",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "county where the proceeding began or was transferred" in text
    assert "exceed two hours" in text
    assert "before the motion notice is served" in text
    assert "urgent motion" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_motion_notice_and_content_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is a prescribed motion notice required, and must it state "
        "precise relief, grounds, Rules relied on, and documentary evidence?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.motion-notice-and-required-content",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-4.02",
        "provision.rules-37.01",
        "provision.rules-37.06",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.motion-ordinarily-requires-prescribed-notice",
        "proposition.motion-notice-states-relief-grounds-and-documentary-evidence",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "nature or circumstances make notice unnecessary" in text
    assert "precise relief sought" in text
    assert "statutory provision or rule relied on" in text
    assert "documentary evidence" in text
    assert packet.covered_items and packet.coverage_limits
    assert {form.form_number for form in packet.forms} == {
        "4A",
        "4B",
        "4C",
        "37A",
    }
    assert not packet.deadline_results


def test_motion_service_and_without_notice_routes_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Who must receive a motion notice seven days before the hearing, when "
        "may an order or interim order proceed without notice, and what must "
        "be served afterward?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.motion-notice-service-and-without-notice-orders",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-37.07"
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.noticed-motion-serves-affected-person-at-least-seven-days-before",
        "proposition.motion-has-two-without-notice-order-routes",
        "proposition.without-notice-order-ordinarily-requires-after-service-of-material",
        "proposition.omitted-motion-notice-permits-dismissal-adjournment-or-directed-service",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "at least seven days" in text
    assert "interim order without notice" in text
    assert "every affidavit and other document used" in text
    assert "dismiss the motion" in text and "adjourn and direct service" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_motion_filing_and_abandonment_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is a noticed or without-notice motion filed, when is a motion "
        "expressly or deemed abandoned, and when does the responding party get costs?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.motion-notice-filing-and-abandonment",
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-37.08",
        "provision.rules-37.09",
    }
    assert {
        proposition.proposition_id for proposition in _all_propositions(packet)
    } == {
        "proposition.motion-notice-filing-time-depends-on-notice-route",
        "proposition.motion-may-be-expressly-or-deemed-abandoned",
        "proposition.abandoned-motion-ordinarily-gives-responding-party-immediate-costs",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "notice and proof of service" in text
    assert "at or before the hearing" in text
    assert "neither files it nor appears" in text
    assert "costs forthwith" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_37_motion_setup_journey_stops_before_materials_at_depth_three(
    ontario_registry: Path,
) -> None:
    county = "issue.motion-county-and-hearing-date"
    content = "issue.motion-notice-and-required-content"
    service = "issue.motion-notice-service-and-without-notice-orders"
    filing = "issue.motion-notice-filing-and-abandonment"
    regional = "issue.regional-practice"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, county, max_depth=3)

    assert {county, content, service, filing, regional} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (county, PalaceRelation.PREREQUISITE_FOR, content),
        (content, PalaceRelation.PREREQUISITE_FOR, service),
        (service, PalaceRelation.PREREQUISITE_FOR, filing),
        (county, PalaceRelation.AFFECTS, regional),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-37.01",
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.06",
        "provision.rules-37.07",
        "provision.rules-37.08",
        "provision.rules-37.09",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_37_01_to_37_09_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    rule_numbers = tuple(f"37.{number:02d}" for number in range(1, 10))

    with Registry.open(ontario_registry) as registry:
        confirmations = tuple(confirm_rule(registry, number) for number in rule_numbers)

    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations
    )

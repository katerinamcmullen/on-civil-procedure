from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue_journey, get_authority

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
WRITTEN_ID = "issue.toronto-associate-judge-written-motions"
SHORT_ID = "issue.toronto-associate-judge-short-motions"
LONG_ID = "issue.toronto-associate-judge-long-and-status-motions"
JURISDICTION_ID = "issue.toronto-associate-judge-jurisdiction-and-case-conferences"
REFERENCE_ID = "issue.toronto-associate-judge-reference-proceedings"
URGENT_ID = "issue.toronto-urgent-associate-judge-hearing"
SIMPLIFIED_ID = "issue.toronto-simplified-discovery-motion"
SPECIALIST_ID = "issue.toronto-specialist-and-managed-associate-judge-motions"
D3_PROVISIONS = {
    "provision.scj-toronto-pd-civil-40-associate-judge-written-motions",
    "provision.scj-toronto-pd-civil-41-associate-judge-short-motions",
    "provision.scj-toronto-pd-civil-42-to-43-associate-judge-long-and-status-motions",
    "provision.scj-toronto-pd-civil-45-to-46-associate-judge-jurisdiction-and-conferences",
    "provision.scj-toronto-pd-civil-48-associate-judge-reference-proceedings",
    "provision.scj-toronto-pd-civil-49-associate-judge-urgent-hearings",
    "provision.scj-toronto-pd-civil-50-simplified-discovery-motions",
    "provision.scj-toronto-pd-civil-51-specialist-and-managed-associate-judge-motions",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def test_toronto_associate_judge_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=D3_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == D3_PROVISIONS


def test_toronto_associate_judge_written_and_short_routes_reuse_motion_rules(
    ontario_registry: Path,
) -> None:
    written_rule = "issue.written-motion-routes-and-response"
    adjudicator = "issue.motion-adjudicator-jurisdiction"
    removal_notice = "issue.lawyer-removal-motion-notice-and-disability-prerequisite"
    removal_confidential = (
        "issue.lawyer-removal-confidential-materials-and-client-service"
    )
    confirmation = "issue.toronto-motion-confirmation-timing"

    with Registry.open(ontario_registry) as registry:
        written = _rooms(explore_issue_journey(registry, WRITTEN_ID, max_depth=1))
        short = _rooms(explore_issue_journey(registry, SHORT_ID, max_depth=1))

    assert {WRITTEN_ID, written_rule, adjudicator} <= set(written)
    assert "provision.rules-37.12.1" in written[written_rule].provision_ids
    assert "provision.rules-37.02" in written[adjudicator].provision_ids

    assert {
        SHORT_ID,
        confirmation,
        removal_notice,
        removal_confidential,
    } <= set(short)
    assert "provision.rules-15.04" in short[removal_notice].provision_ids
    assert "provision.rules-15.04" in short[removal_confidential].provision_ids


def test_toronto_associate_judge_long_and_jurisdiction_routes_cross_rules(
    ontario_registry: Path,
) -> None:
    status = "issue.delay-dismissal-consent-timetable-and-status-hearing"
    managed_motions = "issue.case-managed-motions"
    adjudicator = "issue.motion-adjudicator-jurisdiction"
    conference = "issue.rule-50-case-conference-route-agenda-and-powers"

    with Registry.open(ontario_registry) as registry:
        long_motion = _rooms(explore_issue_journey(registry, LONG_ID, max_depth=1))
        jurisdiction = _rooms(
            explore_issue_journey(registry, JURISDICTION_ID, max_depth=1)
        )

    assert {LONG_ID, status, managed_motions} <= set(long_motion)
    assert "provision.rules-48.14" in long_motion[status].provision_ids
    assert "provision.rules-77.07" in long_motion[managed_motions].provision_ids

    assert {JURISDICTION_ID, adjudicator, conference} <= set(jurisdiction)
    assert "provision.rules-37.02" in jurisdiction[adjudicator].provision_ids
    assert "provision.rules-50.13" in jurisdiction[conference].provision_ids


def test_toronto_associate_judge_special_routes_reach_reference_urgency_discovery_and_management(
    ontario_registry: Path,
) -> None:
    directing = "issue.directing-a-reference"
    directions = "issue.reference-directions-and-participation"
    urgent_motion = "issue.motion-county-and-hearing-date"
    discovery = "issue.simplified-procedure-discovery-limits"
    objections = "issue.oral-examination-reexamination-and-objections"
    individual = "issue.individual-judicial-case-management"
    adjudicator = "issue.motion-adjudicator-jurisdiction"

    with Registry.open(ontario_registry) as registry:
        reference = _rooms(explore_issue_journey(registry, REFERENCE_ID, max_depth=1))
        urgent = _rooms(explore_issue_journey(registry, URGENT_ID, max_depth=1))
        simplified = _rooms(explore_issue_journey(registry, SIMPLIFIED_ID, max_depth=1))
        specialist = _rooms(explore_issue_journey(registry, SPECIALIST_ID, max_depth=1))

    assert {REFERENCE_ID, directing, directions} <= set(reference)
    assert "provision.rules-54.02" in reference[directing].provision_ids
    assert "provision.rules-55.01" in reference[directions].provision_ids

    assert {URGENT_ID, urgent_motion} <= set(urgent)
    assert "provision.rules-37.05" in urgent[urgent_motion].provision_ids

    assert {SIMPLIFIED_ID, discovery, objections} <= set(simplified)
    assert "provision.rules-76.04" in simplified[discovery].provision_ids
    assert "provision.rules-34.12" in simplified[objections].provision_ids

    assert {SPECIALIST_ID, individual, adjudicator} <= set(specialist)
    assert "provision.rules-77.06" in specialist[individual].provision_ids
    assert "provision.rules-37.02" in specialist[adjudicator].provision_ids

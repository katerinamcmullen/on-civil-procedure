from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
ISSUE_ID = "issue.provincial-motion-factum-requirement-and-page-cap"
PRACTICE_DIRECTION_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-40",
    "provision.scj-civil-pd-41",
}
QUALIFICATION = (
    "proposition.provincial-direction-qualifies-optional-motion-factum-baseline"
)


def test_motion_factum_requirement_and_page_cap_are_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=ISSUE_ID,
                query="provincial motion factum requirement and page cap",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.06.1",
        "provision.rules-37.10",
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.regional-practice-directions-set-short-and-long-motion-times",
        (
            "proposition.provincial-civil-practice-direction-scope-excludes-"
            "divisional-and-small-claims"
        ),
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {
        QUALIFICATION,
        "proposition.provincial-motion-factum-cap-is-twenty-pages",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.court-leave-permits-provincial-motion-factum-over-twenty-pages"}
    assert not packet.forms and not packet.deadline_results


def test_rule_37_optional_baseline_returns_its_provincial_qualification(
    ontario_registry: Path,
) -> None:
    contents_id = "issue.motion-record-contents-and-supplemental-materials"
    timing_id = "issue.motion-material-service-filing-and-deadlines"

    with Registry.open(ontario_registry) as registry:
        contents = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=contents_id,
                query="motion factum",
                max_adjacent_rooms=10,
            ),
        )
        timing = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=timing_id,
                query="motion factum timing",
                max_adjacent_rooms=10,
            ),
        )
        confirmation = confirm_rule(registry, "37.10")

    assert QUALIFICATION in {
        proposition.proposition_id for proposition in contents.propositions.limiting
    }
    assert {"proposition.provincial-motion-factum-cap-is-twenty-pages"} <= {
        proposition.proposition_id for proposition in contents.propositions.limiting
    }
    assert QUALIFICATION in {
        proposition.proposition_id for proposition in timing.propositions.limiting
    }
    assert QUALIFICATION in {
        proposition.proposition_id for proposition in confirmation.propositions.limiting
    }
    assert ISSUE_ID in confirmation.issue_ids
    assert all(
        not packet.forms and not packet.deadline_results
        for packet in (contents, timing)
    )


def test_motion_factum_journey_reaches_timing_format_and_authority_content(
    ontario_registry: Path,
) -> None:
    timing = "issue.motion-material-service-filing-and-deadlines"
    factum_format = "issue.factum-argument-citations-and-electronic-format"
    authority_book = "issue.book-of-authorities-requirement-and-content"
    provincial_book = "issue.provincial-authority-book-source-and-content"
    regional = "issue.regional-practice"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=3)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PRACTICE_DIRECTION_PROVISIONS,
        )

    assert {
        ISSUE_ID,
        timing,
        factum_format,
        authority_book,
        provincial_book,
        regional,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, timing),
        (ISSUE_ID, PalaceRelation.PREREQUISITE_FOR, factum_format),
        (ISSUE_ID, PalaceRelation.AFFECTS, regional),
        (factum_format, PalaceRelation.PREREQUISITE_FOR, authority_book),
        (authority_book, PalaceRelation.PREREQUISITE_FOR, provincial_book),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.06.1",
        "provision.rules-37.10",
        *PRACTICE_DIRECTION_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    assert authority.truncated

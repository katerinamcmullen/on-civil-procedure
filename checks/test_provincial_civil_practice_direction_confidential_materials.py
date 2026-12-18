from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
ISSUE_ID = "issue.provincial-case-center-confidential-material-routing"
PRACTICE_DIRECTION_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-22",
    "provision.scj-civil-pd-35",
    "provision.scj-civil-pd-36-widely-shared-case-note",
}
GOVERNING_PROPOSITIONS = {
    (
        "proposition.disability-settlement-unredacted-material-uses-"
        "trial-coordination-and-redacted-case-center-copy"
    ),
    "proposition.inappropriately-uploaded-document-uses-widely-shared-case-note",
    (
        "proposition.lawyer-removal-unredacted-material-uses-trial-"
        "coordination-and-redacted-case-center-copy"
    ),
    (
        "proposition.provincial-civil-practice-direction-scope-excludes-"
        "divisional-and-small-claims"
    ),
    "proposition.remote-sealing-order-requires-sealed-envelope-hardcopy-filing",
    ("proposition.unredacted-sealing-material-uses-trial-coordination-not-case-center"),
}


def test_confidential_material_branches_share_one_grounded_route(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=ISSUE_ID,
                query="confidential Case Center material routing",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-7.08",
        "provision.rules-15.04",
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == GOVERNING_PROPOSITIONS
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert not packet.forms and not packet.deadline_results


def test_confidential_material_packet_preserves_each_distinct_route(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(issue_id=ISSUE_ID, query="unredacted materials"),
        )

    statements = {
        proposition.proposition_id: proposition.statement
        for proposition in packet.propositions.governing
    }
    sealing = statements[
        "proposition.unredacted-sealing-material-uses-trial-coordination-not-case-center"
    ]
    remote = statements[
        "proposition.remote-sealing-order-requires-sealed-envelope-hardcopy-filing"
    ]
    removal = statements[
        "proposition.lawyer-removal-unredacted-material-uses-trial-coordination-"
        "and-redacted-case-center-copy"
    ]
    disability = statements[
        "proposition.disability-settlement-unredacted-material-uses-trial-"
        "coordination-and-redacted-case-center-copy"
    ]
    correction = statements[
        "proposition.inappropriately-uploaded-document-uses-widely-shared-case-note"
    ]

    assert all(
        fragment in sealing
        for fragment in ("not uploaded", "hearing date", "presiding judge")
    )
    assert all(
        fragment in remote
        for fragment in ("telephone or videoconference", "sealed envelope", "hardcopy")
    )
    assert "Rules 15.04" in removal and "redacted motion materials" in removal
    assert "Rules 7.08" in disability and "redacted materials" in disability
    assert (
        "widely shared" in correction
        and "why it should not have been uploaded" in correction
    )


def test_case_center_journey_reaches_confidential_rules_and_filing_context(
    ontario_registry: Path,
) -> None:
    scope = "issue.case-center-scope-uploads-and-deadlines"
    controls = "issue.provincial-case-center-upload-controls"
    contextual_rooms = {
        "issue.motion-public-access-and-private-hearing-routes",
        "issue.lawyer-removal-confidential-materials-and-client-service",
        "issue.disability-settlement-approval-materials-and-confidentiality",
        "issue.provincial-email-and-in-person-filing",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PRACTICE_DIRECTION_PROVISIONS,
        )

    assert {scope, controls, ISSUE_ID, *contextual_rooms} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, controls),
        (controls, PalaceRelation.PREREQUISITE_FOR, ISSUE_ID),
        *{(ISSUE_ID, PalaceRelation.AFFECTS, target) for target in contextual_rooms},
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.05.3",
        "provision.rules-7.08",
        "provision.rules-15.04",
        "provision.rules-37.11",
        *PRACTICE_DIRECTION_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {authority.authority_id for authority in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    assert authority.truncated

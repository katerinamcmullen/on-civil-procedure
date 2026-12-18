from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    RecordNotFound,
    Registry,
    RegistryQueryError,
    RegistryQueryFailure,
    build_release,
    explore_issue,
    explore_issue_journey,
    get_authority,
    search_palace,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


@pytest.mark.parametrize(
    "query",
    ("Courts of Justice Act", "Courts of Justice", "R.S.O. 1990, c. C.43"),
)
def test_palace_search_discovers_authority_ids_from_official_metadata(
    ontario_registry: Path,
    query: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, query, limit=1)
        match = result.authority_hits[0]
        assert match.authority.title == "Courts of Justice Act"
        assert match.matched_fields
        excerpt = get_authority(registry, match.authority.authority_id, limit=1)
        assert excerpt.authority == match.authority
        assert excerpt.provisions


def test_palace_authority_discovery_is_bounded_and_does_not_guess_ids(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        broad = search_palace(registry, "Rules", limit=1)
        assert len(broad.authority_hits) == 1
        assert broad.authority_hits_truncated
        assert broad.truncated

        absent = search_palace(registry, "zzzzunlistedsource")
        assert not absent.authority_hits
        assert not absent.authority_hits_truncated
        with pytest.raises(RecordNotFound):
            get_authority(registry, "authority.zzzzunlistedsource")


@pytest.mark.parametrize(
    "query", ("Fictional Clockwork Act", "Fictional Clockwork Regulation")
)
def test_missing_authority_title_does_not_return_shared_generic_words(
    ontario_registry: Path,
    query: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, query, limit=5)
        assert not result.authority_hits
        assert not result.authority_hits_truncated
        # Missing catalogue coverage does not disable ordinary content search.
        assert result.hits or result.source_hits


def test_issue_neighborhood_is_typed_cycle_safe_and_bounded(tmp_path: Path) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        neighborhood = registry.issue_neighborhood("issue.submit-score")
        assert tuple(issue.issue_id for issue in neighborhood.issues) == (
            "issue.submit-score",
            "issue.review-score",
        )
        assert {
            (edge.relation, edge.source_issue_id, edge.target_id)
            for edge in neighborhood.issue_edges
        } == {
            (
                PalaceRelation.PREREQUISITE_FOR,
                "issue.submit-score",
                "issue.review-score",
            ),
            (
                PalaceRelation.REMEDY_FOR,
                "issue.review-score",
                "issue.submit-score",
            ),
        }
        assert {item.edge.target_kind.value for item in neighborhood.attachments} == {
            "proposition",
            "provision",
            "form",
            "deadline",
        }
        assert any(
            item.record.proposition_id == "proposition.score-card-required"
            for item in neighborhood.attachments
            if item.edge.target_kind.value == "proposition"
        )
        assert not neighborhood.issues_truncated
        assert not neighborhood.linked_records_truncated
        assert not neighborhood.edges_truncated
        assert not neighborhood.frontier_issue_ids
        assert not neighborhood.edge_truncated_issue_ids

        incoming = registry.issue_neighborhood(
            "issue.submit-score",
            relations=(PalaceRelation.REMEDY_FOR,),
            direction=RelationDirection.INCOMING,
        )
        assert tuple(issue.issue_id for issue in incoming.issues) == (
            "issue.submit-score",
            "issue.review-score",
        )
        assert len(incoming.issue_edges) == 1
        assert incoming.issue_edges[0].relation is PalaceRelation.REMEDY_FOR

        bounded = registry.issue_neighborhood(
            "issue.submit-score",
            max_depth=0,
            max_linked_records=1,
        )
        assert tuple(issue.issue_id for issue in bounded.issues) == (
            "issue.submit-score",
        )
        assert bounded.issues_truncated
        assert bounded.frontier_issue_ids == ("issue.review-score",)
        assert bounded.linked_records_truncated
        assert len(bounded.attachments) == 1

        edge_bounded = registry.issue_neighborhood(
            "issue.submit-score",
            max_edges=1,
        )
        assert len(edge_bounded.issue_edges) + len(edge_bounded.attachments) <= 1
        assert edge_bounded.edges_truncated
        assert edge_bounded.edge_truncated_issue_ids

        with pytest.raises(RegistryQueryError) as caught:
            registry.issue_neighborhood("issue.submit-score", max_depth=5)
        assert caught.value.reason is RegistryQueryFailure.INVALID_BOUNDS

        with pytest.raises(RegistryQueryError) as caught_edges:
            registry.issue_neighborhood("issue.submit-score", max_edges=501)
        assert caught_edges.value.reason is RegistryQueryFailure.INVALID_BOUNDS


def test_bounded_public_packets_expose_selectable_continuations(tmp_path: Path) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        exploration = explore_issue(registry, "issue.submit-score")
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.submit-score",
                query="submit the score",
                max_adjacent_rooms=0,
            ),
        )
        journey = explore_issue_journey(
            registry,
            "issue.submit-score",
            max_depth=0,
        )

    assert tuple(item.issue_id for item in exploration.adjacent_issues) == (
        "issue.review-score",
    )
    assert not exploration.truncated
    assert not exploration.continuation_issue_ids
    assert not exploration.edge_truncated_issue_ids
    assert not exploration.grounding_truncated_issue_ids

    assert packet.truncated
    assert packet.continuation_issue_ids == ("issue.review-score",)
    assert not packet.edge_truncated_issue_ids
    assert not packet.grounding_truncated_issue_ids

    assert journey.truncated
    assert journey.continuation_issue_ids == ("issue.review-score",)
    assert not journey.edge_truncated_issue_ids
    assert not journey.grounding_truncated_issue_ids


def test_palace_search_returns_copyable_parent_rule_and_paragraph_references(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        defence = search_palace(
            registry,
            "defence after Ontario service with a timely notice of intent",
            limit=5,
        )
        factum = search_palace(
            registry,
            "long motion factum requirement and page cap",
        )
        case_center = search_palace(
            registry,
            "Provincial Case Center bundle placement",
        )
        fees = search_palace(
            registry,
            "ordinary statement of claim issuance fee",
        )
        toronto_confirmation = search_palace(
            registry,
            "Toronto motion confirmation timing",
            limit=5,
        )

    defence_room = next(
        hit
        for hit in defence.hits
        if hit.issue_id == "issue.statement-of-defence-after-service"
    )
    defence_references = {
        (item.provision_ids[0], item.pinpoint): item
        for item in defence_room.source_references
    }
    assert (
        "provision.rules-3.01",
        "3.01",
    ) in defence_references
    time_reference = defence_references[("provision.rules-3.01", "3.01")]
    assert time_reference.provision_ids == (
        "provision.rules-3.01",
        "provision.rules-3.01-1",
    )
    assert ("provision.rules-18.02", "18.02") in defence_references

    factum_room = next(
        hit
        for hit in factum.hits
        if hit.issue_id == "issue.provincial-motion-factum-requirement-and-page-cap"
    )
    factum_references = {
        (item.provision_ids[0], item.pinpoint) for item in factum_room.source_references
    }
    assert ("provision.scj-civil-pd-40", "40") in factum_references
    assert ("provision.scj-civil-pd-41", "41") in factum_references

    case_center_room = next(
        hit
        for hit in case_center.hits
        if hit.issue_id == "issue.provincial-case-center-bundle-placement"
    )
    paragraph_28 = tuple(
        item
        for item in case_center_room.source_references
        if item.source == "Consolidated Civil Provincial Practice Direction"
        and item.pinpoint == "28"
    )
    assert len(paragraph_28) == 1
    assert {
        "provision.scj-civil-pd-28-bundle-placement",
        "provision.scj-civil-pd-28-compendium-and-exhibits",
    } <= set(paragraph_28[0].provision_ids)

    fee_reference = next(
        item
        for hit in fees.hits
        for item in hit.source_references
        if "provision.oreg-293-92-1-1-1-i" in item.provision_ids
    )
    assert fee_reference.pinpoint == ("section 1 (1), paragraph 1, subparagraph i")

    confirmation_room = next(
        hit
        for hit in toronto_confirmation.hits
        if hit.issue_id == "issue.toronto-motion-confirmation-timing"
    )
    confirmation_references = {
        item.provision_ids[0]: item.pinpoint
        for item in confirmation_room.source_references
    }
    assert (
        confirmation_references["provision.scj-toronto-pd-judge-motion-confirmation"]
        == "28"
    )
    assert (
        confirmation_references[
            "provision.scj-toronto-pd-associate-judge-motion-confirmation"
        ]
        == "41(4)"
    )


def test_search_citations_preserve_paragraph_ranges_and_part_context(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry, "Toronto construction short motion booking", limit=5,
        )
        for provision_id in (
            "provision.scj-toronto-pd-construction-7-1-to-7-2-short-motion-booking",
            "provision.scj-toronto-pd-construction-7-3-to-7-4-long-and-urgent-motion-booking",
        ):
            provision = registry.provision(provision_id)
            reference = next(
                reference
                for hit in result.hits
                for reference in hit.source_references
                if provision_id in reference.provision_ids
            )
            assert reference.pinpoint == provision.pinpoint
            assert reference.citation == (
                f"{registry.authority(provision.authority_id).citation}, "
                f"{provision.pinpoint}"
            )


def test_independent_rebuilds_have_the_same_logical_runtime(tmp_path: Path) -> None:
    first = build_release(FIXTURE, tmp_path / "first")
    second = build_release(FIXTURE, tmp_path / "second")

    assert first.release_digest == second.release_digest
    assert first.registry_logical_digest == second.registry_logical_digest
    with (
        Registry.open(first.directory) as first_registry,
        Registry.open(second.directory) as second_registry,
    ):
        assert first_registry.issue("issue.submit-score") == second_registry.issue(
            "issue.submit-score"
        )
        assert first_registry.issue_neighborhood(
            "issue.submit-score"
        ) == second_registry.issue_neighborhood("issue.submit-score")
        for query in (
            "an email is enough",
            "FL-1",
            "section 2.1",
            "score-card deadline",
        ):
            assert first_registry.search(query) == second_registry.search(query)

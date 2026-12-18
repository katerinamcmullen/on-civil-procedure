from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from checks.source_search_scenarios import _fixture_source
from ontario_civil_procedure import (
    Registry,
    RegistryQueryError,
    RegistryQueryFailure,
    build_release,
    get_authority,
    search_palace,
)

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def test_weighted_search_is_literal_deterministic_and_status_visible(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        email = registry.search("an email is enough")
        assert email == registry.search("an email is enough")
        assert email.original_query == "an email is enough"
        assert email.normalized_query == "an email is enough"
        assert email.hits[0].record_id == "premise.email-is-enough"
        assert {hit.record_id for hit in email.hits} >= {
            "issue.submit-score",
            "premise.email-is-enough",
        }
        assert all(hit.matched_fields for hit in email.hits)
        assert all(hit.verification_status.value == "verified" for hit in email.hits)
        assert tuple(hit.retrieval_score for hit in email.hits) == tuple(
            sorted((hit.retrieval_score for hit in email.hits), reverse=True)
        )

        public_phrase = registry.search(
            "i can use email if staff waived the score card"
        )
        assert "premise.email-after-waiver" in {
            hit.record_id for hit in public_phrase.hits
        }

        form = registry.search("FL-1", record_kinds={"form"})
        assert tuple(hit.record_id for hit in form.hits) == ("form.score-card",)
        assert form.hits[0].coverage_status is None

        expected_discovery = {
            ("participant submits a round result", "proposition"): (
                "proposition.score-card-required"
            ),
            ("Filing League Handbook", "authority"): (
                "authority.filing-league-handbook"
            ),
            ("section 2.1", "provision"): "provision.handbook-2-1",
            ("score card submission window", "deadline"): (
                "deadline.score-card-window"
            ),
        }
        for (query, record_kind), expected_id in expected_discovery.items():
            result = registry.search(query, record_kinds={record_kind})
            assert result.hits[0].record_id == expected_id
        literal = registry.search('email OR "score" (NOT *)')
        assert literal.original_query == 'email OR "score" (NOT *)'
        assert literal.hits

        limited = registry.search("score", limit=1)
        assert len(limited.hits) == 1
        assert limited.truncated

        assert registry.search("   ").hits == ()
        assert registry.search("---").hits == ()

        bounded_long_query = " ".join(
            (*("the", "and"), *(f"word{index}" for index in range(64)))
        )
        assert registry.search(bounded_long_query).original_query == bounded_long_query

        with pytest.raises(RegistryQueryError) as caught:
            registry.search(" ".join(f"word{index}" for index in range(65)))
        assert caught.value.reason is RegistryQueryFailure.TOO_MANY_TOKENS

        with pytest.raises(RegistryQueryError) as caught_kind:
            registry.search("score", record_kinds={"unknown"})
        assert caught_kind.value.reason is RegistryQueryFailure.INVALID_RECORD_KIND

        for hostile_query in ("\x00", chr(0xD800)):
            with pytest.raises(RegistryQueryError) as caught_query:
                registry.search(hostile_query)
            assert caught_query.value.reason is RegistryQueryFailure.INVALID_QUERY


def test_search_filtering_preserves_match_evidence_and_relative_order(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    scopes = (
        {"form"},
        {"provision"},
        {"authority", "form"},
        {"issue", "proposition"},
        {"calendar"},
    )

    with Registry.open(artifacts.directory) as registry:
        for query in ("silver score", "filing filed", "score score", "zyzzyva"):
            unfiltered = registry.search(query, limit=40)
            assert not unfiltered.truncated
            for kinds in scopes:
                expected = tuple(
                    replace(hit, rank=rank)
                    for rank, hit in enumerate(
                        (hit for hit in unfiltered.hits if hit.record_kind in kinds),
                        start=1,
                    )
                )
                filtered = registry.search(query, record_kinds=kinds, limit=40)
                assert filtered.hits == expected
                assert not filtered.truncated
                limited = registry.search(query, record_kinds=kinds, limit=1)
                assert limited.hits == expected[:1]
                assert limited.truncated is (len(expected) > 1)


def test_palace_search_turns_ordinary_wording_into_source_grounded_rooms(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        result = search_palace(
            registry,
            "participant submits a round result",
        )
        direct_result = search_palace(registry, "filing league section 2.1")

    hit = result.hits[0]
    assert hit.issue_id == "issue.submit-score"
    assert "proposition.score-card-required" in {item.record_id for item in hit.matches}
    assert "proposition.score-card-required" in {
        item.proposition_id for item in hit.propositions.governing
    }
    assert tuple(form.form_number for form in hit.forms) == ("FL-1",)
    assert hit.forms[0].required_items
    source = next(
        item
        for item in hit.source_references
        if "provision.handbook-2-1" in item.provision_ids
    )
    assert source.source == "Fictional Filing League Handbook"
    assert source.pinpoint == "section 2.1"
    assert source.official_locator
    assert hit.limits
    assert not hit.grounding_truncated
    direct_room_provisions = {
        provision_id
        for room in direct_result.hits
        for reference in room.source_references
        for provision_id in reference.provision_ids
    }
    assert "provision.handbook-2-1" in direct_room_provisions
    assert "provision.handbook-2-1" not in {
        item.provision.provision_id for item in direct_result.source_hits
    }
    assert result.requested_limit == 3
    assert result.applied_limit == 3
    assert result.limit_capped is False
    assert result.legal_information_notice

    with (
        Registry.open(artifacts.directory) as registry,
        pytest.raises(RegistryQueryError) as caught,
    ):
        search_palace(registry, "   ")
    assert caught.value.reason is RegistryQueryFailure.INVALID_QUERY

    with (
        Registry.open(artifacts.directory) as registry,
        pytest.raises(RegistryQueryError) as caught_limit,
    ):
        search_palace(registry, "score", limit=6)
    assert caught_limit.value.reason is RegistryQueryFailure.INVALID_BOUNDS


def test_authority_retrieval_searches_within_one_known_source(tmp_path: Path) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    authority_id = "authority.filing-league-handbook"

    with Registry.open(artifacts.directory) as registry:
        result = get_authority(
            registry,
            authority_id,
            query="silver eligibility",
            limit=2,
        )
        empty = get_authority(
            registry,
            authority_id,
            query="unfindable zyzzyva",
            limit=2,
        )
        with pytest.raises(RegistryQueryError) as caught:
            get_authority(
                registry,
                authority_id,
                query="silver",
                provision_ids=("provision.handbook-3-6",),
            )
        with pytest.raises(RegistryQueryError) as bad_limit:
            get_authority(
                registry,
                authority_id,
                query="unfindable zyzzyva",
                limit=21,
            )

    assert result.provisions[0].provision_id == "provision.handbook-3-6"
    assert result.matched_provision_ids == ("provision.handbook-3-6",)
    assert result.provisions[1].provision_id == "provision.handbook-3-5"
    assert len(result.provisions) == 2
    assert result.truncated is True
    assert empty.provisions == ()
    assert empty.truncated is False
    assert caught.value.reason is RegistryQueryFailure.INVALID_QUERY
    assert bad_limit.value.reason is RegistryQueryFailure.INVALID_BOUNDS


def test_authority_query_uses_a_literal_non_rule_pinpoint(tmp_path: Path) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        result = get_authority(
            registry, "authority.filing-league-handbook", query=" SECTION  2.1 ",
        )
        expected = registry.provision("provision.handbook-2-1")

    assert result.provisions == (expected,)
    assert result.matched_provision_ids == (expected.provision_id,)
    assert result.truncated is False


def test_exact_pinpoint_keeps_distinct_source_records_and_bounds_them(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    original = next(
        p for p in authority["provisions"]
        if p["provision_id"] == "provision.handbook-2-1"
    )
    alternative = {
        **original,
        "provision_id": "provision.handbook-2-1-alternative",
        "official_locator": "https://example.invalid/handbook#alternative",
    }
    authority["provisions"].append(alternative)
    authority_path.write_text(yaml.safe_dump(authority), encoding="utf-8")
    artifacts = build_release(source, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        result = get_authority(
            registry, authority["authority_id"], query="section 2.1",
        )
        limited = get_authority(
            registry, authority["authority_id"], query="section 2.1", limit=1,
        )

    assert result.matched_provision_ids == (
        original["provision_id"], alternative["provision_id"],
    )
    assert len(result.provisions) == 2
    assert result.truncated is False
    assert len(limited.provisions) == 1
    assert limited.truncated is True


def test_authority_retrieval_prioritizes_recursive_context_within_limit(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    parent_ids = tuple(
        f"provision.handbook-recursive-{suffix}" for suffix in "abcd"
    )
    child_ids = tuple(f"{parent_id}-child" for parent_id in parent_ids)
    sibling_ids = tuple(f"{parent_id}-sibling" for parent_id in parent_ids)
    template = authority["provisions"][0]
    for suffix, parent_id, child_id, sibling_id in zip(
        "abcd", parent_ids, child_ids, sibling_ids, strict=True
    ):
        parent_locator = (
            f"https://example.invalid/filing-league/handbook#recursive-{suffix}"
        )
        child_text = "Orchid marker details."
        authority["provisions"].extend(
            (
                {
                    **template,
                    "provision_id": parent_id,
                    "pinpoint": f"recursive section {suffix}",
                    "official_locator": parent_locator,
                    "official_source": parent_locator,
                },
                {
                    **template,
                    "provision_id": child_id,
                    "parent_provision_id": parent_id,
                    "pinpoint": f"recursive section {suffix} (1)",
                    "text": child_text,
                    "text_sha256": sha256(child_text.encode()).hexdigest(),
                    "official_locator": f"{parent_locator}-child",
                    "official_source": f"{parent_locator}-child",
                },
                {
                    **template,
                    "provision_id": sibling_id,
                    "parent_provision_id": parent_id,
                    "pinpoint": f"recursive section {suffix} (2)",
                    "text": child_text,
                    "text_sha256": sha256(child_text.encode()).hexdigest(),
                    "official_locator": f"{parent_locator}-sibling",
                    "official_source": f"{parent_locator}-sibling",
                },
            )
        )
    authority_path.write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )
    artifacts = build_release(source, tmp_path / "release-recursive-authority")

    with Registry.open(artifacts.directory) as registry:
        limited = get_authority(
            registry,
            "authority.filing-league-handbook",
            query="orchid marker",
            limit=7,
        )
        expanded = get_authority(
            registry,
            "authority.filing-league-handbook",
            query="orchid marker",
            limit=20,
        )

    assert limited.matched_provision_ids == child_ids
    assert tuple(item.provision_id for item in limited.provisions) == (
        *child_ids,
        *parent_ids[:3],
    )
    assert limited.truncated is True
    assert tuple(item.provision_id for item in expanded.provisions[:12]) == (
        *child_ids,
        *sibling_ids,
        *parent_ids,
    )
    assert len(expanded.provisions) <= 20
    assert expanded.truncated is True


def test_authority_retrieval_preserves_exact_recursive_match(
    ontario_registry: Path,
) -> None:
    child_id = "provision.scj-civil-pd-78-carriage-model-order"
    root_id = "provision.scj-civil-pd-78"

    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            "authority.scj-consolidated-civil-provincial-practice-direction",
            query="model order carriage",
            limit=5,
        )

    assert result.provisions[0].provision_id == child_id
    assert result.matched_provision_ids[0] == child_id
    assert root_id in {item.provision_id for item in result.provisions}


def test_recursive_legal_leaves_are_searchable(
    ontario_registry: Path,
) -> None:
    rules_clause = "provision.rules-1.03.subrule-1.definition-holiday.clause-a"
    ccaa_paragraph = (
        "provision.companies-creditors-arrangement-act.section-23."
        "subsection-1.paragraph-f"
    )

    with Registry.open(ontario_registry) as registry:
        rules = registry.search(
            "any Saturday or Sunday",
            record_kinds={"provision"},
            limit=20,
        )
        ccaa = get_authority(
            registry,
            "authority.companies-creditors-arrangement-act",
            query=(
                "file with the Superintendent of Bankruptcy a copy of the "
                "documents specified in the regulations"
            ),
            limit=5,
        )

    assert rules_clause in {hit.record_id for hit in rules.hits}
    assert ccaa.matched_provision_ids[0] == ccaa_paragraph


def test_palace_search_keeps_single_term_source_results(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, "calendly", limit=2)

    assert len(result.source_hits) == 2

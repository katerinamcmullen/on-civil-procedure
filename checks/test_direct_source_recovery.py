from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from checks.source_search_scenarios import (
    _add_civil_pretrial_terms,
    _add_division_fee_row,
    _add_division_fee_schedule,
    _add_exact_locator_scenario,
    _assert_unchanged_prefix,
    _crowd_global_source_candidates,
    _fixture_source,
    _ground_division_fee_provision,
    _ground_division_fee_schedule,
    _ground_provisions,
    _grounded_ids,
    _record_ids,
    _source_ids,
    _source_results_by_limit,
)
from ontario_civil_procedure import (
    Registry,
    build_release,
    search_palace,
)


def test_palace_recovers_complete_civil_pretrial_terminology_privately(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_civil_pretrial_terms(source)
    _crowd_global_source_candidates(
        source,
        terms=(
            "fictional scheduling directory alpha beta gamma delta civil pre "
            "trial cvpt compare listing later epsilon criminal"
        ),
        in_text=True,
    )
    artifacts = build_release(source, tmp_path / "release")
    acronym_id = "provision.fictional-court-event-alpha-cvpts"
    phrase_id = "provision.fictional-court-event-beta-civil-pretrial"
    gamma_id = "provision.fictional-court-event-gamma-cvpts"
    delta_id = "provision.fictional-court-event-delta-civil-pretrial"
    criminal_id = "provision.fictional-court-event-epsilon-criminal-pretrial"
    phrase_queries = (
        "Fictional Scheduling Directory: for an Alpha civil pre-trial, compare "
        "the later Gamma listing.",
        "Fictional Scheduling Directory: for an Alpha civil pre-trials, compare "
        "the later Gamma listing.",
        "Fictional Scheduling Directory: for an Alpha civil pretrial, compare "
        "the later Gamma listing.",
        "Fictional Scheduling Directory: for an Alpha civil pretrials, compare "
        "the later Gamma listing.",
    )
    acronym_queries = (
        "Fictional Scheduling Directory: for a Beta CVPT, compare the later "
        "Delta listing.",
        "Fictional Scheduling Directory: for a Beta CVPTs, compare the later "
        "Delta listing.",
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            phrase_queries[0], record_kinds={"provision"}, limit=5
        )
        phrase_results = tuple(
            search_palace(registry, query, limit=5) for query in phrase_queries
        )
        acronym_results = tuple(
            search_palace(registry, query, limit=5) for query in acronym_queries
        )
        reversed_clause = search_palace(
            registry,
            "Compare the later Gamma listing; for an Alpha civil pre-trial in "
            "the Fictional Scheduling Directory, which entry applies?",
            limit=5,
        )
        no_title_identity = search_palace(
            registry,
            "For an Alpha civil pre-trial, compare the later Gamma listing.",
            limit=5,
        )
        no_discriminator = search_palace(
            registry,
            "Fictional Scheduling Directory beta delta later compare listing: "
            "what applies to a civil pre-trial?",
            limit=5,
        )
        non_civil = search_palace(
            registry,
            "Fictional Scheduling Directory alpha beta gamma delta civil "
            "criminal pre-trial compare listing later",
            limit=5,
        )
        criminal_candidate = search_palace(
            registry,
            "Fictional Scheduling Directory: for an Epsilon CVPT, compare "
            "the later Beta listing.",
            limit=5,
        )
        non_adjacent = search_palace(
            registry,
            "Fictional Scheduling Directory alpha beta gamma delta civil "
            "scheduling before the pre-trial compare listing later",
            limit=5,
        )
        tied = search_palace(
            registry,
            "Fictional Scheduling Directory beta delta listing later compare "
            "Alpha civil pre-trial Gamma",
            limit=5,
        )

    assert all(acronym_id in _source_ids(result) for result in phrase_results)
    assert all(phrase_id in _source_ids(result) for result in acronym_results)
    assert _source_ids(phrase_results[0])[:3] == _record_ids(ordinary)[:3]
    assert acronym_id not in _record_ids(ordinary)
    assert acronym_id in _source_ids(reversed_clause)
    for result in (
        no_title_identity,
        no_discriminator,
        non_civil,
        non_adjacent,
    ):
        assert acronym_id not in _source_ids(result)
    assert {acronym_id, gamma_id}.isdisjoint(_source_ids(tied))
    assert all(delta_id not in _source_ids(result) for result in acronym_results)
    assert criminal_id not in _source_ids(criminal_candidate)


def test_palace_compares_civil_pretrial_context_within_each_authority(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_civil_pretrial_terms(source)
    _crowd_global_source_candidates(
        source,
        terms=(
            "fictional scheduling directory fictional booking directory civil "
            "pre trial contact compare later zeta theta listing"
        ),
        in_text=True,
    )
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "Fictional Scheduling Directory and Fictional Booking Directory: "
        "Alpha civil pre-trial contact; compare later Zeta and Theta listings."
    )
    alpha_id = "provision.fictional-court-event-alpha-cvpts"
    gamma_id = "provision.fictional-court-event-gamma-cvpts"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=40)
        result = search_palace(registry, query, limit=5)

    ordinary_ids = set(_record_ids(ordinary))
    assert alpha_id in ordinary_ids
    assert gamma_id not in ordinary_ids
    assert gamma_id not in _source_ids(result)


def test_palace_source_selection_can_recover_one_supported_missing_authority(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source)
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule entry fee silver amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        results = _source_results_by_limit(registry, query)
        repeated = search_palace(registry, query, limit=5)
        partial_query = "registration entries fee silver"
        partial_ordinary = registry.search(
            partial_query,
            record_kinds={"provision"},
            limit=5,
        )
        partial = search_palace(registry, partial_query, limit=5)
        title_only_query = "registration schedule Division Fee Schedule"
        title_only_ordinary = registry.search(
            title_only_query,
            record_kinds={"provision"},
            limit=5,
        )
        title_only = search_palace(registry, title_only_query, limit=5)

    ordinary_ids = _record_ids(ordinary)
    promoted_id = "provision.division-fee-silver"
    assert ordinary_ids[5] == promoted_id
    _assert_unchanged_prefix(results, ordinary_ids)
    assert _source_ids(results[4]) == (
        *ordinary_ids[:3],
        promoted_id,
    )
    selected_five = results[5].source_hits
    selected_ids = _source_ids(results[5])
    assert selected_ids == (*ordinary_ids[:4], promoted_id)
    ordinary_scores = {hit.record_id: hit.retrieval_score for hit in ordinary.hits}
    assert tuple(hit.retrieval_score for hit in selected_five) == tuple(
        ordinary_scores[record_id] for record_id in selected_ids
    )
    assert tuple(hit.rank for hit in selected_five) == (1, 2, 3, 4, 5)
    assert results[5].source_hits_truncated
    assert repeated == results[5]
    assert _source_ids(partial) == _record_ids(partial_ordinary)
    assert _source_ids(title_only) == _record_ids(title_only_ordinary)


def test_palace_bounds_grounded_source_evidence_across_ranked_rooms(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _crowd_global_source_candidates(source, count=25, in_text=True)
    grounded_ids = tuple(
        f"provision.handbook-crowd-{index:02d}" for index in range(25)
    )
    _ground_provisions(source, grounded_ids)
    artifacts = build_release(source, tmp_path / "release-grounded-evidence")

    with Registry.open(artifacts.directory) as registry:
        result = search_palace(
            registry,
            "participant submit score registration schedule division fee crowd 24",
            limit=5,
        )

    returned_ids = {
        provision.provision_id
        for source_group in result.grounded_sources
        for provision in source_group.provisions
    }
    recoverable_ids = returned_ids | set(_source_ids(result))
    omitted_ids = set(grounded_ids) - returned_ids
    assert len(returned_ids) == 20
    assert returned_ids <= {*grounded_ids, "provision.handbook-2-1"}
    assert omitted_ids
    assert omitted_ids & recoverable_ids
    assert result.grounded_sources_truncated


def test_palace_source_selection_recovers_a_supported_authority_below_forty(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Silver eligibility amount.")
    _add_division_fee_row(source, suffix="bronze", text="Silver amount.")
    _crowd_global_source_candidates(source)
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule Division Fee Schedule silver eligibility amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            query,
            record_kinds={"provision"},
            limit=40,
        )
        results = _source_results_by_limit(registry, query)
        repeated = search_palace(registry, query, limit=5)
        title_only_query = "registration schedule Division Fee Schedule"
        title_only_ordinary = registry.search(
            title_only_query,
            record_kinds={"provision"},
            limit=5,
        )
        title_only = search_palace(registry, title_only_query, limit=5)
        framed_query = (
            "According to the Division Fee Schedule's provisions, identify "
            "registration schedule silver eligibility amount."
        )
        framed_ordinary = registry.search(
            framed_query,
            record_kinds={"provision"},
            limit=5,
        )
        framed = search_palace(registry, framed_query, limit=5)

    target_id = "provision.division-fee-silver"
    ordinary_ids = _record_ids(ordinary)
    assert ordinary.truncated
    assert len(ordinary_ids) == 40
    assert target_id not in ordinary_ids
    _assert_unchanged_prefix(results, ordinary_ids)
    for limit in (4, 5):
        source_hits = results[limit].source_hits
        assert len(source_hits) == limit
        assert target_id in _source_ids(results[limit])
        assert tuple(hit.rank for hit in source_hits) == tuple(range(1, limit + 1))
        assert results[limit].source_hits_truncated
    assert repeated == results[5]
    assert _source_ids(title_only) == _record_ids(title_only_ordinary)
    assert _source_ids(framed) == _record_ids(framed_ordinary)


def test_palace_source_selection_recovers_one_exact_textless_locator(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    statement = (
        "North written consent motions and applications are presumptively heard "
        "in writing after filed confirmation and verified notice."
    )
    target_id = _add_exact_locator_scenario(
        source,
        key="north-written",
        place="North",
        issue_name="North written consent motions and applications",
        statement=statement,
    )[0]
    _crowd_global_source_candidates(source, terms=statement)
    artifacts = build_release(source, tmp_path / "release")
    query = statement

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=40)
        results = _source_results_by_limit(registry, query)
        repeated = search_palace(registry, query, limit=5)
        locator = registry.provision(target_id)
        missing_authority_identity = search_palace(
            registry,
            "Presumptively heard after filed confirmation and verified notice.",
            limit=5,
        )
        missing_issue_identity = search_palace(
            registry,
            "North Region presumptively heard after filed confirmation and "
            "verified notice.",
            limit=5,
        )

    ordinary_ids = _record_ids(ordinary)
    assert len(ordinary_ids) == 40
    assert target_id not in ordinary_ids
    _assert_unchanged_prefix(results, ordinary_ids)
    for limit in (4, 5):
        selected = results[limit].source_hits
        selected_ids = _source_ids(results[limit])
        assert selected_ids[:3] == ordinary_ids[:3]
        assert target_id in selected_ids[3:]
        assert tuple(hit.rank for hit in selected) == tuple(range(1, limit + 1))
        assert results[limit].source_hits_truncated
    target_hit = next(
        hit for hit in results[5].source_hits if hit.provision.provision_id == target_id
    )
    assert target_hit.matched_fields == ("context",)
    assert locator.text is None
    assert repeated == results[5]
    assert target_id not in _source_ids(missing_authority_identity)
    assert target_id not in _source_ids(missing_issue_identity)


@pytest.mark.parametrize(
    ("label", "authority_kind", "anchor_count"),
    (
        ("multi-anchor", "practice_direction", 2),
        ("rules", "rules", 1),
        ("regulation", "regulation", 1),
    ),
)
def test_palace_source_selection_refuses_unsupported_locator_shortcuts(
    tmp_path: Path,
    label: str,
    authority_kind: str,
    anchor_count: int,
) -> None:
    source = _fixture_source(tmp_path, f"source-{label}")
    statement = (
        "Harbour urgent review records require signed routing confirmation, "
        "verified notice, and a scheduled attendance."
    )
    target_ids = _add_exact_locator_scenario(
        source,
        key=f"harbour-{label}",
        place="Harbour",
        issue_name="Harbour urgent review records and routing",
        statement=statement,
        authority_kind=authority_kind,
        anchor_count=anchor_count,
    )
    _crowd_global_source_candidates(source, terms=statement)
    artifacts = build_release(source, tmp_path / f"release-{label}")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(statement, record_kinds={"provision"}, limit=5)
        result = search_palace(registry, statement, limit=5)

    assert set(target_ids).isdisjoint(_record_ids(ordinary))
    assert _source_ids(result) == _record_ids(ordinary)


def test_palace_source_selection_abstains_on_tied_exact_locators(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    statement = (
        "Cedar scheduling records require participant names, verified notices, "
        "filing dates, and confirmation details."
    )
    target_ids = _add_exact_locator_scenario(
        source,
        key="cedar-tie",
        place="Cedar",
        issue_name="Cedar scheduling records and confirmation details",
        statement=statement,
        competing_statements=(
            f"{statement} Alpha route.",
            f"{statement} Bravo route.",
        ),
    )
    _crowd_global_source_candidates(source, terms=statement)
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(statement, record_kinds={"provision"}, limit=5)
        result = search_palace(registry, statement, limit=5)
        repeated = search_palace(registry, statement, limit=5)

    assert set(target_ids).isdisjoint(_record_ids(ordinary))
    assert _source_ids(result) == _record_ids(ordinary)
    assert repeated == result


def test_palace_source_selection_rejects_overbroad_locator_membership(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    statement = (
        "Pine scheduling records require participant names, verified notices, "
        "filing dates, and confirmation details."
    )
    target_id = _add_exact_locator_scenario(
        source,
        key="pine-membership",
        place="Pine",
        issue_name="Pine scheduling records and confirmation details",
        statement=statement,
    )[0]
    extra_issue_ids = []
    for index in range(8):
        issue_id = f"issue.pine-membership-extra-{index:02d}"
        extra_issue_ids.append(issue_id)
        issue = {
            "issue_id": issue_id,
            "name": f"Unrelated fictional membership {index}",
            "scope": "An unrelated fictional procedure.",
            "stages": ["locating a fictional procedure"],
            "postures": ["the fictional procedure may apply"],
            "factual_forks": [f"Synthetic membership branch {index}."],
            "edges": [],
            "completeness_items": ["Synthetic membership coverage."],
            "limits": ["This room contains no legal information."],
            "coverage": "reviewed",
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": "https://example.invalid/pine-membership",
        }
        (source / "palace" / f"pine-membership-extra-{index:02d}.yaml").write_text(
            yaml.safe_dump(issue, sort_keys=False),
            encoding="utf-8",
        )
    proposition_path = source / "propositions" / "locator-pine-membership-00.yaml"
    proposition = yaml.safe_load(proposition_path.read_text(encoding="utf-8"))
    proposition["issue_ids"].extend(extra_issue_ids)
    proposition_path.write_text(
        yaml.safe_dump(proposition, sort_keys=False),
        encoding="utf-8",
    )
    _crowd_global_source_candidates(source, terms=statement)
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(statement, record_kinds={"provision"}, limit=5)
        result = search_palace(registry, statement, limit=5)

    grounded_ids = _grounded_ids(result)
    assert target_id not in grounded_ids
    assert _source_ids(result) == _record_ids(ordinary)


def test_palace_source_selection_prefers_the_specific_regional_identity(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    central_statement = (
        "Central East scheduling records require participant names, verified "
        "notices, filing dates, and confirmation details."
    )
    central_id = _add_exact_locator_scenario(
        source,
        key="central-east-specific",
        place="Central East",
        issue_name="Central East scheduling records and confirmation details",
        statement=central_statement,
    )[0]
    east_statement = (
        "East scheduling records require participant names, verified notices, "
        "filing dates, and confirmation details."
    )
    east_id = _add_exact_locator_scenario(
        source,
        key="east-broad",
        place="East",
        issue_name="East scheduling records and confirmation details",
        statement=east_statement,
        crowd_count=0,
    )[0]
    _crowd_global_source_candidates(source, terms=central_statement)
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            central_statement,
            record_kinds={"provision"},
            limit=40,
        )
        result = search_palace(registry, central_statement, limit=5)

    assert {central_id, east_id}.isdisjoint(_record_ids(ordinary))
    selected_ids = set(_source_ids(result))
    assert central_id in selected_ids
    assert east_id not in selected_ids


def test_palace_source_selection_keeps_authority_local_precedence(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    statement = (
        "Lake Region scheduling records require participant names, verified "
        "notices, filing dates, and confirmation details."
    )
    locator_id = _add_exact_locator_scenario(
        source,
        key="lake-precedence",
        place="Lake",
        issue_name="Lake scheduling records and confirmation details",
        statement=statement,
    )[0]
    authority_path = source / "authorities" / "lake-precedence-direction.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    local_id = "provision.lake-precedence-direction-local"
    authority["provisions"].append(
        {
            "provision_id": local_id,
            "authority_id": "authority.lake-precedence-direction",
            "pinpoint": ("Part B, participant names filing dates confirmation details"),
            "official_locator": (
                "https://example.invalid/lake-precedence-direction#paragraph-20"
            ),
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (
                "https://example.invalid/lake-precedence-direction#paragraph-20"
            ),
        }
    )
    authority_path.write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )
    _crowd_global_source_candidates(
        source,
        terms=statement,
        count=205,
        in_text=True,
    )
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(statement, record_kinds={"provision"}, limit=40)
        result = search_palace(registry, statement, limit=5)

    assert {locator_id, local_id}.isdisjoint(_record_ids(ordinary))
    selected_ids = set(_source_ids(result))
    assert local_id in selected_ids
    assert locator_id not in selected_ids


def test_palace_source_selection_abstains_on_a_tied_local_pair_below_forty(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        text="In a civil action, on filing one notice of appearance.",
    )
    _add_division_fee_row(
        source,
        suffix="bronze",
        text=("In an estate matter, for a notice of appearance, including filing."),
    )
    _crowd_global_source_candidates(
        source,
        terms=(
            "registration schedule division fee notice appearance filing one "
            "civil action estate matter"
        ),
    )
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule Division Fee Schedule notice appearance filing one"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            query,
            record_kinds={"provision"},
            limit=5,
        )
        result = search_palace(registry, query, limit=5)
        civil = search_palace(registry, f"{query} civil action", limit=5)
        estate = search_palace(registry, f"{query} estate matter", limit=5)

    local_ids = {
        "provision.division-fee-silver",
        "provision.division-fee-bronze",
    }
    assert local_ids.isdisjoint(_record_ids(ordinary))
    assert _source_ids(result) == _record_ids(ordinary)
    assert "provision.division-fee-silver" in _source_ids(civil)
    assert "provision.division-fee-bronze" in _source_ids(estate)
    assert result.source_hits_truncated


def test_palace_source_selection_keeps_tied_local_rows_out_of_the_prefix(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    pinpoint = "silver eligibility amount"
    text = "Administrative background."
    _add_division_fee_schedule(source, pinpoint=pinpoint, text=text)
    _add_division_fee_row(
        source,
        suffix="bronze",
        pinpoint=pinpoint,
        text=text,
    )
    _crowd_global_source_candidates(source, count=205, in_text=True)
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule Division Fee Schedule silver eligibility amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            query,
            record_kinds={"provision"},
            limit=5,
        )
        result = search_palace(registry, query, limit=5)

    local_ids = {
        "provision.division-fee-silver",
        "provision.division-fee-bronze",
    }
    assert local_ids.isdisjoint(_record_ids(ordinary))
    assert _source_ids(result) == _record_ids(ordinary)
    assert result.source_hits_truncated


def test_palace_source_selection_keeps_the_global_prefix_for_a_local_gain(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    text = "Administrative background."
    _add_division_fee_schedule(
        source,
        pinpoint="silver eligibility amount",
        text=text,
    )
    _add_division_fee_row(
        source,
        suffix="bronze",
        pinpoint="silver amount",
        text=text,
    )
    _crowd_global_source_candidates(source, count=205, in_text=True)
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule Division Fee Schedule silver eligibility amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            query,
            record_kinds={"provision"},
            limit=5,
        )
        result = search_palace(registry, query, limit=5)

    target_id = "provision.division-fee-silver"
    selected_ids = _source_ids(result)
    assert selected_ids[:3] == _record_ids(ordinary)[:3]
    assert target_id in selected_ids[3:]
    assert result.source_hits_truncated


def test_palace_source_selection_refills_after_a_tied_local_abstention(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    pinpoint = "silver eligibility amount"
    text = "Administrative background."
    _add_division_fee_schedule(source, pinpoint=pinpoint, text=text)
    _add_division_fee_row(
        source,
        suffix="bronze",
        pinpoint=pinpoint,
        text=text,
    )
    _crowd_global_source_candidates(source, count=205, in_text=True)
    _ground_provisions(
        source,
        tuple(f"provision.handbook-crowd-{index:02d}" for index in range(34)),
    )
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "participant submit score registration schedule Division Fee Schedule "
        "silver eligibility amount"
    )

    with Registry.open(artifacts.directory) as registry:
        result = search_palace(registry, query, limit=5)

    local_ids = {
        "provision.division-fee-silver",
        "provision.division-fee-bronze",
    }
    selected_ids = set(_source_ids(result))
    assert len(result.source_hits) == 5
    assert local_ids.isdisjoint(selected_ids)
    assert result.source_hits_truncated


def test_palace_source_selection_builds_its_prefix_and_refill_after_grounding(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    text = "Administrative background."
    _add_division_fee_schedule(
        source,
        pinpoint="silver eligibility amount",
        text=text,
    )
    _add_division_fee_row(
        source,
        suffix="bronze",
        pinpoint="silver amount",
        text=text,
    )
    _crowd_global_source_candidates(source, count=205, in_text=True)
    probe = build_release(source, tmp_path / "release-probe")
    query = (
        "participant submit score registration schedule Division Fee Schedule "
        "silver eligibility amount"
    )

    with Registry.open(probe.directory) as registry:
        ordinary = registry.search(
            query,
            record_kinds={"provision"},
            limit=40,
        )

    ordinary_ids = _record_ids(ordinary)
    target_id = "provision.division-fee-silver"
    assert len(ordinary_ids) == 40
    assert target_id not in ordinary_ids

    _ground_provisions(source, ordinary_ids[:3])
    grounded_release = build_release(source, tmp_path / "release-grounded")
    with Registry.open(grounded_release.directory) as registry:
        grounded = search_palace(registry, query, limit=5)

    grounded_ids = _grounded_ids(grounded)
    grounded_source_ids = _source_ids(grounded)
    assert set(ordinary_ids[:3]) <= grounded_ids
    assert grounded_source_ids[:3] == ordinary_ids[3:6]
    assert target_id in grounded_source_ids[3:]

    _ground_provisions(source, ordinary_ids[3:36])
    refill_release = build_release(source, tmp_path / "release-refill")
    with Registry.open(refill_release.directory) as registry:
        refill = search_palace(registry, query, limit=5)

    refill_ids = _source_ids(refill)
    typed_refill_ids = {
        provision.provision_id
        for source_group in refill.grounded_sources
        for provision in source_group.provisions
    }
    untyped_ordinary_ids = tuple(
        provision_id
        for provision_id in ordinary_ids
        if provision_id not in typed_refill_ids
    )
    assert len(refill_ids) == 5
    assert refill_ids[:3] == untyped_ordinary_ids[:3]
    assert set(refill_ids) == {*untyped_ordinary_ids[:4], target_id}
    assert refill.source_hits_truncated


def test_palace_source_selection_skips_an_exact_grounded_provision_below_forty(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Silver eligibility amount.")
    _ground_division_fee_schedule(source)
    _crowd_global_source_candidates(source)
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "participant submit score registration schedule Division Fee Schedule "
        "silver eligibility amount"
    )

    with Registry.open(artifacts.directory) as registry:
        result = search_palace(registry, query, limit=5)

    target_id = "provision.division-fee-silver"
    grounded_ids = _grounded_ids(result)
    assert target_id in grounded_ids
    assert target_id not in _source_ids(result)
    assert result.source_hits_truncated


def test_palace_source_selection_can_recover_an_ungrounded_sibling_below_forty(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Silver eligibility amount.")
    _add_division_fee_row(source, suffix="bronze", text="Silver amount.")
    _ground_division_fee_provision(
        source,
        "provision.division-fee-bronze",
    )
    _crowd_global_source_candidates(source)
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "participant submit score registration schedule Division Fee Schedule "
        "silver eligibility amount"
    )

    with Registry.open(artifacts.directory) as registry:
        result = search_palace(registry, query, limit=5)

    target_id = "provision.division-fee-silver"
    grounded_ids = _grounded_ids(result)
    assert "provision.division-fee-bronze" in grounded_ids
    assert target_id in _source_ids(result)
    assert result.source_hits_truncated

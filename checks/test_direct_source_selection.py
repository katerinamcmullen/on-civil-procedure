from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from checks.source_search_scenarios import (
    _add_division_fee_schedule,
    _assert_division_source_selection,
    _assert_unchanged_prefix,
    _fixture_source,
    _ground_division_fee_schedule,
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

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


@pytest.mark.parametrize("parent_kind", (
    "complete", "locator", "own_text", "different_date", "same_status",
    "different_status", "different_rule_status", "inherited_status",
))
def test_search_reuses_only_text_actually_covered_by_a_returned_ancestor(
    tmp_path: Path, parent_kind: str,
) -> None:
    source = _fixture_source(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"
    authority = yaml.safe_load(authority_path.read_text())
    parent = authority["provisions"][0]
    catalog = {
        "order": 1, "rule_number": "2", "rule_title": "Synthetic registration",
        "rule_status": "in_force",
        "rule_official_locator": "https://example.invalid/handbook#two",
        "title": "Synthetic registration provision", "status": "in_force",
    }
    if parent_kind in {
        "same_status", "different_status", "different_rule_status", "inherited_status",
    }:
        parent["catalog"] = catalog
    child_text = "Orchid registration details."
    grandchild_text = "Orchid entry requirements."
    if parent_kind != "locator":
        parent["text"] = (
            f"Registration provisions. {child_text} {grandchild_text}"
            if parent_kind != "own_text" else "Registration provisions."
        )
        parent["text_sha256"] = sha256(parent["text"].encode()).hexdigest()
    child_ids = ("provision.orchid-child", "provision.orchid-grandchild")
    for identifier, parent_id, text in (
        (child_ids[0], parent["provision_id"], child_text),
        (child_ids[1], child_ids[0], grandchild_text),
        ("provision.orchid-display", None, child_text),
    ):
        record = {
            **parent, "provision_id": identifier, "pinpoint": identifier,
            "text": text, "text_sha256": sha256(text.encode()).hexdigest(),
            "official_locator": f"https://example.invalid/handbook#{identifier}",
        }
        if parent_id:
            record["parent_provision_id"] = parent_id
            if parent_kind == "different_date":
                record["effective_on"] = "2026-02-01"
            elif parent_kind == "different_status":
                record["catalog"] = {**catalog, "status": "revoked"}
            elif parent_kind == "different_rule_status":
                record["catalog"] = {
                    **catalog, "rule_number": "3", "rule_status": "revoked",
                }
            elif parent_kind == "inherited_status":
                record.pop("catalog", None)
        authority["provisions"].append(record)
    authority_path.write_text(yaml.safe_dump(authority, sort_keys=False))
    room_path = source / "palace" / "submit-score.yaml"
    room = yaml.safe_load(room_path.read_text())
    room["aliases"].append("orchid")
    room_path.write_text(yaml.safe_dump(room, sort_keys=False))
    artifacts = build_release(source, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        result = search_palace(registry, "orchid", limit=3)
        assert parent["provision_id"] in {
            p.provision_id for s in result.grounded_sources for p in s.provisions
        }
        source_ids = _source_ids(result)
        if parent_kind in {"complete", "same_status", "inherited_status"}:
            assert not set(child_ids).intersection(source_ids)
            assert _source_ids(search_palace(registry, "orchid", limit=1)) == (
                "provision.orchid-display",
            )
        else:
            assert set(child_ids) <= set(source_ids)
        assert "provision.orchid-display" in source_ids
        assert all(hit.source_reference.official_locator for hit in result.source_hits)


def test_palace_source_selection_covers_a_missing_source_facet_within_bounds(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    query = "registration schedule silver eligibility"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        results = _source_results_by_limit(registry, query)
        repeated = search_palace(registry, query, limit=5)

    ordinary_ids = _record_ids(ordinary)
    assert ordinary_ids[5] == "provision.handbook-3-6"
    _assert_unchanged_prefix(results, ordinary_ids)
    assert _source_ids(results[4]) == (
        *ordinary_ids[:3],
        "provision.handbook-3-6",
    )
    selected_five = results[5].source_hits
    selected_ids = _source_ids(results[5])
    assert selected_ids == (*ordinary_ids[:4], "provision.handbook-3-6")
    assert tuple(hit.rank for hit in selected_five) == (1, 2, 3, 4, 5)
    ordinary_scores = {hit.record_id: hit.retrieval_score for hit in ordinary.hits}
    assert tuple(hit.retrieval_score for hit in selected_five) == tuple(
        ordinary_scores[record_id] for record_id in selected_ids
    )
    assert results[5].source_hits_truncated
    assert repeated == results[5]


def test_palace_source_selection_preserves_public_relevance_and_representation(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            "registration schedule magenta",
            record_kinds={"provision"},
            limit=5,
        )
        no_false_facet = search_palace(
            registry,
            "registration schedule magenta",
            limit=5,
        )
        coordinated = search_palace(
            registry,
            "blue registration and gold routing",
            limit=4,
        )
        ordinary_relational = registry.search(
            "registration schedule between",
            record_kinds={"provision"},
            limit=10,
        )
        nonrelational = search_palace(
            registry,
            "registration schedule",
            limit=4,
        )
        relational = search_palace(
            registry,
            "registration schedule between",
            limit=4,
        )
        source_framed_query = (
            "According to the Fictional Filing League Handbook's provisions, "
            "identify the registration schedule."
        )
        ordinary_source_framed = registry.search(
            source_framed_query,
            record_kinds={"provision"},
            limit=5,
        )
        source_framed = search_palace(
            registry,
            source_framed_query,
            limit=5,
        )
        unframed_source_terms = search_palace(
            registry,
            "fictional filing league handbook 2026 edition registration schedule",
            limit=4,
        )
        unicode_result = search_palace(registry, "Montréal gold routing", limit=5)
        pinpoint_result = search_palace(
            registry,
            "section 3.1 blue registration",
            limit=5,
        )
        form_result = search_palace(
            registry,
            "Form FL-1 official score card download",
            limit=5,
        )
        grounded_result = search_palace(
            registry,
            "filing league section 2.1",
            limit=3,
        )

    assert _source_ids(no_false_facet) == _record_ids(ordinary)
    assert no_false_facet.source_hits_truncated
    coordinated_ids = set(_source_ids(coordinated))
    assert "provision.handbook-3-7" in coordinated_ids
    assert "provision.handbook-3-9" not in coordinated_ids
    assert "provision.handbook-3-10" not in _source_ids(nonrelational)
    assert ordinary_relational.hits[5].record_id == "provision.handbook-3-10"
    assert "provision.handbook-3-10" in _source_ids(relational)
    assert _source_ids(source_framed) == _record_ids(ordinary_source_framed)
    assert "provision.handbook-3-11" in _source_ids(unframed_source_terms)
    assert unicode_result.source_hits[0].provision.provision_id == (
        "provision.handbook-3-7"
    )
    assert not unicode_result.source_hits_truncated
    assert pinpoint_result.source_hits[0].provision.provision_id == (
        "provision.handbook-3-1"
    )
    assert any(
        form.form_number == "FL-1" for room in form_result.hits for form in room.forms
    )
    assert "provision.handbook-3-8" in _source_ids(form_result)
    assert not form_result.source_hits_truncated
    grounded_ids = _grounded_ids(grounded_result)
    assert "provision.handbook-2-1" in grounded_ids
    assert "provision.handbook-2-1" not in _source_ids(grounded_result)
    assert len(grounded_result.source_hits) == 3
    assert grounded_result.source_hits_truncated


def test_palace_source_selection_does_not_treat_citation_as_title_support(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        text=(
            "Unrelated administrative processing review notices records. Silver amount."
        ),
    )
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule entry fictional 2026 silver amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id not in _source_ids(result)


def test_palace_source_selection_treats_authority_kind_as_title_grammar(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, title="Allocation Act")
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule entry allocation eligibility silver amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert promoted_id in _source_ids(result)


def test_palace_source_selection_requires_substantive_title_identity(
    tmp_path: Path,
) -> None:
    grammatical_query = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, what entry "
        "deadline amount in silver applies at filing for review?"
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-grammar",
        title=(
            "Practice Direction Concerning Civil Appeals at the Court of "
            "Appeal for Ontario"
        ),
        text="Entry deadline amount silver review.",
        rejected_queries=(
            grammatical_query,
            (
                "For registration schedule entries one, two, three, four, and "
                "five in the blue section of the fictional Filing League "
                "Handbook, what Ontario civil court practice sets the entry "
                "deadline amount in silver for review?"
            ),
            (
                "For registration schedule entries one, two, three, four, and "
                "five in the blue section of the fictional Filing League "
                "Handbook, what Ontario civil court practice direction sets "
                "the entry deadline amount in silver for review?"
            ),
        ),
    )
    named_source_query = (
        "For registration entries in the Filing League Handbook, locate the "
        "Practice Direction Concerning Civil Appeals at the Court of Appeal "
        "for Ontario entry deadline amount silver."
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-subject",
        title=(
            "Practice Direction Concerning Civil Appeals at the Court of "
            "Appeal for Ontario"
        ),
        text="Entry deadline amount silver.",
        selected_queries=(
            named_source_query,
            (
                "For registration entries in the Filing League Handbook, "
                "locate the Court of Appeal civil practice direction entry "
                "deadline amount silver."
            ),
        ),
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-request-words",
        title="Official Source About Filing",
        text="Entry deadline amount silver.",
        selected_queries=(
            "For registration entries in the Filing League Handbook, locate "
            "the Official Source About Filing entry deadline amount silver.",
        ),
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-request-porter",
        title="Superior Court of Justice Daily Court Lists guidance",
        text="Entry deadline amount silver.",
        selected_queries=(
            "For registration entries in the Filing League Handbook, locate "
            "the Superior Court of Justice Daily Court Lists guidance entry "
            "deadline amount silver.",
        ),
        rejected_queries=(
            "For a daily registration entry in the Filing League Handbook, "
            "what entry deadline amount silver applies?",
        ),
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-context",
        title="Superior Court of Justice and Court of Appeal — Fees",
        text="Entry deadline amount silver.",
        selected_queries=(
            "For registration schedule entries one, two, three, four, and five "
            "in the blue section of the fictional Filing League Handbook, what "
            "Superior Court fee sets the entry deadline amount in silver?",
        ),
    )


def test_palace_source_selection_requires_substantive_candidate_evidence(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        text=(
            "A charge exists because it had been listed, was being reviewed, "
            "and did apply whether filed under this source."
        ),
    )
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        for word in (
            "also",
            "because",
            "been",
            "being",
            "did",
            "had",
            "however",
            "still",
            "therefore",
            "under",
            "whether",
        ):
            query = f"registration schedule fee {word}"
            ordinary = registry.search(
                query,
                record_kinds={"provision"},
                limit=10,
            )
            result = search_palace(registry, query, limit=5)
            assert ordinary.hits[5].record_id == "provision.division-fee-silver"
            assert _source_ids(result) == _record_ids(ordinary)[:5]


def test_palace_source_selection_counts_expansions_as_one_concept(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Filing.")
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "Where do I file this filing under the Division Fee Schedule for registration?"
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id not in _source_ids(result)


def test_palace_source_selection_counts_porter_variants_as_one_concept(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Review.")
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "For registration entries, what does the Division Fee Schedule say "
        "about a review after the handbook has reviewed them?"
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id not in _source_ids(result)


def test_palace_source_selection_ignores_possessive_authority_framing(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source, text="Registration entry charge amount.")
    artifacts = build_release(source, tmp_path / "release")
    framed_query = "According to the Fee Schedule's provisions, registration entry"
    repeated_framed_query = (
        "registration schedule. According to the Fee Schedule's provisions, "
        "identify the entry."
    )
    unframed_query = "Fee Schedule provisions registration entry"

    with Registry.open(artifacts.directory) as registry:
        framed_ordinary = registry.search(
            framed_query,
            record_kinds={"provision"},
            limit=10,
        )
        framed = search_palace(registry, framed_query, limit=5)
        repeated_framed_ordinary = registry.search(
            repeated_framed_query,
            record_kinds={"provision"},
            limit=10,
        )
        repeated_framed = search_palace(
            registry,
            repeated_framed_query,
            limit=5,
        )
        unframed_ordinary = registry.search(
            unframed_query,
            record_kinds={"provision"},
            limit=10,
        )
        unframed = search_palace(registry, unframed_query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert framed_ordinary.hits[5].record_id == promoted_id
    assert framed_ordinary.hits[5].retrieval_score >= (
        framed_ordinary.hits[4].retrieval_score * 0.65
    )
    assert promoted_id not in _source_ids(framed)
    assert repeated_framed_ordinary.hits[5].record_id == promoted_id
    assert repeated_framed_ordinary.hits[5].retrieval_score >= (
        repeated_framed_ordinary.hits[4].retrieval_score * 0.65
    )
    assert promoted_id not in _source_ids(repeated_framed)
    assert unframed_ordinary.hits[5].record_id == promoted_id
    assert promoted_id in _source_ids(unframed)


def test_palace_source_selection_keeps_unrelated_possessives_separate(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        title="Registration Fee Schedule",
        text="Entry score.",
    )
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "client's question. According to the Registration Fee Schedule's "
        "provisions, entry score"
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id not in _source_ids(result)


def test_palace_source_selection_keeps_distinct_compounds_separate(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        title="Division Procedure Schedule",
        text="Motion record. Motion confirmation.",
    )
    artifacts = build_release(source, tmp_path / "release")
    hyphenated_query = (
        "For registration entries in the handbook league, locate the Division "
        "Procedure Schedule motion-record and motion-confirmation."
    )
    spaced_query = hyphenated_query.replace("motion-", "motion ")
    duplicate_query = (
        "For registration entries in the handbook league, locate the Division "
        "Procedure Schedule motion-record and motion record."
    )
    paired_variants_query = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
        "Division Procedure Schedule motion-record (motion record) and "
        "motion-confirmation (motion confirmation)."
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(
            hyphenated_query,
            record_kinds={"provision"},
            limit=10,
        )
        hyphenated = search_palace(registry, hyphenated_query, limit=5)
        spaced = search_palace(registry, spaced_query, limit=5)
        duplicate_ordinary = registry.search(
            duplicate_query,
            record_kinds={"provision"},
            limit=10,
        )
        duplicate = search_palace(registry, duplicate_query, limit=5)
        paired_variants_ordinary = registry.search(
            paired_variants_query,
            record_kinds={"provision"},
            limit=10,
        )
        paired_variants = search_palace(
            registry,
            paired_variants_query,
            limit=5,
        )

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id in _source_ids(hyphenated)
    assert promoted_id in _source_ids(spaced)
    assert duplicate_ordinary.hits[5].record_id == promoted_id
    assert duplicate_ordinary.hits[5].retrieval_score >= (
        duplicate_ordinary.hits[4].retrieval_score * 0.65
    )
    assert promoted_id not in _source_ids(duplicate)
    assert paired_variants_ordinary.hits[5].record_id == promoted_id
    assert paired_variants_ordinary.hits[5].retrieval_score >= (
        paired_variants_ordinary.hits[4].retrieval_score * 0.65
    )
    assert promoted_id in _source_ids(paired_variants)


def test_palace_source_selection_does_not_split_overlapping_compounds(
    tmp_path: Path,
) -> None:
    query = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
        "Division Procedure Schedule motion-record (motion record) and "
        "motion-record-confirmation (motion record confirmation)."
    )
    _assert_division_source_selection(
        tmp_path,
        label="overlap",
        title="Division Procedure Schedule",
        text="Motion unrelated record confirmation.",
        rejected_queries=(query,),
    )


def test_palace_source_selection_does_not_split_crossed_compounds(
    tmp_path: Path,
) -> None:
    query = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
        "Division Procedure Schedule case-management and management-conference "
        "(case management conference)."
    )
    lone_compound_query = (
        "For management guidance on registration schedule entries one, two, "
        "three, four, and five in the blue section of the fictional Filing "
        "League Handbook, locate the Division Procedure Schedule "
        "case-management and management-conference."
    )

    for label, text, case_query in (
        ("management", "Management conference.", query),
        ("case", "Case management.", query),
        ("lone", "Management conference. Guidance.", lone_compound_query),
    ):
        _assert_division_source_selection(
            tmp_path,
            label=f"crossed-{label}",
            title="Division Procedure Schedule",
            text=text,
            rejected_queries=(case_query,),
        )


def test_palace_source_selection_does_not_recount_shared_compound_words(
    tmp_path: Path,
) -> None:
    query = (
        "For a motion registration schedule with entries one, two, three, four, "
        "and five in the blue section of the fictional Filing League Handbook, "
        "locate the Division Procedure Schedule motion-record (motion record) "
        "and motion-confirmation (motion confirmation)."
    )
    for label, text in (
        ("record", "Motion record."),
        ("confirmation", "Motion confirmation."),
    ):
        _assert_division_source_selection(
            tmp_path,
            label=f"shared-{label}",
            title="Division Procedure Schedule",
            text=text,
            rejected_queries=(query,),
        )


def test_palace_source_selection_does_not_recount_compound_surface_aliases(
    tmp_path: Path,
) -> None:
    query = (
        "For a motion registration schedule with entries one, two, three, four, "
        "and five in the blue section of the fictional Filing League Handbook, "
        "locate the Division Procedure Schedule motion-record and motion/record."
    )
    _assert_division_source_selection(
        tmp_path,
        label="surface",
        title="Division Procedure Schedule",
        text="Motion record.",
        rejected_queries=(query,),
    )


def test_palace_source_selection_keeps_standalone_title_concepts(
    tmp_path: Path,
) -> None:
    queries = (
        "For registration entries in the handbook league, locate the Motion "
        "Schedule motion-record entry deadline.",
        "For registration entries in the handbook league, locate the Motion "
        "Schedule case-record entry deadline.",
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
        "Motion Schedule motion-record (motion record) entry deadline.",
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
        "Motion Schedule case-record (case record) entry deadline.",
    )
    _assert_division_source_selection(
        tmp_path,
        label="standalone-title",
        title="Motion Schedule",
        text="Motion record. Case record. Entry deadline.",
        selected_queries=queries,
    )


def test_palace_source_selection_accepts_quoted_title_concepts(
    tmp_path: Path,
) -> None:
    prefix = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
    )
    queries = tuple(
        f"{prefix}{title} entry deadline amount silver."
        for title in (
            "Motion Schedule",
            "(Motion Schedule)",
            "[Motion Schedule]",
            "“Motion Schedule”",
        )
    )
    _assert_division_source_selection(
        tmp_path,
        label="quoted-title",
        title="Motion Schedule",
        text="Entry deadline amount silver.",
        selected_queries=queries,
    )


def test_palace_source_selection_accepts_compound_title_concepts(
    tmp_path: Path,
) -> None:
    prefix = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
    )
    for label, official_title, query_titles in (
        (
            "spaced",
            "Motion Record Schedule",
            (
                "Motion Record Schedule",
                "Motion-Record Schedule",
                "Motion/Record Schedule",
                "Motion—Record Schedule",
            ),
        ),
        (
            "hyphenated",
            "Motion-Record Schedule",
            ("Motion-Record Schedule", "Motion Record Schedule"),
        ),
        (
            "porter",
            "Reviewed Schedule",
            ("Reviewed Schedule", "Review Schedule"),
        ),
    ):
        queries = tuple(
            f"{prefix}{title} entry deadline amount silver." for title in query_titles
        )
        _assert_division_source_selection(
            tmp_path,
            label=f"title-{label}",
            title=official_title,
            text="Entry deadline amount silver.",
            selected_queries=queries,
        )


def test_palace_source_selection_keeps_title_concepts_outside_evidence_aliases(
    tmp_path: Path,
) -> None:
    prefix = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
    )
    queries = (
        f"{prefix}Motion Record Schedule entry deadline amount.",
        f"{prefix}Motion Record Schedule motion-record entry deadline amount.",
    )
    _assert_division_source_selection(
        tmp_path,
        label="title-alias",
        title="Motion Record Schedule",
        text="Motion record. Entry deadline amount.",
        selected_queries=queries,
    )


def test_palace_source_selection_keeps_body_evidence_separate_from_title(
    tmp_path: Path,
) -> None:
    prefix = (
        "For registration schedule entries one, two, three, four, and five in "
        "the blue section of the fictional Filing League Handbook, locate the "
    )
    for label, title, compound, text in (
        ("shared", "Motion Schedule", "motion-record", "Motion record. Silver."),
        ("control-title", "Case Schedule", "motion-record", "Motion record. Silver."),
        ("control-body", "Motion Schedule", "case-record", "Case record. Silver."),
    ):
        query = f"{prefix}{title} {compound} ({compound.replace('-', ' ')}) silver."
        _assert_division_source_selection(
            tmp_path,
            label=f"body-{label}",
            title=title,
            text=text,
            selected_queries=(query,),
        )


def test_palace_source_selection_uses_positional_compound_occurrences(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(
        source,
        title="Division Procedure Schedule",
        text="Motion record.",
    )
    artifacts = build_release(source, tmp_path / "release")
    query = (
        "For a motion registration, which record applies? For entries in the "
        "handbook league, locate the Division Procedure Schedule motion-record "
        "and motion record details."
    )

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    promoted_id = "provision.division-fee-silver"
    assert ordinary.hits[5].record_id == promoted_id
    assert ordinary.hits[5].retrieval_score >= (ordinary.hits[4].retrieval_score * 0.65)
    assert promoted_id not in _source_ids(result)


def test_palace_source_selection_respects_grounded_authority_representation(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    _add_division_fee_schedule(source)
    _ground_division_fee_schedule(source)
    artifacts = build_release(source, tmp_path / "release")
    query = "submit score registration schedule entry fee bronze amount"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=5)

    grounded_ids = _grounded_ids(result)
    grounded_evidence_ids = {
        provision.provision_id
        for source in result.grounded_sources
        for provision in source.provisions
    }
    assert "provision.division-fee-silver" in grounded_ids
    assert "provision.division-fee-silver" in grounded_evidence_ids
    assert ordinary.hits[5].record_id == "provision.division-fee-bronze"
    assert "provision.division-fee-bronze" not in _source_ids(result)


def test_palace_source_selection_does_not_cross_record_kind_namespaces(
    tmp_path: Path,
) -> None:
    source = _fixture_source(tmp_path)
    collision = {
        "proposition_id": "provision.handbook-3-1",
        "statement": "Participant status is recorded separately.",
        "role": "context",
        "authority_refs": [
            {
                "authority_id": "authority.filing-league-handbook",
                "provision_id": "provision.handbook-2-1",
                "pinpoint": "section 2.1",
            }
        ],
        "issue_ids": ["issue.submit-score"],
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": (
            "https://example.invalid/filing-league/handbook#section-2-1"
        ),
    }
    (source / "propositions" / "record-kind-id-collision.yaml").write_text(
        yaml.safe_dump(collision, sort_keys=False),
        encoding="utf-8",
    )
    artifacts = build_release(source, tmp_path / "release")
    query = "registration schedule participant"

    with Registry.open(artifacts.directory) as registry:
        ordinary = registry.search(query, record_kinds={"provision"}, limit=10)
        result = search_palace(registry, query, limit=4)

    ordinary_ids = _record_ids(ordinary)
    assert _source_ids(result) == ordinary_ids[:4]

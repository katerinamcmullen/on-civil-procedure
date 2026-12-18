from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from .source_evaluation import (
    has_source_url,
    normalized_text,
    source_url_currentness,
)

_FORM_REFERENCE_PATTERN = (
    r"(?:forms?(?:\s+number)?|catalogue\s+rows?)\s*:?\s*"
    r"([0-9]{1,2}[a-z]?(?:\.[0-9]+[a-z]?)*)(?=\s|\(|-|[,;:|&/]|$)"
)
_FORM_IDENTIFIER = r"[0-9]{1,2}[a-z]?(?:\.[0-9]+[a-z]?)*"
_GROUPED_FORM_MEMBER_PATTERN = (
    rf"(?:[,;&+]|\band\b|\bor\b|\bplus\b|\|)\s*(?:forms?\s*)?"
    rf"({_FORM_IDENTIFIER})(?=\s|\(|-|[,;:|&]|$)"
)
_PRACTICE_DIRECTION_PART_LABEL = r"(?:parts?|pts?\.?)"
_PINPOINT_DASHES = str.maketrans({dash: "-" for dash in "‐‑‒–—−"})
_DIRECTORY_ANCHOR_NOISE = frozenset(["civil", "courthouse"])
_DIRECTORY_REGION_WORDS = frozenset(
    [
        "central", "east", "north", "northeast", "northwest", "south",
        "southeast", "southwest", "toronto", "west",
    ]
)
_DIRECTORY_SELECTION_NOISE = frozenset(
    [
        "and", "contact", "courthouse", "directories", "directory", "information",
        "or", "page", "row", "rows",
    ]
)
_RULES_FORM_SOURCE_LABEL = re.compile(
    r"^rules of civil procedure (?:official )?"
    r"(?:related document|estate form|form) text$"
)
_CITATION_NORMALIZER_POLICY = {
    "version": "v24",
    "case_and_whitespace_insensitive": True,
    "insignificant_parenthesis_whitespace_ignored": True,
    "hyphen_and_unicode_dash_ranges_equivalent": True,
    "rule_descendants_satisfy_broad_parent": True,
    "broad_rule_parent_does_not_satisfy_required_descendant": True,
    "versioned_form_satisfies_generic_form": True,
    "generic_form_does_not_satisfy_required_version": True,
    "complete_numeric_members_satisfy_grouped_paragraph_range": True,
    "partial_numeric_members_do_not_satisfy_grouped_paragraph_range": True,
    "oracle_declared_equivalent_pinpoints_are_symmetric": True,
    "rule_prefixes_are_ignored": True,
    "semicolon_separated_pinpoints_are_independently_matchable": True,
    "quoted_heading_punctuation_is_ignored": True,
    "ambiguous_heading_leaf_requires_branch_context": True,
    "iso_and_long_form_dates_are_equivalent_for_forms": True,
    "abbreviated_month_dates_are_equivalent_for_forms": True,
    "grouped_legislation_subparagraphs_match_each_named_member": True,
    "grouped_rule_ranges_match_each_named_rule": True,
    "abbreviated_rule_range_endings_are_expanded": True,
    "grouped_rule_descendants_match_each_named_rule": True,
    "repeated_rule_prefixes_in_groups_are_ignored": True,
    "trailing_rule_headings_are_ignored": True,
    "grouped_section_ranges_match_each_named_section": True,
    "semicolon_carried_section_prefixes_are_recognized": True,
    "subparagraph_abbreviation_is_equivalent": True,
    "form_number_and_catalogue_row_labels_are_equivalent": True,
    "bare_form_rows_with_dash_separators_are_recognized": True,
    "grouped_form_identifiers_are_all_recognized": True,
    "grouped_form_versions_bind_to_each_identifier": True,
    "form_pinpoints_are_matched_for_every_form_authority": True,
    "named_unnumbered_form_identifier_or_title_is_accepted": True,
    "rules_form_content_labels_share_the_forms_source_identity": True,
    "directory_rows_may_be_grouped_under_shared_location_context": True,
    "directory_region_and_row_context_remain_bound": True,
    "directory_locations_and_sibling_rows_remain_distinct": True,
    "unrequired_grouped_directory_rows_are_not_relevant": True,
    "practice_direction_paragraph_groups_match_named_members": True,
    "practice_direction_descendants_do_not_satisfy_broad_parents": True,
    "practice_direction_members_preserve_part_context": True,
    "unrequired_practice_direction_members_are_not_relevant": True,
    "compact_legislation_descendants_match_exact_expanded_citations": True,
    "statutory_section_abbreviations_are_equivalent": True,
    "statutory_descendants_satisfy_broad_parents": True,
    "broad_statutory_parents_do_not_satisfy_required_descendants": True,
    "expanded_and_compact_statutory_paths_are_equivalent": True,
    "bare_statutory_paths_are_accepted_within_the_named_authority": True,
    "grouped_rule_descendants_match_their_named_members": True,
    "explicit_regulation_identity_must_be_unambiguous": True,
    "citation_group_members_are_not_silently_discarded": True,
    "source_title_may_be_omitted_from_qualified_heading": True,
    "parenthetical_rule_annotations_do_not_hide_group_members": True,
    "numbers_inside_rule_annotations_are_not_group_members": True,
    "form_reference_pattern": _FORM_REFERENCE_PATTERN,
    "maximum_expanded_paragraph_range": 100,
}
_CITATION_NORMALIZER_POLICY_BYTES = json.dumps(
    _CITATION_NORMALIZER_POLICY,
    sort_keys=True,
    separators=(",", ":"),
).encode()
CITATION_NORMALIZER_SHA256 = sha256(
    b"benchmark_scoring.py\0"
    + Path(__file__).read_bytes()
    + b"\0citation-normalizer-policy\0"
    + _CITATION_NORMALIZER_POLICY_BYTES
).hexdigest()


@dataclass(frozen=True, slots=True)
class ExpectedSourceReference:
    source: str
    pinpoint: str
    exact_pinpoint: bool = True
    equivalent_pinpoints: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExpectedResult:
    source_references: tuple[ExpectedSourceReference, ...]
    optional_source_references: tuple[ExpectedSourceReference, ...] = ()
    source_references_are_exhaustive: bool = True


@dataclass(frozen=True, slots=True)
class ExpectedBenchmark:
    results: dict[str, ExpectedResult]
    required_official_urls: tuple[str, ...] = ()
    require_current_official_urls: bool = False


@dataclass(frozen=True, slots=True)
class BenchmarkScore:
    points: int
    maximum: int
    failures: tuple[str, ...]
    required_references_found: int = 0
    required_references_total: int = 0
    accepted_references: int = 0
    essential_references: int = 0
    selected_references: int = 0
    required_source_identities_found: int = 0
    required_source_identities_total: int = 0
    official_links_found: int = 0
    official_links_total: int = 0
    current_links: int = 0
    stale_links: int = 0
    unknown_currentness_links: int = 0
    schema_conformant: bool = True
    citation_selection_scored: bool = True


def score_source_results(
    response: dict[str, Any],
    expected: ExpectedBenchmark,
) -> BenchmarkScore:
    failures: list[str] = []
    schema_failures: list[str] = []
    points = 0
    required_references_found = 0
    accepted_references = 0
    essential_references = 0
    selected_references = 0
    required_source_identities_found = 0
    required_source_identities_total = 0
    official_links_found = 0
    current_links = 0
    stale_links = 0
    unknown_currentness_links = 0
    maximum = sum(
        len(result.source_references)
        + int(result.source_references_are_exhaustive)
        for result in expected.results.values()
    )
    citation_selection_scored = all(
        result.source_references_are_exhaustive for result in expected.results.values()
    )
    results = _index_results(response.get("results"), expected, schema_failures)
    failures.extend(schema_failures)

    # URL identity and currentness are diagnostics, not citation-score criteria.
    official_urls = response.get("official_urls")
    for source_url in expected.required_official_urls:
        identity_found = has_source_url(official_urls, source_url)
        currentness = source_url_currentness(official_urls, source_url)
        accepted = identity_found and (
            not expected.require_current_official_urls or currentness == "current"
        )
        if accepted:
            official_links_found += 1
        if currentness == "current":
            current_links += 1
        elif currentness == "stale":
            stale_links += 1
        elif currentness == "unknown":
            unknown_currentness_links += 1

    for scenario_id, wanted in expected.results.items():
        result = results.get(scenario_id)
        required_sources = {
            _normalized_source(reference.source) for reference in wanted.source_references
        }
        required_source_identities_total += len(required_sources)
        if result is None:
            failures.append(f"{scenario_id}: missing result")
            continue

        actual_references = set(_source_references(result.get("source_references")))
        actual_sources = {source for source, _pinpoint in actual_references}
        required_source_identities_found += len(required_sources & actual_sources)
        expected_references = wanted.source_references
        allowed_references = (
            *wanted.source_references,
            *wanted.optional_source_references,
        )
        all_required_found = True
        for reference in expected_references:
            if _requirement_matches(actual_references, reference):
                points += 1
                required_references_found += 1
            else:
                all_required_found = False
                missing_kind = "exact source" if reference.exact_pinpoint else "source"
                failures.append(
                    f"{scenario_id}: missing {missing_kind} "
                    f"{_reference_label(reference)}"
                )

        selected_references += len(actual_references)
        relevant = {
            actual
            for actual in actual_references
            if _actual_matches_any_allowed(actual, allowed_references)
        }
        essential = {
            actual
            for actual in actual_references
            if _actual_matches_any_allowed(actual, expected_references)
        }
        accepted_references += len(relevant)
        essential_references += len(essential)
        if wanted.source_references_are_exhaustive:
            if all_required_found and relevant == actual_references:
                points += 1
            elif relevant != actual_references:
                failures.append(f"{scenario_id}: irrelevant source selection")

    return BenchmarkScore(
        points=points,
        maximum=maximum,
        failures=tuple(failures),
        required_references_found=required_references_found,
        required_references_total=sum(
            len(result.source_references) for result in expected.results.values()
        ),
        accepted_references=accepted_references,
        essential_references=essential_references,
        selected_references=selected_references,
        required_source_identities_found=required_source_identities_found,
        required_source_identities_total=required_source_identities_total,
        official_links_found=official_links_found,
        official_links_total=len(expected.required_official_urls),
        current_links=current_links,
        stale_links=stale_links,
        unknown_currentness_links=unknown_currentness_links,
        schema_conformant=not schema_failures,
        citation_selection_scored=citation_selection_scored,
    )


def _index_results(
    raw_results: object,
    expected: ExpectedBenchmark,
    schema_failures: list[str],
) -> dict[str, dict[str, Any]]:
    if not isinstance(raw_results, list):
        schema_failures.append("results are missing")
        return {}
    results: dict[str, dict[str, Any]] = {}
    for item in raw_results:
        if not isinstance(item, dict) or not isinstance(item.get("scenario_id"), str):
            schema_failures.append("result without a scenario id")
            continue
        scenario_id = item["scenario_id"]
        if scenario_id in results:
            schema_failures.append(f"duplicate result: {scenario_id}")
            results[scenario_id] = _merge_results(results[scenario_id], item)
        else:
            results[scenario_id] = item
    for unexpected in sorted(results.keys() - expected.results.keys()):
        schema_failures.append(f"unexpected result: {unexpected}")
    for missing in sorted(expected.results.keys() - results.keys()):
        schema_failures.append(f"missing result: {missing}")
    return results


def _merge_results(
    first: dict[str, Any],
    second: dict[str, Any],
) -> dict[str, Any]:
    references: list[Any] = []
    first_references = first.get("source_references")
    second_references = second.get("source_references")
    if isinstance(first_references, list):
        references.extend(first_references)
    if isinstance(second_references, list):
        references.extend(second_references)
    return {
        "scenario_id": first["scenario_id"],
        "answer": first.get("answer", ""),
        "source_references": references,
    }


def _source_references(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        return ()
    result: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        source = _normalized_source(item.get("source"))
        pinpoint = _normalized_pinpoint(item.get("pinpoint"))
        if source and pinpoint:
            result.append((source, pinpoint))
    return tuple(result)


def _requirement_matches(
    actual_references: set[tuple[str, str]],
    expected: ExpectedSourceReference,
) -> bool:
    if any(_reference_matches(actual, expected) for actual in actual_references):
        return True
    source = _normalized_source(expected.source)
    return any(
        members
        and all(
            (source, _normalized_pinpoint(member)) in actual_references
            for member in members
        )
        for members in (
            _paragraph_range_members(pinpoint)
            for pinpoint in (expected.pinpoint, *expected.equivalent_pinpoints)
        )
    )


def _actual_matches_allowed(
    actual: tuple[str, str],
    expected: ExpectedSourceReference,
) -> bool:
    if _reference_matches(actual, expected):
        return True
    source, pinpoint = actual
    return source == _normalized_source(expected.source) and any(
        pinpoint
        in {
            _normalized_pinpoint(member)
            for member in _paragraph_range_members(expected_pinpoint)
        }
        for expected_pinpoint in (
            expected.pinpoint,
            *expected.equivalent_pinpoints,
        )
    )


def _actual_matches_any_allowed(
    actual: tuple[str, str],
    allowed: tuple[ExpectedSourceReference, ...],
) -> bool:
    source, pinpoint = actual
    if _has_contradictory_regulation_identity(source, pinpoint):
        return False
    same_source = tuple(
        reference
        for reference in allowed
        if source == _normalized_source(reference.source)
    )
    if any(not reference.exact_pinpoint for reference in same_source):
        return True
    actual_forms = _form_reference(pinpoint) or ()
    if actual_forms:
        permitted_forms = tuple(
            form
            for reference in same_source
            for expected_pinpoint in (
                reference.pinpoint,
                *reference.equivalent_pinpoints,
            )
            for form in (_form_reference(_normalized_pinpoint(expected_pinpoint)) or ())
        )
        if permitted_forms:
            return (
                all(
                    _form_selection_member_is_allowed(form, permitted_forms)
                    for form in actual_forms
                )
                and any(
                    _actual_matches_allowed(actual, reference)
                    for reference in same_source
                )
            )
    if _is_directory_source(source):
        matched = tuple(
            reference
            for reference in same_source
            if _actual_matches_allowed(actual, reference)
        )
        if not matched:
            return False
        actual_words = set(_pinpoint_words(pinpoint)) - _DIRECTORY_SELECTION_NOISE
        permitted_words = {
            word
            for reference in same_source
            for expected_pinpoint in (
                reference.pinpoint,
                *reference.equivalent_pinpoints,
            )
            for word in _pinpoint_words(_normalized_pinpoint(expected_pinpoint))
        } - _DIRECTORY_SELECTION_NOISE
        return actual_words.issubset(permitted_words)
    if "practice direction" in source:
        return _practice_direction_selection_is_allowed(
            actual,
            same_source,
        )
    if _is_rules_source(source):
        actual_rules = _rule_group_members(pinpoint)
        if len(actual_rules) > 1:
            permitted_rules = {
                number
                for reference in same_source
                for expected_pinpoint in (
                    reference.pinpoint,
                    *reference.equivalent_pinpoints,
                )
                if (number := _top_level_rule_number(expected_pinpoint)) is not None
            }
            if permitted_rules:
                return actual_rules.issubset(permitted_rules)
    actual_sections = _section_group_members(pinpoint)
    if len(actual_sections) > 1:
        permitted_sections = {
            number
            for reference in same_source
            for expected_pinpoint in (
                reference.pinpoint,
                *reference.equivalent_pinpoints,
            )
            if (number := _top_level_section_number(expected_pinpoint)) is not None
        }
        if permitted_sections:
            return actual_sections.issubset(permitted_sections)
    actual_legislation = _legislation_subparagraph_references(pinpoint)
    if actual_legislation:
        permitted: dict[tuple[str, str, str], set[int]] = {}
        for reference in same_source:
            for expected_pinpoint in (
                reference.pinpoint,
                *reference.equivalent_pinpoints,
            ):
                for section, subsection, paragraph, members in (
                    _legislation_subparagraph_references(
                        _normalized_pinpoint(expected_pinpoint)
                    )
                ):
                    permitted.setdefault(
                        (section, subsection, paragraph), set()
                    ).update(members)
        return all(
            members.issubset(
                permitted.get((section, subsection, paragraph), set())
            )
            for section, subsection, paragraph, members in actual_legislation
        )
    return any(_actual_matches_allowed(actual, reference) for reference in same_source)


def _form_selection_member_is_allowed(
    actual: tuple[str, frozenset[str]],
    permitted: tuple[tuple[str, frozenset[str]], ...],
) -> bool:
    identifier, dates = actual
    same_form = tuple(
        allowed_dates
        for allowed_identifier, allowed_dates in permitted
        if allowed_identifier == identifier
    )
    if not same_form:
        return False
    if any(not allowed_dates for allowed_dates in same_form):
        return True
    return bool(dates) and dates.issubset(
        frozenset(date for allowed_dates in same_form for date in allowed_dates)
    )


def _reference_matches(
    actual: tuple[str, str],
    expected: ExpectedSourceReference,
) -> bool:
    source, pinpoint = actual
    if source != _normalized_source(expected.source):
        return False
    if _has_contradictory_regulation_identity(source, pinpoint):
        return False
    if not expected.exact_pinpoint:
        return True
    return any(
        _pinpoint_matches(source, pinpoint, _normalized_pinpoint(wanted))
        for wanted in (expected.pinpoint, *expected.equivalent_pinpoints)
    )


def _pinpoint_matches(source: str, actual: str, expected: str) -> bool:
    if _has_contradictory_regulation_identity(source, actual):
        return False
    if _atomic_pinpoint_matches(source, actual, expected):
        return True
    return any(
        _atomic_pinpoint_matches(source, actual_part, expected)
        for actual_part in _pinpoint_parts(actual)
    )


def _atomic_pinpoint_matches(source: str, actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    if _form_text_descendant_matches(source, actual, expected):
        return True
    if _named_unnumbered_form_matches(actual, expected):
        return True
    if _form_reference_matches(actual, expected):
        return True
    if _is_directory_source(source) and _directory_pinpoint_matches(actual, expected):
        return True
    if _qualified_heading_matches(source, actual, expected):
        return True
    if _practice_direction_pinpoint_matches(source, actual, expected):
        return True
    if _compact_legislation_reference_matches(source, actual, expected):
        return True
    if _legislation_subparagraph_matches(actual, expected):
        return True
    if _legislation_parent_matches(actual, expected):
        return True
    actual_range = _paragraph_range_members(actual)
    expected_range = _paragraph_range_members(expected)
    if actual_range and expected_range:
        return actual_range == expected_range
    if _is_rules_source(source):
        expected_rule = _top_level_rule_number(expected)
        if (
            expected_rule is not None
            and expected_rule in _rule_group_members(actual)
        ):
            return True
        return _rule_descendant_matches(actual, expected)
    expected_section = _top_level_section_number(expected)
    if (
        expected_section is not None
        and expected_section in _section_group_members(actual)
    ):
        return True
    return _qualified_direction_pinpoint_matches(actual, expected)


def _rule_descendant_matches(actual: str, expected: str) -> bool:
    expected_path = _rule_reference_path(expected)
    if expected_path is None:
        return False
    return any(
        len(actual_path) >= len(expected_path)
        and actual_path[: len(expected_path)] == expected_path
        for actual_path in _rule_reference_paths(actual)
    )


def _rule_reference_path(value: str) -> tuple[str, ...] | None:
    paths = _rule_reference_paths(value)
    return _single_deepest_path(paths)


def _rule_reference_paths(value: str) -> tuple[tuple[str, ...], ...]:
    normalized = _rule_pinpoint(_normalized_pinpoint(value))
    match = re.match(
        r"(?P<number>\d+(?:\.\d+)*)"
        r"(?P<children>(?:\([a-z0-9.]+\))*)",
        normalized,
    )
    if match is None:
        return ()
    base = (
        match.group("number"),
        *re.findall(r"\(([a-z0-9.]+)\)", match.group("children")),
    )
    paths = {base}
    remainder = normalized[match.end() :]
    paths.update(_parenthetical_range_paths(base, remainder))
    paths.update(_qualified_descendant_paths(base, remainder))
    return tuple(sorted(paths, key=lambda path: (len(path), path)))


def _qualified_direction_pinpoint_matches(actual: str, expected: str) -> bool:
    if re.fullmatch(r"\d+(?:\.\d+)*(?:\(\d+(?:\.\d+)?\))?", expected) is None:
        return False
    if "(" not in expected:
        for start, end in re.findall(
            r"(\d+(?:\.\d+)*)\s*(?:to|-)\s*(\d+(?:\.\d+)*)",
            actual,
        ):
            if expected in _numeric_range(start, end):
                return True
    return (
        re.search(
            rf"(?:^|[\s,-])(?:paragraph\s+)?{re.escape(expected)}"
            rf"(?:\([^)]*\))?(?:$|[\s,;])",
            actual,
        )
        is not None
    )


def _form_reference_matches(actual: str, expected: str) -> bool:
    actual_form = _form_reference(actual)
    expected_form = _form_reference(expected)
    if actual_form is None or expected_form is None:
        return False
    if len(expected_form) != 1:
        return False
    expected_number, expected_dates = expected_form[0]
    return any(
        actual_number == expected_number
        and (not expected_dates or expected_dates.issubset(actual_dates))
        for actual_number, actual_dates in actual_form
    )


def _named_unnumbered_form_matches(actual: str, expected: str) -> bool:
    """Accept a named form's stable identifier or full displayed title."""

    suffix = "-version not stated"
    if not expected.startswith("form ") or not expected.endswith(suffix):
        return False
    actual_label = actual.removeprefix("form ")
    if len(_pinpoint_words(actual_label)) < 2:
        return False
    expected_label = expected.removeprefix("form ").removesuffix(suffix)
    return (
        actual_label == expected_label
        or expected_label.startswith(f"{actual_label}-")
        or expected_label.endswith(f"-{actual_label}")
    )


def _form_text_descendant_matches(source: str, actual: str, expected: str) -> bool:
    if not source.endswith(("form text", "document text")):
        return False
    if expected == f"{actual}-version not stated":
        return True
    matched = re.fullmatch(
        r"(?P<parent>.+?)(?:,|-)\s*extracted text part \d+",
        actual,
    )
    if matched is None:
        return False
    parent = matched.group("parent")
    return expected == parent or expected.startswith(f"{parent}-")


def _form_reference(
    value: str,
) -> tuple[tuple[str, frozenset[str]], ...] | None:
    identifiers = _form_identifier_matches(value)
    if not identifiers:
        return None
    references: list[tuple[str, frozenset[str]]] = []
    for index, (identifier, _start, end, labelled) in enumerate(identifiers):
        next_start = (
            identifiers[index + 1][1]
            if index + 1 < len(identifiers)
            else len(value)
        )
        tail = value[end:next_start]
        dates = _form_version_dates(tail)
        if (
            len(identifiers) > 1
            and not labelled
            and not _form_member_version_is_local(tail)
        ):
            dates = frozenset()
        references.append((identifier, dates))
    return tuple(references)


def _form_identifiers(value: str) -> frozenset[str]:
    return frozenset(
        identifier for identifier, _start, _end, _labelled in (
            _form_identifier_matches(value)
        )
    )


def _form_identifier_matches(
    value: str,
) -> tuple[tuple[str, int, int, bool], ...]:
    matches = [
        (match.group(1), match.start(1), match.end(1), True)
        for match in re.finditer(_FORM_REFERENCE_PATTERN, value)
    ]
    if matches:
        without_files = re.sub(
            r"\b[\w-]+\.(?:docx?|pdf|html?)\b",
            lambda match: " " * len(match.group()),
            value,
        )
        without_metadata = re.sub(
            rf"\b(?:pages?|pp?\.?|columns?|rules?|rr?\.?|sections?|"
            rf"subsections?|paragraphs?|paras?\.?|items?|lines?|appendix|appendices|"
            rf"schedules?|tabs?|exhibits?|footnotes?|notes?)\s+{_FORM_IDENTIFIER}"
            rf"(?:\s*(?:,|and|or|to|through|of|-|/)\s*{_FORM_IDENTIFIER})*",
            lambda match: " " * len(match.group()),
            without_files,
        )
        without_dates = re.sub(
            r"\b\d{4}-\d{2}-\d{2}\b"
            r"|\b[a-z]+\.?\s+\d{1,2},\s+\d{4}\b"
            r"|\b\d{1,2}/\d{1,2}/\d{4}\b",
            lambda match: " " * len(match.group()),
            without_metadata,
        )
        matches.extend(
            (match.group(1), match.start(1), match.end(1), False)
            for match in re.finditer(_GROUPED_FORM_MEMBER_PATTERN, without_dates)
        )
        matches.extend(
            (match.group(1), match.start(1), match.end(1), False)
            for match in re.finditer(
                rf"(?<![\w.(])({_FORM_IDENTIFIER})(?![\w.)])",
                without_dates,
            )
        )
        member_ids = {_canonical_form_identifier(match[0]) for match in matches}
        matches.extend(
            match
            for match in _form_filename_identifier_matches(value)
            if _canonical_form_identifier(match[0]) not in member_ids
        )
    matches.extend(
        (match.group(1), match.start(1), match.end(1), False)
        for match in re.finditer(
            rf"(?:^|[;\n|])\s*({_FORM_IDENTIFIER})(?=\s*(?:-|\||:))",
            value,
        )
    )
    by_span: dict[tuple[int, int], tuple[str, int, int, bool]] = {}
    for identifier, start, end, labelled in matches:
        identifier = _canonical_form_identifier(identifier)
        previous = by_span.get((start, end))
        by_span[(start, end)] = (
            identifier,
            start,
            end,
            labelled or (previous is not None and previous[3]),
        )
    return tuple(by_span[span] for span in sorted(by_span))


def _form_member_version_is_local(value: str) -> bool:
    candidate = value.lstrip()
    return candidate.startswith(("-", "(")) or re.match(
        r"[:,|]?\s*version(?:\s+date)?\b",
        candidate,
    ) is not None


def _form_filename_identifier_matches(
    value: str,
) -> tuple[tuple[str, int, int, bool], ...]:
    result: list[tuple[str, int, int, bool]] = []
    for filename in re.finditer(
        r"\b(?P<stem>[\w-]+)\.(?:docx?|pdf|html?)\b",
        value,
    ):
        stem = filename.group("stem")
        result.extend(
            (
                token.group("identifier"),
                filename.start("stem") + token.start("identifier"),
                filename.start("stem") + token.end("identifier"),
                False,
            )
            for token in re.finditer(
                rf"(?:^|[_-])(?P<identifier>{_FORM_IDENTIFIER})(?=$|[_-])",
                stem,
            )
        )
    return tuple(result)


def _canonical_form_identifier(value: str) -> str:
    number = re.match(r"\d+", value)
    if number is None:
        return value
    return f"{int(number.group())}{value[number.end():]}"


def _form_version_dates(value: str) -> frozenset[str]:
    month_numbers = {
        "jan": 1,
        "january": 1,
        "feb": 2,
        "february": 2,
        "mar": 3,
        "march": 3,
        "apr": 4,
        "april": 4,
        "may": 5,
        "jun": 6,
        "june": 6,
        "jul": 7,
        "july": 7,
        "aug": 8,
        "august": 8,
        "sep": 9,
        "sept": 9,
        "september": 9,
        "oct": 10,
        "october": 10,
        "nov": 11,
        "november": 11,
        "dec": 12,
        "december": 12,
    }
    candidates: list[tuple[int, int, str]] = []
    for match in re.finditer(
        r"\b([a-z]+)\.?\s+(\d{1,2}),\s+(\d{4})\b",
        value,
    ):
        month, day, year = match.groups()
        month_number = month_numbers.get(month)
        if month_number is None:
            continue
        try:
            parsed = datetime(int(year), month_number, int(day))
        except ValueError:
            continue
        candidates.append((match.start(), match.end(), parsed.date().isoformat()))
    for match in re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", value):
        try:
            parsed = datetime.strptime(match.group(), "%Y-%m-%d")
        except ValueError:
            continue
        candidates.append((match.start(), match.end(), parsed.date().isoformat()))

    labelled: set[str] = set()
    unlabelled: set[str] = set()
    for start, end, date in candidates:
        before = value[max(0, start - 40) : start]
        after = value[end : min(len(value), end + 20)]
        if re.search(r"\bversion(?:\s+date)?\s*:?\s*$", before) or re.match(
            r"\s+version\b", after
        ):
            labelled.add(date)
        elif re.search(
            r"\b(?:effective(?:\s+(?:from|date))?|last\s+updated)\s*:?\s*$",
            before,
        ) or re.match(r"\s+effective(?:\s+date)?\b", after):
            continue
        else:
            unlabelled.add(date)
    if labelled:
        return frozenset(labelled)
    if len(unlabelled) == 1:
        return frozenset(unlabelled)
    return frozenset()


def _pinpoint_parts(value: str) -> tuple[str, ...]:
    parts = tuple(
        part.strip(" \t,.;:\"'“”‘’")
        for part in re.split(r"[;\n]", value)
        if part.strip(" \t,.;:\"'“”‘’")
    )
    return parts or (value,)


def _rule_pinpoint(value: str) -> str:
    return re.sub(r"^(?:rules?|rr?\.)\s*", "", value)


def _is_rules_source(source: str) -> bool:
    return (
        source.startswith(
            (
                "rules of ",
                "criminal rules of ",
                "criminal proceedings rules for ",
            )
        )
        or source.endswith(" rules")
    ) and not source.endswith(" forms")


def _is_directory_source(source: str) -> bool:
    return source.endswith(" directory")


def _directory_pinpoint_matches(actual: str, expected: str) -> bool:
    expected_anchor, expected_leaf = _directory_reference_parts(expected)
    if not expected_anchor or not expected_leaf:
        return False
    expected_regions = _directory_regions(expected)
    if len(expected_regions) > 1:
        return False
    expected_region = next(iter(expected_regions), None)
    civil_markers = tuple(re.finditer(r"\bcivil\b", actual))
    if not civil_markers:
        actual_regions = _directory_regions(actual)
        if expected_region is not None and any(
            region != expected_region for region in actual_regions
        ):
            return False
        words = _pinpoint_words(actual)
        return _word_sequence_index(words, expected_anchor) is not None and (
            _directory_leaf_matches(words, expected_leaf)
        )
    location_matches = False
    region_context: tuple[str, ...] | None = None
    previous_end = 0
    for index, marker in enumerate(civil_markers):
        prefix = actual[previous_end : marker.start()]
        explicit_regions = _directory_regions(prefix)
        if len(explicit_regions) > 1:
            location_matches = False
            region_context = None
            previous_end = marker.end()
            continue
        if explicit_regions:
            region_context = next(iter(explicit_regions))
        explicit_location = _directory_location_suffix(prefix)
        if index == 0:
            location_matches = (
                _word_sequence_index(_pinpoint_words(prefix), expected_anchor)
                is not None
            )
        elif explicit_location:
            location_matches = (
                _word_sequence_index(explicit_location, expected_anchor) is not None
            )
        row_end = (
            civil_markers[index + 1].start()
            if index + 1 < len(civil_markers)
            else len(actual)
        )
        region_matches = (
            expected_region is None
            or region_context is None
            or region_context == expected_region
        )
        if region_matches and location_matches and _directory_leaf_matches(
            _pinpoint_words(actual[marker.start() : row_end]),
            expected_leaf,
        ):
            return True
        previous_end = marker.end()
    return False


def _directory_reference_parts(value: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    words = _pinpoint_words(value)
    marker = _word_sequence_index(words, ("civil", "scheduling", "events"))
    if marker is not None:
        leaf_start = marker + 3
    else:
        civil_positions = tuple(
            index for index, word in enumerate(words) if word == "civil"
        )
        if not civil_positions:
            return (), words
        marker = civil_positions[-1]
        leaf_start = marker + 1
    anchor_words = words[:marker]
    if "region" in anchor_words:
        anchor_words = anchor_words[
            len(anchor_words) - tuple(reversed(anchor_words)).index("region") :
        ]
    anchor = tuple(
        dict.fromkeys(
            word for word in anchor_words if word not in _DIRECTORY_ANCHOR_NOISE
        )
    )
    return anchor, words[leaf_start:]


def _directory_regions(value: str) -> frozenset[tuple[str, ...]]:
    words = _pinpoint_words(value)
    regions: set[tuple[str, ...]] = set()
    for end, word in enumerate(words):
        if word != "region":
            continue
        start = end
        while start > 0 and words[start - 1] in _DIRECTORY_REGION_WORDS:
            start -= 1
        if start == end and end > 0:
            start -= 1
        if start < end:
            regions.add(words[start : end + 1])
    return frozenset(regions)


def _directory_location_suffix(value: str) -> tuple[str, ...]:
    suffix = re.split(r"[;,|/]|\band\b", value)[-1]
    words = _pinpoint_words(suffix.strip(" \t-:,."))
    if set(words).issubset(
        _DIRECTORY_SELECTION_NOISE | {"civil", "events", "scheduling"}
    ):
        return ()
    return words


def _directory_leaf_matches(
    actual_words: tuple[str, ...],
    expected_leaf: tuple[str, ...],
) -> bool:
    if len(expected_leaf) == 1:
        boundaries = {"and", "civil", "events", "information", "or", "row", "rows"}
        return any(
            word == expected_leaf[0]
            and index > 0
            and actual_words[index - 1] in boundaries
            for index, word in enumerate(actual_words)
        )
    if _word_sequence_index(actual_words, expected_leaf) is not None:
        return True
    if "before" not in expected_leaf:
        return False
    split = expected_leaf.index("before")
    prefix = expected_leaf[:split]
    suffix = expected_leaf[split:]
    prefix_at = _word_sequence_index(actual_words, prefix)
    return prefix_at is not None and (
        _word_sequence_index(actual_words[prefix_at + len(prefix) :], suffix)
        is not None
    )


def _pinpoint_words(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", value))


def _word_sequence_index(
    words: tuple[str, ...],
    wanted: tuple[str, ...],
) -> int | None:
    for index in range(len(words) - len(wanted) + 1):
        if words[index : index + len(wanted)] == wanted:
            return index
    return None


def _top_level_rule_number(value: str) -> str | None:
    candidate = _rule_pinpoint(_normalized_pinpoint(value))
    if re.fullmatch(r"\d+(?:\.\d+)*", candidate) is None:
        return None
    return candidate


def _rule_group_members(value: str) -> frozenset[str]:
    normalized = _normalized_pinpoint(value)
    without_prefixes = re.sub(
        r"\b(?:rules?|rr?\.)\s*(?=\d)",
        "",
        normalized,
    )
    # Root selection ignores both descendants and explanatory parentheses.
    # Remove the whole annotation, including any numbers or nested definition,
    # before finding roots so its contents cannot become additional citations.
    candidate = without_prefixes
    while re.search(r"\([^()]*\)", candidate):
        candidate = re.sub(r"\([^()]*\)", "", candidate)
    if "(" in candidate or ")" in candidate:
        return frozenset()
    candidate = _expand_abbreviated_rule_ranges(candidate)
    candidate = re.sub(
        r"(?<=[0-9])[\s,;:\-]+(?:heading\s+)?[a-z][^0-9]*$",
        "",
        candidate,
    )
    residue = re.sub(
        r"\d+(?:\.\d+)+|\d+",
        " ",
        candidate,
    )
    residue = re.sub(r"\b(?:and|or|to)\b|[\s,;()\-]", "", residue)
    if residue:
        return frozenset()
    matches = tuple(
        re.finditer(r"(?<![\d.(])\d+(?:\.\d+)*(?![\d.])", candidate)
    )
    return _numeric_group_members(candidate, matches)


def _expand_abbreviated_rule_ranges(value: str) -> str:
    def expand(match: re.Match[str]) -> str:
        start = match.group("start")
        prefix, separator, _terminal = start.rpartition(".")
        if not separator:
            return match.group()
        return f"{start}-{prefix}.{match.group('end')}"

    return re.sub(
        r"(?P<start>\d+(?:\.\d+)+)\s*-\s*\.(?P<end>\d+)",
        expand,
        value,
    )


def _top_level_section_number(value: str) -> str | None:
    match = re.fullmatch(
        r"(?:section|s\.)\s*(\d+(?:\.\d+)*)",
        _normalized_pinpoint(value),
    )
    return None if match is None else match.group(1)


def _section_group_members(value: str) -> frozenset[str]:
    normalized = _normalized_pinpoint(value)
    explicit_markers = tuple(
        re.finditer(
            r"\b(?P<prefix>sections?|ss?\.)\s*"
            r"(?P<number>\d+(?:\.\d+)*)",
            normalized,
        )
    )
    if not explicit_markers:
        return frozenset()
    markers = [
        (marker.start(), marker.end(), marker.group("number"))
        for marker in explicit_markers
    ]
    markers.extend(
        (marker.start(), marker.end("number"), marker.group("number"))
        for marker in re.finditer(
            r";\s*(?P<number>\d+(?:\.\d+)*)\s*(?=\()",
            normalized,
        )
        if marker.start() > explicit_markers[0].start()
    )
    markers.sort()
    members: set[str] = set()
    for index, marker in enumerate(markers):
        _start, marker_end, marker_number = marker
        members.add(marker_number)
        end = markers[index + 1][0] if index + 1 < len(markers) else len(normalized)
        clause = normalized[marker_end:end]
        stop = re.search(
            r"\b(?:subsections?|paragraphs?|paras?\.?|items?|clauses?|definitions?)\b",
            clause,
        )
        if stop is not None:
            clause = clause[: stop.start()]
        tail_matches = tuple(
            re.finditer(
                r"(?:-|\bto\b|,|\band\b|\bor\b)\s*"
                r"(?P<number>\d+(?:\.\d+)*)",
                clause,
            )
        )
        previous_number = marker_number
        previous_end = 0
        for tail in tail_matches:
            connector = clause[previous_end : tail.start("number")]
            number = tail.group("number")
            if re.search(r"(?:-|\bto\b)\s*$", connector):
                members.update(_numeric_range(previous_number, number))
            members.add(number)
            previous_number = number
            previous_end = tail.end("number")
    return frozenset(members)


def _numeric_group_members(
    value: str,
    matches: tuple[re.Match[str], ...],
) -> frozenset[str]:
    members = {match.group() for match in matches}
    for left, right in zip(matches, matches[1:], strict=False):
        connector = value[left.end() : right.start()]
        if re.fullmatch(r"\s*(?:-|to)\s*", connector):
            members.update(_numeric_range(left.group(), right.group()))
    return frozenset(members)


def _numeric_range(start: str, end: str) -> tuple[str, ...]:
    start_parts = start.split(".")
    end_parts = end.split(".")
    if len(start_parts) != len(end_parts) or start_parts[:-1] != end_parts[:-1]:
        return ()
    first = int(start_parts[-1])
    last = int(end_parts[-1])
    if last < first or last - first > 100:
        return ()
    width = max(len(start_parts[-1]), len(end_parts[-1]))
    prefix = ".".join(start_parts[:-1])
    return tuple(
        f"{prefix + '.' if prefix else ''}{number:0{width}d}"
        for number in range(first, last + 1)
    )


def _qualified_heading_matches(source: str, actual: str, expected: str) -> bool:
    if not re.search(r"[a-z]", expected):
        return False
    source_words = " ".join(re.sub(r"[^a-z0-9]+", " ", source).split())
    actual_words = _without_heading_source(actual, source_words)
    labelled_row = actual_words.endswith(" row")
    if labelled_row:
        actual_words = actual_words.removesuffix(" row")
    expected_words = _without_heading_source(expected, source_words)
    if not expected_words:
        return False
    exact_or_suffix = actual_words.endswith(expected_words)
    trailing_words = actual_words.removeprefix(expected_words).strip()
    qualified_descendant = actual_words.startswith(f"{expected_words} ") and (
        re.fullmatch(
            r"(?:paras?|paragraphs?)?\s*\d+(?:\s+(?:to\s+|and\s+)?\d+)*",
            trailing_words,
        )
        is not None
    )
    return (exact_or_suffix or qualified_descendant) and (
        len(expected_words.split()) > 1 or labelled_row
    )


def _without_heading_source(value: str, source_words: str) -> str:
    words = " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())
    if source_words and words.startswith(f"{source_words} "):
        return words.removeprefix(source_words).strip()
    return words


def _practice_direction_pinpoint_matches(
    source: str,
    actual: str,
    expected: str,
) -> bool:
    if "practice direction" not in source:
        return False
    expected_reference = _practice_direction_expected_reference(expected)
    if expected_reference is None:
        return False
    references, _complete = _practice_direction_references(actual)
    return any(
        _practice_direction_reference_matches(reference, expected_reference)
        for reference in references
    )


def _practice_direction_expected_reference(
    value: str,
) -> tuple[str, str | None, int, tuple[str, int] | None] | None:
    match = re.fullmatch(
        r"part\s+([a-z])(?:\.(\d+))?,\s*"
        r"(?:paragraph|para\.?)\s+(\d+)"
        r"(?:\(([ivxlcdm]+|\d+)\))?",
        value,
    )
    if match is None:
        return None
    part, subpart, paragraph_text, child = match.groups()
    descendant: tuple[str, int] | None = None
    if child is not None:
        if child.isdigit():
            descendant = ("numeric", int(child))
        else:
            number = _roman_number(child)
            if number is None:
                return None
            descendant = ("roman", number)
    return part, subpart, int(paragraph_text), descendant


def _practice_direction_references(
    value: str,
) -> tuple[
    frozenset[tuple[str, str | None, int, tuple[str, int] | None]],
    bool,
]:
    result: set[tuple[str, str | None, int, tuple[str, int] | None]] = set()
    context: tuple[tuple[str, str | None], ...] = ()
    complete = True
    part_pattern = re.compile(
        rf"\b{_PRACTICE_DIRECTION_PART_LABEL}\s+[a-z](?:\.\d+)?"
    )
    paragraph_pattern = re.compile(r"\b(?:paragraphs?|paras?\.?)\b")
    for segment in _pinpoint_parts(value):
        markers = tuple(part_pattern.finditer(segment))
        starts = [markers[0].start()] if markers else []
        for marker in markers[1:]:
            if paragraph_pattern.search(segment[starts[-1] : marker.start()]):
                starts.append(marker.start())
        chunks = tuple(
            segment[start : (starts[index + 1] if index + 1 < len(starts) else None)]
            for index, start in enumerate(starts)
        ) or (segment,)
        for chunk in chunks:
            explicit_parts = _practice_direction_parts(chunk)
            parts = explicit_parts or context
            if not parts:
                continue
            if explicit_parts:
                context = explicit_parts
            parents, descendants = _practice_direction_paragraph_references(chunk)
            if paragraph_pattern.search(chunk) and not parents and not descendants:
                complete = False
            if explicit_parts and not parents and not descendants:
                complete = False
            result.update(
                (part[0], part[1], paragraph, None)
                for part in parts
                for paragraph in parents
            )
            result.update(
                (part[0], part[1], paragraph, descendant)
                for part in parts
                for paragraph, children in descendants.items()
                for descendant in children
            )
    return frozenset(result), complete


def _practice_direction_parts(
    value: str,
) -> tuple[tuple[str, str | None], ...]:
    marker = re.search(
        rf"\b{_PRACTICE_DIRECTION_PART_LABEL}\s+([a-z])(?:\.(\d+))?",
        value,
    )
    paragraph = re.search(r"\b(?:paragraphs?|paras?\.?)\b", value)
    if marker is None:
        return ()
    part = marker.group(1)
    result = [(part, marker.group(2))]
    header = value[marker.end() : (paragraph.start() if paragraph else None)]
    for carried in re.finditer(
        r"(?<![a-z0-9])(?:"
        r"(?P<part>[a-z])(?:\.(?P<subpart>\d+))?"
        r"|\.(?P<same_part_subpart>\d+)"
        r")(?![a-z0-9])",
        header,
    ):
        carried_part = carried.group("part") or part
        carried_subpart = (
            carried.group("subpart") or carried.group("same_part_subpart")
        )
        reference = (carried_part, carried_subpart)
        if reference not in result:
            result.append(reference)
    return tuple(result)


def _practice_direction_reference_matches(
    actual: tuple[str, str | None, int, tuple[str, int] | None],
    expected: tuple[str, str | None, int, tuple[str, int] | None],
) -> bool:
    actual_part, actual_subpart, actual_paragraph, actual_descendant = actual
    expected_part, expected_subpart, expected_paragraph, expected_descendant = expected
    return (
        actual_part == expected_part
        and (
            actual_subpart is None
            or expected_subpart is None
            or actual_subpart == expected_subpart
        )
        and actual_paragraph == expected_paragraph
        and actual_descendant == expected_descendant
    )


def _practice_direction_paragraph_references(
    value: str,
) -> tuple[frozenset[int], dict[int, frozenset[tuple[str, int]]]]:
    marker = re.search(r"\b(?:paragraphs?|paras?\.?)\s+", value)
    if marker is None:
        return frozenset(), {}
    clause = value[marker.end() :]
    metadata = re.search(
        r"(?:\b(?:pages?|effective|current|version|appendix|appendices|lines?)\b"
        r"|\bpp?\.(?=\s*\d))",
        clause,
    )
    if metadata is not None:
        clause = clause[: metadata.start()]
    clause = re.sub(
        r"\b\d{4}-\d{2}-\d{2}\b"
        r"|\b[a-z]+\.?\s+\d{1,2},\s+\d{4}\b"
        r"|\b\d{1,2}/\d{1,2}/\d{4}\b",
        lambda match: " " * len(match.group()),
        clause,
    )
    parents: set[int] = set()
    descendants: dict[int, set[tuple[str, int]]] = {}
    pattern = re.compile(
        r"(?<![\w.(])(?P<paragraph>\d+)"
        r"(?:"
        r"(?:\s*,?\s*(?:subparagraphs?|subparas?\.?)\s*)?"
        r"\((?P<child>[ivxlcdm]+|\d+)\)"
        r"(?:-\((?P<child_end>[ivxlcdm]+|\d+)\))?"
        r"|-(?P<paragraph_end>\d+)"
        r")?"
    )
    matches = tuple(pattern.finditer(clause))
    for index, match in enumerate(matches):
        paragraph = int(match.group("paragraph"))
        child = match.group("child")
        if child is None:
            paragraph_end = match.group("paragraph_end")
            if paragraph_end is None:
                parents.add(paragraph)
                continue
            parent_end = int(paragraph_end)
            if paragraph <= parent_end and parent_end - paragraph <= 100:
                parents.update(range(paragraph, parent_end + 1))
            continue
        paragraph_descendants = descendants.setdefault(paragraph, set())
        paragraph_descendants.update(
            _practice_direction_child_members(child, match.group("child_end"))
        )
        tail_end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(clause)
        )
        tail = clause[match.end() : tail_end]
        for carried in re.finditer(
            r"\((?P<child>[ivxlcdm]+|\d+)\)"
            r"(?:-\((?P<child_end>[ivxlcdm]+|\d+)\))?",
            tail,
        ):
            paragraph_descendants.update(
                _practice_direction_child_members(
                    carried.group("child"),
                    carried.group("child_end"),
                )
            )
    return frozenset(parents), {
        paragraph: frozenset(children) for paragraph, children in descendants.items()
    }


def _practice_direction_child_members(
    child: str,
    child_end: str | None,
) -> frozenset[tuple[str, int]]:
    kind = "numeric" if child.isdigit() else "roman"
    start = int(child) if child.isdigit() else _roman_number(child)
    end = (
        start
        if child_end is None
        else (
            int(child_end)
            if child_end.isdigit()
            else _roman_number(child_end)
        )
    )
    if (
        start is None
        or end is None
        or (child_end is not None and child_end.isdigit() != child.isdigit())
        or end < start
        or end - start > 100
    ):
        return frozenset()
    return frozenset((kind, number) for number in range(start, end + 1))


def _practice_direction_selection_is_allowed(
    actual: tuple[str, str],
    allowed: tuple[ExpectedSourceReference, ...],
) -> bool:
    actual_references, complete = _practice_direction_references(actual[1])
    if not complete:
        return False
    if not actual_references:
        return any(_actual_matches_allowed(actual, reference) for reference in allowed)
    permitted = tuple(
        parsed
        for reference in allowed
        for pinpoint in (reference.pinpoint, *reference.equivalent_pinpoints)
        if (
            parsed := _practice_direction_expected_reference(
                _normalized_pinpoint(pinpoint)
            )
        )
        is not None
    )
    return bool(permitted) and all(
        any(
            _practice_direction_reference_matches(reference, expected)
            for expected in permitted
        )
        for reference in actual_references
    )


def _compact_legislation_reference_matches(
    source: str,
    actual: str,
    expected: str,
) -> bool:
    if source != normalized_text(
        "Superior Court of Justice and Court of Appeal — Fees"
    ):
        return False
    expected_match = re.fullmatch(
        r"section\s+(\d+(?:\.\d+)*)\s*\((\d+)\),?\s*"
        r"paragraph\s+(\d+)"
        r"(?:,?\s*subparagraph\s+([ivxlcdm]+))?",
        expected,
    )
    if expected_match is None:
        return False
    actual_match = re.fullmatch(
        r"(?:o\.\s*reg\.\s*(\d+/\d+),?\s*)?"
        r"s\.\s*(\d+(?:\.\d+)*)\s*\((\d+)\)(\d+)"
        r"(?:\.([ivxlcdm]+))?",
        actual,
    )
    return (
        actual_match is not None
        and actual_match.group(1) in {None, "293/92"}
        and actual_match.groups()[1:]
        == (
            expected_match.group(1),
            expected_match.group(2),
            expected_match.group(3),
            expected_match.group(4),
        )
    )


def _has_contradictory_regulation_identity(source: str, pinpoint: str) -> bool:
    if source != normalized_text(
        "Superior Court of Justice and Court of Appeal — Fees"
    ):
        return False
    identity = re.compile(
        r"(?:nos?\.?|numbers?|#)?\s*(\d+)\s*(/|-|\bof\b)\s*(\d+)"
    )
    for marker in re.finditer(
        r"\breg(?:s|ulations?)?\.?(?=\s|\d|#|$)",
        pinpoint,
    ):
        tail = pinpoint[marker.end() :]
        section = re.search(r"\b(?:ss?\.?|sections?)\s*\d", tail)
        clause = tail[: section.start() if section else None]
        clause = re.sub(
            r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b",
            lambda match: " " * len(match.group()),
            clause,
        )
        identities = tuple(identity.finditer(clause))
        if any(
            not (
                left == "293"
                and (
                    (separator in {"/", "-"} and right == "92")
                    or (separator == "of" and right == "1992")
                )
            )
            for match in identities
            for left, separator, right in (match.groups(),)
        ):
            return True
        residue = clause
        for match in reversed(identities):
            residue = residue[: match.start()] + " " * len(match.group()) + residue[match.end() :]
        if re.search(
            r"(?:^|[,;+&/]\s*|\b(?:and|or|plus)\s+)"
            r"(?:nos?\.?|numbers?|#)?\s*\d+\b",
            residue,
        ):
            return True
    return False


def _legislation_parent_matches(actual: str, expected: str) -> bool:
    expected_path = _legislation_reference_path(expected)
    if expected_path is None:
        return False
    return any(
        len(actual_path) >= len(expected_path)
        and actual_path[: len(expected_path)] == expected_path
        for actual_path in _legislation_reference_paths(actual)
    )


def _legislation_reference_path(value: str) -> tuple[str, ...] | None:
    return _single_deepest_path(_legislation_reference_paths(value))


def _legislation_reference_paths(value: str) -> tuple[tuple[str, ...], ...]:
    normalized = _normalized_pinpoint(value)
    paths: set[tuple[str, ...]] = set()
    reverse = re.finditer(
        r"\b(?:paragraph|para\.?)\s*\(?([a-z0-9.]+)\)?\s+of\s+"
        r"subsection\s+(\d+(?:\.\d+)*)\s*\(([a-z0-9.]+)\)",
        normalized,
    )
    paths.update((section, subsection, paragraph) for paragraph, section, subsection in (
        match.groups() for match in reverse
    ))

    matches = tuple(
        re.finditer(
            r"\b(?:sections?|ss?\.)\s*(?P<number>\d+(?:\.\d+)*)"
            r"(?P<children>(?:\([a-z0-9.]+\))*)",
            normalized,
        )
    )
    for index, match in enumerate(matches):
        base = (
            match.group("number"),
            *re.findall(r"\(([a-z0-9.]+)\)", match.group("children")),
        )
        end = matches[index + 1].start() if index + 1 < len(matches) else len(normalized)
        remainder = normalized[match.end() : end]
        paths.add(base)
        paths.update(_parenthetical_range_paths(base, remainder))
        paths.update(_qualified_descendant_paths(base, remainder))

    if not matches:
        bare = re.fullmatch(
            r"(\d+(?:\.\d+)*)((?:\([a-z0-9.]+\))+)",
            normalized,
        )
        if bare is not None:
            paths.add(
                (
                    bare.group(1),
                    *re.findall(r"\(([a-z0-9.]+)\)", bare.group(2)),
                )
            )
    return tuple(sorted(paths, key=lambda path: (len(path), path)))


def _single_deepest_path(
    paths: tuple[tuple[str, ...], ...],
) -> tuple[str, ...] | None:
    if not paths:
        return None
    depth = max(len(path) for path in paths)
    deepest = tuple(path for path in paths if len(path) == depth)
    return deepest[0] if len(deepest) == 1 else None


def _parenthetical_range_paths(
    base: tuple[str, ...],
    remainder: str,
) -> tuple[tuple[str, ...], ...]:
    if len(base) < 2:
        return ()
    match = re.match(r"\s*-\s*\(([a-z0-9.]+)\)", remainder)
    if match is None:
        return ()
    return tuple(
        (*base[:-1], member)
        for member in _reference_member_range(base[-1], match.group(1))
    )


def _qualified_descendant_paths(
    base: tuple[str, ...],
    remainder: str,
) -> tuple[tuple[str, ...], ...]:
    paragraph = re.search(
        r"\b(?:paragraphs?|paras?\.?)\s*\(?([a-z0-9.]+)\)?"
        r"(?:\s*(?:-|to)\s*\(?([a-z0-9.]+)\)?)?",
        remainder,
    )
    if paragraph is None:
        return ()
    start, end = paragraph.groups()
    members = (start,) if end is None else _reference_member_range(start, end)
    paths = {(*base, member) for member in members}
    subparagraph = re.search(
        r"\b(?:subparagraphs?|subparas?\.?)\s*\(?([a-z0-9.]+)\)?"
        r"(?:\s*(?:-|to)\s*\(?([a-z0-9.]+)\)?)?",
        remainder[paragraph.end() :],
    )
    if subparagraph is not None:
        child_start, child_end = subparagraph.groups()
        children = (
            (child_start,)
            if child_end is None
            else _reference_member_range(child_start, child_end)
        )
        paths.update((*base, member, child) for member in members for child in children)
    return tuple(paths)


def _reference_member_range(start: str, end: str) -> tuple[str, ...]:
    if all(part.isdigit() for value in (start, end) for part in value.split(".")):
        numeric = _numeric_range(start, end)
        if numeric:
            return numeric
    if len(start) == len(end) == 1 and start.isalpha() and end.isalpha():
        first, last = ord(start), ord(end)
        if first <= last and last - first <= 25:
            return tuple(chr(value) for value in range(first, last + 1))
    return ()


def _legislation_subparagraph_matches(actual: str, expected: str) -> bool:
    return any(
        expected_section == actual_section
        and expected_subsection == actual_subsection
        and expected_paragraph == actual_paragraph
        and expected_members.issubset(actual_members)
        for (
            expected_section,
            expected_subsection,
            expected_paragraph,
            expected_members,
        ) in _legislation_subparagraph_references(expected)
        for (
            actual_section,
            actual_subsection,
            actual_paragraph,
            actual_members,
        ) in _legislation_subparagraph_references(actual)
    )


def _legislation_subparagraph_references(
    value: str,
) -> tuple[tuple[str, str, str, frozenset[int]], ...]:
    marker_pattern = re.compile(
        r"\b(?:section|s\.)\s*(?P<expanded_section>\d+)\s*,?\s*"
        r"subsection\s*\((?P<expanded_sub>\d+)\)"
        r"|\b(?:section|s\.)\s*(?P<section>\d+)\s*\((?P<section_sub>\d+)\)"
        r"|\b(?:section|s\.)\s*(?P<bare_section>\d+)\b"
        r"|\bsubsection\s*(?:(?P<subsection_section>\d+)\s*)?"
        r"\((?P<subsection>\d+)\)"
        r"|(?:[;,]\s*|\band\s+)(?P<short_section>\d+)\s*"
        r"\((?P<short_sub>\d+)\)(?=\s*,?\s*"
        r"(?:paragraph|para\.?|item)\b)"
    )
    markers: list[tuple[re.Match[str], str, str | None]] = []
    current_section: str | None = None
    for marker in marker_pattern.finditer(value):
        if marker.group("expanded_section") is not None:
            current_section = marker.group("expanded_section")
            subsection = marker.group("expanded_sub")
        elif marker.group("section") is not None:
            current_section = marker.group("section")
            subsection = marker.group("section_sub")
        elif marker.group("bare_section") is not None:
            current_section = marker.group("bare_section")
            subsection = None
        elif marker.group("short_section") is not None:
            current_section = marker.group("short_section")
            subsection = marker.group("short_sub")
        else:
            current_section = marker.group("subsection_section") or current_section
            subsection = marker.group("subsection")
        if current_section is not None:
            markers.append((marker, current_section, subsection))
    references: list[tuple[str, str, str, frozenset[int]]] = []
    for index, (marker, section, subsection) in enumerate(markers):
        end = markers[index + 1][0].start() if index + 1 < len(markers) else len(value)
        clause = value[marker.end() : end]
        if subsection is None:
            continue
        for verbose in re.finditer(
            r"(?:paragraph|para\.?|item)\s+(\d+)\s*,?\s*"
            r"(?:subparagraphs?|subparas?\.?)\s+"
            r"([ivxlcdm]+(?:\s*(?:,\s*(?:(?:and|or)\s+)?|"
            r"(?:and|or)\s+)[ivxlcdm]+)*)",
            clause,
        ):
            members = _roman_members(verbose.group(2))
            if members is not None:
                references.append(
                    (
                        section,
                        subsection,
                        verbose.group(1),
                        members,
                    )
                )
        for compact in re.finditer(
            r"(?:paragraph|para\.?|item)\s+(\d+)\s*\(([ivxlcdm]+)\)"
            r"(?:\s*-\s*\(([ivxlcdm]+)\))?",
            clause,
        ):
            start, range_end = compact.group(2), compact.group(3)
            start_number = _roman_number(start)
            if start_number is None:
                continue
            if range_end is None:
                members = frozenset((start_number,))
            else:
                end_number = _roman_number(range_end)
                if (
                    end_number is None
                    or end_number < start_number
                    or end_number - start_number > 100
                ):
                    continue
                members = frozenset(range(start_number, end_number + 1))
            references.append(
                (
                    section,
                    subsection,
                    compact.group(1),
                    members,
                )
            )
        for compact_list in re.finditer(
            r"(?:paragraph|para\.?|item)\s+(\d+)\s*"
            r"(\([ivxlcdm]+\)(?:\s*(?:,\s*(?:(?:and|or)\s*)?|"
            r"(?:and|or)\s*)\([ivxlcdm]+\))+)",
            clause,
        ):
            members = _roman_members(compact_list.group(2))
            if members is not None:
                references.append(
                    (
                        section,
                        subsection,
                        compact_list.group(1),
                        members,
                    )
                )
    return tuple(references)


def _roman_members(value: str) -> frozenset[int] | None:
    numerals = re.findall(r"\b[ivxlcdm]+\b", value)
    numbers = tuple(_roman_number(numeral) for numeral in numerals)
    if not numbers or any(number is None for number in numbers):
        return None
    return frozenset(number for number in numbers if number is not None)


def _roman_number(value: str) -> int | None:
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    if (
        not value
        or re.fullmatch(
            r"c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})",
            value,
        )
        is None
        or any(character not in values for character in value)
    ):
        return None
    total = 0
    previous = 0
    for character in reversed(value):
        current = values[character]
        total += -current if current < previous else current
        previous = max(previous, current)
    return total


def _paragraph_range_members(value: str) -> tuple[str, ...]:
    match = re.search(
        r"(?:paragraphs?\s+)?(\d+)\s*(?:to|-)\s*(\d+)",
        _normalized_pinpoint(value),
    )
    if match is None:
        return ()
    start, end = (int(item) for item in match.groups())
    if end < start or end - start > 100:
        return ()
    return tuple(str(item) for item in range(start, end + 1))


def _reference_label(reference: ExpectedSourceReference) -> tuple[str, str]:
    return _normalized_source(reference.source), _normalized_pinpoint(reference.pinpoint)


def _normalized_source(value: object) -> str:
    source = normalized_text(value)
    if _RULES_FORM_SOURCE_LABEL.fullmatch(source):
        return "rules of civil procedure forms"
    return source


def _normalized_pinpoint(value: object) -> str:
    normalized = normalized_text(value).translate(_PINPOINT_DASHES)
    normalized = normalized.translate(str.maketrans("", "", "\"'“”‘’"))
    normalized = re.sub(r"\s+\(", "(", normalized)
    normalized = re.sub(r"\(\s+", "(", normalized)
    normalized = re.sub(r"\s+\)", ")", normalized)
    return re.sub(r"\s*-\s*", "-", normalized)

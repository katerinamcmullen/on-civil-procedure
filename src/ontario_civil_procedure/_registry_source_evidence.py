"""Shared query evidence for Palace direct-source retrieval."""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import log

from ._artifacts import normalize_search
from ._registry_search import (
    _QUERY_EXPANSIONS,
    _QUERY_STOPWORDS,
    _FtsEvidenceProjection,
    _ValidatedSearchQuery,
)

_PRETRIAL_TOKEN_RE = re.compile(r"pre(?:[\-\u2010-\u2015]?trials?)\Z")
_SOURCE_AUTHORITY_TITLE_WORDS = frozenset(
    {
        "act",
        "and",
        "attorney",
        "catalogue",
        "civil",
        "consolidated",
        "court",
        "courts",
        "direction",
        "directions",
        "directory",
        "edition",
        "general",
        "guidance",
        "guide",
        "have",
        "justice",
        "ministry",
        "of",
        "official",
        "ontario",
        "or",
        "practice",
        "procedure",
        "procedures",
        "superior",
        "the",
        "your",
    }
)
_SOURCE_LOW_PRIORITY_TITLE_WORDS = frozenset({"appeal"})
_SOURCE_ASSOCIATION_WORDS = frozenset(
    {
        "a",
        "above",
        "across",
        "after",
        "against",
        "all",
        "along",
        "also",
        "although",
        "am",
        "among",
        "an",
        "and",
        "any",
        "around",
        "as",
        "at",
        "before",
        "be",
        "because",
        "been",
        "being",
        "below",
        "beneath",
        "beside",
        "besides",
        "between",
        "beyond",
        "both",
        "but",
        "by",
        "can",
        "could",
        "current",
        "concerning",
        "despite",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "either",
        "else",
        "except",
        "few",
        "following",
        "for",
        "from",
        "further",
        "furthermore",
        "has",
        "had",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "however",
        "if",
        "i",
        "in",
        "inside",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "like",
        "may",
        "me",
        "might",
        "more",
        "moreover",
        "most",
        "must",
        "my",
        "myself",
        "near",
        "neither",
        "nevertheless",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "one",
        "only",
        "onto",
        "opposite",
        "or",
        "other",
        "otherwise",
        "our",
        "ours",
        "ourselves",
        "out",
        "outside",
        "own",
        "over",
        "past",
        "per",
        "published",
        "regarding",
        "round",
        "same",
        "shall",
        "she",
        "should",
        "since",
        "so",
        "some",
        "still",
        "such",
        "than",
        "through",
        "throughout",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "therefore",
        "these",
        "they",
        "this",
        "those",
        "though",
        "to",
        "too",
        "toward",
        "towards",
        "under",
        "underneath",
        "unlike",
        "unless",
        "until",
        "up",
        "upon",
        "via",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "whereas",
        "whereby",
        "whether",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "within",
        "without",
        "would",
        "yet",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    }
)
_SOURCE_REQUEST_WORDS = frozenset(
    {
        "about",
        "according",
        "compare",
        "describe",
        "explain",
        "give",
        "guidance",
        "guide",
        "identify",
        "listed",
        "official",
        "say",
        "show",
        "source",
        "summarize",
        "versus",
        "vs",
    }
)


@dataclass(frozen=True)
class _SourceFacet:
    matches: frozenset[str]
    weight: float


@dataclass(frozen=True)
class _SourceAspectGroups:
    positions: tuple[int, ...]
    merged: tuple[tuple[str, ...], ...]
    occurrences: tuple[tuple[str, ...], ...]
    occurrence_sequences: tuple[frozenset[tuple[str, ...]], ...]
    evidence_occurrences: tuple[frozenset[int], ...]


_EMPTY_SOURCE_ASPECTS = _SourceAspectGroups((), (), (), (), ())


@dataclass(frozen=True, slots=True)
class _SourceQueryGroups:
    positions: tuple[int, ...]
    occurrences: tuple[tuple[str, ...], ...]
    facets: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class _AuthorityFact:
    id: str
    title: str
    kind: str


@dataclass(frozen=True, slots=True)
class _ProvisionFact:
    authority_id: str
    ordinal: int


@dataclass(frozen=True, slots=True)
class _IssueMembership:
    proposition_id: str
    issue_id: str
    issue_title: str


@dataclass(frozen=True, slots=True)
class _LocatorFact:
    proposition_id: str
    provision_id: str
    authority_id: str


@dataclass(frozen=True)
class _SourceAuthorityEvidence:
    identity_indexes: frozenset[int]
    framing_indexes: frozenset[int]


@dataclass(frozen=True)
class _CourtTermAlternative:
    spans: tuple[tuple[int, int], ...]
    search_tokens: tuple[str, ...]
    primary_match_group: tuple[str, ...]


@dataclass(frozen=True)
class _DirectSourceQuery:
    """One parsed query shared by direct-source recovery and selection."""

    lexical: _ValidatedSearchQuery
    aspects: _SourceAspectGroups
    authority_occurrence_groups: tuple[tuple[str, ...], ...]
    facet_groups: tuple[tuple[str, ...], ...]
    authority_facet_groups: tuple[tuple[str, ...], ...]

    @classmethod
    def prepare(
        cls,
        lexical: _ValidatedSearchQuery,
        groups: _SourceQueryGroups,
        occurrence_sequences: tuple[frozenset[tuple[str, ...]], ...],
    ) -> _DirectSourceQuery:
        aspects = (
            _source_aspect_groups(
                groups.positions,
                groups.occurrences,
                occurrence_sequences,
            )
            if groups.occurrences
            else _EMPTY_SOURCE_ASPECTS
        )
        return cls(
            lexical=lexical,
            aspects=aspects,
            authority_occurrence_groups=tuple(
                _authority_aspect_group(group) for group in aspects.occurrences
            ),
            facet_groups=groups.facets,
            authority_facet_groups=tuple(
                _authority_aspect_group(group) for group in groups.facets
            ),
        )


def _source_query_groups(
    validated: _ValidatedSearchQuery,
    *,
    derive_evidence: bool,
) -> _SourceQueryGroups:
    if not derive_evidence:
        return _SourceQueryGroups((), (), ())
    positioned_groups = tuple(
        (
            position,
            tuple(dict.fromkeys((word, *_QUERY_EXPANSIONS.get(word, ())))),
        )
        for position, token in enumerate(validated.token_occurrences)
        if token not in _QUERY_STOPWORDS
        and (word := _source_word(token).casefold())
        and not _is_source_request_word(token)
    )
    return _SourceQueryGroups(
        positions=tuple(position for position, _ in positioned_groups),
        occurrences=tuple(group for _, group in positioned_groups),
        facets=tuple(
            tuple(dict.fromkeys((token, *_QUERY_EXPANSIONS.get(token, ()))))
            for token in validated.retained_tokens
            if token not in _QUERY_STOPWORDS and not _is_source_request_word(token)
        ),
    )


def _court_term_source_alternative(
    validated: _ValidatedSearchQuery,
) -> _CourtTermAlternative | None:
    words = tuple(
        _source_word(token).casefold() for token in validated.token_occurrences
    )
    phrase_spans: list[tuple[int, int]] = []
    acronym_spans: list[tuple[int, int]] = []
    for index, word in enumerate(words):
        if word in {"cvpt", "cvpts"}:
            acronym_spans.append((index, index))
        if word != "civil" or index + 1 >= len(words):
            continue
        following = words[index + 1]
        if _PRETRIAL_TOKEN_RE.fullmatch(following):
            phrase_spans.append((index, index + 1))
        elif (
            following == "pre"
            and index + 2 < len(words)
            and words[index + 2] in {"trial", "trials"}
        ):
            phrase_spans.append((index, index + 2))
    if bool(phrase_spans) == bool(acronym_spans):
        return None
    if phrase_spans:
        return _CourtTermAlternative(
            spans=tuple(phrase_spans),
            search_tokens=tuple(dict.fromkeys((*validated.tokens, "cvpt"))),
            primary_match_group=("cvpt", "cvpts"),
        )
    return _CourtTermAlternative(
        spans=tuple(acronym_spans),
        search_tokens=tuple(
            dict.fromkeys((*validated.tokens, "civil pre-trial", "civil pretrial"))
        ),
        primary_match_group=(
            "civil pre-trial",
            "civil pretrial",
        ),
    )


def _source_term_context_evidence(
    query: _DirectSourceQuery,
    alternative: _CourtTermAlternative,
    candidate_authorities: tuple[tuple[str, str], ...],
    candidate_projection: _FtsEvidenceProjection,
    authority_projection: _FtsEvidenceProjection,
) -> dict[str, tuple[int, int]]:
    aspects = query.aspects
    if not aspects.occurrences:
        return {}
    primary_matches = candidate_projection.primary_match_ids
    authority_matches = authority_projection.primary_match_ids
    candidate_ids = tuple(record_id for record_id, _ in candidate_authorities)
    framing_indexes = _source_framing_aspects(
        aspects.occurrences,
        authority_matches,
    )
    candidate_set = frozenset(candidate_ids)
    term_positions = frozenset(
        position
        for start, end in alternative.spans
        for position in range(start, end + 1)
    )
    authority_by_candidate = dict(candidate_authorities)
    evidence: dict[str, tuple[int, int]] = {}
    for candidate_id in candidate_ids:
        authority_id = authority_by_candidate[candidate_id]
        matched: list[tuple[int, frozenset[tuple[str, ...]]]] = []
        for index, position in enumerate(aspects.positions):
            if (
                position in term_positions
                or index in framing_indexes
                or authority_id in authority_matches[index]
                or _source_word(aspects.occurrences[index][0]).casefold()
                in _SOURCE_ASSOCIATION_WORDS
                or candidate_id not in primary_matches[index]
                or candidate_set <= primary_matches[index]
            ):
                continue
            distance = min(
                start - position
                if position < start
                else position - end
                if position > end
                else 0
                for start, end in alternative.spans
            )
            matched.append((distance, aspects.occurrence_sequences[index]))
        if not matched:
            continue
        nearest = min(distance for distance, _ in matched)
        nearest_groups = {
            sequences for distance, sequences in matched if distance == nearest
        }
        evidence[candidate_id] = (nearest, -len(nearest_groups))
    return evidence


def _most_specific_regional_authorities(
    evidence: dict[str, _SourceAuthorityEvidence],
    authorities: tuple[_AuthorityFact, ...],
    concepts: dict[str, frozenset[str]],
) -> dict[str, _SourceAuthorityEvidence]:
    if len(evidence) < 2:
        return evidence
    regional_ids = frozenset(
        authority.id
        for authority in authorities
        if authority.id in evidence
        and "region" in normalize_search(authority.title).split()
    )
    return {
        authority_id: source_evidence
        for authority_id, source_evidence in evidence.items()
        if authority_id not in regional_ids
        or not any(
            concepts[authority_id] < concepts[other_id]
            for other_id in regional_ids
            if other_id != authority_id
        )
    }


def _propositions_with_query_issue_identity(
    aspects: _SourceAspectGroups,
    memberships: tuple[_IssueMembership, ...],
    title_sequences: tuple[frozenset[tuple[str, ...]], ...],
) -> frozenset[str]:
    query_concepts = frozenset(
        concept
        for group, sequences in zip(
            aspects.occurrences,
            aspects.occurrence_sequences,
            strict=True,
        )
        for concept in _source_occurrence_concepts(group, sequences)
    )
    issue_titles = {
        membership.issue_id: membership.issue_title for membership in memberships
    }
    title_concepts = _source_title_concept_sets(issue_titles, title_sequences)
    return frozenset(
        membership.proposition_id
        for membership in memberships
        if (concepts := title_concepts.get(membership.issue_id, frozenset()))
        and len(concepts & query_concepts) * 2 > len(concepts)
    )


def _source_authority_evidence(
    query: _DirectSourceQuery,
    authorities: tuple[_AuthorityFact, ...],
    occurrence_projection: _FtsEvidenceProjection,
    title_sequences: tuple[frozenset[tuple[str, ...]], ...],
    *,
    regional: bool = False,
) -> dict[str, _SourceAuthorityEvidence]:
    aspects = query.aspects
    occurrence_authority_matches = occurrence_projection.primary_match_ids
    authority_ids = tuple(authority.id for authority in authorities)
    framing_occurrences = _source_framing_aspects(
        aspects.occurrences,
        occurrence_authority_matches,
    )
    framing_indexes = frozenset(
        index
        for index, occurrences in enumerate(aspects.evidence_occurrences)
        if occurrences and occurrences <= framing_occurrences
    )
    titles = {authority.id: authority.title for authority in authorities}
    title_concepts = _source_title_concept_sets(
        titles,
        title_sequences,
    )
    eligible: dict[str, _SourceAuthorityEvidence] = {}
    for authority_id in authority_ids:
        concepts = title_concepts[authority_id]
        if not concepts:
            continue
        identity_indexes = frozenset(
            index
            for index, occurrences in enumerate(aspects.evidence_occurrences)
            if occurrences
            and all(
                authority_id in occurrence_authority_matches[occurrence]
                for occurrence in occurrences
            )
        )
        matching_concepts = frozenset(
            concept
            for occurrence, (group, sequences, matches) in enumerate(
                zip(
                    aspects.occurrences,
                    aspects.occurrence_sequences,
                    occurrence_authority_matches,
                    strict=True,
                )
            )
            if occurrence not in framing_occurrences and authority_id in matches
            for concept in _source_occurrence_concepts(group, sequences)
            if concept in concepts
        )
        if len(matching_concepts) * 2 > len(concepts):
            eligible[authority_id] = _SourceAuthorityEvidence(
                identity_indexes=identity_indexes,
                framing_indexes=framing_indexes,
            )
    if regional:
        return _most_specific_regional_authorities(
            eligible,
            authorities,
            title_concepts,
        )
    return eligible


def _source_candidate_evidence(
    query: _DirectSourceQuery,
    candidate_authorities: dict[str, str],
    authority_evidence: dict[str, _SourceAuthorityEvidence],
    projection: _FtsEvidenceProjection,
) -> tuple[dict[str, int], frozenset[str]]:
    if not candidate_authorities:
        return {}, frozenset()
    aspects = query.aspects
    provision_matches = projection.all_match_ids
    provision_primary_matches = projection.primary_match_ids
    counts = {record_id: 0 for record_id in candidate_authorities}
    primary_evidence: set[str] = set()
    for index, matches in enumerate(provision_matches):
        if _source_word(aspects.merged[index][0]).casefold() in (
            _SOURCE_ASSOCIATION_WORDS
        ):
            continue
        for record_id in matches & candidate_authorities.keys():
            authority = authority_evidence.get(candidate_authorities[record_id])
            if authority is None or index in (
                authority.identity_indexes | authority.framing_indexes
            ):
                continue
            counts[record_id] += 1
            if record_id in provision_primary_matches[index]:
                primary_evidence.add(record_id)
    return counts, frozenset(primary_evidence)


def _source_locator_evidence(
    query: _DirectSourceQuery,
    locators: tuple[_LocatorFact, ...],
    authority_evidence: dict[str, _SourceAuthorityEvidence],
    memberships: tuple[_IssueMembership, ...],
    proposition_projection: _FtsEvidenceProjection,
    title_sequences: tuple[frozenset[tuple[str, ...]], ...],
) -> dict[str, int]:
    eligible = _propositions_with_query_issue_identity(
        query.aspects,
        memberships,
        title_sequences,
    )
    if not eligible:
        return {}
    authority_by_proposition = {
        locator.proposition_id: locator.authority_id for locator in locators
    }
    counts: dict[str, int] = {}
    for proposition_id in eligible:
        exclusions = authority_evidence.get(
            authority_by_proposition[proposition_id],
            _SourceAuthorityEvidence(frozenset(), frozenset()),
        )
        counts[proposition_id] = sum(
            proposition_id in matches
            for index, matches in enumerate(proposition_projection.primary_match_ids)
            if index not in exclusions.identity_indexes
            and index not in exclusions.framing_indexes
            and _source_word(query.aspects.merged[index][0]).casefold()
            not in _SOURCE_ASSOCIATION_WORDS
        )
    return counts


def _source_aspect_groups(
    raw_positions: tuple[int, ...],
    raw_groups: tuple[tuple[str, ...], ...],
    raw_member_sequences: tuple[frozenset[tuple[str, ...]], ...],
) -> _SourceAspectGroups:
    spaced_matches: list[tuple[int, tuple[str, ...], tuple[int, ...]]] = []
    for compound_occurrence, sequences in enumerate(raw_member_sequences):
        for sequence in sequences:
            if len(sequence) < 2:
                continue
            for start in range(len(raw_groups) - len(sequence) + 1):
                spaced_occurrences = tuple(range(start, start + len(sequence)))
                if (
                    compound_occurrence in spaced_occurrences
                    or any(
                        raw_positions[index] != raw_positions[start] + offset
                        for offset, index in enumerate(spaced_occurrences)
                    )
                    or not all(
                        (lexeme,) in raw_member_sequences[index]
                        for index, lexeme in zip(
                            spaced_occurrences,
                            sequence,
                            strict=True,
                        )
                    )
                ):
                    continue
                spaced_matches.append(
                    (compound_occurrence, sequence, spaced_occurrences)
                )

    spaced_owners: dict[int, int] = {}
    for compound_occurrence, _, spaced_occurrences in sorted(
        spaced_matches,
        key=lambda item: (-len(item[1]), item[2][0], item[0], item[1]),
    ):
        for spaced_occurrence in spaced_occurrences:
            spaced_owners.setdefault(spaced_occurrence, compound_occurrence)

    parents = list(range(len(raw_groups)))
    aliases = set(spaced_owners)

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def merge(left: int, right: int) -> None:
        left_root = root(left)
        right_root = root(right)
        if left_root != right_root:
            parents[max(left_root, right_root)] = min(left_root, right_root)

    for right, sequences in enumerate(raw_member_sequences):
        if right in spaced_owners:
            continue
        for left in range(right):
            if left not in spaced_owners and sequences & raw_member_sequences[left]:
                merge(left, right)
    for spaced_occurrence, compound_occurrence in spaced_owners.items():
        merge(spaced_occurrence, compound_occurrence)

    compound_owners: dict[tuple[str, ...], int] = {}
    for occurrence, sequences in enumerate(raw_member_sequences):
        for sequence in sequences:
            if len(sequence) >= 2:
                compound_owners.setdefault(sequence, occurrence)
    for occurrence, sequences in enumerate(raw_member_sequences):
        if occurrence in aliases or any(len(sequence) >= 2 for sequence in sequences):
            continue
        containing_compounds = {
            compound
            for sequence in sequences
            for compound in compound_owners
            if len(sequence) == 1 and sequence[0] in compound
        }
        if containing_compounds:
            owner_sequence = min(
                containing_compounds,
                key=lambda compound: (compound_owners[compound], compound),
            )
            owner = compound_owners[owner_sequence]
            merge(occurrence, owner)
            aliases.add(occurrence)

    component_map: dict[int, list[int]] = {}
    for occurrence in range(len(raw_groups)):
        component_map.setdefault(root(occurrence), []).append(occurrence)
    components = sorted(component_map.values(), key=lambda indexes: indexes[0])
    merged_groups: list[tuple[str, ...]] = []
    merged_evidence_occurrences: list[frozenset[int]] = []
    for occurrences in components:
        evidence_occurrences = tuple(
            occurrence for occurrence in occurrences if occurrence not in aliases
        )
        if not evidence_occurrences:
            evidence_occurrences = tuple(occurrences)
        merged_evidence_occurrences.append(frozenset(evidence_occurrences))
        members = tuple(
            dict.fromkeys(
                member
                for occurrence in evidence_occurrences
                for member in raw_groups[occurrence]
            )
        )
        merged_groups.append(members)
    return _SourceAspectGroups(
        positions=raw_positions,
        merged=tuple(merged_groups),
        occurrences=raw_groups,
        occurrence_sequences=raw_member_sequences,
        evidence_occurrences=tuple(merged_evidence_occurrences),
    )


def _source_title_groups(
    titles: dict[str, str],
    *,
    additional_title_words: frozenset[str] = frozenset(),
) -> tuple[tuple[str, ...], ...]:
    authority_ids = tuple(titles)
    title_groups = tuple(
        tuple(
            word
            for token in normalize_search(titles[authority_id]).split()
            if token not in _QUERY_STOPWORDS
            and (word := _source_word(token).casefold())
            and word not in _SOURCE_ASSOCIATION_WORDS
            and word not in _SOURCE_REQUEST_WORDS
        )
        for authority_id in authority_ids
    )
    return (
        *title_groups,
        tuple(sorted(_SOURCE_AUTHORITY_TITLE_WORDS | additional_title_words)),
        tuple(sorted(_SOURCE_LOW_PRIORITY_TITLE_WORDS)),
    )


def _source_title_concept_sets(
    titles: dict[str, str],
    sequence_sets: tuple[frozenset[tuple[str, ...]], ...],
) -> dict[str, frozenset[str]]:
    authority_ids = tuple(titles)
    source_name_concepts = frozenset(
        _source_concept_key(lexeme)
        for sequence in sequence_sets[-2]
        for lexeme in sequence
    )
    low_priority_concepts = frozenset(
        _source_concept_key(lexeme)
        for sequence in sequence_sets[-1]
        for lexeme in sequence
    )
    concepts_by_authority: dict[str, frozenset[str]] = {}
    for index, authority_id in enumerate(authority_ids):
        non_grammatical = frozenset(
            concept
            for sequence in sequence_sets[index]
            for lexeme in sequence
            if (concept := _source_concept_key(lexeme))
        )
        subject = non_grammatical - source_name_concepts
        preferred_subject = subject - low_priority_concepts
        concepts_by_authority[authority_id] = preferred_subject or subject
    return concepts_by_authority


def _source_occurrence_concepts(
    group: tuple[str, ...],
    member_sequences: frozenset[tuple[str, ...]],
) -> frozenset[str]:
    concepts = {
        _source_concept_key(word)
        for token in _authority_aspect_group(group)
        if (word := _source_word(token).casefold())
        and any(character.isalnum() for character in word)
    }
    concepts.update(
        _source_concept_key(lexeme)
        for sequence in member_sequences
        for lexeme in sequence
    )
    return frozenset(concepts)


def _source_concept_key(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return f"{word[:-3]}y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("is", "ss", "us")):
        return word[:-1]
    return word


def _source_facets(
    query: _DirectSourceQuery,
    candidate_ids: tuple[str, ...],
    provision_projection: _FtsEvidenceProjection,
    authority_projection: _FtsEvidenceProjection,
) -> tuple[_SourceFacet, ...]:
    aspect_groups = query.facet_groups
    if not aspect_groups or not candidate_ids:
        return ()
    match_sets = provision_projection.all_match_ids
    authority_match_sets = authority_projection.primary_match_ids
    source_framing_indexes = _source_framing_aspects(
        aspect_groups,
        authority_match_sets,
    )
    candidate_set = frozenset(candidate_ids)
    threshold = max(1, len(candidate_ids) // 2)
    facets: list[_SourceFacet] = []
    for index, matches in enumerate(match_sets):
        if index in source_framing_indexes:
            continue
        match_count = len(matches & candidate_set)
        if not 0 < match_count <= threshold:
            continue
        weight = log((len(candidate_ids) + 1) / (match_count + 1))
        if weight > 0:
            facets.append(_SourceFacet(matches=matches, weight=weight))
    return tuple(facets)


def _source_framing_aspects(
    aspect_groups: tuple[tuple[str, ...], ...],
    authority_match_sets: tuple[frozenset[str], ...],
) -> frozenset[int]:
    framing: set[int] = set()
    for index, (group, matches) in enumerate(
        zip(aspect_groups, authority_match_sets, strict=True)
    ):
        if not matches or not group[0].endswith(("'s", "’s")):
            continue
        framing.add(index)
        preceding = index - 1
        while preceding >= 0 and authority_match_sets[preceding]:
            framing.add(preceding)
            preceding -= 1
    return frozenset(framing)


def _is_source_request_word(token: str) -> bool:
    return _source_word(token) in _SOURCE_REQUEST_WORDS


def _source_word(token: str) -> str:
    start = 0
    end = len(token)
    while start < end and not token[start].isalnum():
        start += 1
    while end > start and not token[end - 1].isalnum():
        end -= 1
    return token[start:end]


def _authority_aspect_group(group: tuple[str, ...]) -> tuple[str, ...]:
    token = group[0]
    if token.endswith(("'s", "’s")) and len(token) > 2:
        return (*group, token[:-2])
    return group

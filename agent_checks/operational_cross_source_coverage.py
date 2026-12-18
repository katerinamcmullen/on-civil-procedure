from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ontario_civil_procedure._registry_source_search import (
    _search_registry_source_candidates,
)
from ontario_civil_procedure.compiler import compile_release
from ontario_civil_procedure.model import CompiledRelease, Form, Provision
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

from .operational_cross_source_questions import (
    CROSS_SOURCE_CORPUS_VERSION,
    CROSS_SOURCE_QUESTIONS,
    FORMS,
    CrossSourceQuestion,
)
from .operational_question_corpus_v2 import OPERATIONAL_V2_QUESTIONS

DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)

_EXPECTED_FAMILY_COUNTS = {
    "form_rule": 8,
    "form_fee": 8,
    "filing_fee_waiver": 8,
    "directory_calendly": 8,
    "regional_overlay": 8,
    "guide_rule_direction": 8,
}
_EXPECTED_SET_SIZE_COUNTS = {2: 32, 3: 12, 4: 4}
_EXPECTED_QUERY_FORM_COUNTS = {"list": 18, "comparison": 18, "multi_part": 12}


def validate_cross_source_questions(
    compiled: CompiledRelease,
    questions: tuple[CrossSourceQuestion, ...] = CROSS_SOURCE_QUESTIONS,
) -> None:
    """Refuse an internally inconsistent reviewed development bank."""

    if len(questions) != 48:
        raise ValueError("cross-source development bank must contain 48 questions")
    _require_counts(
        Counter(item.source_family for item in questions),
        _EXPECTED_FAMILY_COUNTS,
        "source-family",
    )
    _require_counts(
        Counter(len(item.required_provision_ids) for item in questions),
        _EXPECTED_SET_SIZE_COUNTS,
        "required-set-size",
    )
    _require_counts(
        Counter(item.query_form for item in questions),
        _EXPECTED_QUERY_FORM_COUNTS,
        "query-form",
    )
    _require_unique((item.scenario_id for item in questions), "scenario id")
    _require_unique((item.question for item in questions), "question")

    provisions = {
        provision.provision_id: provision
        for authority in compiled.authorities
        for provision in authority.provisions
    }
    observed_v2_sets = {
        frozenset(question.required_provision_ids)
        for question in OPERATIONAL_V2_QUESTIONS
        if question.stratum == "cross-source"
    }
    observed_v2_text = {
        question.question
        for question in OPERATIONAL_V2_QUESTIONS
        if question.stratum == "cross-source"
    }
    for question in questions:
        required = frozenset(question.required_provision_ids)
        relevant = frozenset(question.relevant_provision_ids)
        declared_authorities = frozenset(question.authority_ids)
        if len(required) != len(question.required_provision_ids):
            raise ValueError(f"{question.scenario_id} repeats a required provision")
        if len(relevant) != len(question.relevant_provision_ids):
            raise ValueError(f"{question.scenario_id} repeats a relevant provision")
        if len(declared_authorities) != len(question.authority_ids):
            raise ValueError(f"{question.scenario_id} repeats an authority")
        if len(declared_authorities) < 2:
            raise ValueError(f"{question.scenario_id} is not cross-source")
        if not required <= relevant:
            raise ValueError(
                f"{question.scenario_id} relevant provisions omit a required record"
            )
        if question.question in observed_v2_text or any(
            observed <= required for observed in observed_v2_sets
        ):
            raise ValueError(
                f"{question.scenario_id} contains an observed operational-v2.1 "
                "cross-source case"
            )
        required_authorities: set[str] = set()
        for provision_id in relevant:
            provision = provisions.get(provision_id)
            if provision is None:
                raise ValueError(
                    f"{question.scenario_id} references a missing provision: "
                    f"{provision_id}"
                )
            if provision.verification_status.value != "verified":
                raise ValueError(
                    f"{question.scenario_id} references an unverified provision: "
                    f"{provision_id}"
                )
            if provision_id in required:
                required_authorities.add(provision.authority_id)
        if required_authorities != set(declared_authorities):
            raise ValueError(
                f"{question.scenario_id} declared authorities do not match its "
                "required provisions"
            )


def cross_source_coverage(
    registry: Registry,
    questions: tuple[CrossSourceQuestion, ...] = CROSS_SOURCE_QUESTIONS,
    *,
    limit: int = 5,
) -> dict[str, object]:
    """Measure cross-source coverage through the public Palace search result."""

    catalog_provisions = registry.authority_excerpt(FORMS, limit=None).provisions
    reviewed_provision_ids = {
        provision_id
        for question in questions
        for provision_id in question.relevant_provision_ids
    }
    provision_authorities = {
        provision_id: registry.provision(provision_id).authority_id
        for provision_id in reviewed_provision_ids
    }
    cases = tuple(
        _case_result(
            registry,
            question,
            catalog_provisions=catalog_provisions,
            provision_authorities=provision_authorities,
            limit=limit,
        )
        for question in questions
    )
    return {
        "version": CROSS_SOURCE_CORPUS_VERSION,
        "questions_sha256": cross_source_questions_digest(questions),
        "question_count": len(questions),
        "search_limit": limit,
        **_summary(cases),
        "by_source_family": _grouped_summary(cases, "source_family"),
        "by_required_set_size": _grouped_summary(cases, "required_set_size"),
        "by_query_form": _grouped_summary(cases, "query_form"),
        "by_authority_count": _grouped_summary(cases, "authority_count"),
        "cases": cases,
    }


def cross_source_questions_digest(
    questions: tuple[CrossSourceQuestion, ...] = CROSS_SOURCE_QUESTIONS,
) -> str:
    payload = [
        {
            "scenario_id": item.scenario_id,
            "source_family": item.source_family,
            "query_form": item.query_form,
            "question": item.question,
            "authority_ids": item.authority_ids,
            "required_provision_ids": item.required_provision_ids,
            "relevant_provision_ids": item.relevant_provision_ids,
            "rationale": item.rationale,
            "reviewed_on": item.reviewed_on,
        }
        for item in questions
    ]
    return sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args(argv)

    with TemporaryDirectory(prefix="ontario-cross-source-coverage-") as temporary:
        compiled = compile_release(args.source)
        validate_cross_source_questions(compiled)
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = cross_source_coverage(registry, limit=args.limit)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _case_result(
    registry: Registry,
    question: CrossSourceQuestion,
    *,
    catalog_provisions: tuple[Provision, ...],
    provision_authorities: dict[str, str],
    limit: int,
) -> dict[str, object]:
    result = search_palace(registry, question.question, limit=limit)
    room_ids = {
        provision_id
        for hit in result.hits
        for reference in hit.source_references
        for provision_id in reference.provision_ids
    }
    form_catalog_ids = {
        provision_id
        for hit in result.hits
        for form in hit.forms
        for provision_id in _catalog_provision_ids(form, catalog_provisions)
    }
    candidates = _search_registry_source_candidates(
        registry._require_connection(),
        question.question,
        room_ids,
        limit,
    )
    ordered_source_hit_ids = tuple(
        hit.provision.provision_id for hit in result.source_hits
    )
    source_hit_ids = set(ordered_source_hit_ids)
    observed_ids = room_ids | form_catalog_ids | source_hit_ids
    required_ids = set(question.required_provision_ids)
    relevant_ids = set(question.relevant_provision_ids)
    found_ids = required_ids & observed_ids
    candidate_ranks = {hit.record_id: hit.rank for hit in candidates.hits}
    found_authorities = {
        provision_authorities[provision_id] for provision_id in found_ids
    }
    statuses = {
        provision_id: _required_status(
            provision_id,
            room_ids=room_ids,
            form_catalog_ids=form_catalog_ids,
            source_hit_ids=source_hit_ids,
            candidate_ranks=candidate_ranks,
        )
        for provision_id in sorted(required_ids)
    }
    return {
        "scenario_id": question.scenario_id,
        "source_family": question.source_family,
        "query_form": question.query_form,
        "required_set_size": len(required_ids),
        "authority_count": len(question.authority_ids),
        "question": question.question,
        "authority_ids": list(question.authority_ids),
        "required_provision_ids": sorted(required_ids),
        "relevant_provision_ids": sorted(relevant_ids),
        "observed_provision_ids": sorted(observed_ids),
        "room_provision_ids": sorted(room_ids),
        "form_catalog_provision_ids": sorted(form_catalog_ids),
        "source_hit_ids": list(ordered_source_hit_ids),
        "source_hits": [
            {
                "provision_id": hit.provision.provision_id,
                "rank": hit.rank,
                "retrieval_score": hit.retrieval_score,
            }
            for hit in result.source_hits
        ],
        "source_candidates": [
            {
                "provision_id": hit.record_id,
                "rank": hit.rank,
                "retrieval_score": hit.retrieval_score,
                "matched_fields": hit.matched_fields,
                "excluded_by_room_grounding": hit.record_id in room_ids,
                "represented_by_form": hit.record_id in form_catalog_ids,
                "selected_as_source_hit": hit.record_id in source_hit_ids,
            }
            for hit in candidates.hits
        ],
        "required_record_status": statuses,
        "required_candidate_ranks": {
            provision_id: candidate_ranks.get(provision_id)
            for provision_id in sorted(required_ids)
        },
        "missing_required_candidate_ids": sorted(
            provision_id
            for provision_id, status in statuses.items()
            if status == "candidate_missing"
        ),
        "found_required_ids": sorted(found_ids),
        "missing_required_ids": sorted(required_ids - observed_ids),
        "irrelevant_observed_ids": sorted(observed_ids - relevant_ids),
        "complete": required_ids <= observed_ids,
        "expected_authorities_represented": set(question.authority_ids)
        <= found_authorities,
        "public_result_truncated": result.truncated,
        "source_hits_truncated": result.source_hits_truncated,
    }


def _required_status(
    provision_id: str,
    *,
    room_ids: set[str],
    form_catalog_ids: set[str],
    source_hit_ids: set[str],
    candidate_ranks: dict[str, int],
) -> str:
    if provision_id in room_ids:
        return "room_grounded"
    if provision_id in form_catalog_ids:
        return "form_grounded"
    if provision_id in source_hit_ids:
        return "source_selected"
    if provision_id in candidate_ranks:
        return "candidate_unselected"
    return "candidate_missing"


def _catalog_provision_ids(
    form: Form,
    catalog_provisions: tuple[Provision, ...],
) -> tuple[str, ...]:
    download = str(form.official_download_url)
    return tuple(
        provision.provision_id
        for provision in catalog_provisions
        if provision.text is not None and download in provision.text
    )


def _summary(cases: tuple[dict[str, object], ...]) -> dict[str, object]:
    question_count = len(cases)
    complete = sum(bool(item["complete"]) for item in cases)
    authorities_complete = sum(
        bool(item["expected_authorities_represented"]) for item in cases
    )
    required = sum(len(_strings(item["required_provision_ids"])) for item in cases)
    found = sum(len(_strings(item["found_required_ids"])) for item in cases)
    returned = sum(len(_strings(item["observed_provision_ids"])) for item in cases)
    relevant = sum(
        len(
            set(_strings(item["observed_provision_ids"]))
            & set(_strings(item["relevant_provision_ids"]))
        )
        for item in cases
    )
    source_hits = sum(len(_strings(item["source_hit_ids"])) for item in cases)
    relevant_source_hits = sum(
        len(
            set(_strings(item["source_hit_ids"]))
            & set(_strings(item["relevant_provision_ids"]))
        )
        for item in cases
    )
    status_counts = Counter(
        status
        for item in cases
        for status in _status_values(item["required_record_status"])
    )
    return {
        "complete_questions": complete,
        "complete_question_rate": _rate(complete, question_count),
        "expected_authorities_represented_questions": authorities_complete,
        "expected_authorities_represented_rate": _rate(
            authorities_complete, question_count
        ),
        "required_records_found": found,
        "required_records": required,
        "required_record_recall": _rate(found, required),
        "relevant_records_returned": relevant,
        "records_returned": returned,
        "returned_record_relevance": _rate(relevant, returned),
        "relevant_source_hits": relevant_source_hits,
        "source_hits_returned": source_hits,
        "source_hit_relevance": _rate(relevant_source_hits, source_hits),
        "required_record_status_counts": dict(sorted(status_counts.items())),
    }


def _grouped_summary(
    cases: tuple[dict[str, object], ...],
    key: str,
) -> dict[str, object]:
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in cases:
        groups[str(item[key])].append(item)
    return {
        label: _summary(tuple(items))
        for label, items in sorted(groups.items(), key=lambda item: item[0])
    }


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TypeError("coverage report expected a list of strings")
    return tuple(value)


def _status_values(value: object) -> tuple[str, ...]:
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    ):
        raise TypeError("coverage report expected a string status mapping")
    return tuple(value.values())


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _require_counts(
    actual: Counter[Any],
    expected: dict[Any, int],
    label: str,
) -> None:
    if dict(actual) != expected:
        raise ValueError(f"unexpected cross-source {label} distribution: {actual}")


def _require_unique(values: Iterable[str], label: str) -> None:
    materialized = tuple(values)
    if len(set(materialized)) != len(materialized):
        raise ValueError(f"cross-source development bank repeats a {label}")


if __name__ == "__main__":
    raise SystemExit(main())

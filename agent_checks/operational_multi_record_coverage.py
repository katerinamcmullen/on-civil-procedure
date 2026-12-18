from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ontario_civil_procedure.compiler import compile_release
from ontario_civil_procedure.model import CompiledRelease
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

from .operational_multi_record_questions import (
    FORMS_AUTHORITY,
    MULTI_RECORD_CORPUS_VERSION,
    SAME_SOURCE_MULTI_RECORD_QUESTIONS,
    MultiRecordQuestion,
)
from .operational_question_corpus_v2 import OPERATIONAL_V2_QUESTIONS
from .retrieval_coverage import RetrievalQuestion, collect_retrieval_coverage

DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)

_EXPECTED_SOURCE_COUNTS = {
    "forms": 8,
    "scheduling": 8,
    "calendly": 8,
    "filing": 8,
    "case_center": 8,
    "fees": 8,
}
_EXPECTED_SET_SIZE_COUNTS = {2: 18, 3: 18, 4: 6, 5: 6}
_EXPECTED_QUERY_FORM_COUNTS = {"list": 18, "comparison": 18, "multi_part": 12}


def validate_multi_record_questions(
    compiled: CompiledRelease,
    questions: tuple[MultiRecordQuestion, ...] = SAME_SOURCE_MULTI_RECORD_QUESTIONS,
) -> None:
    """Refuse an internally inconsistent reviewed development bank."""

    if len(questions) != 48:
        raise ValueError("multi-record development bank must contain 48 questions")
    _require_counts(
        Counter(item.source_family for item in questions),
        _EXPECTED_SOURCE_COUNTS,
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

    authorities = {
        provision.provision_id: authority.authority_id
        for authority in compiled.authorities
        for provision in authority.provisions
    }
    verification = {
        provision.provision_id: provision.verification_status.value
        for authority in compiled.authorities
        for provision in authority.provisions
    }
    observed_v2_sets = {
        frozenset(question.required_provision_ids)
        for question in OPERATIONAL_V2_QUESTIONS
        if len(question.required_provision_ids) > 1
    }
    observed_v2_text = {question.question for question in OPERATIONAL_V2_QUESTIONS}
    for question in questions:
        required = frozenset(question.required_provision_ids)
        relevant = frozenset(question.relevant_provision_ids)
        if len(required) != len(question.required_provision_ids):
            raise ValueError(f"{question.scenario_id} repeats a required provision")
        if len(relevant) != len(question.relevant_provision_ids):
            raise ValueError(f"{question.scenario_id} repeats a relevant provision")
        if not required <= relevant:
            raise ValueError(
                f"{question.scenario_id} relevant provisions omit a required record"
            )
        repeats_observed_set = any(
            observed <= required for observed in observed_v2_sets
        )
        if repeats_observed_set or question.question in observed_v2_text:
            raise ValueError(
                f"{question.scenario_id} contains an observed operational-v2.1 case"
            )
        for provision_id in relevant:
            if authorities.get(provision_id) != question.authority_id:
                raise ValueError(
                    f"{question.scenario_id} references a missing or wrong-authority "
                    f"provision: {provision_id}"
                )
            if verification[provision_id] != "verified":
                raise ValueError(
                    f"{question.scenario_id} references an unverified provision: "
                    f"{provision_id}"
                )


def multi_record_coverage(
    registry: Registry,
    questions: tuple[MultiRecordQuestion, ...] = SAME_SOURCE_MULTI_RECORD_QUESTIONS,
    *,
    limit: int = 5,
) -> dict[str, object]:
    """Measure source coverage exposed by the public Palace search result."""

    catalog_provisions = registry.authority_excerpt(
        FORMS_AUTHORITY,
        limit=None,
    ).provisions
    coverage = collect_retrieval_coverage(
        registry,
        tuple(
            RetrievalQuestion(
                scenario_id=question.scenario_id,
                source_family=question.source_family,
                query_form=question.query_form,
                question=question.question,
                required_provision_ids=question.required_provision_ids,
                relevant_provision_ids=question.relevant_provision_ids,
            )
            for question in questions
        ),
        catalog_provisions=catalog_provisions,
        limit=limit,
    ).report()
    return {
        "version": MULTI_RECORD_CORPUS_VERSION,
        "questions_sha256": multi_record_questions_digest(questions),
        **coverage,
    }


def multi_record_questions_digest(
    questions: tuple[MultiRecordQuestion, ...] = SAME_SOURCE_MULTI_RECORD_QUESTIONS,
) -> str:
    payload = [
        {
            "scenario_id": item.scenario_id,
            "source_family": item.source_family,
            "authority_id": item.authority_id,
            "query_form": item.query_form,
            "question": item.question,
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

    with TemporaryDirectory(prefix="ontario-multi-record-coverage-") as temporary:
        compiled = compile_release(args.source)
        validate_multi_record_questions(compiled)
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = multi_record_coverage(registry, limit=args.limit)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _require_counts(
    actual: Counter[Any],
    expected: dict[Any, int],
    label: str,
) -> None:
    if dict(actual) != expected:
        raise ValueError(f"unexpected multi-record {label} distribution: {actual}")


def _require_unique(values: Iterable[str], label: str) -> None:
    materialized = tuple(values)
    if len(set(materialized)) != len(materialized):
        raise ValueError(f"multi-record development bank repeats a {label}")


if __name__ == "__main__":
    raise SystemExit(main())

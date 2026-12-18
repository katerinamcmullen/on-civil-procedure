from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ontario_civil_procedure import Registry, build_profile, compile_profile

from .federal_question_corpus import (
    FEDERAL_QUESTION_BANK,
    FederalQuestion,
    FederalQuestionCorpus,
    FederalQuestionPartition,
    load_federal_question_corpus,
)
from .federal_research_benchmark import FEDERAL_PROFILE, expected_federal_benchmark
from .retrieval_coverage import RetrievalQuestion, collect_retrieval_coverage

_ACCEPTABLE_EVIDENCE_IDS = dict(
    expected_federal_benchmark().acceptable_evidence_ids
)


def federal_retrieval_coverage(
    registry: Registry,
    corpus: FederalQuestionCorpus,
    *,
    partition: FederalQuestionPartition | None = None,
    limit: int = 5,
) -> dict[str, object]:
    questions = tuple(
        item
        for item in corpus.questions
        if partition is None or item.partition == partition
    )
    coverage = collect_retrieval_coverage(
        registry,
        tuple(_retrieval_question(item) for item in questions),
        limit=limit,
    ).report(diagnose=True)
    return {
        "version": corpus.version,
        "reviewed_on": corpus.reviewed_on.isoformat(),
        "partition": partition,
        "questions_sha256": _questions_digest(questions),
        "authority_count_distribution": dict(
            sorted(Counter(len(item.authority_ids) for item in questions).items())
        ),
        **coverage,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, default=FEDERAL_PROFILE)
    parser.add_argument("--bank", type=Path, default=FEDERAL_QUESTION_BANK)
    parser.add_argument("--partition", choices=("development", "holdout"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args(argv)

    corpus = load_federal_question_corpus(compile_profile(args.profile), args.bank)
    with TemporaryDirectory(prefix="federal-courts-coverage-") as temporary:
        artifacts = build_profile(args.profile, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = federal_retrieval_coverage(
                registry,
                corpus,
                partition=args.partition,
                limit=args.limit,
            )
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _retrieval_question(item: FederalQuestion) -> RetrievalQuestion:
    required_ids = frozenset(item.required_provision_ids)
    return RetrievalQuestion(
        scenario_id=item.scenario_id,
        source_family=item.lane,
        query_form=item.query_form,
        question=item.question,
        required_provision_ids=item.required_provision_ids,
        relevant_provision_ids=item.required_provision_ids,
        acceptable_evidence_ids=tuple(
            (required_id, evidence_ids)
            for required_id, evidence_ids in _ACCEPTABLE_EVIDENCE_IDS.items()
            if required_id in required_ids
        ),
    )


def _questions_digest(questions: tuple[FederalQuestion, ...]) -> str:
    payload = [
        {
            "scenario_id": item.scenario_id,
            "lane": item.lane,
            "query_form": item.query_form,
            "partition": item.partition,
            "question": item.question,
            "source_refs": item.source_refs,
            "authority_ids": item.authority_ids,
            "required_provision_ids": item.required_provision_ids,
        }
        for item in questions
    ]
    return sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())

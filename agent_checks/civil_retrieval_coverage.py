from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ontario_civil_procedure import Registry, build_profile, compile_profile

from .civil_question_corpus import (
    CIVIL_QUESTION_BANK,
    CivilQuestion,
    CivilQuestionCorpus,
    CivilQuestionPartition,
    load_civil_question_corpus,
)
from .retrieval_coverage import RetrievalQuestion, collect_retrieval_coverage

ROOT = Path(__file__).parents[1]
CIVIL_PROFILE = ROOT / "data" / "profiles" / "ontario-civil-procedure-v1.yaml"

_FORM_AUTHORITIES = (
    "authority.ontario-rules-civil-form-content",
    "authority.ontario-rules-civil-estate-form-content",
    "authority.ontario-fee-waiver-form-content",
    "authority.ontario-bilingual-proceeding-form-content",
    "authority.ontario-evidence-certificate-form-content",
    "authority.ontario-juries-form-content",
    "authority.ontario-small-claims-form-content",
    "authority.ontario-construction-form-content",
    "authority.ontario-interprovincial-summons-form-content",
    "authority.ontario-mortgages-form-content",
    "authority.ontario-commercial-bankruptcy-form-content",
    "authority.osb-insolvency-form-content",
)


def civil_retrieval_coverage(
    registry: Registry,
    corpus: CivilQuestionCorpus,
    *,
    partition: CivilQuestionPartition | None = None,
    limit: int = 5,
) -> dict[str, object]:
    questions = tuple(
        item
        for item in corpus.questions
        if partition is None or item.partition == partition
    )
    catalog_provisions = tuple(
        provision
        for authority_id in _FORM_AUTHORITIES
        for provision in registry.authority_excerpt(
            authority_id,
            limit=None,
        ).provisions
    )
    coverage = collect_retrieval_coverage(
        registry,
        tuple(_retrieval_question(item) for item in questions),
        catalog_provisions=catalog_provisions,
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
    parser.add_argument("--profile", type=Path, default=CIVIL_PROFILE)
    parser.add_argument("--bank", type=Path, default=CIVIL_QUESTION_BANK)
    parser.add_argument("--partition", choices=("development", "holdout"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args(argv)

    compiled = compile_profile(args.profile)
    corpus = load_civil_question_corpus(compiled, args.bank)
    with TemporaryDirectory(prefix="ontario-civil-coverage-") as temporary:
        artifacts = build_profile(args.profile, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = civil_retrieval_coverage(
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


def _retrieval_question(question: CivilQuestion) -> RetrievalQuestion:
    return RetrievalQuestion(
        scenario_id=question.scenario_id,
        source_family=question.lane,
        query_form=question.query_form,
        question=question.question,
        required_provision_ids=question.required_provision_ids,
        relevant_provision_ids=question.required_provision_ids,
    )


def _questions_digest(questions: tuple[CivilQuestion, ...]) -> str:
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

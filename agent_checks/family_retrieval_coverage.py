from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ontario_civil_procedure.compiler import compile_release
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

from .family_question_corpus import (
    FAMILY_QUESTION_BANK,
    FamilyQuestionCorpus,
    load_family_question_corpus,
)
from .retrieval_coverage import RetrievalQuestion, collect_retrieval_coverage

DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-family-procedure-v1"
)
_FORM_AUTHORITY = "authority.ontario-family-law-form-content"


def family_retrieval_coverage(
    registry: Registry,
    corpus: FamilyQuestionCorpus,
    *,
    limit: int = 5,
) -> dict[str, object]:
    catalog_provisions = registry.authority_excerpt(
        _FORM_AUTHORITY,
        limit=None,
    ).provisions
    coverage = collect_retrieval_coverage(
        registry,
        tuple(
            RetrievalQuestion(
                scenario_id=item.scenario_id,
                source_family=item.lane,
                query_form=item.query_form,
                question=item.question,
                required_provision_ids=item.required_provision_ids,
                relevant_provision_ids=item.required_provision_ids,
            )
            for item in corpus.questions
        ),
        catalog_provisions=catalog_provisions,
        limit=limit,
    ).report(diagnose=True)
    return {
        "version": corpus.version,
        "reviewed_on": corpus.reviewed_on.isoformat(),
        "questions_sha256": _questions_digest(corpus),
        "authority_count_distribution": dict(
            sorted(Counter(len(item.authority_ids) for item in corpus.questions).items())
        ),
        **coverage,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--bank", type=Path, default=FAMILY_QUESTION_BANK)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args(argv)

    compiled = compile_release(args.source)
    corpus = load_family_question_corpus(compiled, args.bank)
    with TemporaryDirectory(prefix="ontario-family-coverage-") as temporary:
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = family_retrieval_coverage(registry, corpus, limit=args.limit)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _questions_digest(corpus: FamilyQuestionCorpus) -> str:
    payload = [
        {
            "scenario_id": item.scenario_id,
            "lane": item.lane,
            "query_form": item.query_form,
            "question": item.question,
            "source_refs": item.source_refs,
            "authority_ids": item.authority_ids,
            "required_provision_ids": item.required_provision_ids,
        }
        for item in corpus.questions
    ]
    return sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())

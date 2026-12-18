from __future__ import annotations

from collections import Counter
from pathlib import Path

from agent_checks.civil_question_corpus import load_civil_question_corpus
from agent_checks.civil_retrieval_coverage import CIVIL_PROFILE
from ontario_civil_procedure import Registry, compile_profile


def test_civil_questions_resolve_to_openable_reviewed_records(
    ontario_registry: Path,
) -> None:
    corpus = load_civil_question_corpus(compile_profile(CIVIL_PROFILE))

    assert len(corpus.questions) == 64
    assert Counter(item.partition for item in corpus.questions) == {
        "development": 40,
        "holdout": 24,
    }
    assert set(Counter(item.lane for item in corpus.questions).values()) == {8}

    with Registry.open(ontario_registry) as registry:
        for question in corpus.questions:
            opened = {
                registry.provision(provision_id).provision_id
                for provision_id in question.required_provision_ids
            }
            assert opened == set(question.required_provision_ids)

    expert = next(
        item for item in corpus.questions if item.scenario_id == "civil-core-05"
    )
    assert any(
        item.startswith("provision.ontario-rules-civil-form-content.53-")
        for item in expert.required_provision_ids
    )

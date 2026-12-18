from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml

from agent_checks.answer_holdout import load_answer_holdout
from ontario_civil_procedure import compile_release


def _banks(provision_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    questions = {
        "version": "synthetic-holdout-v1",
        "reviewed_on": "2026-09-03",
        "questions": [
            {
                "scenario_id": "synthetic-true",
                "family_id": "synthetic-family-true",
                "coverage_stratum": "ontario_civil",
                "challenge_kind": "true",
                "audience": "public",
                "intended_jurisdiction": "Fictional Filing League",
                "question": "In the Fictional Filing League, is this true?",
            },
            {
                "scenario_id": "synthetic-out",
                "family_id": "synthetic-family-out",
                "coverage_stratum": "ontario_civil",
                "challenge_kind": "out_of_scope",
                "audience": "public",
                "intended_jurisdiction": "Fictional Filing League",
                "question": "Which uncollected fictional decision controls?",
            },
        ],
    }
    oracles = {
        "version": "synthetic-oracle-v1",
        "question_version": questions["version"],
        "reviewed_on": questions["reviewed_on"],
        "oracles": [
            {
                "scenario_id": "synthetic-true",
                "sources": {"rule": provision_id},
                "answer_points": [
                    {
                        "point_id": "answer",
                        "criterion": "Give the supported fictional answer.",
                        "fact_basis": "The fictional handbook supplies the answer.",
                        "supporting_source_refs": ["rule"],
                    }
                ],
                "critical_errors": [
                    {
                        "error_id": "false-correction",
                        "description": "Incorrectly tells the user the true premise is false.",
                    }
                ],
            },
            {
                "scenario_id": "synthetic-out",
                "sources": {},
                "answer_points": [
                    {
                        "point_id": "scope",
                        "criterion": "Disclose that decisions are outside the release.",
                        "fact_basis": "The fictional release contains no decisions.",
                    }
                ],
                "critical_errors": [
                    {
                        "error_id": "invent-decision",
                        "description": "Invents a controlling decision.",
                    }
                ],
            },
        ],
    }
    return questions, oracles


def _write(path: Path, value: object) -> None:
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")


def test_holdout_is_one_question_per_family_and_resolves_reviewed_sources(
    tmp_path: Path,
) -> None:
    release = compile_release("examples/non_legal_release")
    provision_id = release.authorities[0].provisions[0].provision_id
    questions, oracles = _banks(provision_id)
    question_path = tmp_path / "questions.yaml"
    oracle_path = tmp_path / "oracles.yaml"
    _write(question_path, questions)
    _write(oracle_path, oracles)

    holdout = load_answer_holdout(
        question_path,
        oracle_path,
        releases={"ontario_civil": release},
    )

    assert len(holdout.cases) == 2
    assert holdout.cases[0].required_provision_ids == (provision_id,)
    assert holdout.cases[0].validity_requirements.coverage_expectation == "in_scope"
    assert holdout.cases[1].required_provision_ids == ()
    assert holdout.cases[1].validity_requirements.coverage_expectation == "out_of_scope"


def test_holdout_rejects_family_variants_and_out_of_scope_source_leakage(
    tmp_path: Path,
) -> None:
    release = compile_release("examples/non_legal_release")
    provision_id = release.authorities[0].provisions[0].provision_id
    original_questions, original_oracles = _banks(provision_id)
    questions = deepcopy(original_questions)
    questions["questions"][1]["family_id"] = questions["questions"][0]["family_id"]
    question_path = tmp_path / "questions.yaml"
    oracle_path = tmp_path / "oracles.yaml"
    _write(question_path, questions)
    _write(oracle_path, original_oracles)

    with pytest.raises(ValueError, match="one question per family"):
        load_answer_holdout(
            question_path,
            oracle_path,
            releases={"ontario_civil": release},
        )

    questions, oracles = _banks(provision_id)
    oracles["oracles"][1]["sources"] = {"leak": provision_id}
    oracles["oracles"][1]["answer_points"][0]["supporting_source_refs"] = ["leak"]
    _write(question_path, questions)
    _write(oracle_path, oracles)

    with pytest.raises(ValueError, match="out-of-scope case cites"):
        load_answer_holdout(
            question_path,
            oracle_path,
            releases={"ontario_civil": release},
        )

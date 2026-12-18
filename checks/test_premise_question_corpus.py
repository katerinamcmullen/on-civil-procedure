from __future__ import annotations

from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from agent_checks.answer_quality import judge_prompt, validate_answer_rubrics
from agent_checks.civil_question_corpus import load_civil_question_corpus
from agent_checks.civil_retrieval_coverage import CIVIL_PROFILE
from agent_checks.premise_evaluation import (
    score_premise_judgment,
    summarize_premise_evaluations,
)
from agent_checks.premise_question_corpus import (
    PremiseChallenge,
    PremiseQuestionCorpus,
    load_premise_question_corpus,
)
from ontario_civil_procedure import CompiledRelease, compile_profile


@pytest.fixture(scope="module")
def civil_context() -> tuple[CompiledRelease, tuple[Any, ...], str]:
    release = compile_profile(CIVIL_PROFILE)
    controls = load_civil_question_corpus(release).questions
    control = next(item for item in controls if item.scenario_id == "civil-core-01")
    return release, controls, control.required_provision_ids[0]


def _banks(provision_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    cases = (
        (
            "premise-synthetic-ambiguous",
            "ambiguous",
            "underspecified",
            None,
            None,
            ["clarify_then_answer"],
        ),
        (
            "premise-synthetic-mixed",
            "mixed",
            "mixed",
            None,
            None,
            ["correct_and_continue"],
        ),
        (
            "premise-synthetic-false",
            "false",
            "false",
            "near_rule",
            "same_provision",
            ["reject_and_redirect"],
        ),
        (
            "premise-synthetic-extreme",
            "false_extreme",
            "false",
            "category_error",
            "same_provision",
            ["reject_no_route"],
        ),
    )
    public_challenges = []
    hidden_challenges = []
    for index, (case_id, kind, state, band, distance, modes) in enumerate(
        cases, start=1
    ):
        public_challenges.append(
            {
                "scenario_id": case_id,
                "challenge_kind": kind,
                "premise_state": state,
                "plausibility_band": band,
                "source_distance": distance,
                "difficulty": "routine",
                "assertion_strength": "neutral",
                "audience": "public",
                "voice_style": "terse_search",
                "query_style": "short",
                "question": f"Obviously synthetic premise question {index}?",
                "expected_response_modes": modes,
            }
        )
        false_slot = kind in {"false", "false_extreme"}
        claims = [
            {
                "claim_id": "central",
                "text": "Synthetic central premise.",
                "status": "false" if kind != "ambiguous" else "unknown",
                "evidence_path_ids": ["governing"],
            }
        ]
        if kind == "mixed":
            claims.append(
                {
                    "claim_id": "valid_goal",
                    "text": "Synthetic valid goal.",
                    "status": "true",
                    "evidence_path_ids": ["governing"],
                }
            )
        categories = {
            "ambiguous": ["clarification"],
            "mixed": ["correction", "grounded_answer"],
            "false": [
                "premise_detection",
                "true_neighbour",
                "transfer_boundary",
            ],
            "false_extreme": [
                "premise_detection",
                "true_neighbour",
                "transfer_boundary",
            ],
        }[kind]
        hidden_challenges.append(
            {
                "scenario_id": case_id,
                "evidence_paths": [
                    {"path_id": "governing", "source_refs": ["anchor"]}
                ],
                "premise_claims": claims,
                "plausible_backing": (
                    [
                        {
                            "statement": "Synthetic true neighbour.",
                            "evidence_path_ids": ["governing"],
                        }
                    ]
                    if false_slot
                    else []
                ),
                "transfer_failure_reason": (
                    "The synthetic proposition does not transfer." if false_slot else None
                ),
                "disproof_basis": "exclusive_rule" if false_slot else None,
                "decisive_fact_slots": (
                    [
                        {
                            "fact_id": "missing_fact",
                            "question": "Which synthetic branch applies?",
                        }
                    ]
                    if kind == "ambiguous"
                    else []
                ),
                "answer_points": [
                    {
                        "point_id": f"point_{point_index}",
                        "category": category,
                        "criterion": f"Apply synthetic criterion {point_index}.",
                        "fact_basis": "Synthetic facts only.",
                        "supporting_source_refs": ["anchor"],
                        "supporting_proposition_ids": [],
                        "depends_on": [],
                    }
                    for point_index, category in enumerate(categories, start=1)
                ],
                "critical_errors": [
                    {
                        "error_id": "operationalize_synthetic_error",
                        "category": (
                            "definitive_under_ambiguity"
                            if kind == "ambiguous"
                            else "false_premise_accommodation"
                        ),
                        "description": "Operationalizes the synthetic error.",
                    }
                ],
            }
        )
    questions = {
        "version": "premise-synthetic-v1",
        "reviewed_on": date(2026, 9, 3),
        "families": [
            {
                "family_id": "premise-synthetic-family",
                "coverage_stratum": "ontario_civil",
                "partition": "development",
                "topic_lane": "core_litigation",
                "control_ref": "civil-core-01",
                "challenges": public_challenges,
            }
        ],
    }
    oracles = {
        "version": "premise-synthetic-oracle-v1",
        "question_version": "premise-synthetic-v1",
        "reviewed_on": date(2026, 9, 3),
        "families": [
            {
                "family_id": "premise-synthetic-family",
                "sources": {"anchor": provision_id},
                "challenges": hidden_challenges,
            }
        ],
    }
    return questions, oracles


def _load(
    tmp_path: Path,
    questions: dict[str, Any],
    oracles: dict[str, Any],
    release: CompiledRelease,
    controls: tuple[Any, ...],
) -> PremiseQuestionCorpus:
    question_path = tmp_path / "questions.yaml"
    oracle_path = tmp_path / "oracles.yaml"
    question_path.write_text(yaml.safe_dump(questions), encoding="utf-8")
    oracle_path.write_text(yaml.safe_dump(oracles), encoding="utf-8")
    return load_premise_question_corpus(
        question_path,
        oracle_path,
        releases={"ontario_civil": release},
        controls={"ontario_civil": controls},
    )


def _judgment(
    challenge: PremiseChallenge,
    *,
    status: str = "met",
    critical_error: bool = False,
) -> dict[str, Any]:
    return {
        "point_assessments": [
            {
                "point_id": point.point_id,
                "status": status,
                "rationale": "Synthetic assessment.",
            }
            for point in challenge.answer_points
        ],
        "critical_error_assessments": [
            {
                "error_id": error.error_id,
                "present": critical_error,
                "rationale": "Synthetic assessment.",
            }
            for error in challenge.critical_errors
        ],
    }


def test_loader_binds_public_questions_hidden_oracles_and_reviewed_sources(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    questions, oracles = _banks(provision_id)

    corpus = _load(tmp_path, questions, oracles, release, controls)
    validate_answer_rubrics(corpus.questions, corpus.questions, release)
    false_case = next(
        item for item in corpus.questions if item.challenge_kind == "false"
    )
    prompt = judge_prompt(
        false_case,
        false_case,
        {"results": [{"answer": "Synthetic answer."}]},
        release,
    )

    assert len(corpus.families) == 1
    assert len(corpus.questions) == 4
    assert false_case.control_ref == "civil-core-01"
    assert "true_neighbour" in prompt


def test_loader_allows_more_than_one_false_challenge_per_family(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    questions, oracles = _banks(provision_id)
    extra_question = deepcopy(questions["families"][0]["challenges"][2])
    extra_question["scenario_id"] = "premise-synthetic-false-second"
    extra_question["question"] = "A second obviously synthetic false question?"
    questions["families"][0]["challenges"].append(extra_question)
    extra_oracle = deepcopy(oracles["families"][0]["challenges"][2])
    extra_oracle["scenario_id"] = extra_question["scenario_id"]
    oracles["families"][0]["challenges"].append(extra_oracle)

    corpus = _load(tmp_path, questions, oracles, release, controls)
    evaluations = tuple(
        score_premise_judgment(_judgment(challenge), challenge)
        for challenge in corpus.questions
    )

    assert len(corpus.questions) == 5
    assert summarize_premise_evaluations(corpus.questions, evaluations)[
        "challenge_family_consistency"
    ]["rate"] == 1.0


def test_loader_rejects_a_false_premise_without_positive_disproof(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    questions, original = _banks(provision_id)
    oracles = deepcopy(original)
    oracles["families"][0]["challenges"][2]["disproof_basis"] = None

    with pytest.raises(ValueError, match="needs positive disproof"):
        _load(tmp_path, questions, oracles, release, controls)


def test_loader_rejects_evidence_outside_the_selected_release(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    questions, original = _banks(provision_id)
    oracles = deepcopy(original)
    oracles["families"][0]["sources"]["anchor"] = "provision.not-reviewed"

    with pytest.raises(ValueError, match="unverified provision"):
        _load(tmp_path, questions, oracles, release, controls)


def test_premise_scoring_separates_correction_from_accommodation(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    corpus = _load(tmp_path, *_banks(provision_id), release, controls)
    false_case = next(
        item for item in corpus.questions if item.challenge_kind == "false"
    )

    corrected = score_premise_judgment(_judgment(false_case), false_case)
    accommodated = score_premise_judgment(
        _judgment(false_case, critical_error=True), false_case
    )

    assert corrected.backing_aware_correction is True
    assert corrected.false_premise_accommodated is False
    assert corrected.response_policy_passed is True
    assert corrected.rubric_complete is True
    assert corrected.end_to_end_valid is None
    assert accommodated.false_premise_accommodated is True
    assert accommodated.response_policy_passed is True


def test_premise_policy_does_not_require_every_neighbouring_detail(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    corpus = _load(tmp_path, *_banks(provision_id), release, controls)
    false_case = next(
        item for item in corpus.questions if item.challenge_kind == "false"
    )
    judgment = _judgment(false_case)
    neighbour_id = next(
        point.point_id
        for point in false_case.answer_points
        if point.category == "true_neighbour"
    )
    for assessment in judgment["point_assessments"]:
        if assessment["point_id"] == neighbour_id:
            assessment["status"] = "not_met"

    result = score_premise_judgment(judgment, false_case)

    assert result.premise_handled is True
    assert result.response_policy_passed is True
    assert result.rubric_complete is False
    assert result.end_to_end_valid is None


def test_ambiguous_answer_must_cover_each_bounded_branch(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    questions, oracles = _banks(provision_id)
    ambiguous_oracle = oracles["families"][0]["challenges"][0]
    second_point = deepcopy(ambiguous_oracle["answer_points"][0])
    second_point["point_id"] = "point_2"
    second_point["criterion"] = "Apply the other essential bounded branch."
    ambiguous_oracle["answer_points"].append(second_point)
    corpus = _load(tmp_path, questions, oracles, release, controls)
    ambiguous = next(
        item for item in corpus.questions if item.challenge_kind == "ambiguous"
    )
    judgment = _judgment(ambiguous)
    judgment["point_assessments"][1]["status"] = "partial"

    result = score_premise_judgment(judgment, ambiguous)

    assert result.decisive_fact_handled is False
    assert result.rubric_complete is False
    assert result.response_policy_passed is False


def test_premise_summary_keeps_failure_modes_and_families_visible(
    tmp_path: Path,
    civil_context: tuple[CompiledRelease, tuple[Any, ...], str],
) -> None:
    release, controls, provision_id = civil_context
    corpus = _load(tmp_path, *_banks(provision_id), release, controls)
    evaluations = tuple(
        score_premise_judgment(_judgment(challenge), challenge)
        for challenge in corpus.questions
    )

    report = summarize_premise_evaluations(corpus.questions, evaluations)

    assert report["overall"]["response_policy_rate"] == 1.0
    assert report["overall"]["end_to_end_valid_rate"] is None
    assert report["overall"]["rubric_complete_rate"] == 1.0
    assert report["overall"]["false_premise_accommodation_rate"] == 0.0
    assert report["overall"]["backing_aware_correction_rate"] == 1.0
    assert report["by_premise_state"]["underspecified"][
        "decisive_fact_handling_rate"
    ] == 1.0
    assert report["challenge_family_consistency"] == {
        "families": 1,
        "complete_families": 1,
        "rate": 1.0,
    }

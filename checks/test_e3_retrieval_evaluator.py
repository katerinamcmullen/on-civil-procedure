from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from typing import Any, cast

import pytest

from agent_checks.e3_retrieval_evaluator import (
    FrozenEvaluation,
    evaluate_retrieval_bank,
    evaluator_sha256,
    retrieval_checkout_identity,
    retrieval_engine_sha256,
    runtime_sha256,
)
from ontario_civil_procedure import palace as palace_module
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def test_frozen_evaluator_measures_public_grounding_and_refuses_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    copytree(FIXTURE, source)
    _add_fictional_form_catalog(source)
    questions_path = tmp_path / "fictional-questions.json"
    labels_path = tmp_path / "fictional-labels.json"
    questions = {
        "schema_version": 1,
        "bank_kind": "internal_open_book_rehearsal",
        "authorship": "implementer",
        "cohort_id": "fictional-fixture-cohort",
        "frozen_on": "2026-08-23",
        "eligibility": "never_acceptance_evidence",
        "questions": [
            {
                "scenario_id": "fictional-score-card",
                "question": (
                    "In the unmistakably fictional Filing League, what must a "
                    "participant submit to report a completed round score?"
                ),
            },
            {
                "scenario_id": "fictional-unclear-organization",
                "question": (
                    "How should every fictional Filing League record be organized?"
                ),
            },
        ],
    }
    _write_json(questions_path, questions)
    question_digest = sha256(questions_path.read_bytes()).hexdigest()
    labels = {
        "schema_version": 1,
        "bank_kind": "internal_open_book_rehearsal_labels",
        "labeling_mode": "implementer_open_book",
        "reviewed_on": "2026-08-23",
        "eligibility": "never_acceptance_evidence",
        "question_bank_sha256": question_digest,
        "labels": [
            {
                "scenario_id": "fictional-score-card",
                "disposition": "eligible",
                "question_form": "direct_lookup",
                "source_family": "fictional_rules",
                "required_record_ids": ["provision.handbook-2-1"],
                "relevant_record_ids": ["provision.handbook-2-1"],
            },
            {
                "scenario_id": "fictional-unclear-organization",
                "disposition": "excluded",
                "exclusion_reason": "unresolved_ambiguity",
                "exclusion_note": "The fictional record type is not identified.",
            },
        ],
    }
    _write_json(labels_path, labels)
    artifacts = build_release(source, tmp_path / "release")
    retrieval_commit, retrieval_tree = retrieval_checkout_identity()

    with Registry.open(artifacts.directory) as registry:
        frozen = FrozenEvaluation(
            question_bank_sha256=question_digest,
            label_bank_sha256=sha256(labels_path.read_bytes()).hexdigest(),
            evaluator_sha256=evaluator_sha256(),
            retrieval_engine_sha256=retrieval_engine_sha256(),
            retrieval_engine_commit=retrieval_commit,
            retrieval_engine_tree=retrieval_tree,
            runtime_sha256=runtime_sha256(),
            release_id=registry.release_id,
            release_digest=registry.release_digest,
            registry_logical_digest=registry.registry_logical_digest,
            question_count=2,
            eligible_question_count=1,
            excluded_question_count=1,
            cohort_count=1,
        )
        report = evaluate_retrieval_bank(
            registry,
            questions_path=questions_path,
            labels_path=labels_path,
            frozen=frozen,
        )
        with pytest.raises(ValueError, match="label bank digest"):
            evaluate_retrieval_bank(
                registry,
                questions_path=questions_path,
                labels_path=labels_path,
                frozen=replace(frozen, label_bank_sha256="0" * 64),
            )
        with pytest.raises(ValueError, match="retrieval engine digest"):
            evaluate_retrieval_bank(
                registry,
                questions_path=questions_path,
                labels_path=labels_path,
                frozen=replace(frozen, retrieval_engine_sha256="0" * 64),
            )
        with monkeypatch.context() as context:
            context.setattr(
                palace_module,
                "__file__",
                str(tmp_path / "foreign-palace.py"),
            )
            with pytest.raises(ValueError, match="loaded outside retrieval checkout"):
                evaluate_retrieval_bank(
                    registry,
                    questions_path=questions_path,
                    labels_path=labels_path,
                    frozen=frozen,
                )

    observed = cast(dict[str, Any], report)
    assert observed["eligibility"] == "never_acceptance_evidence"
    assert observed["eligible_question_count"] == 1
    assert observed["excluded_question_count"] == 1
    assert observed["identity"]["retrieval_engine_sha256"] == (
        retrieval_engine_sha256()
    )
    assert observed["identity"]["retrieval_engine_commit"] == retrieval_commit
    assert observed["identity"]["retrieval_engine_tree"] == retrieval_tree
    assert observed["identity"]["runtime_sha256"] == runtime_sha256()
    assert observed["identity"]["project_module_origins"][
        "ontario_civil_procedure.palace"
    ] == "palace.py"
    assert observed["complete_questions"] == 1
    assert observed["required_record_recall"] == 1.0
    assert observed["performance"]["registry"]["calls"] == 1
    assert observed["performance"]["palace"]["calls"] == 1
    assert "provision.fictional-form-catalog.fl-1" in observed["cases"][0][
        "irrelevant_observed_ids"
    ]
    assert observed["cases"][0]["form_catalog_provision_ids"] == [
        "provision.fictional-form-catalog.fl-1"
    ]
    assert observed["cases"][0]["required_diagnostics"] == {
        "provision.handbook-2-1": "retrieved"
    }


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _add_fictional_form_catalog(source: Path) -> None:
    text = (
        "Fictional Form FL-1 download: "
        "https://example.invalid/filing-league/forms/fl-1.pdf"
    )
    (source / "authorities" / "fictional-form-catalog.yaml").write_text(
        f"""authority_id: authority.ontario-rules-civil-forms-catalog
provision_id_prefix: provision.fictional-form-catalog
authority_kind: court_form_instructions
title: Fictional Filing League form catalogue
citation: Fictional Filing League form catalogue, 2026
official_url: https://example.invalid/filing-league/forms
as_of_date: 2026-01-01
verified_on: 2026-01-01
verification_status: verified
official_source: https://example.invalid/filing-league/forms
provisions:
  - provision_id: provision.fictional-form-catalog.fl-1
    authority_id: authority.ontario-rules-civil-forms-catalog
    pinpoint: Fictional Form FL-1
    text: {json.dumps(text)}
    text_sha256: {sha256(text.encode()).hexdigest()}
    official_locator: https://example.invalid/filing-league/forms#fl-1
    as_of_date: 2026-01-01
    verified_on: 2026-01-01
    verification_status: verified
    official_source: https://example.invalid/filing-league/forms#fl-1
""",
        encoding="utf-8",
    )

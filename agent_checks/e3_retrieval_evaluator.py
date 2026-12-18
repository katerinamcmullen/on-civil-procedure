from __future__ import annotations

import argparse
import json
import platform
import sqlite3
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal, Self, TypeVar, cast

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from ontario_civil_procedure.model import Provision
from ontario_civil_procedure.registry import RecordNotFound, Registry
from ontario_civil_procedure.release import build_release

from .retrieval_coverage import RetrievalQuestion, collect_retrieval_coverage

DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)
_NEVER_ACCEPTANCE = "never_acceptance_evidence"
_FORMS_CATALOG_AUTHORITY = "authority.ontario-rules-civil-forms-catalog"
_REPOSITORY_ROOT = Path(__file__).parents[1]
_PACKAGE_ROOT = _REPOSITORY_ROOT / "src" / "ontario_civil_procedure"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Question(_FrozenModel):
    scenario_id: Text
    question: Text


class _QuestionBank(_FrozenModel):
    schema_version: Literal[1]
    bank_kind: Literal["internal_open_book_rehearsal"]
    authorship: Literal["implementer"]
    cohort_id: Text
    frozen_on: date
    eligibility: Literal["never_acceptance_evidence"]
    questions: tuple[_Question, ...]


class _EligibleLabel(_FrozenModel):
    scenario_id: Text
    disposition: Literal["eligible"]
    question_form: Text
    source_family: Text
    required_record_ids: tuple[Text, ...]
    relevant_record_ids: tuple[Text, ...]


class _ExcludedLabel(_FrozenModel):
    scenario_id: Text
    disposition: Literal["excluded"]
    exclusion_reason: Text
    exclusion_note: Text


_Label = Annotated[_EligibleLabel | _ExcludedLabel, Field(discriminator="disposition")]


class _LabelBank(_FrozenModel):
    schema_version: Literal[1]
    bank_kind: Literal["internal_open_book_rehearsal_labels"]
    labeling_mode: Literal["implementer_open_book"]
    reviewed_on: date
    eligibility: Literal["never_acceptance_evidence"]
    question_bank_sha256: Sha256
    labels: tuple[_Label, ...]


@dataclass(frozen=True, slots=True)
class FrozenEvaluation:
    question_bank_sha256: str
    label_bank_sha256: str
    evaluator_sha256: str
    retrieval_engine_sha256: str
    retrieval_engine_commit: str
    retrieval_engine_tree: str
    runtime_sha256: str
    release_id: str
    release_digest: str
    registry_logical_digest: str
    question_count: int
    eligible_question_count: int
    excluded_question_count: int
    cohort_count: int

    @classmethod
    def from_receipt(cls, path: Path) -> Self:
        value = _json_object(path)
        if value.get("stage") != "evaluator_frozen":
            raise ValueError("E3 receipt has not frozen the evaluator")
        return cls(
            question_bank_sha256=_text(value, "question_bank_sha256"),
            label_bank_sha256=_text(value, "label_bank_sha256"),
            evaluator_sha256=_text(value, "evaluator_sha256"),
            retrieval_engine_sha256=_text(value, "retrieval_engine_sha256"),
            retrieval_engine_commit=_text(value, "retrieval_engine_commit"),
            retrieval_engine_tree=_text(value, "retrieval_engine_tree"),
            runtime_sha256=_text(value, "runtime_sha256"),
            release_id=_text(value, "release_id"),
            release_digest=_text(value, "release_digest"),
            registry_logical_digest=_text(value, "registry_logical_digest"),
            question_count=_integer(value, "question_count"),
            eligible_question_count=_integer(value, "eligible_question_count"),
            excluded_question_count=_integer(value, "excluded_question_count"),
            cohort_count=_integer(value, "cohort_count"),
        )


def evaluator_sha256() -> str:
    return _files_sha256(
        Path(__file__).parent,
        (Path(__file__), Path(__file__).with_name("retrieval_coverage.py")),
    )


def retrieval_engine_sha256() -> str:
    """Identify the complete local package source used by public retrieval."""

    return _files_sha256(_PACKAGE_ROOT, tuple(sorted(_PACKAGE_ROOT.rglob("*.py"))))


def retrieval_checkout_identity() -> tuple[str, str]:
    """Return the current repository commit and tree identities."""

    return _git_output("rev-parse", "HEAD"), _git_output("rev-parse", "HEAD^{tree}")


def runtime_identity() -> dict[str, str]:
    """Return the interpreter and dependency identity relevant to retrieval."""

    return {
        "machine": platform.machine(),
        "mcp_version": version("mcp"),
        "platform": platform.platform(),
        "pydantic_version": version("pydantic"),
        "python_executable": sys.executable,
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "pyyaml_version": version("PyYAML"),
        "sqlite_version": sqlite3.sqlite_version,
    }


def runtime_sha256() -> str:
    return sha256(
        json.dumps(runtime_identity(), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _files_sha256(root: Path, paths: tuple[Path, ...]) -> str:
    digest = sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _git_output(*arguments: str) -> str:
    try:
        result = subprocess.run(
            ("git", "-C", str(_REPOSITORY_ROOT), *arguments),
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("could not identify retrieval checkout") from error
    return result.stdout.strip()


def _require_clean_checkout() -> None:
    if _git_output("status", "--porcelain=v1", "--untracked-files=no"):
        raise ValueError("retrieval evaluation requires a clean committed checkout")


def _project_module_origins() -> dict[str, str]:
    origins: dict[str, str] = {}
    for name, module in tuple(sys.modules.items()):
        if name != "ontario_civil_procedure" and not name.startswith(
            "ontario_civil_procedure."
        ):
            continue
        value = getattr(module, "__file__", None)
        if value is None:
            continue
        path = Path(value).resolve()
        try:
            relative = path.relative_to(_PACKAGE_ROOT.resolve())
        except ValueError as error:
            raise ValueError(
                f"project module loaded outside retrieval checkout: {name}"
            ) from error
        origins[name] = relative.as_posix()
    if "ontario_civil_procedure" not in origins:
        raise ValueError("retrieval package origin is unavailable")
    return dict(sorted(origins.items()))


def _validate_frozen_checkout(frozen: FrozenEvaluation) -> None:
    if retrieval_engine_sha256() != frozen.retrieval_engine_sha256:
        raise ValueError("retrieval engine digest does not match frozen receipt")
    commit, tree = retrieval_checkout_identity()
    for label, actual, expected in (
        ("retrieval engine commit", commit, frozen.retrieval_engine_commit),
        ("retrieval engine tree", tree, frozen.retrieval_engine_tree),
        ("runtime digest", runtime_sha256(), frozen.runtime_sha256),
    ):
        if actual != expected:
            raise ValueError(f"{label} does not match frozen receipt")
    _project_module_origins()


def evaluate_retrieval_bank(
    registry: Registry,
    *,
    questions_path: Path,
    labels_path: Path,
    frozen: FrozenEvaluation,
) -> dict[str, object]:
    """Validate and evaluate one frozen, never-acceptance rehearsal bank."""

    _validate_frozen(registry, frozen)
    questions = _model(
        _frozen_bytes(
            questions_path,
            frozen.question_bank_sha256,
            "question bank",
        ),
        _QuestionBank,
        "question bank",
    )
    labels = _model(
        _frozen_bytes(labels_path, frozen.label_bank_sha256, "label bank"),
        _LabelBank,
        "label bank",
    )
    eligible, excluded, provisions = _validate_banks(
        registry,
        questions,
        labels,
        frozen,
    )
    coverage = collect_retrieval_coverage(
        registry,
        eligible,
        catalog_provisions=provisions,
        measure=True,
    ).report(diagnose=True)
    coverage.pop("question_count")
    coverage["by_question_form"] = coverage.pop("by_query_form")
    cases = cast(tuple[dict[str, object], ...], coverage["cases"])
    coverage["cases"] = tuple(
        {
            **{key: value for key, value in case.items() if key != "query_form"},
            "question_form": case["query_form"],
        }
        for case in cases
    )
    return {
        "schema_version": 1,
        "bank_kind": "internal_open_book_rehearsal_result",
        "eligibility": _NEVER_ACCEPTANCE,
        "identity": {
            "question_bank_sha256": frozen.question_bank_sha256,
            "label_bank_sha256": frozen.label_bank_sha256,
            "evaluator_sha256": frozen.evaluator_sha256,
            "retrieval_engine_sha256": frozen.retrieval_engine_sha256,
            "retrieval_engine_commit": frozen.retrieval_engine_commit,
            "retrieval_engine_tree": frozen.retrieval_engine_tree,
            "runtime_sha256": frozen.runtime_sha256,
            "runtime": runtime_identity(),
            "project_module_origins": _project_module_origins(),
            "release_id": registry.release_id,
            "release_digest": registry.release_digest,
            "registry_logical_digest": registry.registry_logical_digest,
        },
        "question_count": len(questions.questions),
        "eligible_question_count": len(eligible),
        "excluded_question_count": len(excluded),
        "cohort_count": 1,
        "registry_candidate_limit": 40,
        "exclusions": {
            "count": len(excluded),
            "by_reason": dict(
                sorted(Counter(item.exclusion_reason for item in excluded).items())
            ),
        },
        **coverage,
    }


def _validate_frozen(registry: Registry, frozen: FrozenEvaluation) -> None:
    for label, value in (
        ("question bank", frozen.question_bank_sha256),
        ("label bank", frozen.label_bank_sha256),
        ("evaluator", frozen.evaluator_sha256),
        ("retrieval engine", frozen.retrieval_engine_sha256),
        ("runtime", frozen.runtime_sha256),
    ):
        if len(value) != 64 or any(
            character not in "0123456789abcdef" for character in value
        ):
            raise ValueError(f"invalid {label} SHA-256")
    if evaluator_sha256() != frozen.evaluator_sha256:
        raise ValueError("evaluator digest does not match frozen receipt")
    _validate_frozen_checkout(frozen)
    for label, actual, expected in (
        ("release id", registry.release_id, frozen.release_id),
        ("release digest", registry.release_digest, frozen.release_digest),
        (
            "registry logical digest",
            registry.registry_logical_digest,
            frozen.registry_logical_digest,
        ),
    ):
        if actual != expected:
            raise ValueError(f"{label} does not match frozen receipt")
    counts = (
        frozen.question_count,
        frozen.eligible_question_count,
        frozen.excluded_question_count,
        frozen.cohort_count,
    )
    if min(counts) < 0 or frozen.question_count != sum(counts[1:3]):
        raise ValueError("frozen counts are inconsistent")


def _validate_banks(
    registry: Registry,
    questions: _QuestionBank,
    labels: _LabelBank,
    frozen: FrozenEvaluation,
) -> tuple[
    tuple[RetrievalQuestion, ...],
    tuple[_ExcludedLabel, ...],
    tuple[Provision, ...],
]:
    question_ids = tuple(item.scenario_id for item in questions.questions)
    label_ids = tuple(item.scenario_id for item in labels.labels)
    if len(question_ids) != len(set(question_ids)):
        raise ValueError("question bank repeats a scenario id")
    if len({item.question for item in questions.questions}) != len(question_ids):
        raise ValueError("question bank repeats a question")
    if label_ids != question_ids:
        raise ValueError("label bank must match question ids and order exactly")
    if labels.question_bank_sha256 != frozen.question_bank_sha256:
        raise ValueError("label bank targets a different question bank")

    question_by_id = {item.scenario_id: item.question for item in questions.questions}
    labelled = tuple(
        item for item in labels.labels if isinstance(item, _EligibleLabel)
    )
    excluded = tuple(
        item for item in labels.labels if isinstance(item, _ExcludedLabel)
    )
    if (
        len(question_ids),
        len(labelled),
        len(excluded),
        1,
    ) != (
        frozen.question_count,
        frozen.eligible_question_count,
        frozen.excluded_question_count,
        frozen.cohort_count,
    ):
        raise ValueError("bank counts do not match frozen receipt")
    if not labelled:
        raise ValueError("E3 evaluator requires an eligible question")

    provision_by_id: dict[str, Provision] = {}
    eligible: list[RetrievalQuestion] = []
    for label in labelled:
        required = label.required_record_ids
        relevant = label.relevant_record_ids
        if not required:
            raise ValueError(f"{label.scenario_id} has no required records")
        if len(required) != len(set(required)) or len(relevant) != len(set(relevant)):
            raise ValueError(f"{label.scenario_id} repeats a labelled record")
        if not set(required) <= set(relevant):
            raise ValueError(
                f"{label.scenario_id} omits a required record from relevant records"
            )
        for record_id in relevant:
            try:
                provision = provision_by_id.get(record_id)
                if provision is None:
                    provision = registry.provision(record_id)
                    provision_by_id[record_id] = provision
            except RecordNotFound as error:
                raise ValueError(
                    f"{label.scenario_id} labels a missing provision: {record_id}"
                ) from error
            if provision.verification_status.value != "verified":
                raise ValueError(
                    f"{label.scenario_id} labels an unverified provision: {record_id}"
                )
        eligible.append(
            RetrievalQuestion(
                scenario_id=label.scenario_id,
                source_family=label.source_family,
                query_form=label.question_form,
                question=question_by_id[label.scenario_id],
                required_provision_ids=required,
                relevant_provision_ids=relevant,
            )
        )
    return (
        tuple(eligible),
        excluded,
        _catalog_provisions(registry),
    )


def _catalog_provisions(
    registry: Registry,
) -> tuple[Provision, ...]:
    try:
        return registry.authority_excerpt(
            _FORMS_CATALOG_AUTHORITY,
            limit=None,
        ).provisions
    except RecordNotFound:
        return ()


ModelT = TypeVar("ModelT", bound=BaseModel)


def _model(data: bytes, model: type[ModelT], label: str) -> ModelT:
    try:
        return model.model_validate_json(data)
    except (ValidationError, ValueError) as error:
        raise ValueError(f"invalid E3 {label}") from error


def _frozen_bytes(path: Path, expected: str, label: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{label} digest does not match frozen receipt")
    return data


def _json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"could not read JSON object: {path}") from error
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _text(value: dict[str, Any], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise ValueError(f"E3 receipt requires text field: {key}")
    return item


def _integer(value: dict[str, Any], key: str) -> int:
    item = value.get(key)
    if not isinstance(item, int) or isinstance(item, bool):
        raise ValueError(f"E3 receipt requires integer field: {key}")
    return item


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    frozen = FrozenEvaluation.from_receipt(args.receipt)
    _require_clean_checkout()
    _validate_frozen_checkout(frozen)
    with TemporaryDirectory(prefix="e3-retrieval-evaluation-") as temporary:
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = evaluate_retrieval_bank(
                registry,
                questions_path=args.questions,
                labels_path=args.labels,
                frozen=frozen,
            )
    _project_module_origins()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

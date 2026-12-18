"""Load reviewed question banks and resolve their readable source references."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from ontario_civil_procedure.model import Authority, CompiledRelease, Provision

QUERY_FORMS = frozenset({"comparison", "multi_part", "workflow"})
QUESTION_PARTITIONS = frozenset({"development", "holdout"})


@dataclass(frozen=True, slots=True)
class QuestionBankSpec:
    label: str
    lanes: frozenset[str]
    authority_aliases: Mapping[str, str]
    form_authorities: Mapping[str, str]
    minimum_sources: int
    partitioned: bool
    maximum_sources: int = 5
    forms_are_root_provisions: bool = True


@dataclass(frozen=True, slots=True)
class ResolvedQuestion:
    scenario_id: str
    lane: str
    query_form: str
    partition: str | None
    question: str
    source_refs: tuple[str, ...]
    provisions: tuple[Provision, ...]

    @property
    def authority_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item.authority_id for item in self.provisions))

    @property
    def required_provision_ids(self) -> tuple[str, ...]:
        return tuple(item.provision_id for item in self.provisions)


@dataclass(frozen=True, slots=True)
class ResolvedQuestionBank:
    version: str
    reviewed_on: date
    questions: tuple[ResolvedQuestion, ...]


def load_resolved_question_bank(
    compiled: CompiledRelease,
    path: Path,
    spec: QuestionBankSpec,
) -> ResolvedQuestionBank:
    """Validate a bank and bind every source reference to one reviewed record."""

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != {
        "version",
        "reviewed_on",
        "questions",
    }:
        raise ValueError(f"{spec.label} question bank has an invalid top-level shape")
    version = raw["version"]
    reviewed_on = raw["reviewed_on"]
    values = raw["questions"]
    if not isinstance(version, str) or not version:
        raise ValueError(f"{spec.label} question bank version is invalid")
    if not isinstance(reviewed_on, date):
        raise ValueError(f"{spec.label} question bank review date is invalid")
    if not isinstance(values, list) or not values:
        raise ValueError(f"{spec.label} question bank has no questions")

    authorities = {item.authority_id: item for item in compiled.authorities}
    questions = tuple(
        _load_question(value, authorities, spec=spec, index=index)
        for index, value in enumerate(values, start=1)
    )
    _require_unique(
        (item.scenario_id for item in questions),
        f"{spec.label} question bank repeats a scenario id",
    )
    _require_unique(
        (item.question for item in questions),
        f"{spec.label} question bank repeats a question",
    )
    return ResolvedQuestionBank(version, reviewed_on, questions)


def _load_question(
    value: object,
    authorities: Mapping[str, Authority],
    *,
    spec: QuestionBankSpec,
    index: int,
) -> ResolvedQuestion:
    fields = {"scenario_id", "lane", "query_form", "question", "sources"}
    if spec.partitioned:
        fields.add("partition")
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError(f"{spec.label} question {index} has an invalid shape")

    scenario_id = value["scenario_id"]
    lane = value["lane"]
    query_form = value["query_form"]
    partition = value.get("partition")
    question = value["question"]
    source_values = value["sources"]
    if not isinstance(scenario_id, str) or not scenario_id:
        raise ValueError(f"{spec.label} question {index} has an invalid scenario id")
    if not isinstance(lane, str) or lane not in spec.lanes:
        raise ValueError(f"{scenario_id} has an invalid lane: {lane}")
    if not isinstance(query_form, str) or query_form not in QUERY_FORMS:
        raise ValueError(f"{scenario_id} has an invalid query form: {query_form}")
    if spec.partitioned:
        if not isinstance(partition, str) or partition not in QUESTION_PARTITIONS:
            raise ValueError(f"{scenario_id} has an invalid partition: {partition}")
    elif partition is not None:
        raise ValueError(f"{scenario_id} has an unexpected partition")
    if not isinstance(question, str) or not question.strip():
        raise ValueError(f"{scenario_id} has no question")
    if (
        not isinstance(source_values, list)
        or not spec.minimum_sources <= len(source_values) <= spec.maximum_sources
    ):
        raise ValueError(
            f"{scenario_id} must require {spec.minimum_sources} to "
            f"{spec.maximum_sources} source records"
        )
    if not all(isinstance(item, str) for item in source_values):
        raise ValueError(f"{scenario_id} has an invalid source reference")

    source_refs = tuple(source_values)
    _require_unique(
        source_refs,
        f"{scenario_id} repeats a source reference",
    )
    provisions = tuple(
        _resolve_source(source_ref, authorities, spec) for source_ref in source_refs
    )
    _require_unique(
        (item.provision_id for item in provisions),
        f"{scenario_id} repeats a resolved provision",
    )
    unverified = tuple(
        item.provision_id
        for item in provisions
        if item.verification_status.value != "verified"
    )
    if unverified:
        raise ValueError(
            f"{scenario_id} references unverified records: {', '.join(unverified)}"
        )
    return ResolvedQuestion(
        scenario_id=scenario_id,
        lane=lane,
        query_form=query_form,
        partition=partition,
        question=question.strip(),
        source_refs=source_refs,
        provisions=provisions,
    )


def _resolve_source(
    source_ref: str,
    authorities: Mapping[str, Authority],
    spec: QuestionBankSpec,
) -> Provision:
    alias, separator, locator = source_ref.partition("::")
    if not separator or not alias or not locator:
        raise ValueError(f"invalid {spec.label} source reference: {source_ref}")
    authority_id = spec.form_authorities.get(alias) or spec.authority_aliases.get(alias)
    if authority_id is None:
        raise ValueError(f"unknown {spec.label} source alias: {alias}")
    authority = authorities.get(authority_id)
    if authority is None:
        raise ValueError(f"{spec.label} source authority is missing: {authority_id}")

    normalized = _normalize(locator)
    if alias in spec.form_authorities:
        labels = {
            normalized,
            _normalize(f"Form {locator}"),
            _normalize(f"Schedule, Form {locator}"),
        }
        candidates = tuple(
            item
            for item in authority.provisions
            if (not spec.forms_are_root_provisions or item.parent_provision_id is None)
        )
        matches = tuple(
            item for item in candidates if _normalize(item.pinpoint) in labels
        )
        if not matches:
            matches = tuple(
                item
                for item in candidates
                if (
                    _normalize(item.pinpoint.split(" —", maxsplit=1)[0]) in labels
                    or _normalize(item.heading or "") == normalized
                )
            )
    else:
        matches = tuple(
            item
            for item in authority.provisions
            if _normalize(item.pinpoint) == normalized
        )
        if not matches:
            matches = tuple(
                item
                for item in authority.provisions
                if _normalize(item.pinpoint).endswith(f" — {normalized}")
            )
    if len(matches) != 1:
        raise ValueError(
            f"{spec.label} source reference resolves to {len(matches)} records: "
            f"{source_ref}"
        )
    return matches[0]


def normalize_pinpoint(value: str) -> str:
    return _normalize(value)


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def _require_unique(values: Iterable[str], message: str) -> None:
    materialized = tuple(values)
    if len(set(materialized)) != len(materialized):
        raise ValueError(message)

"""Compile Git-authored YAML records through one validation seam."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeVar, cast

import yaml
from pydantic import BaseModel, ValidationError

from ._record_types import SOURCE_MODELS
from ._relationship_validation import CompilationIssue as CompilationIssue
from ._relationship_validation import relationship_issues
from ._rules_catalog import RuleGroup, merge_rule_groups
from ._yaml import unique_safe_load
from .model import (
    Authority,
    CalculationCalendar,
    CompiledRelease,
    DeadlineFormula,
    Form,
    IssueRoom,
    PremiseCheck,
    Proposition,
    ReleaseManifest,
)


class ReleaseCompilationError(ValueError):
    """All deterministic compilation issues found in one pass."""

    def __init__(self, issues: list[CompilationIssue] | tuple[CompilationIssue, ...]):
        ordered = tuple(
            sorted(
                issues,
                key=lambda item: (
                    item.source,
                    item.record_id or "",
                    item.field or "",
                    item.code,
                    item.message,
                ),
            )
        )
        self.issues = ordered
        lines = [f"release compilation failed with {len(ordered)} issue(s)"]
        lines.extend(f"- {issue}" for issue in ordered)
        super().__init__("\n".join(lines))


ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class _Loaded(Generic[ModelT]):
    value: ModelT
    source: str


def compile_release(source_dir: str | Path) -> CompiledRelease:
    """Parse and validate one release directory or refuse it in full."""

    root = Path(source_dir)
    if not root.exists():
        raise ReleaseCompilationError(
            [
                CompilationIssue(
                    code="source_not_found",
                    source=str(root),
                    message="release source directory does not exist",
                )
            ]
        )
    if not root.is_dir():
        raise ReleaseCompilationError(
            [
                CompilationIssue(
                    code="source_not_directory",
                    source=str(root),
                    message="release source must be a directory",
                )
            ]
        )

    issues: list[CompilationIssue] = []
    _check_source_locations(root, issues)
    if issues:
        raise ReleaseCompilationError(issues)

    manifest_path = root / "release.yaml"
    manifest_raw = _load_yaml_mapping(root, manifest_path, issues)
    manifest = _validate_model(
        ReleaseManifest,
        manifest_raw,
        _relative(root, manifest_path),
        "release_id",
        issues,
    )

    loaded_by_directory: dict[str, list[_Loaded[BaseModel]]] = {}
    for directory, model_type, id_field in SOURCE_MODELS:
        loaded_by_directory[directory] = _load_records(
            root,
            directory,
            model_type,
            id_field,
            issues,
        )

    if issues:
        raise ReleaseCompilationError(issues)
    assert manifest is not None

    for directory, _, id_field in SOURCE_MODELS:
        _check_duplicate_ids(
            loaded_by_directory[directory],
            id_field,
            directory,
            issues,
        )
    if issues:
        raise ReleaseCompilationError(issues)

    authorities = _merge_rule_group_records(
        loaded_by_directory["authorities"],
        loaded_by_directory["rule_groups"],
        issues,
    )
    propositions = _typed_values(loaded_by_directory["propositions"], Proposition)
    premises = _typed_values(loaded_by_directory["premises"], PremiseCheck)
    rooms = _typed_values(loaded_by_directory["palace"], IssueRoom)
    forms = _typed_values(loaded_by_directory["forms"], Form)
    deadlines = _typed_values(loaded_by_directory["deadlines"], DeadlineFormula)
    calendars = _typed_values(loaded_by_directory["calendars"], CalculationCalendar)

    source_maps = {
        directory: {
            str(getattr(item.value, id_field)): item.source
            for item in loaded_by_directory[directory]
        }
        for directory, _, id_field in SOURCE_MODELS
    }
    candidate = CompiledRelease(
        manifest=manifest,
        authorities=tuple(sorted(authorities, key=lambda item: item.authority_id)),
        propositions=tuple(sorted(propositions, key=lambda item: item.proposition_id)),
        premises=tuple(sorted(premises, key=lambda item: item.premise_id)),
        issues=tuple(sorted(rooms, key=lambda item: item.issue_id)),
        forms=tuple(sorted(forms, key=lambda item: item.form_id)),
        deadlines=tuple(sorted(deadlines, key=lambda item: item.deadline_id)),
        calendars=tuple(sorted(calendars, key=lambda item: item.calendar_id)),
    )
    issues.extend(relationship_issues(candidate, source_maps))
    if issues:
        raise ReleaseCompilationError(issues)
    return candidate


def _check_source_locations(root: Path, issues: list[CompilationIssue]) -> None:
    allowed = {item[0] for item in SOURCE_MODELS}
    resolved_root = root.resolve()
    for path in sorted(root.rglob("*.yml")):
        issues.append(
            CompilationIssue(
                code="unsupported_yaml_extension",
                source=_relative(root, path),
                message="use the .yaml extension",
            )
        )
    for path in sorted(root.rglob("*.yaml")):
        relative = path.relative_to(root)
        try:
            safely_contained = path.resolve(strict=True).is_relative_to(resolved_root)
        except OSError:
            safely_contained = False
        if path.is_symlink() or not path.is_file() or not safely_contained:
            issues.append(
                CompilationIssue(
                    code="unsafe_source_file",
                    source=relative.as_posix(),
                    message=(
                        "release YAML must be a regular, non-symlink file under "
                        "the source directory"
                    ),
                )
            )
            continue
        if relative == Path("release.yaml"):
            continue
        if len(relative.parts) < 2 or relative.parts[0] not in allowed:
            issues.append(
                CompilationIssue(
                    code="unknown_source_location",
                    source=relative.as_posix(),
                    message=(
                        "YAML records must be under one of: "
                        + ", ".join(sorted(allowed))
                    ),
                )
            )


def _load_records(
    root: Path,
    directory: str,
    model_type: type[ModelT],
    id_field: str,
    issues: list[CompilationIssue],
) -> list[_Loaded[ModelT]]:
    result: list[_Loaded[ModelT]] = []
    source_path = root / directory
    if not source_path.exists():
        return result
    for path in sorted(source_path.rglob("*.yaml")):
        for raw, source in _load_yaml_record_mappings(root, path, issues):
            value = _validate_model(
                model_type,
                raw,
                source,
                id_field,
                issues,
            )
            if value is not None:
                result.append(_Loaded(value=value, source=source))
    return result


def _load_yaml_mapping(
    root: Path,
    path: Path,
    issues: list[CompilationIssue],
) -> dict[str, Any] | None:
    raw = _load_yaml_value(root, path, issues)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        issues.append(
            CompilationIssue(
                code="invalid_document",
                source=_relative(root, path),
                message="this YAML file must contain one record mapping",
            )
        )
        return None
    return cast(dict[str, Any], raw)


def _load_yaml_record_mappings(
    root: Path,
    path: Path,
    issues: list[CompilationIssue],
) -> tuple[tuple[dict[str, Any], str], ...]:
    source = _relative(root, path)
    raw = _load_yaml_value(root, path, issues)
    if raw is None:
        return ()
    if isinstance(raw, dict):
        return ((raw, source),)
    if not isinstance(raw, list) or not raw:
        issues.append(
            CompilationIssue(
                code="invalid_document",
                source=source,
                message=(
                    "record YAML must contain one mapping or a non-empty "
                    "sequence of mappings"
                ),
            )
        )
        return ()
    records: list[tuple[dict[str, Any], str]] = []
    for index, item in enumerate(raw, start=1):
        item_source = f"{source}[{index}]"
        if not isinstance(item, dict):
            issues.append(
                CompilationIssue(
                    code="invalid_document",
                    source=item_source,
                    message="bundled record must be a mapping",
                )
            )
            continue
        records.append((item, item_source))
    return tuple(records)


def _load_yaml_value(
    root: Path,
    path: Path,
    issues: list[CompilationIssue],
) -> object | None:
    source = _relative(root, path)
    if not path.exists():
        issues.append(
            CompilationIssue(
                code="missing_source",
                source=source,
                message="required source file is missing",
            )
        )
        return None
    try:
        raw = unique_safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        issues.append(
            CompilationIssue(
                code="unreadable_source",
                source=source,
                message=str(exc),
            )
        )
        return None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        field = None
        if mark is not None:
            field = f"line {mark.line + 1}, column {mark.column + 1}"
        issues.append(
            CompilationIssue(
                code="invalid_yaml",
                source=source,
                field=field,
                message=getattr(exc, "problem", None) or str(exc).splitlines()[0],
            )
        )
        return None
    return raw


def _validate_model(
    model_type: type[ModelT],
    raw: dict[str, Any] | None,
    source: str,
    id_field: str,
    issues: list[CompilationIssue],
) -> ModelT | None:
    if raw is None:
        return None
    record_id = raw.get(id_field)
    if not isinstance(record_id, str):
        record_id = None
    try:
        return model_type.model_validate(raw)
    except ValidationError as exc:
        for error in exc.errors(
            include_url=False,
            include_context=False,
            include_input=False,
        ):
            field = ".".join(str(part) for part in error["loc"]) or None
            issues.append(
                CompilationIssue(
                    code="invalid_record",
                    source=source,
                    record_id=record_id,
                    field=field,
                    message=error["msg"],
                )
            )
        return None


def _check_duplicate_ids(
    records: list[_Loaded[BaseModel]],
    id_field: str,
    kind: str,
    issues: list[CompilationIssue],
) -> None:
    first_sources: dict[str, str] = {}
    for item in records:
        record_id = str(getattr(item.value, id_field))
        first_source = first_sources.get(record_id)
        if first_source is None:
            first_sources[record_id] = item.source
        else:
            issues.append(
                CompilationIssue(
                    code="duplicate_id",
                    source=item.source,
                    record_id=record_id,
                    field=id_field,
                    message=f"{kind} id was first declared in {first_source}",
                )
            )


def _merge_rule_group_records(
    authority_records: list[_Loaded[BaseModel]],
    rule_group_records: list[_Loaded[BaseModel]],
    issues: list[CompilationIssue],
) -> tuple[Authority, ...]:
    located_authorities = []
    for loaded in authority_records:
        authority = loaded.value
        assert isinstance(authority, Authority)
        located_authorities.append((authority, loaded.source))
    located_groups = []
    for loaded in rule_group_records:
        group = loaded.value
        assert isinstance(group, RuleGroup)
        located_groups.append((group, loaded.source))
    merged, catalog_issues = merge_rule_groups(
        tuple(located_authorities),
        tuple(located_groups),
    )
    issues.extend(
        CompilationIssue(
            code=item.code,
            source=item.source,
            message=item.message,
            record_id=item.record_id,
            field=item.field,
        )
        for item in catalog_issues
    )
    return merged


def _typed_values(
    records: list[_Loaded[BaseModel]], model_type: type[ModelT]
) -> tuple[ModelT, ...]:
    values: list[ModelT] = []
    for item in records:
        assert isinstance(item.value, model_type)
        values.append(item.value)
    return tuple(values)


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)

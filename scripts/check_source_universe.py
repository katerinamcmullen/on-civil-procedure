"""Validate the source-universe ledger against release profiles."""

from __future__ import annotations

from collections import Counter
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import Field, HttpUrl, ValidationError, model_validator

from ontario_civil_procedure._yaml import unique_safe_load
from ontario_civil_procedure.model import ContractModel, NonEmptyText, RecordId
from ontario_civil_procedure.profile import ProfileBuildError, _load_profile

ROOT = Path(__file__).parents[1]


class CoverageStatus(StrEnum):
    RELEASED = "released"
    INCLUDED = "included"
    HISTORICAL = "historical"
    SUPERSEDED = "superseded"
    UNAVAILABLE = "unavailable"
    EXCLUDED = "excluded"


class OfficialIndex(ContractModel):
    index_id: RecordId
    title: NonEmptyText
    official_url: HttpUrl


class SourceCollection(ContractModel):
    collection_id: RecordId
    title: NonEmptyText
    status: CoverageStatus
    index_ids: Annotated[tuple[RecordId, ...], Field(min_length=1)]
    profile_ids: tuple[RecordId, ...] = ()
    successor_collection_ids: tuple[RecordId, ...] = ()
    note: NonEmptyText

    @model_validator(mode="after")
    def status_fields_agree(self) -> Self:
        _require_unique(self.index_ids, "official index references")
        _require_unique(self.profile_ids, "profile references")
        _require_unique(self.successor_collection_ids, "successor references")
        if self.status is CoverageStatus.RELEASED and not self.profile_ids:
            raise ValueError("released collections must name profiles")
        if self.profile_ids and self.status not in {
            CoverageStatus.RELEASED,
            CoverageStatus.INCLUDED,
        }:
            raise ValueError("only current collections may name profiles")
        if (self.status is CoverageStatus.SUPERSEDED) != bool(
            self.successor_collection_ids
        ):
            raise ValueError("only superseded collections must name successors")
        return self


class SourceUniverse(ContractModel):
    schema_version: Annotated[str, Field(pattern=r"^1$")]
    checked_on: date
    scope: NonEmptyText
    official_indexes: Annotated[tuple[OfficialIndex, ...], Field(min_length=1)]
    collections: Annotated[tuple[SourceCollection, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def references_exist(self) -> Self:
        index_ids = tuple(item.index_id for item in self.official_indexes)
        collection_ids = tuple(item.collection_id for item in self.collections)
        _require_unique(index_ids, "official index ids")
        _require_unique(collection_ids, "source collection ids")

        known_indexes = set(index_ids)
        used_indexes = {
            index_id
            for collection in self.collections
            for index_id in collection.index_ids
        }
        if used_indexes != known_indexes:
            raise ValueError("official indexes must be known and used")

        by_id = {item.collection_id: item for item in self.collections}
        for collection in self.collections:
            for successor_id in collection.successor_collection_ids:
                successor = by_id.get(successor_id)
                if successor is None:
                    raise ValueError(f"unknown successor collection: {successor_id}")
                if successor.status not in {
                    CoverageStatus.RELEASED,
                    CoverageStatus.INCLUDED,
                }:
                    raise ValueError(f"successor is not current: {successor_id}")
        return self


def _require_unique(values: tuple[str, ...], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must be unique")


def _load_universe(path: Path) -> SourceUniverse:
    if path.is_symlink() or not path.is_file():
        raise ValueError("source-universe ledger must be a regular file")
    try:
        raw = unique_safe_load(path.read_text(encoding="utf-8"))
        return SourceUniverse.model_validate(raw)
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as error:
        raise ValueError("source-universe ledger is invalid") from error


def _profile_ids(root: Path) -> tuple[str, ...]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("release profile root is unavailable")
    try:
        profiles = tuple(
            _load_profile(path) for path in sorted(root.glob("**/profiles/*.yaml"))
        )
    except ProfileBuildError as error:
        raise ValueError("release profile directory contains an invalid profile") from error
    if not profiles:
        raise ValueError("release profile directory contains no profiles")
    profile_ids = tuple(item.profile_id for item in profiles)
    _require_unique(profile_ids, "release profile ids")
    _require_unique(tuple(item.release_id for item in profiles), "profile release ids")
    return tuple(sorted(profile_ids))


def _validate_profile_coverage(
    universe: SourceUniverse,
    actual_profiles: tuple[str, ...],
) -> None:
    declared_profiles = tuple(
        profile_id
        for collection in universe.collections
        for profile_id in collection.profile_ids
    )
    _require_unique(declared_profiles, "classified release profiles")
    if set(declared_profiles) != set(actual_profiles):
        raise ValueError("release profiles must each have one source classification")


def main() -> None:
    universe = _load_universe(ROOT / "data" / "source-universe.yaml")
    profiles = _profile_ids(ROOT / "data")
    _validate_profile_coverage(universe, profiles)
    counts = Counter(item.status.value for item in universe.collections)
    status_summary = ", ".join(
        f"{counts[status.value]} {status.value}"
        for status in CoverageStatus
        if counts[status.value]
    )
    print(
        f"Source universe: {len(universe.collections)} classified collections "
        f"({status_summary}); release profiles: {', '.join(profiles)}; "
        "unresolved: 0"
    )


if __name__ == "__main__":
    main()

"""Compose source packages and build one immutable release."""

from __future__ import annotations

import os
import tempfile
import unicodedata
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Annotated, Iterator, Self

import yaml
from pydantic import Field, ValidationError, field_validator, model_validator

from ._yaml import unique_safe_load
from .compiler import compile_release
from .model import CompiledRelease, ContractModel, RecordId
from .release import ReleaseArtifacts, build_release


class ProfileBuildFailure(StrEnum):
    """Stable profile-materialization failure reasons."""

    INVALID_PROFILE = "invalid_profile"
    PACKAGE_NOT_FOUND = "package_not_found"
    UNSAFE_PACKAGE = "unsafe_package"
    CONFLICTING_PATH = "conflicting_path"


class ProfileBuildError(RuntimeError):
    """A release profile could not be materialized."""

    def __init__(self, reason: ProfileBuildFailure, message: str):
        self.reason = reason
        super().__init__(message)


_RelativePackagePath = Annotated[str, Field(min_length=1, max_length=300)]


class _Package(ContractModel):
    package_id: RecordId
    source: _RelativePackagePath
    files: tuple[_RelativePackagePath, ...] | None = None

    @field_validator("source")
    @classmethod
    def portable_relative_source(cls, value: str) -> str:
        path = PurePosixPath(value)
        if (
            path.is_absolute()
            or path.as_posix() != value
            or value == "."
            or "\\" in value
            or ":" in value
        ):
            raise ValueError("package source must be a canonical relative path")
        return value

    @field_validator("files")
    @classmethod
    def portable_relative_files(
        cls,
        values: tuple[str, ...] | None,
    ) -> tuple[str, ...] | None:
        if values is None:
            return None
        if not values:
            raise ValueError("package files must not be empty")
        if len(values) != len(set(values)):
            raise ValueError("package files must be unique")
        for value in values:
            path = PurePosixPath(value)
            if (
                path.is_absolute()
                or path.as_posix() != value
                or value == "."
                or ".." in path.parts
                or "\\" in value
                or ":" in value
            ):
                raise ValueError("package file must be a canonical relative path")
        return values


class _Profile(ContractModel):
    schema_version: Annotated[str, Field(pattern=r"^1$")]
    profile_id: RecordId
    release_id: RecordId
    packages: Annotated[tuple[_Package, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_packages(self) -> Self:
        package_ids = tuple(item.package_id for item in self.packages)
        sources = tuple(item.source for item in self.packages)
        if len(package_ids) != len(set(package_ids)):
            raise ValueError("package ids must be unique")
        if len(sources) != len(set(sources)):
            raise ValueError("package sources must be unique")
        return self


def build_profile(
    profile_path: str | Path,
    output_dir: str | Path,
) -> ReleaseArtifacts:
    """Materialize one source profile and publish its immutable release."""

    with _materialized_profile(Path(profile_path)) as source:
        return build_release(source, output_dir)


def compile_profile(profile_path: str | Path) -> CompiledRelease:
    """Materialize and compile one source profile without publishing it."""

    with _materialized_profile(Path(profile_path)) as source:
        return compile_release(source)


@contextmanager
def _materialized_profile(path: Path) -> Iterator[Path]:
    profile = _load_profile(path)
    files = _package_files(path, profile)
    release_path = PurePosixPath("release.yaml")
    if release_path not in files:
        raise ProfileBuildError(
            ProfileBuildFailure.INVALID_PROFILE,
            "profile packages do not provide release.yaml",
        )
    _check_release_identity(profile, files[release_path])

    with tempfile.TemporaryDirectory(prefix=f".{path.stem}.profile-") as temporary:
        source = Path(temporary) / "source"
        source.mkdir()
        for relative, content in sorted(files.items()):
            destination = source.joinpath(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        yield source


def _load_profile(path: Path) -> _Profile:
    if _is_link(path) or not path.is_file():
        raise ProfileBuildError(
            ProfileBuildFailure.INVALID_PROFILE,
            "release profile must be a regular, non-link file",
        )
    try:
        raw = unique_safe_load(path.read_text(encoding="utf-8"))
        return _Profile.model_validate(raw)
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as error:
        raise ProfileBuildError(
            ProfileBuildFailure.INVALID_PROFILE,
            "release profile is invalid",
        ) from error


def _check_release_identity(profile: _Profile, content: bytes) -> None:
    try:
        raw = unique_safe_load(content.decode("utf-8"))
    except (UnicodeError, yaml.YAMLError):
        return
    release_id = raw.get("release_id") if isinstance(raw, dict) else None
    if isinstance(release_id, str) and release_id.strip() != profile.release_id:
        raise ProfileBuildError(
            ProfileBuildFailure.INVALID_PROFILE,
            "profile release_id does not match release.yaml",
        )


def _package_files(
    profile_path: Path,
    profile: _Profile,
) -> dict[PurePosixPath, bytes]:
    scope = Path(os.path.abspath(profile_path.parent.parent))
    files: dict[PurePosixPath, bytes] = {}
    providers: dict[PurePosixPath, str] = {}
    for package in profile.packages:
        source = Path(os.path.abspath(profile_path.parent / package.source))
        if not source.is_relative_to(scope):
            raise ProfileBuildError(
                ProfileBuildFailure.UNSAFE_PACKAGE,
                f"package {package.package_id} is outside the profile scope",
            )
        if _has_link_component(scope, source):
            raise ProfileBuildError(
                ProfileBuildFailure.UNSAFE_PACKAGE,
                f"package {package.package_id} source contains a filesystem link",
            )
        if not source.is_dir():
            raise ProfileBuildError(
                ProfileBuildFailure.PACKAGE_NOT_FOUND,
                f"package {package.package_id} source directory does not exist",
            )
        _merge_package(
            package.package_id,
            source,
            package.files,
            files,
            providers,
        )
    _refuse_portable_path_collisions(files)
    return files


def _merge_package(
    package_id: str,
    source: Path,
    selected_files: tuple[str, ...] | None,
    files: dict[PurePosixPath, bytes],
    providers: dict[PurePosixPath, str],
) -> None:
    if selected_files is not None:
        for value in selected_files:
            relative = PurePosixPath(value)
            path = source.joinpath(*relative.parts)
            if _has_link_component(source, path):
                raise ProfileBuildError(
                    ProfileBuildFailure.UNSAFE_PACKAGE,
                    f"package {package_id} selected file contains a filesystem link",
                )
            if not path.is_file():
                raise ProfileBuildError(
                    ProfileBuildFailure.PACKAGE_NOT_FOUND,
                    f"package {package_id} does not provide {relative.as_posix()}",
                )
            _merge_package_file(
                package_id,
                path,
                relative,
                files,
                providers,
            )
        return

    def walk_error(error: OSError) -> None:
        raise ProfileBuildError(
            ProfileBuildFailure.UNSAFE_PACKAGE,
            f"package {package_id} could not be read",
        ) from error

    for root, directory_names, file_names in os.walk(
        source,
        followlinks=False,
        onerror=walk_error,
    ):
        root_path = Path(root)
        for name in tuple(directory_names):
            path = root_path / name
            if _is_link(path):
                raise ProfileBuildError(
                    ProfileBuildFailure.UNSAFE_PACKAGE,
                    f"package {package_id} contains a filesystem link",
                )
        for name in file_names:
            path = root_path / name
            if _is_link(path) or not path.is_file():
                raise ProfileBuildError(
                    ProfileBuildFailure.UNSAFE_PACKAGE,
                    f"package {package_id} contains a non-regular file",
                )
            _merge_package_file(
                package_id,
                path,
                PurePosixPath(path.relative_to(source).as_posix()),
                files,
                providers,
            )


def _merge_package_file(
    package_id: str,
    path: Path,
    relative: PurePosixPath,
    files: dict[PurePosixPath, bytes],
    providers: dict[PurePosixPath, str],
) -> None:
    try:
        content = path.read_bytes()
    except OSError as error:
        raise ProfileBuildError(
            ProfileBuildFailure.UNSAFE_PACKAGE,
            f"package {package_id} contains an unreadable file",
        ) from error
    existing = files.get(relative)
    if existing is not None and existing != content:
        raise ProfileBuildError(
            ProfileBuildFailure.CONFLICTING_PATH,
            f"packages {providers[relative]} and {package_id} conflict at "
            f"{relative.as_posix()}",
        )
    files[relative] = content
    providers.setdefault(relative, package_id)


def _has_link_component(scope: Path, source: Path) -> bool:
    current = scope
    if _is_link(current):
        return True
    for part in source.relative_to(scope).parts:
        current /= part
        if _is_link(current):
            return True
    return False


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _refuse_portable_path_collisions(
    files: dict[PurePosixPath, bytes],
) -> None:
    portable_paths: dict[str, PurePosixPath] = {}
    for relative in sorted(files):
        for length in range(1, len(relative.parts) + 1):
            prefix = PurePosixPath(*relative.parts[:length])
            key = unicodedata.normalize("NFC", prefix.as_posix()).casefold()
            existing = portable_paths.get(key)
            if existing is not None and existing != prefix:
                raise ProfileBuildError(
                    ProfileBuildFailure.CONFLICTING_PATH,
                    f"package paths {existing.as_posix()} and {prefix.as_posix()} "
                    "are not portable",
                )
            portable_paths[key] = prefix

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest

from ontario_civil_procedure import (
    ProfileBuildError,
    ProfileBuildFailure,
    build_profile,
    build_release,
    compile_profile,
    compile_release,
)

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "examples" / "non_legal_release"
ONTARIO = ROOT / "data" / "ontario"
PROFILES = ROOT / "data" / "profiles"


def test_single_package_profile_preserves_release_artifacts(tmp_path: Path) -> None:
    direct = build_release(
        ONTARIO / "ontario-family-procedure-v1", tmp_path / "direct"
    )
    profiled = build_profile(
        PROFILES / "ontario-family-procedure-v1.yaml", tmp_path / "profiled"
    )

    assert direct.release_digest == profiled.release_digest
    assert direct.registry_logical_digest == profiled.registry_logical_digest
    assert direct.release_json.read_bytes() == profiled.release_json.read_bytes()
    assert direct.manifest_json.read_bytes() == profiled.manifest_json.read_bytes()
    assert direct.registry_sqlite.read_bytes() == profiled.registry_sqlite.read_bytes()


def test_civil_profile_compiles_shared_and_specialist_authorities() -> None:
    base = compile_release(ONTARIO / "ontario-civil-procedure-v1")
    composed = compile_profile(PROFILES / "ontario-civil-procedure-v1.yaml")

    base_ids = {item.authority_id for item in base.authorities}
    composed_authorities = {
        item.authority_id: item for item in composed.authorities
    }
    composed_ids = composed_authorities.keys()
    assert base_ids < composed_ids
    assert {
        "authority.administration-of-justice-act",
        "authority.bankruptcy-and-insolvency-act",
        "authority.construction-act",
        "authority.judicial-review-procedure-act",
        "authority.ontario-fee-waiver-form-content",
        "authority.oreg-2-05-fee-waiver",
        "authority.oreg-294-92-sheriffs-fees",
        "authority.oreg-332-16-small-claims-fees",
        "authority.oreg-43-05-estates-mediator-fees",
        "authority.oreg-451-98-civil-mediator-fees",
        "authority.osb-insolvency-form-content",
        "authority.toronto-bankruptcy-practice-direction",
    } < composed_ids
    forms = {item.form_id: item for item in composed.forms}
    assert {
        "form.ccaa-regulations-schedule-1",
        "form.catalog-fee-waiver-4-2023-01-01",
        "form.ontario-toronto-bankruptcy-request-form",
        "form.osb-1",
    } < forms.keys()
    assert tuple(
        reference.provision_id
        for reference in forms["form.ccaa-regulations-schedule-2"].rule_refs
    ) == (
        "provision.companies-creditors-arrangement-regulations."
        "section-9.paragraph-c",
    )
    assert composed_authorities[
        "authority.commercial-list-e-service-guide"
    ].effective_on == date(2014, 7, 1)
    assert composed_authorities[
        "authority.toronto-bankruptcy-practice-direction"
    ].effective_on == date(2025, 10, 14)


def test_profile_composes_source_packages_before_compilation(tmp_path: Path) -> None:
    root_package = tmp_path / "packages" / "root"
    form_package = tmp_path / "packages" / "forms"
    shutil.copytree(FIXTURE, root_package)
    form_package.mkdir(parents=True)
    (form_package / "forms").mkdir()
    shutil.move(
        root_package / "forms" / "score-card.yaml",
        form_package / "forms" / "score-card.yaml",
    )
    profile = _write_profile(tmp_path, root_package, form_package)

    direct = build_release(FIXTURE, tmp_path / "direct")
    composed = build_profile(profile, tmp_path / "composed")
    compiled = compile_profile(profile)

    assert compiled.manifest.release_id == "release.fictional-filing-league-v1"
    assert len(compiled.forms) == 1
    assert composed.release_json.read_bytes() == direct.release_json.read_bytes()
    assert composed.manifest_json.read_bytes() == direct.manifest_json.read_bytes()
    assert composed.registry_sqlite.read_bytes() == direct.registry_sqlite.read_bytes()


def test_profile_can_select_reviewed_files_from_an_existing_package(
    tmp_path: Path,
) -> None:
    root_package = tmp_path / "packages" / "root"
    form_package = tmp_path / "packages" / "forms"
    shutil.copytree(FIXTURE, root_package)
    form_package.mkdir(parents=True)
    (form_package / "forms").mkdir()
    shutil.move(
        root_package / "forms" / "score-card.yaml",
        form_package / "forms" / "score-card.yaml",
    )
    (form_package / "not-selected.txt").write_text(
        "not part of the release\n",
        encoding="utf-8",
    )
    profile = _write_profile(tmp_path, root_package, form_package)
    profile.write_text(
        profile.read_text(encoding="utf-8").replace(
            "  source: ../packages/forms\n",
            "  source: ../packages/forms\n"
            "  files:\n"
            "  - forms/score-card.yaml\n",
        ),
        encoding="utf-8",
    )

    direct = build_release(FIXTURE, tmp_path / "direct-selected")
    composed = build_profile(profile, tmp_path / "composed-selected")

    assert composed.release_json.read_bytes() == direct.release_json.read_bytes()
    assert composed.manifest_json.read_bytes() == direct.manifest_json.read_bytes()
    assert composed.registry_sqlite.read_bytes() == direct.registry_sqlite.read_bytes()


def test_profile_refuses_an_empty_file_selection(tmp_path: Path) -> None:
    root_package = tmp_path / "packages" / "root"
    shutil.copytree(FIXTURE, root_package)
    profile = _write_profile(tmp_path, root_package)
    profile.write_text(
        profile.read_text(encoding="utf-8").replace(
            "  source: ../packages/root\n",
            "  source: ../packages/root\n  files: []\n",
        ),
        encoding="utf-8",
    )

    with pytest.raises(ProfileBuildError) as caught:
        build_profile(profile, tmp_path / "empty-selection")

    assert caught.value.reason is ProfileBuildFailure.INVALID_PROFILE
    assert not (tmp_path / "empty-selection").exists()


def test_profile_refuses_conflicting_package_paths(tmp_path: Path) -> None:
    root_package = tmp_path / "packages" / "root"
    conflicting_package = tmp_path / "packages" / "conflict"
    shutil.copytree(FIXTURE, root_package)
    conflicting_package.mkdir(parents=True)
    (conflicting_package / "release.yaml").write_text(
        "schema_version: 'different'\n",
        encoding="utf-8",
    )
    profile = _write_profile(tmp_path, root_package, conflicting_package)

    with pytest.raises(ProfileBuildError) as caught:
        build_profile(profile, tmp_path / "release")

    assert caught.value.reason is ProfileBuildFailure.CONFLICTING_PATH
    assert "release.yaml" in str(caught.value)
    assert not (tmp_path / "release").exists()


def test_profile_refuses_a_different_release_identity(tmp_path: Path) -> None:
    root_package = tmp_path / "packages" / "root"
    shutil.copytree(FIXTURE, root_package)
    profile = _write_profile(tmp_path, root_package)
    profile.write_text(
        profile.read_text(encoding="utf-8").replace(
            "release.fictional-filing-league-v1",
            "release.another-filing-league-v1",
        ),
        encoding="utf-8",
    )

    with pytest.raises(ProfileBuildError) as caught:
        build_profile(profile, tmp_path / "release")

    assert caught.value.reason is ProfileBuildFailure.INVALID_PROFILE
    assert not (tmp_path / "release").exists()


def test_profile_refuses_packages_outside_its_scope(tmp_path: Path) -> None:
    profiles = tmp_path / "scope" / "profiles"
    profiles.mkdir(parents=True)
    profile = profiles / "release.yaml"
    profile.write_text(
        """\
schema_version: '1'
profile_id: profile.outside-package
release_id: release.fictional-filing-league-v1
packages:
- package_id: package.outside
  source: ../../outside
""",
        encoding="utf-8",
    )
    (tmp_path / "outside").mkdir()

    with pytest.raises(ProfileBuildError) as caught:
        build_profile(profile, tmp_path / "release")

    assert caught.value.reason is ProfileBuildFailure.UNSAFE_PACKAGE


def test_profile_refuses_nonportable_package_paths(tmp_path: Path) -> None:
    root_package = tmp_path / "packages" / "root"
    conflicting_package = tmp_path / "packages" / "conflict"
    shutil.copytree(FIXTURE, root_package)
    (conflicting_package / "Forms").mkdir(parents=True)
    (conflicting_package / "Forms" / "other.yaml").write_text(
        "not: materialized\n",
        encoding="utf-8",
    )
    profile = _write_profile(tmp_path, root_package, conflicting_package)

    with pytest.raises(ProfileBuildError) as caught:
        build_profile(profile, tmp_path / "release")

    assert caught.value.reason is ProfileBuildFailure.CONFLICTING_PATH
    assert "not portable" in str(caught.value)


def _write_profile(tmp_path: Path, *packages: Path) -> Path:
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    package_lines = "\n".join(
        f"- package_id: package.part-{index}\n"
        f"  source: ../{package.relative_to(tmp_path).as_posix()}"
        for index, package in enumerate(packages, start=1)
    )
    profile = profiles / "release.yaml"
    profile.write_text(
        "schema_version: '1'\n"
        "profile_id: profile.composed-fixture\n"
        "release_id: release.fictional-filing-league-v1\n"
        "packages:\n"
        f"{package_lines}\n",
        encoding="utf-8",
    )
    return profile

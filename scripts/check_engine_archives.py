"""Build, inspect, install, and smoke-test the engine archives."""

from __future__ import annotations

import json
import os
import shutil
import site
import stat
import subprocess
import sys
import tarfile
import zipfile
from importlib.metadata import Distribution, distribution, version
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).parents[1]
DISTRIBUTION = "ontario-civil-procedure"
PACKAGE = "ontario_civil_procedure"
PUBLIC_NAMES = {
    "AuthorityResult",
    "CalculationBasis",
    "CompilationIssue",
    "CompiledRelease",
    "GroundedJourneyRoom",
    "IssueExplorationResult",
    "IssueJourneyResult",
    "JourneyEdge",
    "PalaceSearchHit",
    "PalaceSearchMatch",
    "PalaceSearchResult",
    "ProfileBuildError",
    "ProfileBuildFailure",
    "RecordNotFound",
    "Registry",
    "RegistryClosedError",
    "RegistryIntegrityError",
    "RegistryIntegrityFailure",
    "RegistryQueryError",
    "RegistryQueryFailure",
    "ReleaseArtifacts",
    "ReleaseBuildError",
    "ReleaseBuildFailure",
    "ReleaseCompilationError",
    "RuleConfirmationResult",
    "SourceReference",
    "build_profile",
    "build_release",
    "compile_profile",
    "compile_release",
    "confirm_rule",
    "explore_issue",
    "explore_issue_journey",
    "get_authority",
    "get_calculation_basis",
    "search_palace",
}
EXPERIMENTAL_NAMES = {
    "AnalysisRequest",
    "DeadlineCheckResult",
    "GroundedPacket",
    "analyze_ontario_civil_procedure",
    "check_deadline",
}
FORBIDDEN_PARTS = {
    ".git",
    ".venv",
    "__pycache__",
    "agent_checks",
    "benchmark-results",
    "build",
    "checks",
    "data",
}
FORBIDDEN_FILES = {"manifest.json", "registry.sqlite3", "release.json", "uv.lock"}
DIST_INFO_FILES = {
    "METADATA",
    "RECORD",
    "WHEEL",
    "entry_points.txt",
    "top_level.txt",
}
EGG_INFO_FILES = {
    "PKG-INFO",
    "SOURCES.txt",
    "dependency_links.txt",
    "entry_points.txt",
    "requires.txt",
    "top_level.txt",
}


def _run(arguments: tuple[str, ...], *, cwd: Path | None = None) -> str:
    environment = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONUSERBASE"):
        environment.pop(name, None)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        arguments,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        details = completed.stderr.strip() or completed.stdout.strip()
        raise SystemExit(f"archive check command failed: {details}")
    return completed.stdout


def _safe_parts(name: str, *, reject_release_content: bool = True) -> tuple[str, ...]:
    if not name or "\\" in name or "\x00" in name or ":" in name:
        raise SystemExit(f"archive contains an unsafe path: {name}")
    normalized = name[:-1] if name.endswith("/") else name
    raw_parts = normalized.split("/")
    if normalized.startswith("/") or any(part in {"", ".", ".."} for part in raw_parts):
        raise SystemExit(f"archive contains an unsafe path: {name}")
    parts = tuple(raw_parts)
    if reject_release_content and (
        FORBIDDEN_PARTS.intersection(parts)
        or (parts and parts[-1] in FORBIDDEN_FILES)
    ):
        raise SystemExit(f"archive contains a forbidden path: {name}")
    return parts


def _wheel_member_allowed(parts: tuple[str, ...], *, directory: bool) -> bool:
    if parts[0] == PACKAGE:
        return directory or parts[-1] == "py.typed" or parts[-1].endswith(".py")
    if not parts[0].endswith(".dist-info"):
        return False
    if directory:
        return len(parts) == 1 or (len(parts) == 2 and parts[1] == "licenses")
    return (len(parts) == 2 and parts[1] in DIST_INFO_FILES) or (
        len(parts) == 3 and parts[1] == "licenses"
    )


def _check_wheel(path: Path) -> None:
    names: set[str] = set()
    dist_info_roots: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            if item.filename in names:
                raise SystemExit(f"wheel repeats an archive path: {item.filename}")
            names.add(item.filename)
            parts = _safe_parts(item.filename)
            mode = item.external_attr >> 16
            file_type = stat.S_IFMT(mode)
            if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                raise SystemExit(f"wheel contains a link or special file: {item.filename}")
            if item.is_dir() != (file_type == stat.S_IFDIR) and file_type != 0:
                raise SystemExit(f"wheel member type is inconsistent: {item.filename}")
            if not _wheel_member_allowed(parts, directory=item.is_dir()):
                raise SystemExit(f"wheel contains an unexpected path: {item.filename}")
            if parts[0].endswith(".dist-info"):
                dist_info_roots.add(parts[0])
    if len(dist_info_roots) != 1:
        raise SystemExit("wheel must contain exactly one distribution metadata root")
    required = {
        f"{PACKAGE}/__init__.py",
        f"{PACKAGE}/experimental.py",
        f"{PACKAGE}/mcp_server.py",
        f"{PACKAGE}/py.typed",
    }
    if not required.issubset(names):
        raise SystemExit("wheel is missing its documented engine surface")


def _sdist_member_allowed(parts: tuple[str, ...], *, directory: bool) -> bool:
    if not parts:
        return directory
    if directory:
        return parts in {("docs",), ("docs", "release"), ("src",)} or (
            parts[:2] == ("src", PACKAGE)
            or (len(parts) == 2 and parts[0] == "src" and parts[1].endswith(".egg-info"))
        )
    if len(parts) == 1:
        return parts[0] in {
            "CHANGELOG.md",
            "LICENSE",
            "MANIFEST.in",
            "NOTICE",
            "PKG-INFO",
            "README.md",
            "pyproject.toml",
            "setup.cfg",
        }
    if parts == ("docs", "release", "python-api.md"):
        return True
    if parts[:2] == ("src", PACKAGE):
        return parts[-1] == "py.typed" or parts[-1].endswith(".py")
    return (
        len(parts) == 3
        and parts[0] == "src"
        and parts[1].endswith(".egg-info")
        and parts[2] in EGG_INFO_FILES
    )


def _check_sdist(path: Path) -> str:
    root_name: str | None = None
    relative_names: set[str] = set()
    names: set[str] = set()
    with tarfile.open(path) as archive:
        for member in archive.getmembers():
            if member.name in names:
                raise SystemExit(f"sdist repeats an archive path: {member.name}")
            names.add(member.name)
            parts = _safe_parts(member.name)
            if root_name is None:
                root_name = parts[0]
            if parts[0] != root_name:
                raise SystemExit("sdist members do not share one release root")
            if not (member.isfile() or member.isdir()):
                raise SystemExit(f"sdist contains a link or special file: {member.name}")
            relative = parts[1:]
            if not _sdist_member_allowed(relative, directory=member.isdir()):
                raise SystemExit(f"sdist contains an unexpected path: {member.name}")
            if member.isfile():
                relative_names.add("/".join(relative))
    required = {
        "CHANGELOG.md",
        "README.md",
        "docs/release/python-api.md",
        f"src/{PACKAGE}/__init__.py",
        f"src/{PACKAGE}/experimental.py",
    }
    if not required.issubset(relative_names):
        raise SystemExit("sdist is missing its documented engine surface")
    if root_name is None:
        raise SystemExit("sdist is empty")
    return root_name


def _python_in(environment: Path) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def _command_in(environment: Path, name: str) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / f"{name}.exe"
    return environment / "bin" / name


def _uv() -> Path:
    found = shutil.which("uv")
    if found is not None:
        return Path(found)
    beside_python = Path(sys.executable).with_name("uv")
    if beside_python.is_file():
        return beside_python
    raise SystemExit("uv is required to install the archive checks")


def _requirement_enabled(requirement: Requirement, extras: frozenset[str]) -> bool:
    if requirement.marker is None:
        return True
    return any(
        requirement.marker.evaluate({"extra": extra}) for extra in ("", *extras)
    )


def _runtime_distributions() -> tuple[Distribution, ...]:
    root_name = canonicalize_name(DISTRIBUTION)
    requested_extras: dict[str, set[str]] = {root_name: set()}
    processed_extras: dict[str, frozenset[str]] = {}
    selected: dict[str, Distribution] = {}
    pending = [root_name]
    while pending:
        name = pending.pop()
        extras = frozenset(requested_extras[name])
        if processed_extras.get(name) == extras:
            continue
        package_distribution = distribution(name)
        selected[name] = package_distribution
        processed_extras[name] = extras
        for raw_requirement in package_distribution.requires or ():
            requirement = Requirement(raw_requirement)
            if not _requirement_enabled(requirement, extras):
                continue
            dependency_name = canonicalize_name(requirement.name)
            known_extras = requested_extras.setdefault(dependency_name, set())
            prior = frozenset(known_extras)
            known_extras.update(requirement.extras)
            if dependency_name not in processed_extras or frozenset(known_extras) != prior:
                pending.append(dependency_name)
    return tuple(selected[name] for name in sorted(selected) if name != root_name)


def _copy_distribution(package_distribution: Distribution, target: Path) -> None:
    dependency_root = Path(str(package_distribution.locate_file(""))).resolve()
    installed_roots = tuple(Path(item).resolve() for item in site.getsitepackages())
    if dependency_root not in installed_roots:
        raise SystemExit(
            f"runtime dependency is outside the locked environment: "
            f"{package_distribution.metadata['Name']}"
        )
    files = package_distribution.files
    if files is None:
        raise SystemExit(
            f"runtime dependency has no installed-file inventory: "
            f"{package_distribution.metadata['Name']}"
        )
    for package_path in files:
        source = Path(str(package_distribution.locate_file(package_path)))
        if not source.exists():
            continue
        resolved = source.resolve()
        if not resolved.is_relative_to(dependency_root):
            continue
        if source.is_symlink() or source.suffix in {".egg-link", ".pth"}:
            raise SystemExit(
                f"runtime dependency contains an unsafe path: {package_path}"
            )
        if not source.is_file():
            continue
        relative = resolved.relative_to(dependency_root)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.read_bytes() != source.read_bytes():
                raise SystemExit(f"runtime dependencies collide at {relative}")
            continue
        shutil.copy2(source, destination)


def _seed_locked_runtime(environment_python: Path) -> None:
    target_path: object = json.loads(
        _run(
            (
                str(environment_python),
                "-c",
                "import json, sysconfig; "
                "print(json.dumps(sysconfig.get_path('purelib')))",
            )
        )
    )
    if not isinstance(target_path, str) or not target_path:
        raise SystemExit("clean environment site-packages path is invalid")
    target = Path(target_path)
    for package_distribution in _runtime_distributions():
        _copy_distribution(package_distribution, target)


def _install_and_check(archive: Path, environment: Path) -> None:
    _run((sys.executable, "-m", "venv", "--without-pip", str(environment)))
    environment_python = _python_in(environment)
    _seed_locked_runtime(environment_python)
    _run(
        (
            str(_uv()),
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--no-build-isolation",
            "--python",
            str(environment_python),
            str(archive),
        )
    )
    _run((str(_uv()), "pip", "check", "--python", str(environment_python)))
    public_names = repr(sorted(PUBLIC_NAMES))
    experimental_names = repr(sorted(EXPERIMENTAL_NAMES))
    verification = (
        "from importlib.metadata import version; "
        "from importlib.util import find_spec; "
        "from pathlib import Path; "
        "import ontario_civil_procedure as package; "
        "import ontario_civil_procedure.experimental as experimental; "
        f"assert version('{DISTRIBUTION}') == '{version(DISTRIBUTION)}'; "
        f"public_names = set({public_names}); "
        f"experimental_names = set({experimental_names}); "
        "assert set(package.__all__) == public_names; "
        "assert set(experimental.__all__) == experimental_names; "
        "assert all(hasattr(package, name) for name in public_names); "
        "assert all(hasattr(experimental, name) for name in experimental_names); "
        "assert not any(hasattr(package, name) for name in experimental_names); "
        "assert all(find_spec(name) is None for name in "
        "('build', 'mypy', 'pip_audit', 'pytest', 'ruff')); "
        "assert Path(package.__file__).resolve().is_relative_to("
        "Path(sys.prefix).resolve()); "
        "print(version('ontario-civil-procedure'))"
    )
    _run((str(environment_python), "-P", "-c", "import sys; " + verification))
    for command in ("ontario-court-mcp", "ontario-civil-mcp"):
        _run((str(_command_in(environment, command)), "--help"))


def _copy_tracked_checkout(destination: Path) -> None:
    names = _run(("git", "ls-files", "-z"), cwd=ROOT).split("\x00")
    resolved_root = ROOT.resolve()
    for name in names:
        if not name:
            continue
        parts = _safe_parts(name, reject_release_content=False)
        source = ROOT.joinpath(*parts)
        cursor = source
        while cursor != ROOT:
            if cursor.is_symlink():
                raise SystemExit(f"tracked build input traverses a symlink: {name}")
            cursor = cursor.parent
        if not source.is_file() or not source.resolve().is_relative_to(resolved_root):
            raise SystemExit(f"tracked build input is not a regular file: {name}")
        target = destination.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _wheel_from_sdist(sdist: Path, root_name: str, workspace: Path) -> Path:
    extracted = workspace / "extracted"
    rebuilt = workspace / "rebuilt"
    workspace.mkdir()
    extracted.mkdir()
    rebuilt.mkdir()
    with tarfile.open(sdist) as archive:
        archive.extractall(extracted, filter="data")
    source = extracted / root_name
    _run(
        (
            sys.executable,
            "-m",
            "build",
            "--no-isolation",
            "--wheel",
            "--outdir",
            str(rebuilt),
            str(source),
        ),
        cwd=workspace,
    )
    wheels = tuple(rebuilt.glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit("sdist did not rebuild into exactly one wheel")
    _check_wheel(wheels[0])
    return wheels[0]


def main() -> None:
    with TemporaryDirectory(prefix="ontario-engine-archives-") as temporary:
        root = Path(temporary)
        project = root / "project"
        archives = root / "archives"
        _copy_tracked_checkout(project)
        archives.mkdir()
        _run(
            (
                sys.executable,
                "-m",
                "build",
                "--no-isolation",
                "--sdist",
                "--wheel",
                "--outdir",
                str(archives),
                str(project),
            ),
            cwd=root,
        )
        wheels = tuple(archives.glob("*.whl"))
        sdists = tuple(archives.glob("*.tar.gz"))
        if len(wheels) != 1 or len(sdists) != 1:
            raise SystemExit("engine build did not produce one wheel and one sdist")
        wheel = wheels[0]
        sdist = sdists[0]
        _check_wheel(wheel)
        root_name = _check_sdist(sdist)
        sdist_wheel = _wheel_from_sdist(sdist, root_name, root / "sdist-build")
        _install_and_check(wheel, root / "wheel-environment")
        _install_and_check(sdist_wheel, root / "sdist-environment")
    print(f"engine wheel and sdist pass at {version(DISTRIBUTION)}")


if __name__ == "__main__":
    main()

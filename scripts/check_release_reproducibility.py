"""Build the Ontario profile in two isolated processes and compare it."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

ROOT = Path(__file__).parents[1]
DATA = ROOT / "data"
PROFILE = DATA / "profiles" / "ontario-civil-procedure-v1.yaml"


def _file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _build_once(
    runtime: Path,
    profile: Path,
    destination: Path,
    dependency_paths: tuple[Path, ...],
    forbidden_source: Path,
) -> dict[str, str]:
    sys.path.extend(str(path) for path in dependency_paths)
    sys.path.insert(0, str(runtime))
    if any(
        Path(item).resolve() == forbidden_source.resolve() for item in sys.path if item
    ):
        raise SystemExit("isolated build can import from the live checkout")
    import ontario_civil_procedure
    from ontario_civil_procedure import Registry, build_profile

    package_path = Path(ontario_civil_procedure.__file__).resolve()
    if not package_path.is_relative_to(runtime.resolve()):
        raise SystemExit("isolated build imported the package from outside its runtime")

    artifacts = build_profile(profile, destination)
    result = {
        "release_id": artifacts.release_id,
        "release_digest": artifacts.release_digest,
        "registry_logical_digest": artifacts.registry_logical_digest,
        "release_json_sha256": _file_digest(artifacts.release_json),
        "manifest_json_sha256": _file_digest(artifacts.manifest_json),
        "registry_sqlite_sha256": _file_digest(artifacts.registry_sqlite),
    }
    with Registry.open(artifacts.directory) as registry:
        if (
            registry.release_id != artifacts.release_id
            or registry.release_digest != artifacts.release_digest
            or registry.registry_logical_digest != artifacts.registry_logical_digest
        ):
            raise SystemExit("accepted registry identities differ from build output")
    return result


def _run_worker(
    worker: Path,
    runtime: Path,
    profile: Path,
    destination: Path,
    dependency_paths: tuple[Path, ...],
    forbidden_source: Path,
    *,
    hash_seed: str,
) -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    environment["PYTHONHASHSEED"] = hash_seed
    completed = subprocess.run(
        (
            sys.executable,
            "-P",
            "-s",
            "-S",
            str(worker),
            "--worker",
            str(runtime),
            str(profile),
            str(destination),
            json.dumps([str(path) for path in dependency_paths]),
            str(forbidden_source),
        ),
        cwd=worker.parent,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        details = completed.stderr.strip() or completed.stdout.strip()
        raise SystemExit(
            f"isolated build failed with hash seed {hash_seed}: {details}"
        )
    value: object = json.loads(completed.stdout)
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    ):
        raise SystemExit("isolated build returned an invalid result")
    return cast(dict[str, str], value)


def main() -> None:
    with TemporaryDirectory(prefix="ontario-release-reproducibility-") as temporary:
        root = Path(temporary)
        runtime = root / "runtime"
        data = root / DATA.name
        profile = data / "profiles" / PROFILE.name
        worker = root / "check_release_reproducibility.py"
        runtime_source = ROOT / "src"
        dependency_paths = tuple(Path(path).resolve() for path in site.getsitepackages())
        if not dependency_paths or not all(path.is_dir() for path in dependency_paths):
            raise SystemExit("installed dependency path is unavailable")
        if any(path.is_symlink() for path in runtime_source.rglob("*")):
            raise SystemExit("runtime source contains a symlink")
        shutil.copytree(
            runtime_source,
            runtime,
            symlinks=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(DATA, data, symlinks=True)
        shutil.copy2(__file__, worker)

        first = _run_worker(
            worker,
            runtime,
            profile,
            root / "first",
            dependency_paths,
            runtime_source,
            hash_seed="1",
        )
        second = _run_worker(
            worker,
            runtime,
            profile,
            root / "second",
            dependency_paths,
            runtime_source,
            hash_seed="2",
        )
        if first != second:
            changed = sorted(key for key in first if first[key] != second.get(key))
            raise SystemExit(
                "Ontario release is not reproducible across processes: "
                + ", ".join(changed)
            )

    print(
        "Ontario release is reproducible: "
        f"{first['release_digest']}; {first['registry_logical_digest']}"
    )


if __name__ == "__main__":
    if len(sys.argv) == 7 and sys.argv[1] == "--worker":
        raw_dependency_paths: object = json.loads(sys.argv[5])
        if not isinstance(raw_dependency_paths, list) or not all(
            isinstance(item, str) for item in raw_dependency_paths
        ):
            raise SystemExit("worker dependency paths are invalid")
        outcome = _build_once(
            Path(sys.argv[2]),
            Path(sys.argv[3]),
            Path(sys.argv[4]),
            tuple(Path(item) for item in raw_dependency_paths),
            Path(sys.argv[6]),
        )
        print(json.dumps(outcome, sort_keys=True))
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("usage: check_release_reproducibility.py")

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_source_universe_classifies_every_release_profile() -> None:
    completed = subprocess.run(
        (sys.executable, "scripts/check_source_universe.py"),
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "profile.ontario-civil-procedure-v1" in completed.stdout
    assert "profile.ontario-family-procedure-v1" in completed.stdout
    assert "unresolved: 0" in completed.stdout

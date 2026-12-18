from pathlib import Path

import pytest

from ontario_civil_procedure import build_profile

ONTARIO_PROFILE = (
    Path(__file__).parents[1]
    / "data"
    / "profiles"
    / "ontario-civil-procedure-v1.yaml"
)


@pytest.fixture(scope="session")
def ontario_registry(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("ontario-release") / "release"
    return build_profile(ONTARIO_PROFILE, output).directory

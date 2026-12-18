"""Build federal authorities shared by multiple procedure profiles."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._justice_laws_update import (
    JusticeLawsFamily,
    justice_laws_source,
    run_justice_laws_update,
)
from ontario_civil_procedure.model import AuthorityKind

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "canada" / "packages" / "shared-federal-v1"

FAMILY = JusticeLawsFamily(
    name="shared federal procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/shared-federal-legislation-sources-v1.json",
    sources=(
        justice_laws_source(
            "canada-evidence-act",
            "Canada Evidence Act",
            "R.S.C., 1985, c. C-5",
            "https://laws-lois.justice.gc.ca/eng/acts/C-5/",
            "https://laws-lois.justice.gc.ca/eng/XML/C-5.xml",
            authority_kind=AuthorityKind.STATUTE,
        ),
    ),
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

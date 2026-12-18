"""Build specialized Federal Court legislation from Justice Laws."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._justice_laws_update import (
    JusticeLawsFamily,
    justice_laws_source,
    run_justice_laws_update,
)
from ontario_civil_procedure.model import AuthorityKind

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "canada" / "packages" / "federal-court-specialized-practice-v1"
)

FAMILY = JusticeLawsFamily(
    name="specialized Federal Court procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/federal-court-specialized-legislation-sources-v1.json",
    sources=(
        justice_laws_source(
            "patented-medicines-notice-of-compliance-regulations",
            "Patented Medicines (Notice of Compliance) Regulations",
            "SOR/93-133",
            "https://laws-lois.justice.gc.ca/eng/regulations/SOR-93-133/",
            "https://laws-lois.justice.gc.ca/eng/XML/SOR-93-133.xml",
            authority_kind=AuthorityKind.REGULATION,
        ),
    ),
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

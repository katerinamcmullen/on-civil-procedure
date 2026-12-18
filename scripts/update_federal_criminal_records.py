"""Build core federal criminal-procedure authorities from Justice Laws."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._justice_laws_update import (
    JusticeLawsFamily,
    justice_laws_source,
    run_justice_laws_update,
)
from ontario_civil_procedure.model import AuthorityKind

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "canada" / "packages" / "criminal-procedure-v1"

SOURCES = (
    justice_laws_source(
        "criminal-code",
        "Criminal Code",
        "R.S.C., 1985, c. C-46",
        "https://laws-lois.justice.gc.ca/eng/acts/C-46/",
        "https://laws-lois.justice.gc.ca/eng/XML/C-46.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
    justice_laws_source(
        "youth-criminal-justice-act",
        "Youth Criminal Justice Act",
        "S.C. 2002, c. 1",
        "https://laws-lois.justice.gc.ca/eng/acts/Y-1.5/",
        "https://laws-lois.justice.gc.ca/eng/XML/Y-1.5.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
    justice_laws_source(
        "controlled-drugs-and-substances-act",
        "Controlled Drugs and Substances Act",
        "S.C. 1996, c. 19",
        "https://laws-lois.justice.gc.ca/eng/acts/C-38.8/",
        "https://laws-lois.justice.gc.ca/eng/XML/C-38.8.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
)

FAMILY = JusticeLawsFamily(
    name="federal criminal procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/federal-criminal-legislation-sources-v1.json",
    sources=SOURCES,
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

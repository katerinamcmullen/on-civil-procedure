"""Build federal insolvency procedure authorities from Justice Laws."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._justice_laws_update import (
    JusticeLawsFamily,
    justice_laws_source,
    run_justice_laws_update,
)
from ontario_civil_procedure.model import AuthorityKind

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "canada" / "packages" / "insolvency-procedure-v1"
SOURCES = (
    justice_laws_source(
        "bankruptcy-and-insolvency-act",
        "Bankruptcy and Insolvency Act",
        "R.S.C., 1985, c. B-3",
        "https://laws-lois.justice.gc.ca/eng/acts/B-3/",
        "https://laws-lois.justice.gc.ca/eng/XML/B-3.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
    justice_laws_source(
        "bankruptcy-and-insolvency-general-rules",
        "Bankruptcy and Insolvency General Rules",
        "C.R.C., c. 368",
        "https://laws-lois.justice.gc.ca/eng/Regulations/C.R.C.,_c._368/",
        "https://laws-lois.justice.gc.ca/eng/XML/C.R.C.%2C_c._368.xml",
        authority_kind=AuthorityKind.RULES,
        root_kind="rule",
    ),
    justice_laws_source(
        "companies-creditors-arrangement-act",
        "Companies’ Creditors Arrangement Act",
        "R.S.C., 1985, c. C-36",
        "https://laws-lois.justice.gc.ca/eng/acts/C-36/",
        "https://laws-lois.justice.gc.ca/eng/XML/C-36.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
    justice_laws_source(
        "companies-creditors-arrangement-regulations",
        "Companies’ Creditors Arrangement Regulations",
        "SOR/2009-219",
        "https://laws-lois.justice.gc.ca/eng/regulations/SOR-2009-219/",
        "https://laws-lois.justice.gc.ca/eng/XML/SOR-2009-219.xml",
        authority_kind=AuthorityKind.REGULATION,
    ),
    justice_laws_source(
        "winding-up-and-restructuring-act",
        "Winding-up and Restructuring Act",
        "R.S.C., 1985, c. W-11",
        "https://laws-lois.justice.gc.ca/eng/acts/W-11/",
        "https://laws-lois.justice.gc.ca/eng/XML/W-11.xml",
        authority_kind=AuthorityKind.STATUTE,
    ),
)

FAMILY = JusticeLawsFamily(
    name="federal insolvency procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/federal-insolvency-legislation-sources-v1.json",
    sources=SOURCES,
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

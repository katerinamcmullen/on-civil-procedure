"""Build the governing Federal Courts authorities from Justice Laws."""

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
    ROOT / "data" / "canada" / "packages" / "federal-courts-core-v1"
)

FAMILY = JusticeLawsFamily(
    name="Federal Courts procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/federal-courts-legislation-sources-v1.json",
    sources=(
        justice_laws_source(
            "federal-courts-act",
            "Federal Courts Act",
            "R.S.C., 1985, c. F-7",
            "https://laws-lois.justice.gc.ca/eng/acts/F-7/",
            "https://laws-lois.justice.gc.ca/eng/XML/F-7.xml",
            authority_kind=AuthorityKind.STATUTE,
        ),
        justice_laws_source(
            "federal-courts-rules",
            "Federal Courts Rules",
            "SOR/98-106",
            "https://laws-lois.justice.gc.ca/eng/regulations/SOR-98-106/",
            "https://laws-lois.justice.gc.ca/eng/XML/SOR-98-106.xml",
            authority_kind=AuthorityKind.RULES,
            root_kind="rule",
            rule_query_prefixes=(
                "Federal Courts Rules",
                "Federal Courts",
            ),
        ),
        justice_laws_source(
            "interpretation-act",
            "Interpretation Act",
            "R.S.C., 1985, c. I-21",
            "https://laws-lois.justice.gc.ca/eng/acts/I-21/",
            "https://laws-lois.justice.gc.ca/eng/XML/I-21.xml",
            authority_kind=AuthorityKind.STATUTE,
        ),
        justice_laws_source(
            "crown-liability-and-proceedings-act",
            "Crown Liability and Proceedings Act",
            "R.S.C., 1985, c. C-50",
            "https://laws-lois.justice.gc.ca/eng/acts/C-50/",
            "https://laws-lois.justice.gc.ca/eng/XML/C-50.xml",
            authority_kind=AuthorityKind.STATUTE,
        ),
        justice_laws_source(
            "official-languages-act",
            "Official Languages Act",
            "R.S.C., 1985, c. 31 (4th Supp.)",
            "https://laws-lois.justice.gc.ca/eng/acts/O-3.01/",
            "https://laws-lois.justice.gc.ca/eng/XML/O-3.01.xml",
            authority_kind=AuthorityKind.STATUTE,
        ),
    ),
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

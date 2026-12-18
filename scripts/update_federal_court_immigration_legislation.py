"""Build Federal Court immigration legislation from Justice Laws."""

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
    ROOT
    / "data"
    / "canada"
    / "packages"
    / "federal-court-immigration-practice-v1"
)

FAMILY = JusticeLawsFamily(
    name="Federal Court immigration procedure",
    default_source_root=DEFAULT_SOURCE_ROOT,
    manifest_path="manifests/federal-court-immigration-legislation-sources-v1.json",
    sources=(
        justice_laws_source(
            "immigration-and-refugee-protection-act-federal-court-procedure",
            "Immigration and Refugee Protection Act",
            "S.C. 2001, c. 27",
            "https://laws-lois.justice.gc.ca/eng/acts/I-2.5/",
            "https://laws-lois.justice.gc.ca/eng/XML/I-2.5.xml",
            authority_kind=AuthorityKind.STATUTE,
            included_root_pinpoints=(
                "section 48",
                "section 49",
                "section 50",
                "section 52",
                "section 72",
                "section 73",
                "section 74",
                "section 75",
                "section 76",
                "section 77",
                "section 77.1",
                "section 78",
                "section 79",
                "section 79.1",
                "section 80",
                "section 81",
                "section 82",
                "section 82.1",
                "section 82.2",
                "section 82.3",
                "section 82.31",
                "section 82.4",
                "section 83",
                "section 84",
                "section 85",
                "section 85.1",
                "section 85.2",
                "section 85.3",
                "section 85.4",
                "section 85.5",
                "section 85.6",
                "section 86",
                "section 86.1",
                "section 87",
                "section 87.01",
                "section 87.1",
                "section 87.2",
                "section 169",
            ),
            record_title=(
                "Immigration and Refugee Protection Act — Federal Court "
                "procedure provisions"
            ),
        ),
        justice_laws_source(
            "irpr-removal-stay",
            "Immigration and Refugee Protection Regulations",
            "SOR/2002-227",
            "https://laws-lois.justice.gc.ca/eng/regulations/SOR-2002-227/",
            "https://laws-lois.justice.gc.ca/eng/XML/SOR-2002-227.xml",
            authority_kind=AuthorityKind.REGULATION,
            included_root_pinpoints=("section 231",),
            record_title=(
                "Immigration and Refugee Protection Regulations — removal-stay "
                "provision"
            ),
        ),
        justice_laws_source(
            "citizenship-act-federal-court-procedure",
            "Citizenship Act",
            "R.S.C., 1985, c. C-29",
            "https://laws-lois.justice.gc.ca/eng/acts/C-29/",
            "https://laws-lois.justice.gc.ca/eng/XML/C-29.xml",
            authority_kind=AuthorityKind.STATUTE,
            included_root_pinpoints=(
                "section 10",
                "section 10.1",
                "section 10.2",
                "section 10.5",
                "section 10.6",
                "section 10.7",
                "section 22.1",
                "section 22.2",
                "section 22.3",
                "section 22.4",
            ),
            record_title="Citizenship Act — Federal Court procedure provisions",
        ),
        justice_laws_source(
            "federal-courts-citizenship-immigration-refugee-protection-rules",
            "Federal Courts Citizenship, Immigration and Refugee Protection Rules",
            "SOR/93-22",
            "https://laws-lois.justice.gc.ca/eng/regulations/SOR-93-22/",
            "https://laws-lois.justice.gc.ca/eng/XML/SOR-93-22.xml",
            authority_kind=AuthorityKind.RULES,
            root_kind="rule",
            rule_query_prefixes=(
                "Federal Courts Citizenship, Immigration and Refugee Protection Rules",
                "Federal Court immigration",
                "immigration rules",
                "immigration",
            ),
        ),
    ),
)


def main(argv: list[str] | None = None) -> int:
    return run_justice_laws_update(FAMILY, argv)


if __name__ == "__main__":
    raise SystemExit(main())

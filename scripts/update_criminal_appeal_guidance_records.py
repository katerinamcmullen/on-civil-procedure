"""Build current Court of Appeal criminal-practice records."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._guidance_update import run_guidance_update
from ontario_civil_procedure._official_guidance import (
    GuidanceFamilySpec,
    GuidanceSectionWindow,
    GuidanceSourceSpec,
)
from ontario_civil_procedure._source_fetch import SourceFetchPolicy

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "ontario" / "packages" / "criminal-appeals-v1"
)
_GENERAL_URL = "https://www.ontariocourts.ca/coa/how-to-proceed-court/general/"
_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)

_SOURCES = (
    GuidanceSourceSpec(
        key="coa-criminal-appeal-practice-direction",
        authority_id="authority.coa-criminal-appeal-practice-direction",
        title=(
            "Practice Direction Concerning Criminal Appeals at the Court of "
            "Appeal for Ontario"
        ),
        citation=(
            "Court of Appeal for Ontario, Practice Direction Concerning "
            "Criminal Appeals"
        ),
        url=(
            "https://www.ontariocourts.ca/coa/how-to-proceed-court/"
            "practice-directions-guidelines/criminal/"
        ),
        minimum_records=42,
        kind="practice_direction",
        section_windows=(
            GuidanceSectionWindow(
                root=(
                    "20. CONTACT INFORMATION FOR THE COURT’S CRIMINAL APPEAL "
                    "COORDINATOR"
                ),
                stop_prefix="Superior Court of Justice",
            ),
        ),
    ),
    GuidanceSourceSpec(
        key="coa-general-practice-direction",
        authority_id="authority.coa-general-practice-direction",
        title="General Practice Direction Regarding All Proceedings in the Court of Appeal",
        citation=(
            "Court of Appeal for Ontario, General Practice Direction Regarding "
            "All Proceedings"
        ),
        url=_GENERAL_URL,
        minimum_records=56,
        kind="practice_direction",
        excluded_roots=(
            "(c) Issued and Entered Orders Required in Civil Proceedings",
            "Appendix C: Best Practices for Zoom Appearances",
        ),
    ),
    GuidanceSourceSpec(
        key="coa-electronic-material-naming-conventions",
        authority_id="authority.coa-electronic-material-naming-conventions",
        title="Court of Appeal electronic-material naming conventions",
        citation=(
            "Court of Appeal for Ontario, General Practice Direction, Appendix B"
        ),
        url=f"{_GENERAL_URL}appendix-b/",
        minimum_records=1,
        section_windows=(
            GuidanceSectionWindow(
                root="Appendix B: Naming Conventions for Electronic Materials",
                stop_prefix="Superior Court of Justice",
            ),
        ),
    ),
    GuidanceSourceSpec(
        key="coa-criminal-lower-court-records-direction",
        authority_id="authority.coa-criminal-lower-court-records-direction",
        title=(
            "Practice Direction Regarding Accessing Court Documents and Exhibits "
            "from Lower Courts"
        ),
        citation=(
            "Court of Appeal for Ontario, Practice Direction Regarding Accessing "
            "Court Documents and Exhibits from Lower Courts"
        ),
        url=(
            "https://www.ontariocourts.ca/coa/how-to-proceed-court/"
            "practice-directions-guidelines/practice-direction-regarding-accessing-"
            "court-documents-and-exhibits-from-lower-courts-for-purposes-of-"
            "preparing-appeal-books-in-criminal-appeals/"
        ),
        minimum_records=7,
        kind="practice_direction",
        section_windows=(
            GuidanceSectionWindow(
                root="VI. SEALED COURT DOCUMENTS AND SEALED EXHIBITS",
                stop_prefix="Superior Court of Justice",
            ),
        ),
    ),
)

_FAMILY = GuidanceFamilySpec(
    sources=_SOURCES,
    manifest_path="manifests/coa-criminal-appeal-guidance-sources-v1.json",
    fetch_policy=_POLICY,
)


def main(argv: list[str] | None = None) -> int:
    return run_guidance_update(
        _FAMILY,
        default_source_root=DEFAULT_SOURCE_ROOT,
        source_label="Court of Appeal criminal-practice",
        argv=argv,
    )


if __name__ == "__main__":
    raise SystemExit(main())

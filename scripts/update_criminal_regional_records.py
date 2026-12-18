"""Build reviewed location-specific Ontario criminal practice records."""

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
    ROOT / "data" / "ontario" / "packages" / "criminal-regional-v1"
)
_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)


def _scj(
    key: str,
    region: str,
    url: str,
    minimum_records: int,
    *included_roots: str,
    excluded_roots: tuple[str, ...] = (),
    section_windows: tuple[GuidanceSectionWindow, ...] = (),
) -> GuidanceSourceSpec:
    title = f"Consolidated Practice Direction for the {region} Region"
    return GuidanceSourceSpec(
        key=f"scj-{key}-criminal-direction",
        authority_id=f"authority.scj-{key}-criminal-direction",
        title=title,
        citation=f"Ontario Superior Court of Justice, {title}",
        url=url,
        minimum_records=minimum_records,
        kind="practice_direction",
        included_roots=included_roots,
        excluded_roots=excluded_roots,
        section_windows=section_windows,
    )


def _ocj(
    key: str,
    title: str,
    url: str,
    minimum_records: int,
    *,
    kind: str = "practice_direction",
) -> GuidanceSourceSpec:
    return GuidanceSourceSpec(
        key=f"ocj-{key}",
        authority_id=f"authority.ocj-{key}",
        title=title,
        citation=f"Ontario Court of Justice, {title}",
        url=url,
        minimum_records=minimum_records,
        kind=kind,
    )


_SOURCES = (
    _scj(
        "central-east",
        "Central East",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-central-east-region/",
        5,
        "Criminal",
        "Criminal Events",
        "Part 4: Criminal Proceedings",
    ),
    _scj(
        "central-south",
        "Central South",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-central-south-region/",
        18,
        "A. Criminal Proceedings",
        "Part 4: Criminal Proceedings",
    ),
    _scj(
        "central-west",
        "Central West",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-central-west-region/",
        3,
        "A. Mode of Proceedings",
        "B. Filing Court Documents",
        "PART 5 – CRIMINAL PROCEEDINGS",
        section_windows=(
            GuidanceSectionWindow(
                "A. Mode of Proceedings",
                stop_prefix="Civil |",
            ),
            GuidanceSectionWindow(
                "B. Filing Court Documents",
                start_prefix="Documents which do not comply",
                stop_prefix="Fees required by regulation",
            ),
            GuidanceSectionWindow(
                "B. Filing Court Documents",
                start_prefix="Documents for criminal matters",
                stop_prefix="In the circumstances outlined",
            ),
        ),
    ),
    _scj(
        "east",
        "East",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "practice-direction-for-the-east-region/",
        2,
        "Part 4 : Criminal Proceedings",
    ),
    _scj(
        "northeast",
        "Northeast",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-northeast-region/",
        3,
        "PART 4: CRIMINAL PROCEEDINGS",
    ),
    _scj(
        "northwest",
        "Northwest",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-northwest-region/",
        4,
        "PART 4: CRIMINAL PROCEEDINGS",
    ),
    _scj(
        "southwest",
        "Southwest",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-southwest-region-2/",
        3,
        "A. Presumptive Mode of Hearing",
        "B. Filing Court Documents",
        "Part 7 : Criminal Proceedings",
        excluded_roots=("Family", "Civil"),
    ),
    _scj(
        "toronto",
        "Toronto",
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-toronto-region/",
        10,
        "A. Criminal Matters",
    ),
    _ocj(
        "bail-waiver-bring-forward",
        "Practice Direction: Bail Court Waiver of Appearance and Bring Forward Protocol",
        "https://www.ontariocourts.ca/ocj/criminal-court/"
        "practice-directions-and-policies/practice-direction-bail-court-waiver-"
        "of-appearance-and-bring-forward-protocol/",
        8,
    ),
    _ocj(
        "toronto-self-represented-court",
        "Self-Represented Person's Court – Toronto Pilot Practice Direction",
        "https://www.ontariocourts.ca/ocj/notices/self-rep-toronto-pilot-pd/",
        4,
    ),
    _ocj(
        "north-bay-streamlined-case-management",
        "North Bay Courthouse Streamlined Case Management Pilot Project Protocol",
        "https://www.ontariocourts.ca/ocj/notices/"
        "north-bay-case-management-pilot-protocol/",
        10,
        kind="court_guidance",
    ),
    _ocj(
        "written-consent-release-pilot",
        "Written Consent Release Pilot Project Practice Direction",
        "https://www.ontariocourts.ca/ocj/notices/written-consent-release-pilot/",
        4,
    ),
    _ocj(
        "windsor-streamlined-case-management",
        "Streamlined Case Management Protocol – Windsor Courthouse",
        "https://www.ontariocourts.ca/ocj/notices/"
        "streamlined-case-management-protocol-windsor-courthouse/",
        2,
        kind="court_guidance",
    ),
    _ocj(
        "oshawa-streamlined-case-management",
        "Oshawa Courthouse Streamlined Case Management Pilot Project Protocol",
        "https://www.ontariocourts.ca/ocj/notices/"
        "oshawa-courthouse-streamlined-case-management-pilot-project-protocol/",
        10,
        kind="court_guidance",
    ),
    _ocj(
        "toronto-integrated-domestic-violence-court",
        "Practice Direction regarding the Integrated Domestic Violence Court at 10 Armoury St., Toronto",
        "https://www.ontariocourts.ca/ocj/notices/"
        "practice-direction-integrated-domestic-violence-court-10-armoury-toronto/",
        1,
    ),
)

_FAMILY = GuidanceFamilySpec(
    sources=_SOURCES,
    manifest_path="manifests/criminal-regional-sources-v1.json",
    fetch_policy=_POLICY,
)


def main(argv: list[str] | None = None) -> int:
    return run_guidance_update(
        _FAMILY,
        default_source_root=DEFAULT_SOURCE_ROOT,
        source_label="location-specific criminal-practice",
        argv=argv,
    )


if __name__ == "__main__":
    raise SystemExit(main())

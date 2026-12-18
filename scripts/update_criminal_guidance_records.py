"""Build reviewed province-wide Ontario criminal practice records."""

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
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "criminal-guidance-v1"
_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca", "www.ontariocourts.ca"}),
    fallback_text_encoding="windows-1252",
    max_redirects=3,
    max_attempts=2,
)

_SOURCES = (
    GuidanceSourceSpec(
        key="scj-criminal-practice-direction",
        authority_id="authority.scj-criminal-practice-direction",
        title="Consolidated Provincial Practice Direction for Criminal Proceedings",
        citation=(
            "Ontario Superior Court of Justice, Consolidated Provincial Practice "
            "Direction for Criminal Proceedings"
        ),
        url=(
            "https://www.ontariocourts.ca/scj/areas-of-law/criminal/"
            "criminal-pd/"
        ),
        minimum_records=61,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-criminal-serving-filing",
        authority_id="authority.ocj-criminal-serving-filing",
        title="Serving and Filing Criminal Court Documents",
        citation="Ontario Court of Justice, Serving and Filing Criminal Court Documents",
        url="https://www.ontariocourts.ca/ocj/notices/serving-and-filing/",
        minimum_records=17,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-criminal-mode-appearance",
        authority_id="authority.ocj-criminal-mode-appearance",
        title="Mode of Appearance for Ontario Court of Justice Criminal Proceedings",
        citation=(
            "Ontario Court of Justice, Mode of Appearance for Ontario Court of "
            "Justice Criminal Proceedings"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "mode-of-appearance-guidelines/"
        ),
        minimum_records=13,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-remote-appearance-code",
        authority_id="authority.ocj-remote-appearance-code",
        title="Remote Appearance Code of Conduct",
        citation="Ontario Court of Justice, Remote Appearance Code of Conduct",
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "remote-court-appearances-guide/"
        ),
        minimum_records=3,
    ),
    GuidanceSourceSpec(
        key="ocj-public-access-electronic-devices",
        authority_id="authority.ocj-public-access-electronic-devices",
        title=(
            "Public Access to Court Proceedings and Protocol Regarding the Use "
            "of Electronic Communication Devices"
        ),
        citation=(
            "Ontario Court of Justice, Public Access to Court Proceedings and "
            "Electronic Communication Devices Protocol"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/public-access/"
            "court-proceedings/"
        ),
        minimum_records=2,
        included_roots=(
            "Access to Court Proceedings",
            "Protocol Regarding the Use of Electronic Communication Devices in "
            "Court Proceedings",
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-pronouns-notice",
        authority_id="authority.ocj-pronouns-notice",
        title="Use of Pronouns for Lawyers and Parties",
        citation=(
            "Ontario Court of Justice, Notice to the Profession and Public: "
            "Pronouns for Lawyers and Parties"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "pronouns-for-lawyers-and-parties/"
        ),
        minimum_records=1,
        section_windows=(
            GuidanceSectionWindow(
                root="Overview",
                start_prefix="Pronouns for Lawyers and Parties",
                stop_prefix="Sharon Nicklas",
            ),
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-media-proceeding-access",
        authority_id="authority.ocj-media-proceeding-access",
        title="Media Access to Ontario Court of Justice Proceedings",
        citation=(
            "Ontario Court of Justice, Media Access to In-Person, Video or "
            "Teleconference Court Proceedings"
        ),
        url="https://www.ontariocourts.ca/ocj/media/court-proceedings/",
        minimum_records=1,
        included_roots=(
            "Media access to in-person, video or teleconference court proceedings",
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-media-recording-access",
        authority_id="authority.ocj-media-recording-access",
        title="Media Access to Ontario Court of Justice Recordings",
        citation="Ontario Court of Justice, Media Access to Court Recordings",
        url="https://www.ontariocourts.ca/ocj/media/court-recordings/",
        minimum_records=2,
        included_roots=(
            "Joint Courts’ list of designated media for access to digital court "
            "recordings",
            "How to access court records",
        ),
    ),
    GuidanceSourceSpec(
        key="joint-courts-designated-media",
        authority_id="authority.joint-courts-designated-media",
        title="Joint Courts' List of Designated Media for Digital Court Recordings",
        citation=(
            "Ontario Superior Court of Justice and Ontario Court of Justice, "
            "Joint Courts' List of Designated Media for Access to Digital Court "
            "Recordings"
        ),
        url="https://www.ontariocourts.ca/en/media-list.htm",
        minimum_records=5,
        document_page_count=5,
        linked_urls=(
            "https://www.ontariocourts.ca/en/drd/newspapers.htm",
            "https://www.ontariocourts.ca/en/drd/news-agencies.htm",
            "https://www.ontariocourts.ca/en/drd/radio.htm",
            "https://www.ontariocourts.ca/en/drd/tv.htm",
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-digital-recording-policy",
        authority_id="authority.ocj-digital-recording-policy",
        title="Policy Regarding Access to Digital Audio Recordings",
        citation=(
            "Ontario Court of Justice, Policy Regarding Access to Digital Audio "
            "Recordings"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/public-access/"
            "public-access-to-court-recordings/"
        ),
        minimum_records=5,
        included_roots=("Policy regarding access to digital audio recordings",),
    ),
    GuidanceSourceSpec(
        key="ontario-criminal-court-file-access",
        authority_id="authority.ontario-criminal-court-file-access",
        title="Public Access to Criminal Court Files and Documents",
        citation=(
            "Ontario Ministry of the Attorney General, Public Access to Criminal "
            "Court Files and Documents"
        ),
        url=(
            "https://www.ontario.ca/document/access-court-files-documents-and-"
            "exhibits/section-2-public-access-criminal-court-files-and-documents"
        ),
        minimum_records=28,
        excluded_roots=(
            "2.5 Provincial Offences Act court documents",
            "2.6 Prevention of and Remedies for Human Trafficking Act, 2017 court "
            "documents",
            "Footnotes",
        ),
    ),
    GuidanceSourceSpec(
        key="ontario-criminal-exhibit-access",
        authority_id="authority.ontario-criminal-exhibit-access",
        title="Public Access to Exhibits in Criminal Cases",
        citation=(
            "Ontario Ministry of the Attorney General, Public Access to Exhibits "
            "in Criminal Cases"
        ),
        url=(
            "https://www.ontario.ca/document/access-court-files-documents-and-"
            "exhibits/section-6-public-access-exhibits"
        ),
        minimum_records=3,
        included_roots=("6.1 Exhibits in criminal cases",),
    ),
    GuidanceSourceSpec(
        key="ontario-criminal-record-access-fees",
        authority_id="authority.ontario-criminal-record-access-fees",
        title="Fees to Access Criminal Court Documents",
        citation=(
            "Ontario Ministry of the Attorney General, Fees to Access Criminal "
            "Court Documents"
        ),
        url=(
            "https://www.ontario.ca/document/access-court-files-documents-and-"
            "exhibits/section-7-fees-public-access-court-documents"
        ),
        minimum_records=1,
        included_roots=("7.1 Fees to access criminal court documents",),
    ),
    GuidanceSourceSpec(
        key="scj-electronic-devices",
        authority_id="authority.scj-electronic-devices",
        title="Rules About Electronic Devices in Superior Court",
        citation="Ontario Superior Court of Justice, Rules About Electronic Devices",
        url=(
            "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
            "rules-about-use-of-electronic-devices-in-court/"
        ),
        minimum_records=5,
    ),
    GuidanceSourceSpec(
        key="scj-digital-recordings-transcripts",
        authority_id="authority.scj-digital-recordings-transcripts",
        title="Accessing a Superior Court Digital Recording and Ordering Transcripts",
        citation=(
            "Ontario Superior Court of Justice, Accessing a Digital Recording and "
            "Ordering Transcripts"
        ),
        url=(
            "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
            "access-to-digital-recordings-court-records/"
            "accessing-a-digital-recording-ordering-transcripts/"
        ),
        minimum_records=2,
    ),
    GuidanceSourceSpec(
        key="scj-virtual-courtroom-etiquette",
        authority_id="authority.scj-virtual-courtroom-etiquette",
        title="Attending Virtual Court in the Superior Court of Justice",
        citation="Ontario Superior Court of Justice, Attending Virtual Court",
        url=(
            "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
            "virtual-courtroom-etiquette/virtual-courtroom-etiquette/"
        ),
        minimum_records=1,
    ),
    GuidanceSourceSpec(
        key="ocj-bail-hearing-direction",
        authority_id="authority.ocj-bail-hearing-direction",
        title="Practice Direction Regarding Bail Hearings",
        citation="Ontario Court of Justice, Practice Direction Regarding Bail Hearings",
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "practice-direction-regarding-bail-hearings/"
        ),
        minimum_records=10,
        kind="practice_direction",
        section_windows=(
            GuidanceSectionWindow(
                root="6. Complex Bail Matters",
                stop_prefix="Sharon Nicklas",
            ),
            GuidanceSectionWindow(
                root="6. Complex Bail Matters",
                start_prefix="1 This includes synopses or summaries",
            ),
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-expanded-surety-protocol",
        authority_id="authority.ocj-expanded-surety-protocol",
        title="Expanded Surety Declaration Provincial Protocol",
        citation=(
            "Ontario Court of Justice, Expanded Surety Declaration Provincial Protocol"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "expanded-surety-declaration-pilot-project-protocol/"
        ),
        minimum_records=5,
    ),
    GuidanceSourceSpec(
        key="ocj-consent-variation-procedures",
        authority_id="authority.ocj-consent-variation-procedures",
        title=(
            "Consent Variation Procedures for Release Orders and Police "
            "Undertakings in the Ontario Court of Justice"
        ),
        citation=(
            "Ontario Court of Justice, Consent Variation Procedures for Release "
            "Orders and Police Undertakings"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/consent-variation-"
            "procedures-for-release-orders-and-police-undertakings/"
        ),
        minimum_records=3,
    ),
    GuidanceSourceSpec(
        key="ocj-criminal-case-management",
        authority_id="authority.ocj-criminal-case-management",
        title="Criminal Case Management Appearances",
        citation="Ontario Court of Justice, Criminal Case Management Appearances",
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "criminal-case-management-appearances/"
        ),
        minimum_records=5,
        kind="practice_direction",
        excluded_roots=(
            "5. Enhanced Designations of Counsel",
            "6. Additional Resources",
        ),
    ),
    GuidanceSourceSpec(
        key="ocj-jordan-trial-scheduling",
        authority_id="authority.ocj-jordan-trial-scheduling",
        title="Ontario Court of Justice Practice Direction: Jordan-Compliant Trial Scheduling",
        citation=(
            "Ontario Court of Justice, Practice Direction: Jordan-Compliant Trial "
            "Scheduling"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "jordan-compliant-trial-scheduling/"
        ),
        minimum_records=7,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-twelve-week-adjournment",
        authority_id="authority.ocj-twelve-week-adjournment",
        title=(
            "Ontario Court of Justice Practice Direction: 12-Week Adjournment from "
            "First Appearance in Criminal Case Management Court for Counsel Matters"
        ),
        citation=(
            "Ontario Court of Justice, Practice Direction: 12-Week Adjournment from "
            "First Appearance in Criminal Case Management Court for Counsel Matters"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "12-week-adjournment-first-appearance/"
        ),
        minimum_records=4,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-custody-appearance-waiver",
        authority_id="authority.ocj-custody-appearance-waiver",
        title=(
            "Waiver of Personal Attendance and Request for Adjournment / Remand by "
            "Accused Persons in Custody"
        ),
        citation=(
            "Ontario Court of Justice, Waiver of Personal Attendance and Request for "
            "Adjournment / Remand by Accused Persons in Custody"
        ),
        url="https://www.ontariocourts.ca/ocj/notices/waiver/",
        minimum_records=6,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-intensive-case-management",
        authority_id="authority.ocj-intensive-case-management",
        title="Practice Direction: Judge-led Intensive Case Management Courts",
        citation=(
            "Ontario Court of Justice, Practice Direction: Judge-led Intensive Case "
            "Management Courts"
        ),
        url="https://www.ontariocourts.ca/ocj/notices/jicmc/",
        minimum_records=4,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-judicial-pretrial-best-practices",
        authority_id="authority.ocj-judicial-pretrial-best-practices",
        title="Judicial Criminal Pre-trial Best Practices",
        citation="Ontario Court of Justice, Judicial Criminal Pre-trial Best Practices",
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "judicial-criminal-pre-trial-best-practices/"
        ),
        minimum_records=10,
        excluded_roots=("10. On-going review of judicial pre-trials",),
    ),
    GuidanceSourceSpec(
        key="ocj-trial-scheduling-procedure",
        authority_id="authority.ocj-trial-scheduling-procedure",
        title="Practice Direction: Procedure for Scheduling of Criminal Trials and Preliminary Inquiries",
        citation=(
            "Ontario Court of Justice, Practice Direction: Procedure for Scheduling "
            "of Criminal Trials and Preliminary Inquiries"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "procedure-scheduling-criminal-trials/"
        ),
        minimum_records=8,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-trial-dates-direction",
        authority_id="authority.ocj-trial-dates-direction",
        title="Practice Direction: Trial Dates",
        citation="Ontario Court of Justice, Practice Direction: Trial Dates",
        url="https://www.ontariocourts.ca/ocj/notices/trial-dates",
        minimum_records=1,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="ocj-section-11b-direction",
        authority_id="authority.ocj-section-11b-direction",
        title="Ontario Court of Justice Practice Direction: Section 11(b) Charter Applications",
        citation=(
            "Ontario Court of Justice, Practice Direction: Section 11(b) Charter "
            "Applications"
        ),
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "time-limits-oral-arguments/"
        ),
        minimum_records=1,
        kind="practice_direction",
    ),
)

_FAMILY = GuidanceFamilySpec(
    sources=_SOURCES,
    manifest_path="manifests/criminal-guidance-sources-v1.json",
    fetch_policy=_POLICY,
)


def main(argv: list[str] | None = None) -> int:
    return run_guidance_update(
        _FAMILY,
        default_source_root=DEFAULT_SOURCE_ROOT,
        source_label="criminal-practice",
        argv=argv,
    )


if __name__ == "__main__":
    raise SystemExit(main())

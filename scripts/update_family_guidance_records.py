"""Build reviewed official family-procedure guidance records."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._guidance_update import run_guidance_update
from ontario_civil_procedure._official_guidance import (
    GuidanceFamilySpec,
    GuidanceSourceSpec,
)
from ontario_civil_procedure._source_fetch import (
    SourceFetchPolicy,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-family-procedure-v1"
_MANIFEST_PATH = "manifests/family-guidance-sources-v1.json"
_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca", "www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)

_SOURCES = (
    GuidanceSourceSpec(
        key="ontario-family-court-guide",
        authority_id="authority.ontario-family-court-guide",
        title="Guide to procedures in family court",
        citation="Ontario Ministry of the Attorney General, Guide to procedures in family court",
        url="https://www.ontario.ca/document/guide-procedures-family-court",
        document_page_count=29,
        minimum_records=170,
    ),
    GuidanceSourceSpec(
        key="ocj-family-case-guide",
        authority_id="authority.ocj-family-case-guide",
        title="Starting and Responding to a Family Law Case",
        citation="Ontario Court of Justice, Starting and Responding to a Family Law Case",
        url=(
            "https://www.ontariocourts.ca/ocj/family-court/"
            "family-case-step-by-step/"
        ),
        minimum_records=9,
    ),
    GuidanceSourceSpec(
        key="ocj-family-case-center-guide",
        authority_id="authority.ocj-family-case-center-guide",
        title="Case Center",
        citation="Ontario Court of Justice, Case Center",
        url="https://www.ontariocourts.ca/ocj/family-court/casecenter/",
        minimum_records=35,
    ),
    GuidanceSourceSpec(
        key="ocj-child-protection-guide",
        authority_id="authority.ocj-child-protection-guide",
        title="Child protection",
        citation="Ontario Court of Justice, Child protection",
        url="https://www.ontariocourts.ca/ocj/family-court/child-protection/",
        minimum_records=7,
        excluded_roots=("Police investigation and arrest",),
    ),
    GuidanceSourceSpec(
        key="ocj-child-protection-court-guide",
        authority_id="authority.ocj-child-protection-court-guide",
        title="Going to court in a child protection case",
        citation="Ontario Court of Justice, Going to court in a child protection case",
        url=(
            "https://www.ontariocourts.ca/ocj/family-court/child-protection/"
            "going-to-court/"
        ),
        minimum_records=6,
    ),
    GuidanceSourceSpec(
        key="ocj-family-trial-guide",
        authority_id="authority.ocj-family-trial-guide",
        title="Family Law Trial",
        citation="Ontario Court of Justice, Family Law Trial",
        url="https://www.ontariocourts.ca/ocj/family-court/family-law-trial/",
        minimum_records=5,
    ),
    GuidanceSourceSpec(
        key="ocj-family-scheduling-guidance",
        authority_id="authority.ocj-family-scheduling-guidance",
        title="Scheduling of Family Matters",
        citation="Ontario Court of Justice, Scheduling of Family Matters",
        url=(
            "https://www.ontariocourts.ca/ocj/notices/"
            "scheduling-of-family-matters/"
        ),
        minimum_records=9,
    ),
    GuidanceSourceSpec(
        key="scj-family-practice-direction",
        authority_id="authority.scj-family-practice-direction",
        title="Consolidated Provincial Practice Direction for Family Proceedings",
        citation="Ontario Superior Court of Justice, Consolidated Provincial Practice Direction for Family Proceedings",
        url="https://www.ontariocourts.ca/scj/areas-of-law/family/family-pd/",
        minimum_records=80,
        kind="practice_direction",
    ),
    GuidanceSourceSpec(
        key="coa-family-appeal-guide",
        authority_id="authority.coa-family-appeal-guide",
        title="How to Proceed with a Family Appeal",
        citation="Court of Appeal for Ontario, How to Proceed with a Family Appeal",
        url=(
            "https://www.ontariocourts.ca/coa/how-to-proceed-court/"
            "civil-family/family-law-appeals/"
        ),
        minimum_records=5,
    ),
    GuidanceSourceSpec(
        key="ontario-divisional-court-appeal-guide",
        authority_id="authority.ontario-divisional-court-appeal-guide",
        title="Guide to procedures in Divisional Court appeals",
        citation="Ontario Ministry of the Attorney General, Guide to procedures in Divisional Court appeals",
        url=(
            "https://www.ontario.ca/document/"
            "guide-procedures-divisional-court-appeals"
        ),
        document_page_count=15,
        minimum_records=115,
    ),
    GuidanceSourceSpec(
        key="ontario-childrens-lawyer-family-guidance",
        authority_id="authority.ontario-childrens-lawyer-family-guidance",
        title="Office of the Children's Lawyer in family law",
        citation="Ontario Ministry of the Attorney General, Office of the Children's Lawyer in family law",
        url="https://www.ontario.ca/page/office-childrens-lawyer-family-law",
        minimum_records=15,
    ),
    GuidanceSourceSpec(
        key="ontario-support-enforcement-guidance",
        authority_id="authority.ontario-support-enforcement-guidance",
        title="Enforcing child and spousal support payments",
        citation="Ontario Ministry of Children, Community and Social Services, Enforcing child and spousal support payments",
        url=(
            "https://www.ontario.ca/page/"
            "enforcing-child-and-spousal-support-payments"
        ),
        minimum_records=30,
    ),
    GuidanceSourceSpec(
        key="ontario-family-arbitration-guidance",
        authority_id="authority.ontario-family-arbitration-guidance",
        title="Family arbitration",
        citation="Ontario Ministry of the Attorney General, Family arbitration",
        url="https://www.ontario.ca/page/family-arbitration",
        minimum_records=19,
    ),
    GuidanceSourceSpec(
        key="ontario-interjurisdictional-support-guidance",
        authority_id="authority.ontario-interjurisdictional-support-guidance",
        title="Child and spousal support when one person lives outside of Ontario",
        citation="Ontario Ministry of the Attorney General, Child and spousal support when one person lives outside of Ontario",
        url=(
            "https://www.ontario.ca/page/"
            "child-and-spousal-support-when-one-person-lives-outside-ontario"
        ),
        minimum_records=35,
    ),
    GuidanceSourceSpec(
        key="ontario-international-child-abduction-guidance",
        authority_id="authority.ontario-international-child-abduction-guidance",
        title="Child abduction by a family member",
        citation="Ontario Ministry of the Attorney General, Child abduction by a family member",
        url="https://www.ontario.ca/page/child-abduction-family-member",
        minimum_records=11,
    ),
    GuidanceSourceSpec(
        key="ontario-secure-treatment-guidance",
        authority_id="authority.ontario-secure-treatment-guidance",
        title="Secure treatment for children and youth",
        citation="Ontario Ministry of Health, Secure treatment for children and youth",
        url="https://www.ontario.ca/page/mental-health-services-children-and-youth",
        minimum_records=3,
        included_roots=("Secure treatment",),
    ),
    GuidanceSourceSpec(
        key="ontario-family-court-file-access-guidance",
        authority_id="authority.ontario-family-court-file-access-guidance",
        title="Public access to family court files",
        citation="Ontario Ministry of the Attorney General, Public access to family court files",
        url=(
            "https://www.ontario.ca/document/access-court-files-documents-and-"
            "exhibits/section-4-public-access-family-court-files"
        ),
        minimum_records=12,
    ),
    GuidanceSourceSpec(
        key="ontario-family-justice-services-guidance",
        authority_id="authority.ontario-family-justice-services-guidance",
        title="Family justice services",
        citation="Ontario Ministry of the Attorney General, Family justice services",
        url="https://www.ontario.ca/page/family-justice-services",
        minimum_records=9,
    ),
    GuidanceSourceSpec(
        key="ontario-family-online-filing-guidance",
        authority_id="authority.ontario-family-online-filing-guidance",
        title="File family court documents online",
        citation="Ontario Ministry of the Attorney General, File family court documents online",
        url="https://www.ontario.ca/page/file-family-court-documents-online",
        minimum_records=28,
    ),
)

_FAMILY = GuidanceFamilySpec(
    sources=_SOURCES,
    manifest_path=_MANIFEST_PATH,
    fetch_policy=_POLICY,
)


def main(argv: list[str] | None = None) -> int:
    return run_guidance_update(
        _FAMILY,
        default_source_root=DEFAULT_SOURCE_ROOT,
        source_label="family",
        argv=argv,
    )


if __name__ == "__main__":
    raise SystemExit(main())

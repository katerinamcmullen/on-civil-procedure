"""Build the current Federal Courts prescribed-form records."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yaml
from pydantic import HttpUrl

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._federal_court_forms import (
    FederalCourtFormRow,
    ScheduledFederalCourtForm,
    parse_federal_court_form_catalog,
    parse_federal_courts_scheduled_forms,
)
from ontario_civil_procedure._official_html import official_page_digest, slug
from ontario_civil_procedure._source_fetch import (
    BinarySourceSnapshot,
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_bytes,
    fetch_https_source,
)
from ontario_civil_procedure.model import (
    Authority,
    AuthorityAnchor,
    Form,
    Provision,
    VerificationStatus,
)
from ontario_civil_procedure.source_update import (
    GeneratedUpdate,
    run_generated_update,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "canada" / "packages" / "federal-courts-core-v1"
)
FORMS_PATH = "forms/generated-federal-courts-forms.yaml"
MANIFEST_PATH = "manifests/federal-courts-form-sources-v1.json"

FORMS_URL = "https://www.fct-cf.ca/en/online-access/forms"
RULES_XML_URL = "https://laws-lois.justice.gc.ca/eng/XML/SOR-98-106.xml"
RULES_PDF_URL = "https://laws-lois.justice.gc.ca/PDF/SOR-98-106.pdf"
RULES_URL = "https://laws-lois.justice.gc.ca/eng/regulations/SOR-98-106/"
ISSUE_ID = "issue.canada-federal-courts-procedure"

RULES_AUTHORITY_ID = "authority.federal-courts-rules"
RULES_PROVISION_PREFIX = "provision.federal-courts-rules"
ACT_AUTHORITY_ID = "authority.federal-courts-act"
ACT_PROVISION_PREFIX = "provision.federal-courts-act"
STATUTORY_FORM_NUMBER = "Statement of Claim (Section 48)"

EXPECTED_CATALOG_ROWS = 92
EXPECTED_SCHEDULE_ENTRIES = 88
EXPECTED_CURRENT_RULES_FORMS = 85
EXPECTED_STANDALONE_RULES_FORMS = 83
EXPECTED_REPEALED = frozenset({"71", "140", "381"})
EXPECTED_SCHEDULE_ONLY = frozenset({"52.2", "382.2"})
EXPECTED_IMMIGRATION = frozenset({"IR-1", "IR-2", "IR-3", "IR-4", "IR-5"})
EXPECTED_PAUSED_ROWS = 3

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"text/html"}),
    max_response_bytes=8 * 1024 * 1024,
    max_redirects=3,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_XML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"laws-lois.justice.gc.ca"}),
    accepted_content_types=frozenset({"application/xml", "text/xml"}),
    max_response_bytes=8 * 1024 * 1024,
    max_redirects=3,
    max_attempts=2,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset(
        {"laws-lois.justice.gc.ca", "www.fct-cf.ca"}
    ),
    accepted_content_types=frozenset(
        {"application/octet-stream", "application/pdf", "application/rtf", "text/rtf"}
    ),
    max_response_bytes=8 * 1024 * 1024,
    max_redirects=3,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)


def _load_authority(source_root: Path, filename: str) -> Authority:
    path = source_root / "authorities" / filename
    return Authority.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _source_material() -> tuple[SourceSnapshot, BinarySourceSnapshot]:
    page_budget = SourceFetchBudget(
        max_requests=_PAGE_POLICY.max_attempts * (_PAGE_POLICY.max_redirects + 1),
        max_bytes=16 * 1024 * 1024,
        timeout_seconds=120,
    )
    xml_budget = SourceFetchBudget(
        max_requests=_XML_POLICY.max_attempts * (_XML_POLICY.max_redirects + 1),
        max_bytes=16 * 1024 * 1024,
        timeout_seconds=120,
    )
    return (
        fetch_https_source(FORMS_URL, policy=_PAGE_POLICY, budget=page_budget),
        fetch_https_bytes(RULES_XML_URL, policy=_XML_POLICY, budget=xml_budget),
    )


def _reconcile(
    rows: tuple[FederalCourtFormRow, ...],
    scheduled: tuple[ScheduledFederalCourtForm, ...],
) -> tuple[
    tuple[ScheduledFederalCourtForm, ...],
    dict[str, FederalCourtFormRow],
    FederalCourtFormRow,
]:
    if len(rows) != EXPECTED_CATALOG_ROWS:
        raise ValueError(f"Federal Court catalogue row count changed: {len(rows)}")
    if len(scheduled) != EXPECTED_SCHEDULE_ENTRIES:
        raise ValueError(
            f"Federal Courts Rules schedule form count changed: {len(scheduled)}"
        )
    repealed = frozenset(item.number for item in scheduled if item.repealed)
    if repealed != EXPECTED_REPEALED:
        raise ValueError(f"Federal Courts repealed form set changed: {sorted(repealed)}")
    current = tuple(item for item in scheduled if not item.repealed)
    if len(current) != EXPECTED_CURRENT_RULES_FORMS:
        raise ValueError(f"current Federal Courts form count changed: {len(current)}")

    paused = tuple(row for row in rows if row.paused)
    immigration = tuple(
        row
        for row in rows
        if row.category == "Federal Courts Immigration and Refugee Protection Rules"
    )
    statutory = tuple(row for row in rows if row.number == STATUTORY_FORM_NUMBER)
    rules = tuple(
        row
        for row in rows
        if row.category.startswith("PART ") and row.number != STATUTORY_FORM_NUMBER
    )
    for row in rows:
        memberships = (
            row in paused,
            row in immigration,
            row in statutory,
            row in rules,
        )
        if sum(memberships) != 1:
            raise ValueError(
                f"Federal Court catalogue form family is ambiguous: {row.title}"
            )
    if len(paused) != EXPECTED_PAUSED_ROWS:
        raise ValueError(f"paused Federal Court form count changed: {len(paused)}")
    immigration_numbers = frozenset(row.number for row in immigration)
    if immigration_numbers != EXPECTED_IMMIGRATION:
        raise ValueError(
            "Federal Court immigration form set changed: "
            f"{sorted(immigration_numbers)}"
        )
    if len(statutory) != 1:
        raise ValueError("Federal Courts Act section 48 form is not unique")
    if len(rules) != EXPECTED_STANDALONE_RULES_FORMS:
        raise ValueError(f"standalone Federal Courts form count changed: {len(rules)}")

    catalogue_by_number = {row.number: row for row in rules}
    if len(catalogue_by_number) != len(rules):
        raise ValueError("Federal Court catalogue repeats a Rules form number")
    current_numbers = frozenset(item.number for item in current)
    catalogue_numbers = frozenset(catalogue_by_number)
    if catalogue_numbers - current_numbers:
        raise ValueError(
            "Federal Court catalogue lists non-current Rules forms: "
            f"{sorted(catalogue_numbers - current_numbers)}"
        )
    if current_numbers - catalogue_numbers != EXPECTED_SCHEDULE_ONLY:
        raise ValueError(
            "Federal Courts schedule-only form set changed: "
            f"{sorted(current_numbers - catalogue_numbers)}"
        )
    return current, catalogue_by_number, statutory[0]


def _schedule_provisions(authority: Authority) -> dict[str, Provision]:
    prefix = "Schedule, Form "
    provisions = {
        item.pinpoint.removeprefix(prefix): item
        for item in authority.provisions
        if item.pinpoint.startswith(prefix)
    }
    if len(provisions) != EXPECTED_SCHEDULE_ENTRIES:
        raise ValueError(
            "generated Federal Courts Rules schedule provisions do not match XML"
        )
    return provisions


def _fetch_documents(urls: tuple[str, ...]) -> tuple[BinarySourceSnapshot, ...]:
    budget = SourceFetchBudget(
        max_requests=(
            len(urls)
            * _DOCUMENT_POLICY.max_attempts
            * (_DOCUMENT_POLICY.max_redirects + 1)
        ),
        max_bytes=256 * 1024 * 1024,
        timeout_seconds=600,
    )

    def fetch(url: str) -> BinarySourceSnapshot:
        try:
            return fetch_https_bytes(url, policy=_DOCUMENT_POLICY, budget=budget)
        except RuntimeError as error:
            raise RuntimeError(
                f"could not verify Federal Court form download {url}"
            ) from error

    with ThreadPoolExecutor(max_workers=4) as executor:
        return tuple(executor.map(fetch, urls))


def _rule_forms(
    current: tuple[ScheduledFederalCourtForm, ...],
    catalogue_by_number: dict[str, FederalCourtFormRow],
    schedule_provisions: dict[str, Provision],
    authority: Authority,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Form, ...]:
    if authority.currency_date is None:
        raise ValueError("Federal Courts Rules have no currency date")
    available_ids = {item.provision_id for item in authority.provisions}
    forms: list[Form] = []
    for scheduled in current:
        if scheduled.title is None:
            raise ValueError(f"current Federal Courts Form {scheduled.number} has no title")
        row = catalogue_by_number.get(scheduled.number)
        if row is None:
            download_url = RULES_PDF_URL
            available_formats = ("PDF",)
            official_source = RULES_URL
        else:
            if len(row.downloads) != 1:
                raise ValueError(
                    f"Federal Courts Form {scheduled.number} has multiple downloads"
                )
            download_url = row.downloads[0].url
            available_formats = (row.downloads[0].format,)
            official_source = FORMS_URL
        rule_ids = tuple(
            f"{RULES_PROVISION_PREFIX}.rule-{number.replace('.', '-')}"
            for number in scheduled.rule_numbers
        )
        missing_rule_refs = tuple(
            provision_id for provision_id in rule_ids if provision_id not in available_ids
        )
        if missing_rule_refs:
            raise ValueError(
                f"Federal Courts Form {scheduled.number} has missing rule refs: "
                + ", ".join(missing_rule_refs)
            )
        rule_refs = tuple(
            AuthorityAnchor(
                authority_id=RULES_AUTHORITY_ID,
                provision_id=provision_id,
            )
            for provision_id in rule_ids
        )
        content = schedule_provisions[scheduled.number]
        forms.append(
            Form(
                form_id=f"form.federal-courts-form-{slug(scheduled.number)}",
                form_number=scheduled.number,
                title=scheduled.title,
                official_download_url=HttpUrl(download_url),
                rule_refs=rule_refs,
                content_refs=(
                    AuthorityAnchor(
                        authority_id=RULES_AUTHORITY_ID,
                        provision_id=content.provision_id,
                    ),
                ),
                issue_ids=(ISSUE_ID,),
                language_availability=("English",),
                available_formats=available_formats,
                as_of_date=authority.currency_date,
                verified_on=reviewed_on,
                verification_status=verification_status,
                official_source=HttpUrl(official_source),
            )
        )
    return tuple(forms)


def _statutory_form(
    row: FederalCourtFormRow,
    authority: Authority,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Form:
    if authority.currency_date is None:
        raise ValueError("Federal Courts Act has no currency date")
    if len(row.downloads) != 1:
        raise ValueError("Federal Courts Act section 48 form has multiple downloads")
    available_ids = {item.provision_id for item in authority.provisions}
    expected_ids = {
        f"{ACT_PROVISION_PREFIX}.section-48",
        f"{ACT_PROVISION_PREFIX}.schedule",
    }
    if not expected_ids <= available_ids:
        raise ValueError("Federal Courts Act section 48 form anchors are missing")
    return Form(
        form_id="form.federal-courts-act-section-48",
        form_number="Section 48",
        title="Statement of Claim (Federal Courts Act section 48)",
        official_download_url=HttpUrl(row.downloads[0].url),
        rule_refs=(
            AuthorityAnchor(
                authority_id=ACT_AUTHORITY_ID,
                provision_id=f"{ACT_PROVISION_PREFIX}.section-48",
            ),
        ),
        content_refs=(
            AuthorityAnchor(
                authority_id=ACT_AUTHORITY_ID,
                provision_id=f"{ACT_PROVISION_PREFIX}.schedule",
            ),
        ),
        issue_ids=(ISSUE_ID,),
        language_availability=("English",),
        available_formats=(row.downloads[0].format,),
        as_of_date=authority.currency_date,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(FORMS_URL),
    )


def _generated(
    source_root: Path,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    rules_authority = _load_authority(source_root, "federal-courts-rules.yaml")
    act_authority = _load_authority(source_root, "federal-courts-act.yaml")
    page, xml = _source_material()
    rows = parse_federal_court_form_catalog(page.text, source_url=FORMS_URL)
    scheduled = parse_federal_courts_scheduled_forms(xml.body)
    current, catalogue_by_number, statutory_row = _reconcile(rows, scheduled)
    schedule_provisions = _schedule_provisions(rules_authority)
    if frozenset(schedule_provisions) != frozenset(item.number for item in scheduled):
        raise ValueError("generated Rules schedule form identities differ from XML")

    forms = (
        *_rule_forms(
            current,
            catalogue_by_number,
            schedule_provisions,
            rules_authority,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        _statutory_form(
            statutory_row,
            act_authority,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
    )
    document_urls = tuple(
        sorted(
            {
                str(form.official_download_url)
                for form in forms
            }
        )
    )
    documents = _fetch_documents(document_urls)
    files = {
        FORMS_PATH: _yaml(
            tuple(
                form.model_dump(
                    mode="json",
                    exclude_defaults=True,
                    exclude_none=True,
                )
                for form in forms
            )
        ),
    }
    files[MANIFEST_PATH] = _manifest(
        page,
        xml,
        documents,
        forms,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return files


def _manifest(
    page: SourceSnapshot,
    xml: BinarySourceSnapshot,
    documents: tuple[BinarySourceSnapshot, ...],
    forms: tuple[Form, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    return canonical_bytes(
        {
            "schema_version": "1",
            "reviewed_on": reviewed_on.isoformat(),
            "verification_status": verification_status.value,
            "catalog": {
                "requested_url": page.requested_url,
                "redirect_urls": list(page.redirect_urls),
                "final_url": page.final_url,
                "content_type": page.content_type,
                "official_page_sha256": official_page_digest(page.text),
            },
            "rules_xml": _binary_provenance(xml),
            "documents": [_binary_provenance(item) for item in documents],
            "reconciliation": {
                "repealed_form_numbers": sorted(EXPECTED_REPEALED),
                "schedule_only_form_numbers": sorted(EXPECTED_SCHEDULE_ONLY),
                "deferred_immigration_form_numbers": sorted(EXPECTED_IMMIGRATION),
                "excluded_paused_rows": EXPECTED_PAUSED_ROWS,
            },
            "record_counts": {
                "catalog_rows": EXPECTED_CATALOG_ROWS,
                "schedule_entries": EXPECTED_SCHEDULE_ENTRIES,
                "current_rules_forms": EXPECTED_CURRENT_RULES_FORMS,
                "standalone_rules_downloads": EXPECTED_STANDALONE_RULES_FORMS,
                "statutory_forms": 1,
                "forms": len(forms),
            },
        }
    ) + b"\n"


def _binary_provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
        "content_type": snapshot.content_type,
    }


def _yaml(value: object) -> bytes:
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode()


def main(argv: list[str] | None = None) -> int:
    return run_generated_update(
        argv,
        default_source_root=DEFAULT_SOURCE_ROOT,
        build=_build_update,
        review_date_option="--reviewed-on",
    )


def _build_update(
    source_root: Path,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> GeneratedUpdate:
    files = _generated(
        source_root,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    counts = yaml.safe_load(files[MANIFEST_PATH])["record_counts"]
    return GeneratedUpdate(
        files=tuple(files.items()),
        ownership_manifest=MANIFEST_PATH,
        legacy_owned_paths=tuple(files),
        summary=(
            f"{counts['current_rules_forms']} current Rules forms; "
            f"{counts['statutory_forms']} statutory form"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())

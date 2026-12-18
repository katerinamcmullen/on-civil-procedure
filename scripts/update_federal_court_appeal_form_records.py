"""Build the Federal Court of Appeal administrative-form records."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import yaml
from pydantic import HttpUrl

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._court_forms import (
    chunk_court_form_items,
    extract_court_form,
)
from ontario_civil_procedure._federal_court_forms import (
    FederalCourtAdministrativeForm,
    parse_fca_administrative_form_catalog,
)
from ontario_civil_procedure._official_html import official_page_digest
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
    AuthorityKind,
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
    ROOT / "data" / "canada" / "packages" / "federal-court-appeal-practice-v1"
)
FORMS_URL = "https://www.fca-caf.ca/en/pages/how-to-proceed-in-the-court/forms"
FORMS_PATH = "forms/generated-fca-administrative-forms.yaml"
AUTHORITY_PATH = "authorities/fca-administrative-form-content.yaml"
MANIFEST_PATH = "manifests/fca-administrative-form-source-v1.json"
FORM_TITLE = (
    "Request Form for Access to Digital Audio Recordings of Federal Court of "
    "Appeal Hearings"
)
FORM_ID = "form.fca-audio-recording-request"
AUTHORITY_ID = "authority.fca-administrative-form-content"
PROVISION_PREFIX = "provision.fca-administrative-form-content"
CONTENT_ROOT_ID = f"{PROVISION_PREFIX}.audio-recording-request"
GOVERNING_PROVISION_ID = (
    "provision.fca-consolidated-practice-direction."
    "consolidated-practice-direction-j-access-to-court-documents-and-recordings-"
    "of-proceedings-label-33-e"
)
ISSUE_ID = "issue.canada-federal-courts-procedure"

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fca-caf.ca"}),
    accepted_content_types=frozenset({"text/html"}),
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fca-caf.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=8 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)


def _source_material() -> tuple[
    SourceSnapshot,
    FederalCourtAdministrativeForm,
    BinarySourceSnapshot,
]:
    budget = SourceFetchBudget(
        max_requests=16,
        max_bytes=24 * 1024 * 1024,
        timeout_seconds=180,
    )
    page = fetch_https_source(FORMS_URL, policy=_PAGE_POLICY, budget=budget)
    forms = parse_fca_administrative_form_catalog(
        page.text,
        source_url=FORMS_URL,
    )
    if len(forms) != 1 or forms[0].title != FORM_TITLE:
        raise ValueError("Federal Court of Appeal administrative form set changed")
    document = fetch_https_bytes(
        forms[0].download.url,
        policy=_PDF_POLICY,
        budget=budget,
    )
    return page, forms[0], document


def _records(
    source: FederalCourtAdministrativeForm,
    document: BinarySourceSnapshot,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Authority, Form, str, int]:
    extraction = extract_court_form(source.download, document.body)
    if len(extraction.items) != 42:
        raise ValueError("Federal Court of Appeal audio form text changed")
    extracted_text = "\n".join(extraction.items)
    for required in (
        "COURT FILE NUMBER",
        "FEES PAYABLE FOR DIGITAL RECORDING",
        "pay $15 per recording",
        "The requester undertakes not to reproduce, broadcast or distribute",
    ):
        if required.casefold() not in extracted_text.casefold():
            raise ValueError(f"Federal Court of Appeal audio form lost {required!r}")
    parts = chunk_court_form_items(extraction.items)
    common = {
        "authority_id": AUTHORITY_ID,
        "official_locator": source.download.url,
        "as_of_date": reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": source.download.url,
    }
    summary = (
        f"{FORM_TITLE}. Official PDF: {source.download.url}. Source document "
        f"SHA-256: {extraction.source_sha256}; extracted text SHA-256: "
        f"{extraction.text_sha256}."
    )
    provisions = [
        Provision.model_validate(
            {
                **common,
                "provision_id": CONTENT_ROOT_ID,
                "pinpoint": "Audio recording request form",
                "heading": FORM_TITLE,
                "text": summary,
                "text_sha256": hashlib.sha256(summary.encode()).hexdigest(),
            }
        )
    ]
    for index, part in enumerate(parts, start=1):
        provisions.append(
            Provision.model_validate(
                {
                    **common,
                    "provision_id": f"{CONTENT_ROOT_ID}.part-{index:03d}",
                    "parent_provision_id": CONTENT_ROOT_ID,
                    "pinpoint": f"Audio recording request form — part {index}",
                    "text": part,
                    "text_sha256": hashlib.sha256(part.encode()).hexdigest(),
                }
            )
        )
    authority = Authority(
        authority_id=AUTHORITY_ID,
        provision_id_prefix=PROVISION_PREFIX,
        authority_kind=AuthorityKind.COURT_FORM_INSTRUCTIONS,
        title="Federal Court of Appeal administrative form text",
        citation="Federal Court of Appeal, Forms",
        official_url=HttpUrl(FORMS_URL),
        provisions=tuple(provisions),
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(FORMS_URL),
    )
    form = Form(
        form_id=FORM_ID,
        form_number="Unnumbered audio recording request",
        title=FORM_TITLE,
        official_download_url=HttpUrl(source.download.url),
        rule_refs=(
            AuthorityAnchor(
                authority_id="authority.fca-consolidated-practice-direction",
                provision_id=GOVERNING_PROVISION_ID,
            ),
        ),
        content_refs=tuple(
            AuthorityAnchor(
                authority_id=AUTHORITY_ID,
                provision_id=f"{CONTENT_ROOT_ID}.part-{index:03d}",
            )
            for index in range(1, len(parts) + 1)
        ),
        issue_ids=(ISSUE_ID,),
        language_availability=("English",),
        available_formats=("PDF",),
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(FORMS_URL),
    )
    return authority, form, extraction.text_sha256, len(extraction.items)


def _generated(
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    page, source, document = _source_material()
    authority, form, extracted_sha256, item_count = _records(
        source,
        document,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return {
        AUTHORITY_PATH: authority_yaml(authority).encode(),
        FORMS_PATH: yaml.safe_dump(
            [
                form.model_dump(
                    mode="json",
                    exclude_defaults=True,
                    exclude_none=True,
                )
            ],
            allow_unicode=True,
            sort_keys=False,
            width=100,
        ).encode(),
        MANIFEST_PATH: canonical_bytes(
            {
                "schema_version": "1",
                "reviewed_on": reviewed_on.isoformat(),
                "verification_status": verification_status.value,
                "question_specific_metadata_added": False,
                "catalog": {
                    "requested_url": page.requested_url,
                    "redirect_urls": list(page.redirect_urls),
                    "final_url": page.final_url,
                    "content_type": page.content_type,
                    "official_page_sha256": official_page_digest(page.text),
                },
                "document": {
                    "requested_url": document.requested_url,
                    "redirect_urls": list(document.redirect_urls),
                    "final_url": document.final_url,
                    "content_type": document.content_type,
                    "raw_sha256": document.raw_sha256,
                    "raw_byte_length": document.raw_byte_length,
                    "extracted_text_sha256": extracted_sha256,
                },
                "reconciliation": {
                    "prescribed_rules_forms_package": "federal-courts-core-v1",
                    "administrative_forms": 1,
                },
                "record_counts": {
                    "forms": 1,
                    "form_text_items": item_count,
                    "form_content_provisions": len(authority.provisions),
                },
            }
        )
        + b"\n",
    }


def main(argv: list[str] | None = None) -> int:
    return run_generated_update(
        argv,
        default_source_root=DEFAULT_SOURCE_ROOT,
        build=_build_update,
        review_date_option="--reviewed-on",
    )


def _build_update(
    _source_root: Path,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> GeneratedUpdate:
    files = _generated(
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return GeneratedUpdate(
        files=tuple(files.items()),
        ownership_manifest=MANIFEST_PATH,
        legacy_owned_paths=tuple(files),
        summary="1 Federal Court of Appeal administrative form",
    )


if __name__ == "__main__":
    raise SystemExit(main())

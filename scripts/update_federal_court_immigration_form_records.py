"""Build the current Federal Court immigration prescribed-form records."""

from __future__ import annotations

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
    VerificationStatus,
)
from ontario_civil_procedure.source_update import (
    GeneratedUpdate,
    run_generated_update,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT
    / "data"
    / "canada"
    / "packages"
    / "federal-court-immigration-practice-v1"
)
FORMS_PATH = "forms/generated-federal-court-immigration-forms.yaml"
MANIFEST_PATH = "manifests/federal-court-immigration-form-sources-v1.json"

FORMS_URL = "https://www.fct-cf.ca/en/online-access/forms"
RULES_XML_URL = "https://laws-lois.justice.gc.ca/eng/XML/SOR-93-22.xml"
RULES_AUTHORITY_ID = (
    "authority.federal-courts-citizenship-immigration-refugee-protection-rules"
)
RULES_PREFIX = (
    "provision.federal-courts-citizenship-immigration-refugee-protection-rules"
)
RULES_FILENAME = (
    "federal-courts-citizenship-immigration-refugee-protection-rules.yaml"
)
ISSUE_ID = "issue.canada-federal-court-immigration-procedure"
EXPECTED_NUMBERS = ("IR-1", "IR-2", "IR-3", "IR-4", "IR-5")

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"text/html"}),
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_XML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"laws-lois.justice.gc.ca"}),
    accepted_content_types=frozenset({"application/xml", "text/xml"}),
    max_attempts=2,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset(
        {"application/octet-stream", "application/rtf", "text/rtf"}
    ),
    max_response_bytes=8 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)


def _load_rules(source_root: Path) -> Authority:
    path = source_root / "authorities" / RULES_FILENAME
    return Authority.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _source_material() -> tuple[SourceSnapshot, BinarySourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=24,
        max_bytes=32 * 1024 * 1024,
        timeout_seconds=180,
    )
    return (
        fetch_https_source(FORMS_URL, policy=_PAGE_POLICY, budget=budget),
        fetch_https_bytes(RULES_XML_URL, policy=_XML_POLICY, budget=budget),
    )


def _reconcile(
    rows: tuple[FederalCourtFormRow, ...],
    scheduled: tuple[ScheduledFederalCourtForm, ...],
) -> tuple[tuple[FederalCourtFormRow, ScheduledFederalCourtForm], ...]:
    catalog = {
        row.number: row
        for row in rows
        if row.category == "Federal Courts Immigration and Refugee Protection Rules"
    }
    schedule = {item.number: item for item in scheduled}
    if tuple(catalog) != EXPECTED_NUMBERS or tuple(schedule) != EXPECTED_NUMBERS:
        raise ValueError(
            "Federal Court immigration form set changed: "
            f"catalog={tuple(catalog)}, schedule={tuple(schedule)}"
        )
    if any(item.repealed for item in schedule.values()):
        raise ValueError("Federal Court immigration catalogue includes a repealed form")
    return tuple((catalog[number], schedule[number]) for number in EXPECTED_NUMBERS)


def _forms(
    pairs: tuple[tuple[FederalCourtFormRow, ScheduledFederalCourtForm], ...],
    rules: Authority,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Form, ...]:
    if rules.currency_date is None:
        raise ValueError("Federal Court immigration Rules have no currency date")
    provisions = {item.provision_id: item for item in rules.provisions}
    schedule = {
        item.pinpoint.removeprefix("Schedule, Form "): item
        for item in rules.provisions
        if item.pinpoint.startswith("Schedule, Form ")
    }
    if tuple(schedule) != EXPECTED_NUMBERS:
        raise ValueError("generated immigration form content differs from the Rules XML")

    forms = []
    for row, scheduled in pairs:
        if len(row.downloads) != 1:
            raise ValueError(f"Federal Court Form {row.number} has multiple downloads")
        prefix = f"Form {row.number} - "
        if not row.title.startswith(prefix):
            raise ValueError(f"Federal Court Form {row.number} title changed")
        rule_ids = tuple(
            f"{RULES_PREFIX}.rule-{number.replace('.', '-')}"
            for number in scheduled.rule_numbers
        )
        if not rule_ids or any(rule_id not in provisions for rule_id in rule_ids):
            raise ValueError(f"Federal Court Form {row.number} has missing rule refs")
        content = schedule[row.number]
        forms.append(
            Form(
                form_id=f"form.federal-court-immigration-{slug(row.number)}",
                form_number=row.number,
                title=row.title.removeprefix(prefix),
                official_download_url=HttpUrl(row.downloads[0].url),
                rule_refs=tuple(
                    AuthorityAnchor(
                        authority_id=RULES_AUTHORITY_ID,
                        provision_id=rule_id,
                    )
                    for rule_id in rule_ids
                ),
                content_refs=(
                    AuthorityAnchor(
                        authority_id=RULES_AUTHORITY_ID,
                        provision_id=content.provision_id,
                    ),
                ),
                issue_ids=(ISSUE_ID,),
                language_availability=("English",),
                available_formats=(row.downloads[0].format,),
                as_of_date=rules.currency_date,
                verified_on=reviewed_on,
                verification_status=verification_status,
                official_source=HttpUrl(FORMS_URL),
            )
        )
    return tuple(forms)


def _fetch_documents(forms: tuple[Form, ...]) -> tuple[BinarySourceSnapshot, ...]:
    budget = SourceFetchBudget(
        max_requests=len(forms) * 12,
        max_bytes=48 * 1024 * 1024,
        timeout_seconds=240,
    )
    return tuple(
        fetch_https_bytes(
            str(form.official_download_url),
            policy=_DOCUMENT_POLICY,
            budget=budget,
        )
        for form in forms
    )


def _provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "content_type": snapshot.content_type,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
    }


def _generated(
    source_root: Path,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    rules = _load_rules(source_root)
    page, xml = _source_material()
    pairs = _reconcile(
        parse_federal_court_form_catalog(page.text, source_url=FORMS_URL),
        parse_federal_courts_scheduled_forms(xml.body),
    )
    forms = _forms(
        pairs,
        rules,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    documents = _fetch_documents(forms)
    return {
        FORMS_PATH: yaml.safe_dump(
            [
                form.model_dump(
                    mode="json",
                    exclude_defaults=True,
                    exclude_none=True,
                )
                for form in forms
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
                "catalog": {
                    "requested_url": page.requested_url,
                    "redirect_urls": list(page.redirect_urls),
                    "final_url": page.final_url,
                    "content_type": page.content_type,
                    "official_page_sha256": official_page_digest(page.text),
                },
                "rules_xml": _provenance(xml),
                "documents": [_provenance(item) for item in documents],
                "reconciliation": {
                    "form_numbers": list(EXPECTED_NUMBERS),
                    "rule_anchors_derived_from_rules_xml": True,
                    "content_anchors_derived_from_generated_rules": True,
                },
                "record_counts": {"forms": len(forms)},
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
    source_root: Path,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> GeneratedUpdate:
    files = _generated(
        source_root,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return GeneratedUpdate(
        files=tuple(files.items()),
        ownership_manifest=MANIFEST_PATH,
        legacy_owned_paths=tuple(files),
        summary=f"{len(EXPECTED_NUMBERS)} Federal Court immigration forms",
    )


if __name__ == "__main__":
    raise SystemExit(main())

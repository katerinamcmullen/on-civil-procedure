"""Build the Federal Court model-order catalogue and template text."""

from __future__ import annotations

import argparse
import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml
from pydantic import HttpUrl

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._court_forms import (
    CourtFormDownload,
    ExtractedCourtForm,
    chunk_court_form_items,
    extract_court_form,
)
from ontario_civil_procedure._official_html import (
    official_page_digest,
    parse_page_sections,
)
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
    synchronize_generated_update,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "canada" / "packages" / "federal-court-specialized-practice-v1"
)
DEFAULT_RULES_ROOT = ROOT / "data" / "canada" / "packages" / "federal-courts-core-v1"
NOTICES_URL = "https://www.fct-cf.ca/en/pages/law-and-practice/notices"
AUTHORITY_ID = "authority.federal-court-model-order-content"
PROVISION_PREFIX = "provision.federal-court-model-order-content"
AUTHORITY_PATH = "authorities/federal-court-model-order-content.yaml"
FORMS_PATH = "forms/generated-federal-court-model-orders.yaml"
MANIFEST_PATH = "manifests/federal-court-model-order-sources-v1.json"
RULES_AUTHORITY_ID = "authority.federal-courts-rules"
RULES_PROVISION_PREFIX = "provision.federal-courts-rules"
ISSUE_ID = "issue.canada-federal-courts-procedure"

_DISCLAIMER = (
    "These model orders are intended to provide guidance to the parties and the "
    "Court and are not intended to create a presumption in favor of the provisions "
    "in the model order and against alternative language proposed by the parties. "
    "The Court may make the final decision on the terms of any order notwithstanding "
    "the agreement of the parties.",
    "Any changes to a model order as necessary to the specific case must be reflected "
    "by redlining that indicates both deletions and additions to the model text. It is "
    "the responsibility of counsel to ensure that the proposed order meets the "
    "requirements of their case and to provide evidentiary support and judicial "
    "authority for the relief sought, whether contained in the model order or "
    "otherwise.",
)


@dataclass(frozen=True, slots=True)
class _OrderSpec:
    key: str
    title: str
    url: str
    rule_numbers: tuple[str, ...]
    expected_items: int
    required_text: tuple[str, ...]
    legacy_text_file: str | None = None
    legacy_source_sha256: str | None = None
    revised_on: date | None = None

    @property
    def form_id(self) -> str:
        return f"form.federal-court-{self.key}"

    @property
    def root_provision_id(self) -> str:
        return f"{PROVISION_PREFIX}.{self.key}"


_ORDERS = (
    _OrderSpec(
        key="model-bifurcation-order",
        title="Model Bifurcation Order",
        url=(
            "https://www.fct-cf.ca/content/assets/docs/base/"
            "Draft%20Model%20Bifurcation%20Order(CF)_E.doc"
        ),
        rule_numbers=("107",),
        expected_items=40,
        required_text=("Liability Issues", "Quantification Issues"),
        legacy_text_file="model-bifurcation-order.txt",
        legacy_source_sha256=(
            "7880ae2474b8919e868347b8118091b0eb1ea2558d95e81bdb0731c4898fe704"
        ),
    ),
    _OrderSpec(
        key="model-jeopardy-order",
        title="Model Jeopardy Order",
        url=(
            "https://www.fct-cf.ca/content/assets/docs/base/"
            "Draft%20Model%20Jeopardy%20Order%20(ENG).doc"
        ),
        rule_numbers=("128",),
        expected_items=16,
        required_text=(
            "subsection 225.2(2) of the Income Tax Act",
            "six (6) clear days’ notice",
        ),
        legacy_text_file="model-jeopardy-order.txt",
        legacy_source_sha256=(
            "f79e7d25da8c083ed2af9758f8c3d273e8c206f31ae4aef6c3316a1cc239c347"
        ),
    ),
    _OrderSpec(
        key="model-protective-order",
        title="Model Protective Order",
        url=(
            "https://www.fct-cf.ca/content/assets/docs/base/"
            "Model_Protective_Order-ENG.docx"
        ),
        rule_numbers=("53",),
        expected_items=124,
        required_text=(
            "does not authorize any party to file material into the Court Record "
            "under seal",
            "Solicitor’s Eyes Only Information",
        ),
        revised_on=date(2019, 12, 12),
    ),
    _OrderSpec(
        key="model-confidentiality-order",
        title="Model Confidentiality Order",
        url=(
            "https://www.fct-cf.ca/content/assets/docs/base/"
            "Draft%20Model%20Confidentiality%20Order.docx"
        ),
        rule_numbers=("151", "152"),
        expected_items=27,
        required_text=(
            "pursuant to Rule 151",
            "may be filed and treated as confidential",
        ),
    ),
    _OrderSpec(
        key="model-interim-sealing-order",
        title="Model Interim Sealing Order",
        url=(
            "https://www.fct-cf.ca/content/assets/docs/base/"
            "Draft%20Model%20Interim%20Sealing%20Order.docx"
        ),
        rule_numbers=("151", "152"),
        expected_items=35,
        required_text=(
            "at least 10 days’ notice",
            "in accordance with Rule 152",
        ),
    ),
)

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"text/html"}),
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset(
        {
            "application/msword",
            "application/octet-stream",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
    ),
    max_response_bytes=16 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_CATALOG_FRAGMENT = re.compile(r"^(?P<title>Model .+ Order) \[(?P<url>https://.+)]$")
_IGNORED_ITEMS = frozenset({"- 2 -", "- 3 -", "2941566"})


@dataclass(frozen=True, slots=True)
class _OrderRecord:
    spec: _OrderSpec
    snapshot: BinarySourceSnapshot
    extraction: ExtractedCourtForm
    items: tuple[str, ...]

    @property
    def included_text_sha256(self) -> str:
        return hashlib.sha256("\n".join(self.items).encode()).hexdigest()


def _catalog(page: SourceSnapshot) -> tuple[_OrderSpec, ...]:
    sections = tuple(
        section
        for section in parse_page_sections(page.text, url=NOTICES_URL)
        if section.path == ("Notices", "Model Orders")
    )
    if len(sections) != 1:
        raise ValueError("Federal Court notices page has no unique model-order section")
    fragments = sections[0].fragments
    if fragments[:2] != _DISCLAIMER:
        raise ValueError("Federal Court model-order limitations changed")
    rows = []
    for fragment in fragments[2:]:
        matched = _CATALOG_FRAGMENT.fullmatch(fragment)
        if matched is None:
            raise ValueError("Federal Court model-order catalogue changed")
        rows.append((matched.group("title"), matched.group("url")))
    expected = tuple((order.title, order.url) for order in _ORDERS)
    if tuple(rows) != expected:
        raise ValueError(f"Federal Court model-order set changed: {rows}")
    return _ORDERS


def _source_material(
    source_root: Path,
) -> tuple[SourceSnapshot, tuple[_OrderRecord, ...]]:
    page_budget = SourceFetchBudget(
        max_requests=8,
        max_bytes=16 * 1024 * 1024,
        timeout_seconds=120,
    )
    page = fetch_https_source(NOTICES_URL, policy=_PAGE_POLICY, budget=page_budget)
    orders = _catalog(page)
    document_budget = SourceFetchBudget(
        max_requests=32,
        max_bytes=96 * 1024 * 1024,
        timeout_seconds=300,
    )

    def fetch(order: _OrderSpec) -> _OrderRecord:
        snapshot = fetch_https_bytes(
            order.url,
            policy=_DOCUMENT_POLICY,
            budget=document_budget,
        )
        reviewed_text = None
        if order.legacy_text_file is not None:
            if snapshot.raw_sha256 != order.legacy_source_sha256:
                raise ValueError(f"legacy model order changed: {order.title}")
            reviewed_text = (
                source_root / "text-overrides" / order.legacy_text_file
            ).read_text(encoding="utf-8")
        extraction = extract_court_form(
            CourtFormDownload("Microsoft Word", order.url),
            snapshot.body,
            reviewed_text=reviewed_text,
        )
        items = tuple(item for item in extraction.items if item not in _IGNORED_ITEMS)
        if len(items) != order.expected_items:
            raise ValueError(f"{order.title} text-item count changed: {len(items)}")
        text = "\n".join(items)
        for required in order.required_text:
            if required not in text:
                raise ValueError(f"{order.title} lost reviewed text {required!r}")
        if order.key == "model-jeopardy-order" and "Income Tax Act (RSC" in text:
            raise ValueError(
                "model jeopardy order retained its embedded statutory copy"
            )
        return _OrderRecord(order, snapshot, extraction, items)

    with ThreadPoolExecutor(max_workers=5) as executor:
        records = tuple(executor.map(fetch, orders))
    return page, records


def _load_rules(rules_root: Path) -> Authority:
    path = rules_root / "authorities" / "federal-courts-rules.yaml"
    return Authority.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _rule_refs(order: _OrderSpec, rules: Authority) -> tuple[AuthorityAnchor, ...]:
    available = {item.provision_id for item in rules.provisions}
    provision_ids = tuple(
        f"{RULES_PROVISION_PREFIX}.rule-{number.replace('.', '-')}"
        for number in order.rule_numbers
    )
    missing = tuple(
        provision_id for provision_id in provision_ids if provision_id not in available
    )
    if missing:
        raise ValueError(
            f"{order.title} has missing Rules anchors: {', '.join(missing)}"
        )
    return tuple(
        AuthorityAnchor(authority_id=RULES_AUTHORITY_ID, provision_id=provision_id)
        for provision_id in provision_ids
    )


def _records(
    source_records: tuple[_OrderRecord, ...],
    rules: Authority,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Authority, tuple[Form, ...]]:
    common = {
        "authority_id": AUTHORITY_ID,
        "as_of_date": reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": NOTICES_URL,
    }
    caveat_text = "\n".join(_DISCLAIMER)
    provisions = [
        Provision.model_validate(
            {
                **common,
                "provision_id": f"{PROVISION_PREFIX}.limitations",
                "pinpoint": "Model Orders — limitations",
                "text": caveat_text,
                "text_sha256": hashlib.sha256(caveat_text.encode()).hexdigest(),
                "official_locator": NOTICES_URL,
            }
        )
    ]
    forms = []
    for record in source_records:
        order = record.spec
        summary = (
            f"{order.title}. Official Microsoft Word template: {order.url}. "
            f"Source document SHA-256: {record.snapshot.raw_sha256}; included text "
            f"SHA-256: {record.included_text_sha256}."
        )
        provisions.append(
            Provision.model_validate(
                {
                    **common,
                    "provision_id": order.root_provision_id,
                    "pinpoint": order.title,
                    "heading": order.title,
                    "text": summary,
                    "text_sha256": hashlib.sha256(summary.encode()).hexdigest(),
                    "official_locator": order.url,
                    "official_source": order.url,
                }
            )
        )
        parts = chunk_court_form_items(record.items)
        for index, part in enumerate(parts, start=1):
            provisions.append(
                Provision.model_validate(
                    {
                        **common,
                        "provision_id": f"{order.root_provision_id}.part-{index:03d}",
                        "parent_provision_id": order.root_provision_id,
                        "pinpoint": f"{order.title} — part {index}",
                        "text": part,
                        "text_sha256": hashlib.sha256(part.encode()).hexdigest(),
                        "official_locator": order.url,
                        "official_source": order.url,
                    }
                )
            )
        forms.append(
            Form(
                form_id=order.form_id,
                form_number=(
                    "Unnumbered — "
                    f"{order.title.removeprefix('Model ').removesuffix(' Order')}"
                ),
                title=order.title,
                official_download_url=HttpUrl(order.url),
                revised_on=order.revised_on,
                rule_refs=_rule_refs(order, rules),
                content_refs=(
                    AuthorityAnchor(
                        authority_id=AUTHORITY_ID,
                        provision_id=f"{PROVISION_PREFIX}.limitations",
                    ),
                    *(
                        AuthorityAnchor(
                            authority_id=AUTHORITY_ID,
                            provision_id=f"{order.root_provision_id}.part-{index:03d}",
                        )
                        for index in range(1, len(parts) + 1)
                    ),
                ),
                issue_ids=(ISSUE_ID,),
                language_availability=("English",),
                available_formats=("Microsoft Word",),
                as_of_date=reviewed_on,
                verified_on=reviewed_on,
                verification_status=verification_status,
                official_source=HttpUrl(NOTICES_URL),
            )
        )
    authority = Authority(
        authority_id=AUTHORITY_ID,
        provision_id_prefix=PROVISION_PREFIX,
        authority_kind=AuthorityKind.COURT_FORM_INSTRUCTIONS,
        title="Federal Court model-order templates",
        citation="Federal Court, Model Orders",
        official_url=HttpUrl(NOTICES_URL),
        provisions=tuple(provisions),
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(NOTICES_URL),
    )
    return authority, tuple(forms)


def _provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "content_type": snapshot.content_type,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
    }


def _manifest(
    page: SourceSnapshot,
    source_records: tuple[_OrderRecord, ...],
    authority: Authority,
    forms: tuple[Form, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    return (
        canonical_bytes(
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
                    "limitations_text_sha256": hashlib.sha256(
                        "\n".join(_DISCLAIMER).encode()
                    ).hexdigest(),
                },
                "documents": [
                    {
                        "key": record.spec.key,
                        "title": record.spec.title,
                        **_provenance(record.snapshot),
                        "extracted_text_sha256": record.extraction.text_sha256,
                        "included_text_sha256": record.included_text_sha256,
                        "reviewed_text_override": record.spec.legacy_text_file
                        is not None,
                        **(
                            {"embedded_legislative_copy_excluded": True}
                            if record.spec.key == "model-jeopardy-order"
                            else {}
                        ),
                    }
                    for record in source_records
                ],
                "record_counts": {
                    "model_orders": len(forms),
                    "forms": len(forms),
                    "content_provisions": len(authority.provisions),
                },
            }
        )
        + b"\n"
    )


def _yaml(value: object) -> bytes:
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode()


def _generated(
    source_root: Path,
    rules_root: Path,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    page, source_records = _source_material(source_root)
    authority, forms = _records(
        source_records,
        _load_rules(rules_root),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return {
        AUTHORITY_PATH: authority_yaml(authority).encode(),
        FORMS_PATH: _yaml(
            tuple(
                form.model_dump(mode="json", exclude_defaults=True, exclude_none=True)
                for form in forms
            )
        ),
        MANIFEST_PATH: _manifest(
            page,
            source_records,
            authority,
            forms,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--rules-root", type=Path, default=DEFAULT_RULES_ROOT)
    parser.add_argument("--reviewed-on", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    files = _generated(
        arguments.source_root,
        arguments.rules_root,
        reviewed_on=arguments.reviewed_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    return synchronize_generated_update(
        arguments.source_root,
        GeneratedUpdate(
            files=tuple(files.items()),
            ownership_manifest=MANIFEST_PATH,
            legacy_owned_paths=tuple(files),
            summary=f"{len(_ORDERS)} Federal Court model orders",
        ),
        write=arguments.write,
    )


if __name__ == "__main__":
    raise SystemExit(main())

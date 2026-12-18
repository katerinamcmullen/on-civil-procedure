"""Build reviewed Court of Appeal criminal-rule records."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._coa_criminal_rules import (
    COA_CRIMINAL_APPEAL_RULES_EFFECTIVE_ON,
    COA_CRIMINAL_APPEAL_RULES_PDF_URL,
    COA_CRIMINAL_APPEAL_RULES_URL,
    parse_coa_criminal_appeal_rules,
)
from ontario_civil_procedure._official_html import nodes, parse_html
from ontario_civil_procedure._rules_package import (
    RulesPackageSpec,
    rules_package_differences,
    rules_package_files,
)
from ontario_civil_procedure._source_fetch import (
    BinarySourceSnapshot,
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_bytes,
    fetch_https_source,
)
from ontario_civil_procedure.model import VerificationStatus

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "ontario" / "packages" / "criminal-appeals-v1"
)
RULES_AUTHORITY_ID = "authority.coa-criminal-appeal-rules"
RULES_PROVISION_PREFIX = "provision.coa-criminal-appeal-rules"
RULE_GROUP_ID_PREFIX = "rule-group.coa-criminal-appeal-rules"
_MANIFEST_PATH = "manifests/coa-criminal-appeal-rules-source-v1.json"
_PACKAGE = RulesPackageSpec(
    authority_id=RULES_AUTHORITY_ID,
    provision_prefix=RULES_PROVISION_PREFIX,
    rule_group_id_prefix=RULE_GROUP_ID_PREFIX,
    authority_path="authorities/coa-criminal-appeal-rules.yaml",
    navigation_path="palace/generated-coa-criminal-appeal-rule-navigation.yaml",
    title="Criminal Appeal Rules",
    citation="Court of Appeal for Ontario, Criminal Appeal Rules",
    official_url=COA_CRIMINAL_APPEAL_RULES_URL,
    official_source=COA_CRIMINAL_APPEAL_RULES_URL,
    rule_query_prefixes=(
        "Court of Appeal criminal",
        "Ontario criminal appeal",
    ),
    issue_id_prefix="issue.coa-criminal-appeal-rule-",
    issue_name_prefix="Court of Appeal Criminal Rule",
    filename_label="coa-criminal-appeal-rule",
    effective_on=COA_CRIMINAL_APPEAL_RULES_EFFECTIVE_ON,
)
_HTML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=20_000_000,
    max_redirects=3,
    max_attempts=2,
)


def _fetch_sources() -> tuple[SourceSnapshot, BinarySourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=8,
        max_bytes=30 * 1024 * 1024,
        timeout_seconds=120,
    )
    html = fetch_https_source(
        COA_CRIMINAL_APPEAL_RULES_URL,
        policy=_HTML_POLICY,
        budget=budget,
    )
    pdf_url = _linked_pdf(html.text)
    pdf = fetch_https_bytes(pdf_url, policy=_PDF_POLICY, budget=budget)
    return html, pdf


def _linked_pdf(rules_html: str) -> str:
    links = tuple(
        urljoin(COA_CRIMINAL_APPEAL_RULES_URL, node.attrs.get("href", ""))
        for node in nodes(parse_html(rules_html), tag="a")
        if node.attrs.get("href", "").casefold().endswith("criminal-rules-en.pdf")
    )
    if links != (COA_CRIMINAL_APPEAL_RULES_PDF_URL,):
        raise RuntimeError("Criminal Appeal Rules PDF link changed; review required")
    return links[0]


def _audit_pdf(pdf: BinarySourceSnapshot) -> dict[str, object]:
    try:
        from pypdf import PdfReader
    except ImportError as error:  # pragma: no cover - update environment guard
        raise RuntimeError(
            "Criminal Appeal Rules PDF audit requires the pypdf dev dependency"
        ) from error
    reader = PdfReader(BytesIO(pdf.body), strict=True)
    page_text = tuple(" ".join((page.extract_text() or "").split()) for page in reader.pages)
    visible = "\n".join(page_text)
    required = (
        "Effective: November 1, 2021",
        "AMENDMENTS OF OCTOBER 20, 2022",
        "1. APPLICATION AND INTERPRETATION",
        "71. APPLICATIONS RESPECTING DISPOSITION AND PLACEMENT DECISIONS UNDER APPEAL",
    )
    if len(reader.pages) != 174 or not all(value in visible for value in required):
        raise RuntimeError("Criminal Appeal Rules PDF identity changed; review required")
    return {
        "status": "corroborating_official_pdf",
        "pages": len(reader.pages),
        "text_engine": f"pypdf {version('pypdf')}",
        "note": (
            "The HTML is selected for recursive structure; the linked official PDF "
            "corroborates the title, currency notes, and first and last rules."
        ),
    }


def _binary_provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
        "content_type": snapshot.content_type,
    }


def _manifest(
    html: SourceSnapshot,
    pdf: BinarySourceSnapshot,
    parsed_count: tuple[int, int, int],
    catalog_digest: str,
    content_digest: str,
    pdf_audit: dict[str, object],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    groups, provisions, passages = parsed_count
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "question_specific_metadata_added": False,
            "source_snapshots": [
                html.provenance_value(),
                _binary_provenance(pdf),
            ],
            "source_identity": {
                "effective_on": (
                    COA_CRIMINAL_APPEAL_RULES_EFFECTIVE_ON.isoformat()
                ),
                "last_amendment": "October 20, 2022",
                "catalog_sha256": catalog_digest,
                "content_sha256": content_digest,
            },
            "record_counts": {
                "rule_groups": groups,
                "provisions": provisions,
                "passages": passages,
            },
            "source_audits": [pdf_audit],
            "source_normalizations": [
                {
                    "status": "implicit_list_markers_materialized",
                    "note": (
                        "HTML lower-alpha and lower-roman counters are stored as "
                        "canonical parenthetical subdivision markers; substantive "
                        "source wording is unchanged."
                    ),
                }
            ],
        }
    ) + b"\n"


def _generate(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[str, bytes], ...]:
    html, pdf = _fetch_sources()
    parsed = parse_coa_criminal_appeal_rules(
        html.text,
        observed_on=verified_on,
    )
    catalog = parsed.catalog
    counts = (len(catalog.groups), catalog.provision_count, catalog.passage_count)
    if counts != (71, 71, 1103):
        raise RuntimeError(
            "Criminal Appeal Rules recursive record counts changed; review required"
        )
    pdf_audit = _audit_pdf(pdf)
    package = rules_package_files(
        parsed,
        _PACKAGE,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return (
        package[0],
        package[1],
        (
            _MANIFEST_PATH,
            _manifest(
                html,
                pdf,
                counts,
                catalog.digest,
                catalog.content_digest,
                pdf_audit,
                verified_on=verified_on,
                verification_status=verification_status,
            ),
        ),
        *package[2:],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--verified-on", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    generated = _generate(
        verified_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = rules_package_differences(arguments.source_root, generated)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        for relative, content in generated:
            path = arguments.source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print("71 Court of Appeal criminal Rules; 1103 recursive passages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

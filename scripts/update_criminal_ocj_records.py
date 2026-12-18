"""Build reviewed Ontario Court of Justice criminal-rule records."""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._court_rules import (
    OCJ_CRIMINAL_RULES_URL,
    OfficialCourtCommentary,
    OfficialCourtRules,
    parse_ocj_criminal_rules,
)
from ontario_civil_procedure._official_html import nodes, parse_html
from ontario_civil_procedure._rules_package import (
    RulesPackageSpec,
    rules_package_differences,
    rules_package_files,
    yaml_bytes,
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
    AuthorityKind,
    Provision,
    VerificationStatus,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "criminal-ocj-v1"
RULES_AUTHORITY_ID = "authority.ocj-criminal-rules"
COMMENTARY_AUTHORITY_ID = "authority.ocj-criminal-rules-commentary"
RULES_PROVISION_PREFIX = "provision.ocj-criminal-rules"
COMMENTARY_PROVISION_PREFIX = "provision.ocj-criminal-rules-commentary"
RULE_GROUP_ID_PREFIX = "rule-group.ocj-criminal-rules"
PDF_URL = "https://www.ontariocourts.ca/ocj/files/rules/criminal-rules-EN.pdf"
ENHANCED_DESIGNATION_RETIREMENT_URL = (
    "https://www.ontariocourts.ca/ocj/news/"
    "province-wide-expansion-of-the-12-week-adjournment-practice-direction-"
    "effective-june-2-2025/"
)
_RETIRED_ENHANCED_DESIGNATION_SENTENCE = (
    "Pursuant to this rule, the Court’s Practice Direction Authorizing Alternate "
    "Form of Appearance where an Enhanced Designation of Counsel has been Filed "
    "authorizes a procedure for accused persons to sign Enhanced Designations "
    "through their counsel."
)
_MANIFEST_PATH = "manifests/ocj-criminal-rules-source-v1.json"
_NAVIGATION_PATH = "palace/generated-ocj-criminal-rule-navigation.yaml"
_HTML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=2_000_000,
    max_redirects=3,
    max_attempts=2,
)
_PACKAGE = RulesPackageSpec(
    authority_id=RULES_AUTHORITY_ID,
    provision_prefix=RULES_PROVISION_PREFIX,
    rule_group_id_prefix=RULE_GROUP_ID_PREFIX,
    authority_path="authorities/ocj-criminal-rules.yaml",
    navigation_path=_NAVIGATION_PATH,
    title="Criminal Rules of the Ontario Court of Justice",
    citation="Ontario Court of Justice, Criminal Rules",
    official_url=OCJ_CRIMINAL_RULES_URL,
    official_source=OCJ_CRIMINAL_RULES_URL,
    rule_query_prefixes=(
        "OCJ criminal",
        "Ontario Court of Justice criminal",
    ),
    issue_id_prefix="issue.ocj-criminal-rule-",
    issue_name_prefix="OCJ Criminal Rule",
)


def _fetch_sources() -> tuple[SourceSnapshot, BinarySourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=8,
        max_bytes=12 * 1024 * 1024,
        timeout_seconds=120,
    )
    html = fetch_https_source(
        OCJ_CRIMINAL_RULES_URL,
        policy=_HTML_POLICY,
        budget=budget,
    )
    linked_pdf = _linked_pdf_url(html.text)
    pdf = fetch_https_bytes(linked_pdf, policy=_PDF_POLICY, budget=budget)
    return html, pdf


def _linked_pdf_url(rules_html: str) -> str:
    links = tuple(
        urljoin(OCJ_CRIMINAL_RULES_URL, node.attrs.get("href", ""))
        for node in nodes(parse_html(rules_html), tag="a")
        if node.attrs.get("href", "").casefold().endswith(".pdf")
        and "criminal-rules" in node.attrs.get("href", "").casefold()
    )
    if links != (PDF_URL,):
        raise RuntimeError(
            "OCJ Criminal Rules page has a missing, repeated, or changed PDF link"
        )
    return links[0]


def _pdf_conflict(pdf: BinarySourceSnapshot, parsed: OfficialCourtRules) -> dict[str, object]:
    try:
        from pypdf import PdfReader
    except ImportError as error:  # pragma: no cover - update environment guard
        raise RuntimeError(
            "OCJ Criminal Rules PDF audit requires the pypdf dev dependency"
        ) from error
    reader = PdfReader(BytesIO(pdf.body), strict=True)
    value = " ".join(
        " ".join((page.extract_text() or "").split()) for page in reader.pages
    )
    html_31 = next(
        provision
        for group in parsed.catalog.groups
        for provision in group.provisions
        if provision.number == "3.1"
    ).text
    html_phrase = (
        "An application in Form 1 shall be served and filed with proof of service "
        "at least 30 days"
    )
    pdf_phrase = (
        "An application in Form 1 shall be served and filed at least 30 days"
    )
    if (
        "Updated March 31, 2025" not in value
        or "Amendments in force June 2, 2025" not in value
        or html_phrase not in html_31
        or html_phrase in value
        or pdf_phrase not in value
    ):
        raise RuntimeError(
            "the known OCJ HTML/PDF rule 3.1 source conflict changed; review required"
        )
    return {
        "status": "conflicting_linked_pdf",
        "selected_rule_text_source": OCJ_CRIMINAL_RULES_URL,
        "conflicting_source": PDF_URL,
        "pinpoint": "rule 3.1 (1)",
        "html_text": html_phrase,
        "pdf_text": pdf_phrase,
        "reason": (
            "The current HTML includes proof-of-service wording omitted from the "
            "linked PDF, whose own title says Updated March 31, 2025 even though it "
            "also contains the June 2, 2025 amendment schedule."
        ),
    }


def _source_anomalies(parsed: OfficialCourtRules) -> list[dict[str, str]]:
    rule_14 = next(
        provision
        for group in parsed.catalog.groups
        for provision in group.provisions
        if provision.number == "1.4"
    )
    if "part XX11.01 (Remote Attendance by Certain Persons)" not in rule_14.text:
        raise RuntimeError(
            "the known OCJ rule 1.4 source typography changed; review required"
        )
    return [
        {
            "status": "apparent_source_typography_retained",
            "pinpoint": "rule 1.4 (a)",
            "source_text": "part XX11.01",
            "note": (
                "The source text is retained verbatim and is not silently corrected."
            ),
        },
        {
            "status": "superseded_commentary_omitted",
            "pinpoint": "Commentary on rule 3.4 (2)",
            "source_text": _RETIRED_ENHANCED_DESIGNATION_SENTENCE,
            "retirement_source": ENHANCED_DESIGNATION_RETIREMENT_URL,
            "note": (
                "The court retired Enhanced Designations and stopped accepting "
                "them on June 2, 2025. The superseded final sentence is omitted "
                "from the reviewed commentary record."
            ),
        },
    ]


def _reviewed_commentary(
    commentary: tuple[OfficialCourtCommentary, ...],
) -> tuple[OfficialCourtCommentary, ...]:
    matches = tuple(
        item
        for item in commentary
        if item.pinpoint == "Commentary on rule 3.4 (2)"
    )
    suffix = f" {_RETIRED_ENHANCED_DESIGNATION_SENTENCE}"
    if len(matches) != 1 or not matches[0].text.endswith(suffix):
        raise RuntimeError(
            "the retired Enhanced Designation commentary changed; review required"
        )
    stale = matches[0]
    text = stale.text.removesuffix(suffix)
    replacement = replace(
        stale,
        text=text,
        text_sha256=hashlib.sha256(text.encode()).hexdigest(),
    )
    return tuple(replacement if item is stale else item for item in commentary)


def _commentary_authority(
    commentary: tuple[OfficialCourtCommentary, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    provisions = tuple(
        Provision.model_validate(
            {
                "provision_id": f"{COMMENTARY_PROVISION_PREFIX}-{item.order:03d}",
                "authority_id": COMMENTARY_AUTHORITY_ID,
                "pinpoint": item.pinpoint,
                "text": item.text,
                "text_sha256": item.text_sha256,
                "official_locator": item.official_locator,
                "as_of_date": verified_on,
                "verified_on": verified_on,
                "verification_status": verification_status,
                "official_source": OCJ_CRIMINAL_RULES_URL,
            }
        )
        for item in commentary
    )
    return Authority.model_validate(
        {
            "authority_id": COMMENTARY_AUTHORITY_ID,
            "provision_id_prefix": COMMENTARY_PROVISION_PREFIX,
            "authority_kind": AuthorityKind.COURT_GUIDANCE,
            "title": "Commentary to the Criminal Rules of the Ontario Court of Justice",
            "citation": "Ontario Court of Justice, Criminal Rules, Commentary",
            "official_url": OCJ_CRIMINAL_RULES_URL,
            "provisions": provisions,
            "as_of_date": verified_on,
            "verified_on": verified_on,
            "verification_status": verification_status,
            "official_source": OCJ_CRIMINAL_RULES_URL,
        }
    )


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
    parsed: OfficialCourtRules,
    conflict: dict[str, object],
    anomalies: list[dict[str, str]],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    catalog = parsed.catalog
    commentary_digest = hashlib.sha256(
        "\n".join(item.text_sha256 for item in parsed.commentary).encode()
    ).hexdigest()
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "source_snapshots": [
                html.provenance_value(),
                _binary_provenance(pdf),
            ],
            "source_identity": {
                "currency_date": catalog.currency_date.isoformat(),
                "last_amendment": catalog.last_amendment,
                "catalog_sha256": catalog.digest,
                "content_sha256": catalog.content_digest,
                "commentary_sha256": commentary_digest,
            },
            "record_counts": {
                "rule_groups": len(catalog.groups),
                "provisions": catalog.provision_count,
                "passages": catalog.passage_count,
                "commentary": len(parsed.commentary),
            },
            "source_conflicts": [conflict],
            "source_anomalies": anomalies,
        }
    ) + b"\n"


def _generate(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[str, bytes], ...]:
    html, pdf = _fetch_sources()
    parsed = parse_ocj_criminal_rules(html.text, observed_on=verified_on)
    if parsed.catalog.passage_count != 139 or len(parsed.commentary) != 21:
        raise RuntimeError(
            "OCJ Criminal Rules passage or commentary count changed; review required"
        )
    reviewed_commentary = _reviewed_commentary(parsed.commentary)
    conflict = _pdf_conflict(pdf, parsed)
    anomalies = _source_anomalies(parsed)
    commentary_authority = _commentary_authority(
        reviewed_commentary,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    package = rules_package_files(
        parsed,
        _PACKAGE,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return (
        package[0],
        (
            "authorities/ocj-criminal-rules-commentary.yaml",
            yaml_bytes(
                commentary_authority.model_dump(mode="json", exclude_none=True)
            ),
        ),
        package[1],
        (
            _MANIFEST_PATH,
            _manifest(
                html,
                pdf,
                parsed,
                conflict,
                anomalies,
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
    print("7 OCJ Criminal Rule groups; 25 provisions; 139 recursive passages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build reviewed Superior Court criminal-rule records."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from datetime import date
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urljoin

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._court_rules import (
    OfficialCourtCommentary,
    OfficialCourtRules,
)
from ontario_civil_procedure._official_html import nodes, parse_html, text
from ontario_civil_procedure._rules_package import (
    RulesPackageSpec,
    rules_package_differences,
    rules_package_files,
    yaml_bytes,
)
from ontario_civil_procedure._scj_criminal_rules import (
    SCJ_CRIMINAL_RULES_EFFECTIVE_ON,
    SCJ_CRIMINAL_RULES_PAGE_URL,
    SCJ_CRIMINAL_RULES_PDF_URL,
    parse_scj_criminal_rules_pdf,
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
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "criminal-scj-v1"
RULES_AUTHORITY_ID = "authority.scj-criminal-rules"
GUIDANCE_AUTHORITY_ID = "authority.scj-criminal-rules-guidance"
RULES_PROVISION_PREFIX = "provision.scj-criminal-rules"
GUIDANCE_PROVISION_PREFIX = "provision.scj-criminal-rules-guidance"
RULE_GROUP_ID_PREFIX = "rule-group.scj-criminal-rules"
JUSTICE_LAWS_OLD_RULES_URL = (
    "https://laws.justice.gc.ca/eng/regulations/SI-2012-7/index.html"
)
_MANIFEST_PATH = "manifests/scj-criminal-rules-source-v1.json"
_NAVIGATION_PATH = "palace/generated-scj-criminal-rule-navigation.yaml"
_COURT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=8_000_000,
    max_redirects=3,
    max_attempts=2,
)
_JUSTICE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"laws.justice.gc.ca", "laws-lois.justice.gc.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_JUSTICE_DEPLOYMENT_MARKER = re.compile(r"<!-- (?:CURATE|ELAPSE) -->")
_PACKAGE = RulesPackageSpec(
    authority_id=RULES_AUTHORITY_ID,
    provision_prefix=RULES_PROVISION_PREFIX,
    rule_group_id_prefix=RULE_GROUP_ID_PREFIX,
    authority_path="authorities/scj-criminal-rules.yaml",
    navigation_path=_NAVIGATION_PATH,
    title=(
        "Criminal Proceedings Rules for the Superior Court of Justice (Ontario)"
    ),
    citation=(
        "Criminal Proceedings Rules for the Superior Court of Justice (Ontario)"
    ),
    official_url=SCJ_CRIMINAL_RULES_PAGE_URL,
    official_source=SCJ_CRIMINAL_RULES_PDF_URL,
    rule_query_prefixes=(
        "SCJ criminal",
        "Superior Court of Justice criminal",
    ),
    issue_id_prefix="issue.scj-criminal-rule-",
    issue_name_prefix="SCJ Criminal Rule",
    filename_label="scj-criminal-rule",
    effective_on=SCJ_CRIMINAL_RULES_EFFECTIVE_ON,
)


def _fetch_sources() -> tuple[SourceSnapshot, BinarySourceSnapshot, SourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=10,
        max_bytes=20 * 1024 * 1024,
        timeout_seconds=120,
    )
    page = fetch_https_source(
        SCJ_CRIMINAL_RULES_PAGE_URL,
        policy=_COURT_POLICY,
        budget=budget,
    )
    linked_pdf = _linked_rules_pdf(page.text)
    pdf = fetch_https_bytes(linked_pdf, policy=_PDF_POLICY, budget=budget)
    old_rules = fetch_https_source(
        JUSTICE_LAWS_OLD_RULES_URL,
        policy=_JUSTICE_POLICY,
        budget=budget,
    )
    return page, pdf, old_rules


def _linked_rules_pdf(page_html: str) -> str:
    links = tuple(
        urljoin(SCJ_CRIMINAL_RULES_PAGE_URL, node.attrs.get("href", ""))
        for node in nodes(parse_html(page_html), tag="a")
        if "English-Criminal-Proceeding-Rules-with-Title-Page.pdf"
        in node.attrs.get("href", "")
    )
    if links != (SCJ_CRIMINAL_RULES_PDF_URL,):
        raise RuntimeError("SCJ criminal-rules PDF link changed; review required")
    return links[0]


def _stale_source_exclusion(
    old_rules: SourceSnapshot,
    parsed: OfficialCourtRules,
) -> dict[str, object]:
    visible = text(parse_html(old_rules.text))
    expected = (
        "These rules of court are current to September 18, 2019.",
        "As of September 19, 2019, the Department of Justice Canada no longer "
        "publishes",
    )
    old_rules_repealed = next(
        provision
        for group in parsed.catalog.groups
        for provision in group.provisions
        if provision.number == "1.02"
    )
    if not all(fragment in visible for fragment in expected) or not all(
        fragment in old_rules_repealed.text
        for fragment in ("SI/2012-7", "are repealed")
    ):
        raise RuntimeError(
            "Justice Laws staleness notice or SCJ repeal text changed; review required"
        )
    return {
        "status": "excluded_stale_official_mirror",
        "source": old_rules.final_url,
        "source_currency": "current to September 18, 2019",
        "reason": (
            "Justice Laws says it stopped publishing these court-made rules after "
            "September 18, 2019, and current SCJ rule 1.02(3) repeals SI/2012-7."
        ),
        "selected_current_source": SCJ_CRIMINAL_RULES_PDF_URL,
    }


def _guidance_authority(
    guidance: tuple[OfficialCourtCommentary, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    provisions = tuple(
        Provision.model_validate(
            {
                "provision_id": f"{GUIDANCE_PROVISION_PREFIX}-{item.order:03d}",
                "authority_id": GUIDANCE_AUTHORITY_ID,
                "pinpoint": item.pinpoint,
                "text": item.text,
                "text_sha256": item.text_sha256,
                "official_locator": item.official_locator,
                "as_of_date": verified_on,
                "verified_on": verified_on,
                "verification_status": verification_status,
                "official_source": item.official_locator,
                "effective_on": SCJ_CRIMINAL_RULES_EFFECTIVE_ON,
            }
        )
        for item in guidance
    )
    return Authority.model_validate(
        {
            "authority_id": GUIDANCE_AUTHORITY_ID,
            "provision_id_prefix": GUIDANCE_PROVISION_PREFIX,
            "authority_kind": AuthorityKind.COURT_GUIDANCE,
            "title": (
                "SCJ Criminal Proceedings Rules Source Notes and Schedule 1 Protocol"
            ),
            "citation": (
                "Criminal Proceedings Rules for the Superior Court of Justice "
                "(Ontario)"
            ),
            "official_url": SCJ_CRIMINAL_RULES_PAGE_URL,
            "provisions": provisions,
            "as_of_date": verified_on,
            "verified_on": verified_on,
            "verification_status": verification_status,
            "official_source": SCJ_CRIMINAL_RULES_PDF_URL,
            "effective_on": SCJ_CRIMINAL_RULES_EFFECTIVE_ON,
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


def _stable_justice_provenance(snapshot: SourceSnapshot) -> dict[str, object]:
    normalized, replacements = _JUSTICE_DEPLOYMENT_MARKER.subn(
        "<!-- deployment marker -->",
        snapshot.text,
    )
    if replacements != 1:
        raise RuntimeError(
            "Justice Laws deployment marker changed; review required"
        )
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "raw_byte_length": snapshot.raw_byte_length,
        "content_type": snapshot.content_type,
        "normalized_text_sha256": hashlib.sha256(normalized.encode()).hexdigest(),
        "normalization": (
            "The non-visible CURATE/ELAPSE deployment marker was normalized; "
            "selected current sources retain raw hashes."
        ),
    }


def _manifest(
    page: SourceSnapshot,
    pdf: BinarySourceSnapshot,
    old_rules: SourceSnapshot,
    parsed: OfficialCourtRules,
    exclusion: dict[str, object],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    catalog = parsed.catalog
    guidance_digest = hashlib.sha256(
        "\n".join(item.text_sha256 for item in parsed.commentary).encode()
    ).hexdigest()
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "source_snapshots": [
                page.provenance_value(),
                _binary_provenance(pdf),
                _stable_justice_provenance(old_rules),
            ],
            "source_identity": {
                "effective_on": SCJ_CRIMINAL_RULES_EFFECTIVE_ON.isoformat(),
                "currency_date": catalog.currency_date.isoformat(),
                "catalog_sha256": catalog.digest,
                "content_sha256": catalog.content_digest,
                "guidance_sha256": guidance_digest,
                "pdf_text_engine": f"pdfminer.six {version('pdfminer.six')}",
            },
            "record_counts": {
                "rule_groups": len(catalog.groups),
                "provisions": catalog.provision_count,
                "passages": catalog.passage_count,
                "guidance": len(parsed.commentary),
            },
            "excluded_sources": [exclusion],
            "source_anomalies": [
                {
                    "status": "source_title_variation_retained",
                    "title_page": "Criminal Proceeding Rules",
                    "rule_1_01_short_title": (
                        "Criminal Proceedings Rules for the Superior Court of "
                        "Justice (Ontario)"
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
    page, pdf, old_rules = _fetch_sources()
    parsed = parse_scj_criminal_rules_pdf(pdf.body, observed_on=verified_on)
    if parsed.catalog.passage_count != 1198 or len(parsed.commentary) != 11:
        raise RuntimeError(
            "SCJ criminal-rule passage or guidance count changed; review required"
        )
    exclusion = _stale_source_exclusion(old_rules, parsed)
    guidance = _guidance_authority(
        parsed.commentary,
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
            "authorities/scj-criminal-rules-guidance.yaml",
            yaml_bytes(
                guidance.model_dump(mode="json", exclude_none=True)
            ),
        ),
        package[1],
        (
            _MANIFEST_PATH,
            _manifest(
                page,
                pdf,
                old_rules,
                parsed,
                exclusion,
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
    print("32 SCJ criminal Rule groups; 195 provisions; 1198 recursive passages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

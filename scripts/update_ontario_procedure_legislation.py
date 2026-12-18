"""Build shared and specialist Ontario procedure authorities from e-Laws."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._elaws import ELAWS_CURRENCY_URL
from ontario_civil_procedure._legislation_source_binding import (
    LegislationSource,
    legislation_authority_files_for,
    legislation_source,
)
from ontario_civil_procedure._official_html import (
    official_page_digest,
    parse_html,
)
from ontario_civil_procedure._official_html import text as html_text
from ontario_civil_procedure._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from ontario_civil_procedure.model import Authority, VerificationStatus

ROOT = Path(__file__).parents[1]
_STATUTE_TITLE = re.compile(
    r"^(?P<title>.+), (?:R\.S\.O\.|S\.O\.) [0-9]{4},"
)
_API_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
    max_response_bytes=20_000_000,
)
_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"text/html"}),
    user_agent="curl",
    max_redirects=3,
    max_attempts=2,
    max_response_bytes=20_000_000,
)


def _statute(
    slug: str,
    document_id: str,
    wire_title: str,
    citation: str,
    *,
    document_source: str | None = None,
) -> LegislationSource:
    title_match = _STATUTE_TITLE.match(wire_title)
    if title_match is None:
        raise ValueError(f"statute title has no official citation suffix: {slug}")
    return legislation_source(
        slug=slug,
        alias=f"statute/{document_id}",
        wire_title=wire_title,
        citation=citation,
        title=title_match.group("title"),
        document_source=document_source,
    )


def _regulation(
    slug: str,
    document_id: str,
    wire_title: str,
    citation: str,
    title: str,
) -> LegislationSource:
    return legislation_source(
        slug=slug,
        alias=f"regulation/{document_id}",
        wire_title=wire_title,
        citation=citation,
        title=title,
    )


_SHARED_SOURCES = (
    _statute(
        "administration-of-justice-act",
        "90a06",
        "Administration of Justice Act, R.S.O. 1990, c. A.6",
        "R.S.O. 1990, c. A.6",
    ),
    _statute(
        "juries-act",
        "90j03",
        "Juries Act, R.S.O. 1990, c. J.3",
        "R.S.O. 1990, c. J.3",
    ),
    _regulation(
        "oreg-53-01-bilingual-proceedings",
        "010053",
        "BILINGUAL PROCEEDINGS",
        "O. Reg. 53/01",
        "Bilingual Proceedings",
    ),
    _regulation(
        "rro-1990-reg-186-designation-of-regions",
        "900186",
        "DESIGNATION OF REGIONS",
        "R.R.O. 1990, Reg. 186",
        "Designation of Regions",
    ),
    _regulation(
        "rro-1990-reg-680-juries-general",
        "900680",
        "GENERAL",
        "R.R.O. 1990, Reg. 680",
        "Juries Act General Regulation",
    ),
    _regulation(
        "oreg-158-03-recordings-and-transcripts",
        "030158",
        "CERTIFICATION OF RECORDINGS AND TRANSCRIPTS",
        "O. Reg. 158/03",
        "Certification of Recordings and Transcripts",
    ),
    _regulation(
        "oreg-94-14-court-transcript-fees",
        "140094",
        "FEES FOR COURT TRANSCRIPTS",
        "O. Reg. 94/14",
        "Fees for Court Transcripts",
    ),
    _regulation(
        "rro-1990-reg-4-juror-witness-fees",
        "900004",
        "FEES AND EXPENSES OF JURORS AND CROWN WITNESSES",
        "R.R.O. 1990, Reg. 4",
        "Fees and Expenses of Jurors and Crown Witnesses",
    ),
    _regulation(
        "rro-1990-reg-6-court-service-expenses",
        "900006",
        "FEES AND EXPENSES - SHERIFF'S OFFICERS, PROCESS SERVERS, ESCORTS AND MUNICIPAL POLICE FORCES",
        "R.R.O. 1990, Reg. 6",
        "Court Service Fees and Expenses",
    ),
    _regulation(
        "rro-1990-reg-11-kilometre-allowances",
        "900011",
        "KILOMETRE ALLOWANCES",
        "R.R.O. 1990, Reg. 11",
        "Kilometre Allowances",
    ),
)


_CIVIL_SHARED_SOURCES = (
    _regulation(
        "oreg-2-05-fee-waiver",
        "050002",
        "FEE WAIVER",
        "O. Reg. 2/05",
        "Fee Waiver",
    ),
    _regulation(
        "oreg-294-92-sheriffs-fees",
        "920294",
        "SHERIFFS - FEES",
        "O. Reg. 294/92",
        "Sheriffs' Fees",
    ),
    _regulation(
        "oreg-332-16-small-claims-fees",
        "160332",
        "SMALL CLAIMS COURT - FEES AND ALLOWANCES",
        "O. Reg. 332/16",
        "Small Claims Court Fees and Allowances",
    ),
    _regulation(
        "oreg-451-98-civil-mediator-fees",
        "980451",
        "MEDIATORS' FEES (RULE 24.1, RULES OF CIVIL PROCEDURE)",
        "O. Reg. 451/98",
        "Civil Mandatory Mediation Fees",
    ),
    _regulation(
        "oreg-43-05-estates-mediator-fees",
        "050043",
        "MEDIATORS' FEES (RULE 75.1, RULES OF CIVIL PROCEDURE)",
        "O. Reg. 43/05",
        "Estates Mandatory Mediation Fees",
    ),
)


# RCP 1.03 and 7.02–7.03 incorporate absentee status; 4.06(1)(e)
# incorporates commissioning law. The age statute supplies the meaning of
# minor/majority used throughout the Rules. Keep this bounded dependency set
# separate so its review does not rewrite the existing fee-source records.
_CIVIL_SUPPORTING_SOURCES = (
    _statute(
        "absentees-act",
        "90a03",
        "Absentees Act, R.S.O. 1990, c. A.3",
        "R.S.O. 1990, c. A.3",
    ),
    _statute(
        "age-of-majority-and-accountability-act",
        "90a07",
        "Age of Majority and Accountability Act, R.S.O. 1990, c. A.7",
        "R.S.O. 1990, c. A.7",
    ),
    _statute(
        "commissioners-for-taking-affidavits-act",
        "90c17",
        "Commissioners for Taking Affidavits Act, R.S.O. 1990, c. C.17",
        "R.S.O. 1990, c. C.17",
    ),
    _regulation(
        "oreg-386-12-commissioners-by-virtue-of-office",
        "120386",
        "COMMISSIONERS AND OTHER PERSONS WHO MAY TAKE AFFIDAVITS",
        "O. Reg. 386/12",
        "Commissioners and Other Persons Who May Take Affidavits",
    ),
    _regulation(
        "oreg-431-20-administering-oath-or-declaration-remotely",
        "200431",
        "ADMINISTERING OATH OR DECLARATION REMOTELY",
        "O. Reg. 431/20",
        "Administering Oath or Declaration Remotely",
    ),
)


_SPECIALIST_SOURCES = (
    _statute(
        "judicial-review-procedure-act",
        "90j01",
        "Judicial Review Procedure Act, R.S.O. 1990, c. J.1",
        "R.S.O. 1990, c. J.1",
    ),
    _statute(
        "crown-liability-and-proceedings-act-2019",
        "19c07c",
        "Crown Liability and Proceedings Act, 2019, S.O. 2019, c. 7, Sched. 17",
        "S.O. 2019, c. 7, Sched. 17",
    ),
    _statute(
        "construction-act",
        "90c30",
        "Construction Act, R.S.O. 1990, c. C.30",
        "R.S.O. 1990, c. C.30",
    ),
    _statute(
        "estates-act",
        "90e21",
        "Estates Act, R.S.O. 1990, c. E.21",
        "R.S.O. 1990, c. E.21",
    ),
    _statute(
        "estates-administration-act",
        "90e22",
        "Estates Administration Act, R.S.O. 1990, c. E.22",
        "R.S.O. 1990, c. E.22",
    ),
    _statute(
        "succession-law-reform-act",
        "90s26",
        "Succession Law Reform Act, R.S.O. 1990, c. S.26",
        "R.S.O. 1990, c. S.26",
    ),
    _statute(
        "trustee-act",
        "90t23",
        "Trustee Act, R.S.O. 1990, c. T.23",
        "R.S.O. 1990, c. T.23",
    ),
    _statute(
        "settled-estates-act",
        "90s07",
        "Settled Estates Act, R.S.O. 1990, c. S.7",
        "R.S.O. 1990, c. S.7",
    ),
    _statute(
        "variation-of-trusts-act",
        "90v01",
        "Variation of Trusts Act, R.S.O. 1990, c. V.1",
        "R.S.O. 1990, c. V.1",
    ),
    _statute(
        "crown-administration-of-estates-act",
        "90c47",
        "Crown Administration of Estates Act, R.S.O. 1990, c. C.47",
        "R.S.O. 1990, c. C.47",
    ),
    _statute(
        "estate-administration-tax-act-1998",
        "98e34",
        "Estate Administration Tax Act, 1998, S.O. 1998, c. 34, Sched.",
        "S.O. 1998, c. 34, Sched.",
    ),
    _statute(
        "mortgages-act",
        "90m40",
        "Mortgages Act, R.S.O. 1990, c. M.40",
        "R.S.O. 1990, c. M.40",
    ),
    _statute(
        "real-property-limitations-act",
        "90l15",
        "Real Property Limitations Act, R.S.O. 1990, c. L.15",
        "R.S.O. 1990, c. L.15",
    ),
    _statute(
        "solicitors-act",
        "90s15",
        "Solicitors Act, R.S.O. 1990, c. S.15",
        "R.S.O. 1990, c. S.15",
    ),
    _statute(
        "interprovincial-summonses-act",
        "90i12",
        "Interprovincial Summonses Act, R.S.O. 1990, c. I.12",
        "R.S.O. 1990, c. I.12",
    ),
    _statute(
        "reciprocal-enforcement-of-judgments-act",
        "90r05",
        "Reciprocal Enforcement of Judgments Act, R.S.O. 1990, c. R.5",
        "R.S.O. 1990, c. R.5",
    ),
    _statute(
        "reciprocal-enforcement-of-judgments-uk-act",
        "90r06",
        "Reciprocal Enforcement of Judgments (U.K.) Act, R.S.O. 1990, c. R.6",
        "R.S.O. 1990, c. R.6",
        document_source="html/statutes/english/elaws_statutes_90r06_e.htm",
    ),
    _statute(
        "enforcement-of-judgments-conventions-act-1999",
        "99e12",
        "Enforcement of Judgments Conventions Act, 1999, S.O. 1999, c. 12, Sched. C",
        "S.O. 1999, c. 12, Sched. C",
        document_source="html/statutes/english/elaws_statutes_99e12_e.htm",
    ),
    _statute(
        "international-choice-of-court-agreements-convention-act-2017",
        "17i02a",
        "International Choice of Court Agreements Convention Act, 2017, S.O. 2017, c. 2, Sched. 4",
        "S.O. 2017, c. 2, Sched. 4",
    ),
    _statute(
        "international-commercial-arbitration-act-2017",
        "17i02b",
        "International Commercial Arbitration Act, 2017, S.O. 2017, c. 2, Sched. 5",
        "S.O. 2017, c. 2, Sched. 5",
    ),
    _statute(
        "prevention-and-remedies-human-trafficking-act-2017",
        "17p12",
        "Prevention of and Remedies for Human Trafficking Act, 2017, S.O. 2017, c. 12, Sched. 2",
        "S.O. 2017, c. 12, Sched. 2",
    ),
    _statute(
        "assignments-and-preferences-act",
        "90a33",
        "Assignments and Preferences Act, R.S.O. 1990, c. A.33",
        "R.S.O. 1990, c. A.33",
    ),
    _statute(
        "absconding-debtors-act",
        "90a02",
        "Absconding Debtors Act, R.S.O. 1990, c. A.2",
        "R.S.O. 1990, c. A.2",
    ),
    _statute(
        "creditors-relief-act-2010",
        "10c16b",
        "Creditors' Relief Act, 2010, S.O. 2010, c. 16 , Sched. 4",
        "S.O. 2010, c. 16, Sched. 4",
    ),
    _statute(
        "commercial-tenancies-act",
        "90l07",
        "Commercial Tenancies Act, R.S.O. 1990, c. L.7",
        "R.S.O. 1990, c. L.7",
    ),
    _statute(
        "partition-act",
        "90p04",
        "Partition Act, R.S.O. 1990, c. P.4",
        "R.S.O. 1990, c. P.4",
    ),
    _statute(
        "vendors-and-purchasers-act",
        "90v02",
        "Vendors and Purchasers Act, R.S.O. 1990, c. V.2",
        "R.S.O. 1990, c. V.2",
    ),
    _statute(
        "libel-and-slander-act",
        "90l12",
        "Libel and Slander Act, R.S.O. 1990, c. L.12",
        "R.S.O. 1990, c. L.12",
    ),
    _regulation(
        "oreg-210-19-crown-garnishment",
        "190210",
        "GARNISHMENT",
        "O. Reg. 210/19",
        "Crown Garnishment",
    ),
    _regulation(
        "oreg-814-21-mortgages-forms",
        "210814",
        "FORMS",
        "O. Reg. 814/21",
        "Mortgages Act Forms",
    ),
    _regulation(
        "oreg-811-21-estates-administration-forms",
        "210811",
        "FORMS",
        "O. Reg. 811/21",
        "Estates Administration Act Forms",
    ),
    _regulation(
        "oreg-346-18-human-trafficking-applications",
        "180346",
        "RESTRAINING ORDER APPLICATIONS AND APPEALS",
        "O. Reg. 346/18",
        "Human Trafficking Restraining Order Applications and Appeals",
    ),
    _regulation(
        "oreg-110-21-small-estates",
        "210110",
        "SMALL ESTATES",
        "O. Reg. 110/21",
        "Small Estates",
    ),
    _regulation(
        "oreg-54-95-succession-general",
        "950054",
        "GENERAL",
        "O. Reg. 54/95",
        "Succession Law Reform Act General Regulation",
    ),
    _regulation(
        "oreg-322-92-reciprocal-judgments",
        "920322",
        "APPLICATION OF ACT",
        "O. Reg. 322/92",
        "Reciprocal Enforcement of Judgments Application",
    ),
    _regulation(
        "oreg-563-20-contingency-fees",
        "200563",
        "CONTINGENCY FEE AGREEMENTS",
        "O. Reg. 563/20",
        "Contingency Fee Agreements",
    ),
    _regulation(
        "oreg-813-21-interprovincial-summonses-forms",
        "210813",
        "FORMS",
        "O. Reg. 813/21",
        "Interprovincial Summonses Act Forms",
    ),
    _regulation(
        "oreg-303-18-construction-forms",
        "180303",
        "FORMS",
        "O. Reg. 303/18",
        "Construction Act Forms",
    ),
    _regulation(
        "oreg-304-18-construction-general",
        "180304",
        "GENERAL",
        "O. Reg. 304/18",
        "Construction Act General Regulation",
    ),
    _regulation(
        "oreg-302-18-construction-actions",
        "180302",
        "PROCEDURES FOR ACTIONS UNDER PART VIII",
        "O. Reg. 302/18",
        "Construction Act Court Procedures",
    ),
    _regulation(
        "oreg-264-25-construction-adjudications",
        "250264",
        "ADJUDICATIONS UNDER PART II.1 OF THE ACT",
        "O. Reg. 264/25",
        "Construction Act Adjudications",
    ),
    _regulation(
        "oreg-384-25-construction-transition",
        "250384",
        "TRANSITIONAL MATTERS",
        "O. Reg. 384/25",
        "Construction Act Transitional Matters",
    ),
)


@dataclass(frozen=True, slots=True)
class _Profile:
    source_root: Path
    sources: tuple[LegislationSource, ...]
    manifest_path: str
    snapshot_official_pages: bool = False


_PROFILES = {
    "shared": _Profile(
        ROOT / "data" / "ontario" / "packages" / "shared-court-v1",
        _SHARED_SOURCES,
        "manifests/shared-court-legislation-sources-v1.json",
        snapshot_official_pages=True,
    ),
    "civil-shared": _Profile(
        ROOT / "data" / "ontario" / "packages" / "civil-shared-court-v1",
        _CIVIL_SHARED_SOURCES,
        "manifests/civil-shared-court-legislation-sources-v1.json",
        snapshot_official_pages=True,
    ),
    "civil-supporting": _Profile(
        ROOT / "data" / "ontario" / "packages" / "civil-shared-court-v1",
        _CIVIL_SUPPORTING_SOURCES,
        "manifests/civil-supporting-legislation-sources-v1.json",
        snapshot_official_pages=True,
    ),
    "civil-specialist": _Profile(
        ROOT / "data" / "ontario" / "packages" / "civil-specialist-v1",
        _SPECIALIST_SOURCES,
        "manifests/civil-specialist-legislation-sources-v1.json",
    ),
}


@dataclass(frozen=True, slots=True)
class _FetchedSources:
    api: tuple[SourceSnapshot, ...]
    pages: tuple[SourceSnapshot, ...]


def _fetch_sources(
    sources: tuple[LegislationSource, ...],
    *,
    snapshot_official_pages: bool,
) -> _FetchedSources:
    budget = SourceFetchBudget(
        max_requests=(
            (len(sources) + 1)
            * _API_POLICY.max_attempts
            * (_API_POLICY.max_redirects + 1)
            + len(sources)
            * snapshot_official_pages
            * _PAGE_POLICY.max_attempts
            * (_PAGE_POLICY.max_redirects + 1)
        ),
        max_bytes=512 * 1024 * 1024,
        timeout_seconds=900,
    )
    api_urls = (
        ELAWS_CURRENCY_URL,
        *(source.spec.identity.source_url for source in sources),
    )
    api = tuple(
        fetch_https_source(url, policy=_API_POLICY, budget=budget)
        for url in api_urls
    )
    pages = (
        tuple(
            fetch_https_source(
                str(source.spec.official_url),
                policy=_PAGE_POLICY,
                budget=budget,
            )
            for source in sources
        )
        if snapshot_official_pages
        else ()
    )
    if pages:
        for source, page in zip(sources, pages, strict=True):
            visible = html_text(parse_html(page.text))
            if (
                source.spec.identity.title not in visible
                or source.spec.identity.citation not in visible
            ):
                raise ValueError(
                    "official e-Laws page identity changed: "
                    f"{source.spec.authority_id}"
                )
    return _FetchedSources(api=api, pages=pages)


def _manifest(
    sources: tuple[LegislationSource, ...],
    snapshots: tuple[SourceSnapshot, ...],
    pages: tuple[SourceSnapshot, ...],
    files: dict[str, bytes],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    by_url = {snapshot.requested_url: snapshot for snapshot in snapshots}
    pages_by_url = {snapshot.requested_url: snapshot for snapshot in pages}
    records = []
    provision_count = 0
    for source in sources:
        authority = Authority.model_validate(yaml.safe_load(files[source.path]))
        snapshot = by_url[source.spec.identity.source_url]
        page = pages_by_url.get(str(source.spec.official_url))
        provision_count += len(authority.provisions)
        record = {
            "authority_id": authority.authority_id,
            "path": source.path,
            "url": snapshot.requested_url,
            "raw_sha256": snapshot.raw_sha256,
            "raw_bytes": snapshot.raw_byte_length,
            "provisions": len(authority.provisions),
        }
        if page is not None:
            record["official_page"] = {
                "requested_url": page.requested_url,
                "redirect_urls": list(page.redirect_urls),
                "final_url": page.final_url,
                "content_type": page.content_type,
                "visible_content_sha256": official_page_digest(page.text),
            }
        records.append(record)
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "currency": {
                "url": by_url[ELAWS_CURRENCY_URL].requested_url,
                "raw_sha256": by_url[ELAWS_CURRENCY_URL].raw_sha256,
                "raw_bytes": by_url[ELAWS_CURRENCY_URL].raw_byte_length,
            },
            "sources": records,
            "record_counts": {
                "authorities": len(records),
                "provisions": provision_count,
            },
        }
    ) + b"\n"


def _generated(
    profile: _Profile,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    snapshots = _fetch_sources(
        profile.sources,
        snapshot_official_pages=profile.snapshot_official_pages,
    )
    files = legislation_authority_files_for(
        profile.sources,
        snapshots.api,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    files[profile.manifest_path] = _manifest(
        profile.sources,
        snapshots.api,
        snapshots.pages,
        files,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return files


def _differences(source_root: Path, files: dict[str, bytes]) -> tuple[str, ...]:
    differences = []
    for relative, content in files.items():
        path = source_root / relative
        if not path.is_file():
            differences.append(f"missing generated file: {relative}")
        elif path.read_bytes() != content:
            differences.append(f"generated file differs: {relative}")
    return tuple(differences)


def _write(source_root: Path, files: Iterable[tuple[str, bytes]]) -> None:
    for relative, content in files:
        path = source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=tuple(_PROFILES), required=True)
    parser.add_argument("--source-root", type=Path)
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

    profile = _PROFILES[arguments.profile]
    source_root = arguments.source_root or profile.source_root
    files = _generated(
        profile,
        verified_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = _differences(source_root, files)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        _write(source_root, files.items())

    manifest = yaml.safe_load(files[profile.manifest_path])
    counts = manifest["record_counts"]
    print(
        f"{counts['authorities']} official authorities; "
        f"{counts['provisions']} structured provisions"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

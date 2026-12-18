"""Bind reviewed e-Laws statutes and regulations to authority files."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from ._authority_yaml import authority_yaml
from ._elaws import ELAWS_CURRENCY_URL, ElawsDocumentIdentity, read_elaws_document
from ._elaws_legislation import ElawsAuthoritySpec, build_elaws_authority
from ._source_fetch import SourceSnapshot
from .model import AuthorityKind, VerificationStatus


@dataclass(frozen=True, slots=True)
class LegislationSource:
    path: str
    spec: ElawsAuthoritySpec


def legislation_source(
    *,
    slug: str,
    alias: str,
    wire_title: str,
    citation: str,
    title: str,
    provision_slug: str | None = None,
    rules: bool = False,
    document_source: str | None = None,
) -> LegislationSource:
    statute = alias.startswith("statute/")
    document_id = alias.partition("/")[2]
    return LegislationSource(
        f"authorities/{slug}.yaml",
        ElawsAuthoritySpec(
            ElawsDocumentIdentity(
                alias,
                wire_title,
                citation,
                document_source or f"elaws/{document_id}_e.html",
                0 if statute else citation,
            ),
            f"authority.{slug}",
            f"provision.{provision_slug or slug}",
            (
                AuthorityKind.STATUTE
                if statute
                else AuthorityKind.RULES
                if rules
                else AuthorityKind.REGULATION
            ),
            title,
            "rule" if rules else "section",
        ),
    )


LEGISLATION_SOURCES = (
    legislation_source(
        slug="courts-of-justice-act",
        alias="statute/90c43",
        wire_title="Courts of Justice Act, R.S.O. 1990, c. C.43",
        citation="R.S.O. 1990, c. C.43",
        title="Courts of Justice Act",
    ),
    legislation_source(
        slug="evidence-act",
        alias="statute/90e23",
        wire_title="Evidence Act, R.S.O. 1990, c. E.23",
        citation="R.S.O. 1990, c. E.23",
        title="Evidence Act",
    ),
    legislation_source(
        slug="execution-act",
        alias="statute/90e24",
        wire_title="Execution Act, R.S.O. 1990, c. E.24",
        citation="R.S.O. 1990, c. E.24",
        title="Execution Act",
    ),
    legislation_source(
        slug="limitations-act-2002",
        alias="statute/02l24",
        wire_title="Limitations Act, 2002, S.O. 2002, c. 24, Sched. B",
        citation="S.O. 2002, c. 24, Sched. B",
        title="Limitations Act, 2002",
    ),
    legislation_source(
        slug="arbitration-act-1991",
        alias="statute/91a17",
        wire_title="Arbitration Act, 1991, S.O. 1991, c. 17",
        citation="S.O. 1991, c. 17",
        title="Arbitration Act, 1991",
    ),
    legislation_source(
        slug="personal-property-security-act",
        alias="statute/90p10",
        wire_title="Personal Property Security Act, R.S.O. 1990, c. P.10",
        citation="R.S.O. 1990, c. P.10",
        title="Personal Property Security Act",
    ),
    legislation_source(
        slug="class-proceedings-act-1992",
        alias="statute/92c06",
        wire_title="Class Proceedings Act, 1992, S.O. 1992, c. 6",
        citation="S.O. 1992, c. 6",
        title="Class Proceedings Act, 1992",
    ),
    legislation_source(
        slug="oreg-258-98-small-claims-court-rules",
        alias="regulation/980258",
        wire_title="RULES OF THE SMALL CLAIMS COURT",
        citation="O. Reg. 258/98",
        title="Rules of the Small Claims Court",
        provision_slug="oreg-258-98",
        rules=True,
    ),
    legislation_source(
        slug="oreg-626-00-small-claims-court-jurisdiction",
        alias="regulation/000626",
        wire_title="SMALL CLAIMS COURT JURISDICTION AND APPEAL LIMIT",
        citation="O. Reg. 626/00",
        title="Small Claims Court Jurisdiction and Appeal Limit",
        provision_slug="oreg-626-00",
    ),
    legislation_source(
        slug="oreg-657-05-exemptions",
        alias="regulation/050657",
        wire_title="EXEMPTIONS",
        citation="O. Reg. 657/05",
        title="Exemptions",
        provision_slug="oreg-657-05",
    ),
)

LEGISLATION_PATHS = tuple(source.path for source in LEGISLATION_SOURCES)
LEGISLATION_SOURCE_URLS = frozenset(
    {ELAWS_CURRENCY_URL, *(source.spec.identity.source_url for source in LEGISLATION_SOURCES)}
)


def legislation_authority_files(
    source_snapshots: tuple[SourceSnapshot, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    """Regenerate every authority byte-for-byte from one complete source set."""

    return legislation_authority_files_for(
        LEGISLATION_SOURCES,
        source_snapshots,
        verified_on=verified_on,
        verification_status=verification_status,
    )


def legislation_authority_files_for(
    sources: tuple[LegislationSource, ...],
    source_snapshots: tuple[SourceSnapshot, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    """Build one exact authority file for every supplied e-Laws source."""

    snapshots = {item.requested_url: item for item in source_snapshots}
    expected_urls = {
        ELAWS_CURRENCY_URL,
        *(source.spec.identity.source_url for source in sources),
    }
    if len(snapshots) != len(source_snapshots) or set(snapshots) != expected_urls:
        raise ValueError("legislation source snapshots are incomplete")
    currency = snapshots[ELAWS_CURRENCY_URL]
    files: dict[str, bytes] = {}
    for source in sources:
        document = read_elaws_document(
            snapshots[source.spec.identity.source_url],
            currency,
            expected=source.spec.identity,
        )
        authority = build_elaws_authority(
            document,
            source.spec,
            verified_on=verified_on,
            verification_status=verification_status,
        )
        files[source.path] = authority_yaml(authority).encode()
    return files


def validate_legislation_candidate_source(
    candidate_files: Mapping[str, bytes],
    source_snapshots: tuple[SourceSnapshot, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> None:
    """Require exact authority bytes regenerated from the supplied snapshots."""

    expected = legislation_authority_files(
        source_snapshots,
        verified_on=reviewed_on,
        verification_status=VerificationStatus(verification_status),
    )
    observed = {
        path: candidate_files[path]
        for path in LEGISLATION_PATHS
        if path in candidate_files
    }
    if observed != expected:
        raise ValueError(
            "candidate legislation differs from the supplied source snapshots"
        )

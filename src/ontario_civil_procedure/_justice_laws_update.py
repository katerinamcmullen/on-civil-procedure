"""Update a bounded family of authorities from federal Justice Laws."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath

import yaml

from ._artifacts import canonical_bytes
from ._authority_yaml import authority_yaml
from ._justice_laws import JusticeLawsAuthoritySpec, build_justice_laws_authority
from ._official_html import official_page_digest
from ._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from .model import Authority, AuthorityKind, VerificationStatus
from .source_update import GeneratedUpdate, run_generated_update

_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"laws-lois.justice.gc.ca"}),
    accepted_content_types=frozenset({"text/html", "text/xml"}),
    max_redirects=3,
    max_attempts=2,
    max_response_bytes=48_000_000,
)


@dataclass(frozen=True, slots=True)
class JusticeLawsSource:
    """One generated authority and its official Justice Laws identities."""

    path: str
    spec: JusticeLawsAuthoritySpec
    included_root_pinpoints: tuple[str, ...] = ()
    record_title: str | None = None

    def __post_init__(self) -> None:
        if len(self.included_root_pinpoints) != len(
            set(self.included_root_pinpoints)
        ):
            raise ValueError("Justice Laws source repeats an included root pinpoint")
        if any(not pinpoint.strip() for pinpoint in self.included_root_pinpoints):
            raise ValueError("Justice Laws source has an empty root pinpoint")
        if self.record_title is not None and not self.record_title.strip():
            raise ValueError("Justice Laws source has an empty record title")


@dataclass(frozen=True, slots=True)
class JusticeLawsFamily:
    """The small declaration needed to update one generated source family."""

    name: str
    default_source_root: Path
    manifest_path: str
    sources: tuple[JusticeLawsSource, ...]

    def __post_init__(self) -> None:
        if not self.name or not self.manifest_path or not self.sources:
            raise ValueError("Justice Laws family declaration is incomplete")
        paths = tuple(source.path for source in self.sources)
        urls = tuple(
            url
            for source in self.sources
            for url in (source.spec.index_url, source.spec.xml_url)
        )
        if len(set(paths)) != len(paths):
            raise ValueError("Justice Laws family has duplicate output paths")
        if len(set(urls)) != len(urls):
            raise ValueError("Justice Laws family has duplicate source URLs")


def justice_laws_source(
    slug: str,
    title: str,
    citation: str,
    index_url: str,
    xml_url: str,
    *,
    authority_kind: AuthorityKind,
    root_kind: str = "section",
    rule_query_prefixes: tuple[str, ...] = (),
    included_root_pinpoints: tuple[str, ...] = (),
    record_title: str | None = None,
) -> JusticeLawsSource:
    """Declare one conventional Justice Laws authority output."""

    return JusticeLawsSource(
        path=f"authorities/{slug}.yaml",
        spec=JusticeLawsAuthoritySpec(
            authority_id=f"authority.{slug}",
            provision_id_prefix=f"provision.{slug}",
            authority_kind=authority_kind,
            title=title,
            citation=citation,
            index_url=index_url,
            xml_url=xml_url,
            root_kind="rule" if root_kind == "rule" else "section",
            rule_query_prefixes=rule_query_prefixes,
        ),
        included_root_pinpoints=included_root_pinpoints,
        record_title=record_title,
    )


def run_justice_laws_update(
    family: JusticeLawsFamily,
    argv: list[str] | None = None,
) -> int:
    """Run the conventional write-or-check CLI for one declared family."""

    def build(
        source_root: Path,
        verified_on: date,
        verification_status: VerificationStatus,
    ) -> GeneratedUpdate:
        files = _generated(
            family,
            verified_on=verified_on,
            verification_status=verification_status,
        )
        manifest = yaml.safe_load(files[family.manifest_path])
        counts = manifest["record_counts"]
        return GeneratedUpdate(
            files=tuple(files.items()),
            ownership_manifest=family.manifest_path,
            legacy_owned_paths=_owned_authority_paths(
                source_root / family.manifest_path
            ),
            summary=(
                f"{counts['authorities']} official authorities; "
                f"{counts['provisions']} structured provisions"
            ),
        )

    return run_generated_update(
        argv,
        default_source_root=family.default_source_root,
        build=build,
    )


def _fetch_sources(family: JusticeLawsFamily) -> tuple[SourceSnapshot, ...]:
    budget = SourceFetchBudget(
        max_requests=len(family.sources) * 4 * _POLICY.max_attempts,
        max_bytes=max(128 * 1024 * 1024, len(family.sources) * 48_000_000),
        timeout_seconds=600,
    )
    return tuple(
        fetch_https_source(url, policy=_POLICY, budget=budget)
        for source in family.sources
        for url in (source.spec.index_url, source.spec.xml_url)
    )


def _generated(
    family: JusticeLawsFamily,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    snapshots = _fetch_sources(family)
    by_url = {snapshot.requested_url: snapshot for snapshot in snapshots}
    expected_urls = {
        url
        for source in family.sources
        for url in (source.spec.index_url, source.spec.xml_url)
    }
    if len(by_url) != len(snapshots) or set(by_url) != expected_urls:
        raise RuntimeError(f"{family.name} source snapshots are incomplete")

    files: dict[str, bytes] = {}
    records: list[dict[str, object]] = []
    provision_count = 0
    for source in family.sources:
        index = by_url[source.spec.index_url]
        xml = by_url[source.spec.xml_url]
        authority = build_justice_laws_authority(
            index,
            xml,
            source.spec,
            verified_on=verified_on,
            verification_status=verification_status,
        )
        authority = _bounded_authority(authority, source)
        files[source.path] = authority_yaml(authority).encode()
        provision_count += len(authority.provisions)
        record: dict[str, object] = {
            "authority_id": authority.authority_id,
            "path": source.path,
            "index": {
                "requested_url": index.requested_url,
                "redirect_urls": list(index.redirect_urls),
                "final_url": index.final_url,
                "content_type": index.content_type,
                "official_page_sha256": official_page_digest(index.text),
            },
            "xml": xml.provenance_value(),
            "provisions": len(authority.provisions),
        }
        if source.included_root_pinpoints:
            record["included_root_pinpoints"] = list(
                source.included_root_pinpoints
            )
        records.append(record)
    files[family.manifest_path] = canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "sources": records,
            "record_counts": {
                "authorities": len(records),
                "provisions": provision_count,
            },
        }
    ) + b"\n"
    return files


def _bounded_authority(
    authority: Authority,
    source: JusticeLawsSource,
) -> Authority:
    requested = frozenset(source.included_root_pinpoints)
    if not requested:
        if source.record_title is None:
            return authority
        return authority.model_copy(update={"title": source.record_title})

    roots = {
        provision.pinpoint: provision.provision_id
        for provision in authority.provisions
        if provision.parent_provision_id is None
    }
    missing = requested - roots.keys()
    if missing:
        raise ValueError(
            "Justice Laws selected roots are missing: " + ", ".join(sorted(missing))
        )
    selected_ids = {roots[pinpoint] for pinpoint in requested}
    provisions = []
    for provision in authority.provisions:
        if (
            provision.provision_id in selected_ids
            or provision.parent_provision_id in selected_ids
        ):
            provisions.append(provision)
            selected_ids.add(provision.provision_id)
    if not provisions:
        raise ValueError("Justice Laws source selection has no provisions")
    return authority.model_copy(
        update={
            "title": source.record_title or authority.title,
            "provisions": tuple(provisions),
        }
    )


def _owned_authority_paths(manifest_path: Path) -> tuple[str, ...]:
    if manifest_path.is_symlink():
        raise RuntimeError("existing Justice Laws manifest is not a regular file")
    if not manifest_path.exists():
        return ()
    if not manifest_path.is_file():
        raise RuntimeError("existing Justice Laws manifest is not a regular file")
    try:
        manifest = yaml.safe_load(manifest_path.read_bytes())
        sources = manifest["sources"]
    except (OSError, KeyError, TypeError, yaml.YAMLError) as error:
        raise RuntimeError("existing Justice Laws manifest is invalid") from error
    if not isinstance(sources, list):
        raise RuntimeError("existing Justice Laws manifest is invalid")

    owned = []
    for source in sources:
        value = source.get("path") if isinstance(source, dict) else None
        if not isinstance(value, str):
            raise RuntimeError("existing Justice Laws manifest is invalid")
        relative = PurePosixPath(value)
        if (
            relative.is_absolute()
            or relative.as_posix() != value
            or len(relative.parts) != 2
            or relative.parts[0] != "authorities"
            or relative.suffix != ".yaml"
            or "\\" in value
            or ":" in value
        ):
            raise RuntimeError("existing Justice Laws manifest has an unsafe path")
        owned.append(value)
    if len(owned) != len(set(owned)):
        raise RuntimeError("existing Justice Laws manifest has duplicate paths")
    return tuple(owned)

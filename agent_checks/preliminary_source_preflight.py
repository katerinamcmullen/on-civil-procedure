"""Verify that holdout authorities still match accepted official snapshots."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ontario_civil_procedure._elaws import (
    ELAWS_FAMILY_RULES_IDENTITY,
    ELAWS_RULES_IDENTITY,
)
from ontario_civil_procedure._official_html import official_page_digest
from ontario_civil_procedure.model import CompiledRelease

from .answer_holdout import AnswerHoldout
from .mcp_web_comparison import (
    OfficialPageSnapshot,
    OfficialRawSnapshot,
    _fetch_official_raw_with_retry,
    _fetch_official_text_with_retry,
    _official_raw_budget,
    _read_live_rules_catalog,
)
from .source_snapshots import (
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_URL,
    RULES_CATALOG_SHA256,
    RULES_CONTENT_SHA256,
)


def verify_live_holdout_sources(
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
    additional_provision_ids: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Refuse a comparison when a cited authority has drifted or is unbound."""

    authority_ids = _required_authorities(holdout, releases)
    provision_ids: dict[str, set[str]] = defaultdict(set)
    for case in holdout.cases:
        provision_ids[case.coverage_stratum].update(case.required_provision_ids)
    for stratum, values in (additional_provision_ids or {}).items():
        provision_ids[stratum].update(values)
        provisions = {
            str(p.provision_id): p for a in releases[stratum].authorities
            for p in a.provisions
        }
        authority_ids.setdefault(stratum, set()).update(
            str(provisions[value].authority_id) for value in values
        )
    raw, pages, rules, covered = _accepted_snapshots(authority_ids, releases, provision_ids)
    missing = {
        (stratum, authority_id)
        for stratum, values in authority_ids.items()
        for authority_id in values
        if (stratum, authority_id) not in covered
    }
    if missing:
        rendered = ", ".join(f"{stratum}/{authority}" for stratum, authority in missing)
        raise ValueError(f"holdout authorities have no live source preflight: {rendered}")

    for identity, expected_catalog, expected_content in rules:
        live = _read_live_rules_catalog(identity)
        if live.digest != expected_catalog and live.content_digest != expected_content:
            raise ValueError(
                f"official Rules source drifted for {identity.alias}; refresh the release"
            )

    for page_expected in pages:
        page_observed = official_page_digest(
            _fetch_official_text_with_retry(page_expected.url)
        )
        if page_observed != page_expected.content_sha256:
            raise ValueError(
                f"official page drifted for {page_expected.url}; refresh the release"
            )

    budget = _official_raw_budget(len(raw)) if raw else None
    for raw_expected in raw:
        assert budget is not None
        raw_observed = _fetch_official_raw_with_retry(raw_expected, budget=budget)
        if (
            raw_observed.content_type != raw_expected.content_type
            or raw_observed.raw_sha256 != raw_expected.raw_sha256
        ):
            raise ValueError(
                f"official raw source drifted for {raw_expected.url}; refresh the release"
            )

    return {
        "verified_against_live_official_sources": True,
        "authorities": {
            stratum: sorted(values) for stratum, values in sorted(authority_ids.items())
        },
        "rules": [
            {
                "source_alias": identity.alias,
                "catalog_sha256": catalog,
                "content_sha256": content,
            }
            for identity, catalog, content in rules
        ],
        "official_pages": [
            {"url": item.url, "content_sha256": item.content_sha256}
            for item in pages
        ],
        "official_raw_sources": [
            {
                "url": item.url,
                "content_type": item.content_type,
                "raw_sha256": item.raw_sha256,
            }
            for item in raw
        ],
    }


def _required_authorities(
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
) -> dict[str, set[str]]:
    required: dict[str, set[str]] = defaultdict(set)
    for case in holdout.cases:
        provisions = {
            provision.provision_id: provision
            for authority in releases[case.coverage_stratum].authorities
            for provision in authority.provisions
        }
        required[case.coverage_stratum].update(
            str(provisions[provision_id].authority_id)
            for provision_id in case.required_provision_ids
        )
    return dict(required)


def _accepted_snapshots(
    authority_ids: dict[str, set[str]],
    releases: dict[str, CompiledRelease],
    provision_ids: dict[str, set[str]] | None = None,
) -> tuple[
    tuple[OfficialRawSnapshot, ...],
    tuple[OfficialPageSnapshot, ...],
    tuple[tuple[Any, str, str], ...],
    set[tuple[str, str]],
]:
    # These benchmark modules are the reviewed binding between release authorities
    # and exact official-source snapshots. Import lazily so ordinary unit tests do
    # not compile every release merely by importing the answer runner.
    from .operational_research_benchmark import _operational_page_snapshots

    operational_pages = _operational_page_snapshots()

    raw: set[OfficialRawSnapshot] = set()
    pages: set[OfficialPageSnapshot] = set()
    rules = []
    covered: set[tuple[str, str]] = set()
    authorities = {
        stratum: {str(item.authority_id): item for item in release.authorities}
        for stratum, release in releases.items()
    }

    for stratum, values in authority_ids.items():
        for authority_id in values:
            authority = authorities[stratum][authority_id]
            url = str(authority.official_url)
            key = (stratum, authority_id)
            if stratum == "ontario_civil":
                from . import civil_research_benchmark as civil

                if authority_id == "authority.rules-of-civil-procedure":
                    rules.append(
                        (
                            ELAWS_RULES_IDENTITY,
                            RULES_CATALOG_SHA256,
                            RULES_CONTENT_SHA256,
                        )
                    )
                    covered.add(key)
                elif authority_id in civil._AUTHORITY_RAW_SNAPSHOTS:
                    raw.add(civil._AUTHORITY_RAW_SNAPSHOTS[authority_id])
                    covered.add(key)
                elif authority_id in civil._AUTHORITY_PAGE_SNAPSHOTS:
                    pages.add(civil._AUTHORITY_PAGE_SNAPSHOTS[authority_id])
                    covered.add(key)
                elif url == PROVINCIAL_PRACTICE_DIRECTION_URL:
                    pages.add(OfficialPageSnapshot(
                        url, PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
                    ))
                    covered.add(key)
                elif url in operational_pages:
                    pages.add(OfficialPageSnapshot(url, operational_pages[url]))
                    covered.add(key)
                else:
                    selected = [
                        p for p in authority.provisions
                        if str(p.provision_id) in (provision_ids or {}).get(stratum, set())
                    ]
                    documents = {
                        civil._DOCUMENT_SNAPSHOTS[document_key]
                        for p in selected if p.official_locator is not None
                        if (document_key := civil._url_key(str(p.official_locator)))
                        in civil._DOCUMENT_SNAPSHOTS
                    }
                    if selected and all(
                        p.official_locator is not None
                        and civil._url_key(str(p.official_locator)) in civil._DOCUMENT_SNAPSHOTS
                        for p in selected
                    ):
                        raw.update(documents)
                        # A current form also depends on its catalogue still
                        # identifying the accepted version.
                        for path in civil._FORM_SOURCE_MANIFESTS:
                            for source in civil._manifest(path).get("sources", []):
                                if source.get("catalog_url") == url:
                                    raw.add(OfficialRawSnapshot(
                                        url, "text/html", source["catalog_sha256"],
                                    ))
                        covered.add(key)
            elif stratum == "ontario_family":
                from . import family_research_benchmark as family

                if authority_id == "authority.family-law-rules":
                    rules.append(
                        (
                            ELAWS_FAMILY_RULES_IDENTITY,
                            family._RULES_CATALOG_SHA256,
                            family._RULES_CONTENT_SHA256,
                        )
                    )
                    covered.add(key)
            elif stratum == "ontario_criminal":
                from . import criminal_research_benchmark as criminal

                snapshots = criminal._raw_snapshots_for_url(url)
                page_snapshots = criminal._page_snapshots_for_url(url)
                raw.update(snapshots)
                pages.update(page_snapshots)
                if snapshots or page_snapshots:
                    covered.add(key)
            elif stratum in {"federal_courts", "federal_immigration"}:
                from . import federal_research_benchmark as federal

                snapshots = federal._raw_snapshots_for_url(url)
                page_snapshots = federal._page_snapshots_for_url(url)
                raw.update(snapshots)
                pages.update(page_snapshots)
                if snapshots or page_snapshots:
                    covered.add(key)

    return (
        tuple(sorted(raw, key=lambda item: item.url)),
        tuple(sorted(pages, key=lambda item: item.url)),
        tuple(sorted(rules, key=lambda item: item[0].alias)),
        covered,
    )

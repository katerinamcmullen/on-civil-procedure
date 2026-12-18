"""Fetch deterministic Ontario civil forms and scheduling source catalogs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import yaml

from ontario_civil_procedure._court_forms import parse_court_form_catalog
from ontario_civil_procedure._elaws import (
    ELAWS_CURRENCY_URL,
    ELAWS_FEES_IDENTITY,
    ELAWS_FEES_URL,
    read_elaws_document,
)
from ontario_civil_procedure._fee_catalog import (
    FEES_URL,
    fee_authority,
    parse_fee_catalog,
)
from ontario_civil_procedure._official_html import (
    GuidanceSection as _GuidanceSection,
)
from ontario_civil_procedure._official_html import (
    HtmlNode as _Node,
)
from ontario_civil_procedure._official_html import (
    chunk_section as _chunk_section,
)
from ontario_civil_procedure._official_html import (
    classes as _classes,
)
from ontario_civil_procedure._official_html import (
    direct_nodes as _direct_nodes,
)
from ontario_civil_procedure._official_html import (
    first_descendant as _first_descendant,
)
from ontario_civil_procedure._official_html import (
    nodes as _nodes,
)
from ontario_civil_procedure._official_html import official_page_digest
from ontario_civil_procedure._official_html import (
    parse_html as _parse_html,
)
from ontario_civil_procedure._official_html import (
    parse_ontario_guidance_sections as _parse_ontario_guidance_sections,
)
from ontario_civil_procedure._official_html import (
    rich_text as _rich_text,
)
from ontario_civil_procedure._official_html import (
    slug as _slug,
)
from ontario_civil_procedure._official_html import (
    text as _text,
)
from ontario_civil_procedure._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from ontario_civil_procedure._source_review import stage_source_proposal
from ontario_civil_procedure.model import VerificationStatus

FORMS_URL = "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
LOCATIONS_URL = "https://www.ontariocourts.ca/scj/court-locations/all-court-locations/"
CALENDLY_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
    "how-to-use-calendly/judicial-regions-and-court-locations-using-calendly-2/"
)
FILING_URL = (
    "https://www.ontario.ca/page/file-civil-or-divisional-court-documents-online"
)
FEE_WAIVER_URL = "https://www.ontario.ca/page/have-your-court-fees-waived"
CASE_CENTER_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/case-center/"
)
CASE_CENTER_URLS = (
    CASE_CENTER_URL,
    CASE_CENTER_URL + "requirements-for-uploading/",
    CASE_CENTER_URL + "accessing-your-case/",
    CASE_CENTER_URL + "how-to-organize-upload-documents/",
    CASE_CENTER_URL + "how-to-use-case-center-effectively-during-your-appearance/",
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"
OFFICIAL_SOURCE_HOSTS = frozenset(
    {
        "ontariocourtforms.on.ca",
        "www.ontario.ca",
        "www.ontariocourts.ca",
    }
)
GUIDANCE_SOURCE_URLS = (
    FILING_URL,
    FEE_WAIVER_URL,
    *CASE_CENTER_URLS,
    ELAWS_FEES_URL,
    ELAWS_CURRENCY_URL,
)
FIXED_SOURCE_URLS = (
    FORMS_URL,
    LOCATIONS_URL,
    CALENDLY_URL,
    *GUIDANCE_SOURCE_URLS,
)
SOURCE_FETCH_POLICY = SourceFetchPolicy(
    allowed_hosts=OFFICIAL_SOURCE_HOSTS,
    max_redirects=3,
    max_attempts=2,
)
ELAWS_FETCH_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
)
ELAWS_SOURCE_URLS = frozenset({ELAWS_FEES_URL, ELAWS_CURRENCY_URL})
MAX_LOCATION_SOURCE_COUNT = 100
MAX_SOURCE_COUNT = len(FIXED_SOURCE_URLS) + MAX_LOCATION_SOURCE_COUNT
SOURCE_FETCH_REQUEST_LIMIT = MAX_SOURCE_COUNT * max(
    SOURCE_FETCH_POLICY.max_attempts * (SOURCE_FETCH_POLICY.max_redirects + 1),
    ELAWS_FETCH_POLICY.max_attempts * (ELAWS_FETCH_POLICY.max_redirects + 1),
)
SOURCE_FETCH_BYTE_LIMIT = 256 * 1024 * 1024
SOURCE_FETCH_TIMEOUT_SECONDS = 600.0

_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


@dataclass(frozen=True)
class _Download:
    format: str
    url: str


@dataclass(frozen=True)
class _FormRow:
    number: str
    title: str
    version_date: date
    effective_date: date
    downloads: tuple[_Download, ...]
    future: bool


@dataclass(frozen=True)
class _LocationSource:
    region: str
    location: str
    url: str


@dataclass(frozen=True)
class _SchedulingRow:
    region: str
    location: str
    event: str
    contact: str
    details: tuple[tuple[str, str], ...]
    url: str


@dataclass(frozen=True)
class _CalendlyRow:
    region: str
    location: str
    event: str
    url: str


@dataclass(frozen=True)
class _GeneratedCatalogs:
    files: tuple[tuple[str, bytes], ...]
    source_snapshots: tuple[SourceSnapshot, ...]
    summary: str


@dataclass(frozen=True)
class _ExpectedCounts:
    forms: int
    locations: int
    scheduling_pages: int
    scheduling_rows: int
    calendly_rows: int
    filing_sections: int
    fee_waiver_sections: int
    case_center_sections: int
    fee_provisions: int


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


def _direct_cells(row: _Node) -> tuple[_Node, ...]:
    return tuple(
        child
        for child in row.children
        if isinstance(child, _Node) and child.tag in {"td", "th"}
    )


def _absolute_https(base: str, href: str) -> str:
    absolute = urljoin(base, href.strip())
    if urlparse(absolute).scheme != "https":
        raise ValueError(f"official catalog link is not HTTPS: {absolute}")
    return absolute


def _english_date(value: str) -> date:
    matched = re.fullmatch(
        r"([A-Za-z]+)\.?\s+(\d{1,2}),\s+(\d{4})",
        value.strip(),
    )
    if matched is None:
        raise ValueError(f"unexpected English date: {value!r}")
    month_name, day, year = matched.groups()
    month = _MONTHS.get(month_name.casefold())
    if month is None:
        raise ValueError(f"unexpected English month: {month_name!r}")
    return date(int(year), month, int(day))


def _text_digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _visible_digest(html: str) -> str:
    return official_page_digest(html)


def _source_updated(html: str) -> date:
    visible = _text(_parse_html(html))
    matched = re.search(
        r"\bUpdated:\s*([A-Z][A-Za-z]+\.?\s+\d{1,2},\s+\d{4})",
        visible,
    )
    if matched is None:
        raise ValueError("official guidance page has no Updated date")
    return _english_date(matched.group(1))


def _parse_case_center_sections(
    html: str,
    *,
    url: str,
) -> tuple[_GuidanceSection, ...]:
    root = _parse_html(html)
    page_heading = next(
        (
            _text(node)
            for node in _nodes(root, tag="h1")
            if _text(node) != "Ontario Superior Court of Justice"
        ),
        None,
    )
    if page_heading is None:
        raise ValueError(f"Case Center page heading was not found: {url}")
    sections: list[_GuidanceSection] = []
    introduction = _first_descendant(root, class_name="section-content")
    if introduction is None:
        raise ValueError(f"Case Center introduction was not found: {url}")
    intro_block = _first_descendant(introduction, class_name="lc-block")
    intro_text = _rich_text(intro_block or introduction, base_url=url)
    if intro_text:
        sections.append(
            _GuidanceSection(
                path=(page_heading, "Overview"),
                fragments=(intro_text,),
                url=url,
            )
        )

    region_spans = tuple(
        node
        for node in _nodes(root, tag="span")
        if re.fullmatch(r"Collapse\d+", node.attrs.get("id", ""))
    )
    for span in region_spans:
        heading_node = _first_descendant(
            span,
            class_name="collapse-text-wrapper",
        )
        if heading_node is None:
            raise ValueError(f"Case Center accordion has no heading: {url}")
        heading = _text(heading_node)
        if heading.casefold().startswith("criminal "):
            continue
        href = span.attrs.get("href", "")
        if not href.startswith("#"):
            raise ValueError(f"Case Center accordion has no target: {heading}")
        body = _first_descendant(root, node_id=href[1:])
        if body is None:
            raise ValueError(f"Case Center accordion body was not found: {heading}")
        accordion = _first_descendant(body, class_name="accordion-body") or body
        fragments = tuple(
            rendered
            for child in _direct_nodes(accordion)
            if (rendered := _rich_text(child, base_url=url))
        )
        if not fragments:
            raise ValueError(f"Case Center accordion is empty: {heading}")
        sections.append(
            _GuidanceSection(
                path=(page_heading, heading),
                fragments=fragments,
                url=f"{url}{href}",
            )
        )
    return tuple(sections)


def _parse_forms(html: str) -> tuple[_FormRow, ...]:
    rows = parse_court_form_catalog(html, source_url=FORMS_URL)
    if any(
        row.version_date is None or row.effective_date is None for row in rows
    ):
        raise ValueError("Rules of Civil Procedure form has no exact dated version")
    return tuple(
        _FormRow(
            number=row.number,
            title=row.title,
            version_date=row.version_date,
            effective_date=row.effective_date,
            downloads=tuple(
                _Download(download.format, download.url)
                for download in row.downloads
            ),
            future=row.future,
        )
        for row in rows
        if row.version_date is not None and row.effective_date is not None
    )


def _region_for_location(link: _Node) -> str:
    ancestor = link.parent
    while ancestor is not None and "card" not in _classes(ancestor):
        ancestor = ancestor.parent
    if ancestor is None:
        raise ValueError(f"location has no region card: {_text(link)}")
    heading = _first_descendant(ancestor, tag="p", class_name="card-title")
    if heading is None:
        raise ValueError(f"location has no region heading: {_text(link)}")
    return _text(heading)


def _parse_locations(html: str) -> tuple[_LocationSource, ...]:
    root = _parse_html(html)
    locations: list[_LocationSource] = []
    for link in _nodes(root, tag="a"):
        if "locations" not in _classes(link):
            continue
        href = link.attrs.get("href")
        if not href:
            raise ValueError(f"court location has no URL: {_text(link)}")
        locations.append(
            _LocationSource(
                region=_region_for_location(link),
                location=_text(link),
                url=_absolute_https(LOCATIONS_URL, href),
            )
        )
    urls = tuple(location.url for location in locations)
    if len(urls) != len(set(urls)):
        raise ValueError("court location index contains duplicate URLs")
    return tuple(locations)


def _parse_civil_schedule(
    source: _LocationSource,
    html: str,
) -> tuple[_SchedulingRow, ...]:
    root = _parse_html(html)
    pane = _first_descendant(root, node_id="ex1-tabs-1")
    if pane is None:
        return ()
    tables = tuple(
        table
        for table in _nodes(pane, tag="table")
        if (
            (caption := _first_descendant(table, tag="caption")) is not None
            and _text(caption).casefold() == "civil scheduling events"
        )
    )
    if not tables:
        return ()
    if len(tables) != 1:
        raise ValueError(
            f"multiple civil scheduling tables found for {source.location}"
        )
    table = tables[0]
    header_row = _first_descendant(table, tag="tr")
    if header_row is None:
        raise ValueError(f"civil scheduling table has no header: {source.location}")
    headers = tuple(_text(cell) for cell in _direct_cells(header_row))
    if headers[:2] != ("Court Event", "Contact Email"):
        raise ValueError(
            f"unexpected civil scheduling headers for {source.location}: {headers!r}"
        )
    if len(headers) < 2:
        raise ValueError(
            f"unexpected civil scheduling column count for {source.location}"
        )
    if len(headers) != len(set(headers)):
        raise ValueError(f"duplicate scheduling headers for {source.location}")

    rows: list[_SchedulingRow] = []
    for table_row in _nodes(table, tag="tr"):
        cells = _direct_cells(table_row)
        if not cells or cells[0].tag != "td":
            continue
        if len(cells) != len(headers):
            raise ValueError(
                f"civil scheduling row has wrong column count for {source.location}"
            )
        event = _text(cells[0])
        contact = _text(cells[1])
        if not event or not contact:
            raise ValueError(f"empty civil scheduling row for {source.location}")
        rows.append(
            _SchedulingRow(
                region=source.region,
                location=source.location,
                event=event,
                contact=contact,
                details=tuple(
                    (header, _text(cell))
                    for header, cell in zip(headers[2:], cells[2:], strict=True)
                    if _text(cell)
                ),
                url=source.url,
            )
        )
    return tuple(rows)


def _parse_calendly(html: str) -> tuple[_CalendlyRow, ...]:
    root = _parse_html(html)
    rows: list[_CalendlyRow] = []
    region_spans = tuple(
        node
        for node in _nodes(root, tag="span")
        if re.fullmatch(r"Collapse\d+", node.attrs.get("id", ""))
    )
    if not region_spans:
        raise ValueError("Calendly region accordions were not found")
    for span in region_spans:
        region_heading = _first_descendant(
            span,
            class_name="collapse-text-wrapper",
        )
        if region_heading is None:
            raise ValueError("Calendly region has no heading")
        region = _text(region_heading)
        href = span.attrs.get("href", "")
        if not href.startswith("#"):
            raise ValueError(f"Calendly region has no target: {region}")
        body = _first_descendant(root, node_id=href[1:])
        if body is None:
            raise ValueError(f"Calendly region has no body: {region}")
        location: str | None = None
        for node in _nodes(body):
            if node.tag == "p":
                strong = _first_descendant(node, tag="strong")
                if strong is not None:
                    location = _text(strong).rstrip(":")
            if node.tag != "li":
                continue
            link = _first_descendant(node, tag="a")
            if link is None:
                continue
            event = _text(link)
            if not event.casefold().startswith(("civil ", "estates ")):
                continue
            if location is None:
                raise ValueError(f"Calendly event has no location: {event}")
            link_href = link.attrs.get("href")
            if not link_href:
                raise ValueError(f"Calendly event has no URL: {event}")
            rows.append(
                _CalendlyRow(
                    region=region,
                    location=location,
                    event=event,
                    url=_absolute_https(CALENDLY_URL, link_href),
                )
            )
    keys = tuple((row.region, row.location, row.event, row.url) for row in rows)
    if len(keys) != len(set(keys)):
        raise ValueError("Calendly directory contains duplicate civil/estates rows")
    return tuple(rows)


def _unique_id(prefix: str, value: str, used: set[str]) -> str:
    base = f"{prefix}.{_slug(value)}"
    candidate = base
    ordinal = 2
    while candidate in used:
        candidate = f"{base}-{ordinal}"
        ordinal += 1
    used.add(candidate)
    return candidate


def _provision(
    *,
    provision_id: str,
    authority_id: str,
    pinpoint: str,
    text: str,
    official_locator: str,
    reviewed_on: date,
    verification_status: str,
    effective_on: date | None = None,
    as_of_date: date | None = None,
) -> dict[str, object]:
    value: dict[str, object] = {
        "provision_id": provision_id,
        "authority_id": authority_id,
        "pinpoint": pinpoint,
        "text": text,
        "text_sha256": _text_digest(text),
        "official_locator": official_locator,
        "as_of_date": as_of_date or reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": official_locator,
    }
    if effective_on is not None:
        value["effective_on"] = effective_on
    return value


def _locator_provision(
    *,
    provision_id: str,
    authority_id: str,
    pinpoint: str,
    official_locator: str,
    as_of_date: date,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    return {
        "provision_id": provision_id,
        "authority_id": authority_id,
        "pinpoint": pinpoint,
        "official_locator": official_locator,
        "as_of_date": as_of_date,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": urldefrag(official_locator).url,
    }


def _authority(
    *,
    authority_id: str,
    prefix: str,
    kind: str,
    title: str,
    citation: str,
    official_url: str,
    provisions: list[dict[str, object]],
    reviewed_on: date,
    verification_status: str,
    as_of_date: date | None = None,
) -> dict[str, object]:
    return {
        "authority_id": authority_id,
        "provision_id_prefix": prefix,
        "authority_kind": kind,
        "title": title,
        "citation": citation,
        "official_url": official_url,
        "provisions": provisions,
        "as_of_date": as_of_date or reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": official_url,
    }


def _forms_authority(
    rows: tuple[_FormRow, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-rules-civil-forms-catalog"
    current_by_number: dict[str, _FormRow] = {}
    for number in {row.number for row in rows}:
        effective_rows = tuple(
            row
            for row in rows
            if row.number == number
            and not row.future
            and row.effective_date <= reviewed_on
        )
        if effective_rows:
            current_by_number[number] = max(
                effective_rows,
                key=lambda row: (row.effective_date, row.version_date),
            )
    provisions: list[dict[str, object]] = []
    used: set[str] = set()
    for row in rows:
        if row.future:
            if row.effective_date <= reviewed_on:
                raise ValueError(
                    f"Form {row.number} is marked future after its effective date"
                )
            status = (
                "Not yet effective; do not use before "
                f"{row.effective_date.isoformat()}."
            )
        elif row.effective_date > reviewed_on:
            raise ValueError(
                f"Form {row.number} is not marked future before its effective date"
            )
        elif current_by_number.get(row.number) == row:
            status = "Current listed version."
        else:
            status = "Earlier listed version; a later effective version is also listed."
        downloads = "; ".join(
            f"{download.format}: {download.url}" for download in row.downloads
        )
        text = (
            f"Form {row.number}: {row.title}. Version date: "
            f"{row.version_date.isoformat()}. Effective date: "
            f"{row.effective_date.isoformat()}. {status} Official downloads: "
            f"{downloads}."
        )
        provision_id = _unique_id(
            "provision.ontario-civil-form",
            f"{row.number}-{row.version_date.isoformat()}",
            used,
        )
        provisions.append(
            _provision(
                provision_id=provision_id,
                authority_id=authority_id,
                pinpoint=(
                    f"Form {row.number} — {row.title} — version "
                    f"{row.version_date.isoformat()}"
                ),
                text=text,
                official_locator=FORMS_URL,
                reviewed_on=reviewed_on,
                verification_status=verification_status,
                effective_on=row.effective_date,
            )
        )
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-civil-form",
        kind="court_form_instructions",
        title="Rules of Civil Procedure Forms catalogue",
        citation="Ontario Court Services, Rules of Civil Procedure Forms",
        official_url=FORMS_URL,
        provisions=provisions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )


def _scheduling_authority(
    rows: tuple[_SchedulingRow, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-scj-civil-scheduling-directory"
    provisions: list[dict[str, object]] = []
    used: set[str] = set()
    for row in rows:
        details = "".join(f" {heading}: {value}." for heading, value in row.details)
        text = (
            f"{row.region} Region. {row.location}. Civil scheduling event: "
            f"{row.event}. Contact email: {row.contact}.{details}"
        )
        provision_id = _unique_id(
            "provision.ontario-civil-scheduling",
            f"{urlparse(row.url).path}-{row.event}",
            used,
        )
        provisions.append(
            _provision(
                provision_id=provision_id,
                authority_id=authority_id,
                pinpoint=f"{row.location} — Civil Scheduling Events — {row.event}",
                text=text,
                official_locator=row.url,
                reviewed_on=reviewed_on,
                verification_status=verification_status,
            )
        )
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-civil-scheduling",
        kind="court_guidance",
        title="Superior Court civil scheduling contact directory",
        citation="Ontario Superior Court of Justice, Court Locations & Scheduling",
        official_url=LOCATIONS_URL,
        provisions=provisions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )


def _calendly_authority(
    rows: tuple[_CalendlyRow, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-scj-civil-estates-calendly-directory"
    provisions: list[dict[str, object]] = []
    used: set[str] = set()
    for row in rows:
        text = (
            f"{row.region}. {row.location}. Calendly event: {row.event}. "
            f"Official booking link: {row.url}."
        )
        provision_id = _unique_id(
            "provision.ontario-civil-calendly",
            f"{row.region}-{row.location}-{row.event}",
            used,
        )
        provisions.append(
            _provision(
                provision_id=provision_id,
                authority_id=authority_id,
                pinpoint=f"{row.region} — {row.location} — {row.event}",
                text=text,
                official_locator=CALENDLY_URL,
                reviewed_on=reviewed_on,
                verification_status=verification_status,
            )
        )
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-civil-calendly",
        kind="court_guidance",
        title="Superior Court civil and estates Calendly directory",
        citation=(
            "Ontario Superior Court of Justice, Judicial Regions and Court "
            "Locations Using Calendly"
        ),
        official_url=CALENDLY_URL,
        provisions=provisions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )


def _section_provisions(
    sections: tuple[_GuidanceSection, ...],
    *,
    authority_id: str,
    prefix: str,
    as_of_date: date,
    reviewed_on: date,
    verification_status: str,
) -> list[dict[str, object]]:
    provisions: list[dict[str, object]] = []
    used: set[str] = set()
    for original in sections:
        for section in _chunk_section(original):
            text = "\n".join(section.fragments)
            provision_id = _unique_id(prefix, "-".join(section.path), used)
            provisions.append(
                _provision(
                    provision_id=provision_id,
                    authority_id=authority_id,
                    pinpoint=" — ".join(section.path),
                    text=text,
                    official_locator=section.url,
                    reviewed_on=reviewed_on,
                    verification_status=verification_status,
                    as_of_date=as_of_date,
                )
            )
    return provisions


def _filing_authority(
    sections: tuple[_GuidanceSection, ...],
    *,
    source_updated: date,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-civil-online-filing-guidance"
    provisions = [
        _locator_provision(
            provision_id=(
                "provision.ontario-civil-online-filing-toronto-route-and-status"
            ),
            authority_id=authority_id,
            pinpoint="Toronto online filing, submission status, and correction route",
            official_locator=FILING_URL,
            as_of_date=source_updated,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        _locator_provision(
            provision_id=(
                "provision.ontario-civil-online-filing-time-sensitive-exclusion"
            ),
            authority_id=authority_id,
            pinpoint=(
                "Toronto and outside-Toronto urgent or near-term online exclusions"
            ),
            official_locator=FILING_URL,
            as_of_date=source_updated,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        *_section_provisions(
            sections,
            authority_id=authority_id,
            prefix="provision.ontario-civil-online-filing.section",
            as_of_date=source_updated,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
    ]
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-civil-online-filing",
        kind="court_guidance",
        title="File civil or Divisional Court documents online",
        citation="Ontario Ministry of the Attorney General online filing guidance",
        official_url=FILING_URL,
        provisions=provisions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
        as_of_date=source_updated,
    )


def _fee_waiver_authority(
    sections: tuple[_GuidanceSection, ...],
    *,
    source_updated: date,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-court-fee-waiver-guidance"
    provisions = [
        _locator_provision(
            provision_id="provision.ontario-court-fee-waiver-online-route",
            authority_id=authority_id,
            pinpoint="Submit online",
            official_locator=f"{FEE_WAIVER_URL}#submit-online",
            as_of_date=source_updated,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        *_section_provisions(
            sections,
            authority_id=authority_id,
            prefix="provision.ontario-court-fee-waiver.section",
            as_of_date=source_updated,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
    ]
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-court-fee-waiver",
        kind="court_guidance",
        title="Have your court fees waived",
        citation="Ontario Ministry of the Attorney General fee-waiver guidance",
        official_url=FEE_WAIVER_URL,
        provisions=provisions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
        as_of_date=source_updated,
    )


def _case_center_authority(
    sections: tuple[_GuidanceSection, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> dict[str, object]:
    authority_id = "authority.ontario-scj-case-center-guidance"
    return _authority(
        authority_id=authority_id,
        prefix="provision.ontario-scj-case-center",
        kind="court_guidance",
        title="Case Center guidance",
        citation="Ontario Superior Court of Justice, Case Center guidance",
        official_url=CASE_CENTER_URL,
        provisions=_section_provisions(
            sections,
            authority_id=authority_id,
            prefix="provision.ontario-scj-case-center",
            as_of_date=reviewed_on,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )


def _yaml(value: dict[str, object]) -> str:
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    )


def _record_ids(authority: dict[str, object]) -> tuple[str, ...]:
    provisions = authority["provisions"]
    if not isinstance(provisions, list):
        raise TypeError("authority provisions must be a list")
    return tuple(str(provision["provision_id"]) for provision in provisions)


def _text_record_ids(authority: dict[str, object]) -> tuple[str, ...]:
    provisions = authority["provisions"]
    if not isinstance(provisions, list):
        raise TypeError("authority provisions must be a list")
    return tuple(
        str(provision["provision_id"])
        for provision in provisions
        if provision.get("text") is not None
    )


def _locator_record_ids(authority: dict[str, object]) -> tuple[str, ...]:
    provisions = authority["provisions"]
    if not isinstance(provisions, list):
        raise TypeError("authority provisions must be a list")
    return tuple(
        str(provision["provision_id"])
        for provision in provisions
        if provision.get("text") is None
    )


def _record_ids_by_source(
    authorities: tuple[dict[str, object], ...],
) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for authority in authorities:
        provisions = authority["provisions"]
        if not isinstance(provisions, list):
            raise TypeError("authority provisions must be a list")
        for provision in provisions:
            source = urldefrag(str(provision["official_locator"])).url
            grouped.setdefault(source, []).append(str(provision["provision_id"]))
    return grouped


def _manifest(
    *,
    reviewed_on: date,
    forms_html: str,
    locations_html: str,
    calendly_html: str,
    location_snapshots: tuple[SourceSnapshot, ...],
    guidance_pages: tuple[tuple[str, str], ...],
    forms_authority: dict[str, object],
    scheduling_authority: dict[str, object],
    calendly_authority: dict[str, object],
    filing_authority: dict[str, object],
    fee_waiver_authority: dict[str, object],
    case_center_authority: dict[str, object],
    fees_authority: dict[str, object],
) -> str:
    form_ids = _record_ids(forms_authority)
    scheduling_ids_by_url: dict[str, list[str]] = {}
    scheduling_provisions = scheduling_authority["provisions"]
    if not isinstance(scheduling_provisions, list):
        raise TypeError("authority provisions must be a list")
    for provision in scheduling_provisions:
        url = str(provision["official_locator"])
        scheduling_ids_by_url.setdefault(url, []).append(str(provision["provision_id"]))
    calendly_ids = _record_ids(calendly_authority)
    guidance_ids_by_url = _record_ids_by_source(
        (
            filing_authority,
            fee_waiver_authority,
            case_center_authority,
            fees_authority,
        )
    )
    sources = [
        {
            "url": FORMS_URL,
            "visible_content_sha256": _visible_digest(forms_html),
            "record_ids": list(form_ids),
        },
        {
            "url": LOCATIONS_URL,
            "visible_content_sha256": _visible_digest(locations_html),
            "record_ids": [],
        },
        *(
            {
                "url": snapshot.requested_url,
                "visible_content_sha256": _visible_digest(snapshot.text),
                "record_ids": scheduling_ids_by_url.get(snapshot.requested_url, []),
            }
            for snapshot in location_snapshots
        ),
        {
            "url": CALENDLY_URL,
            "visible_content_sha256": _visible_digest(calendly_html),
            "record_ids": list(calendly_ids),
        },
        *(
            {
                "url": url,
                "visible_content_sha256": _visible_digest(page),
                "record_ids": guidance_ids_by_url.get(url, []),
            }
            for url, page in guidance_pages
        ),
    ]
    value = {
        "version": "operational-sources-v1",
        "reviewed_on": reviewed_on.isoformat(),
        "question_specific_metadata_added": False,
        "record_counts": {
            "forms": len(_text_record_ids(forms_authority)),
            "civil_scheduling": len(_text_record_ids(scheduling_authority)),
            "civil_estates_calendly": len(_text_record_ids(calendly_authority)),
            "filing_guidance": len(_text_record_ids(filing_authority)),
            "fee_waiver_guidance": len(_text_record_ids(fee_waiver_authority)),
            "case_center_guidance": len(_text_record_ids(case_center_authority)),
            "superior_court_fees": len(_text_record_ids(fees_authority)),
        },
        "locator_record_counts": {
            "filing_guidance": len(_locator_record_ids(filing_authority)),
            "fee_waiver_guidance": len(_locator_record_ids(fee_waiver_authority)),
        },
        "sources": sources,
    }
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _differences(expected: dict[Path, bytes]) -> tuple[str, ...]:
    differences = []
    for path, content in expected.items():
        if not path.exists():
            differences.append(f"missing {path}")
        elif path.read_bytes() != content:
            differences.append(f"changed {path}")
    return tuple(differences)


def _committed_generation_metadata(
    authority_output: Path,
    manifest_output: Path,
) -> tuple[date, str]:
    try:
        manifest = json.loads(manifest_output.read_text(encoding="utf-8"))
        reviewed_on = date.fromisoformat(str(manifest["reviewed_on"]))
        authority = yaml.safe_load(
            (
                authority_output / "rules-of-civil-procedure-forms-catalog.yaml"
            ).read_text(encoding="utf-8")
        )
        verification_status = str(authority["verification_status"])
    except (KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        raise RuntimeError(
            "--check could not infer committed review metadata; pass "
            "--verified-on and --verification-status"
        ) from exc
    if verification_status not in {"needs_review", "verified"}:
        raise RuntimeError(
            "committed operational authority has an invalid verification status"
        )
    return reviewed_on, verification_status


def _fetch_location_snapshots(
    locations: tuple[_LocationSource, ...],
    *,
    budget: SourceFetchBudget,
) -> tuple[SourceSnapshot, ...]:
    urls = _validated_location_urls(locations)
    with ThreadPoolExecutor(max_workers=8) as executor:
        return tuple(
            executor.map(
                lambda url: _fetch_source(url, budget=budget),
                urls,
            )
        )


def _validated_location_urls(
    locations: tuple[_LocationSource, ...],
) -> tuple[str, ...]:
    if len(locations) > MAX_LOCATION_SOURCE_COUNT:
        raise RuntimeError("court location index exceeds its source URL limit")
    urls = tuple(location.url for location in locations)
    for url in urls:
        parsed = urlparse(url)
        if (
            parsed.scheme.casefold() != "https"
            or parsed.hostname is None
            or parsed.hostname.casefold() not in OFFICIAL_SOURCE_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
            or parsed.fragment
        ):
            raise ValueError(f"court location source URL is not allowed: {url}")
    return urls


def _fetch_budget() -> SourceFetchBudget:
    return SourceFetchBudget(
        max_requests=SOURCE_FETCH_REQUEST_LIMIT,
        max_bytes=SOURCE_FETCH_BYTE_LIMIT,
        timeout_seconds=SOURCE_FETCH_TIMEOUT_SECONDS,
    )


def _fetch_snapshots(
    urls: tuple[str, ...],
    *,
    budget: SourceFetchBudget,
) -> tuple[SourceSnapshot, ...]:
    with ThreadPoolExecutor(max_workers=8) as executor:
        return tuple(
            executor.map(
                lambda url: _fetch_source(url, budget=budget),
                urls,
            )
        )


def _fetch_source(url: str, *, budget: SourceFetchBudget) -> SourceSnapshot:
    policy = ELAWS_FETCH_POLICY if url in ELAWS_SOURCE_URLS else SOURCE_FETCH_POLICY
    return fetch_https_source(url, policy=policy, budget=budget)


def _generate_catalogs(
    *,
    reviewed_on: date,
    verification_status: str,
    expected: _ExpectedCounts,
) -> _GeneratedCatalogs:
    fetch_budget = _fetch_budget()
    fixed_snapshots = _fetch_snapshots(
        FIXED_SOURCE_URLS,
        budget=fetch_budget,
    )
    fixed_by_url = {snapshot.requested_url: snapshot for snapshot in fixed_snapshots}
    fixed_pages = {url: snapshot.text for url, snapshot in fixed_by_url.items()}
    forms_html = fixed_pages[FORMS_URL]
    locations_html = fixed_pages[LOCATIONS_URL]
    calendly_html = fixed_pages[CALENDLY_URL]
    guidance_snapshots = tuple(
        snapshot
        for snapshot in fixed_snapshots
        if snapshot.requested_url in GUIDANCE_SOURCE_URLS
    )
    fees_document = read_elaws_document(
        fixed_by_url[ELAWS_FEES_URL],
        fixed_by_url[ELAWS_CURRENCY_URL],
        expected=ELAWS_FEES_IDENTITY,
    )
    guidance_pages = tuple(
        (
            (FEES_URL, fees_document.content)
            if snapshot.requested_url == ELAWS_FEES_URL
            else (snapshot.requested_url, snapshot.text)
        )
        for snapshot in guidance_snapshots
    )
    forms = _parse_forms(forms_html)
    locations = _parse_locations(locations_html)
    if len(locations) != expected.locations:
        raise RuntimeError(
            f"expected {expected.locations} locations; found {len(locations)}"
        )
    location_snapshots = _fetch_location_snapshots(
        locations,
        budget=fetch_budget,
    )
    scheduling = tuple(
        row
        for location, snapshot in zip(locations, location_snapshots, strict=True)
        for row in _parse_civil_schedule(location, snapshot.text)
    )
    scheduling_page_count = len({row.url for row in scheduling})
    calendly = _parse_calendly(calendly_html)
    filing_html = fixed_pages[FILING_URL]
    fee_waiver_html = fixed_pages[FEE_WAIVER_URL]
    filing_sections = _parse_ontario_guidance_sections(
        filing_html,
        url=FILING_URL,
    )
    fee_waiver_sections = _parse_ontario_guidance_sections(
        fee_waiver_html,
        url=FEE_WAIVER_URL,
    )
    case_center_sections = tuple(
        section
        for url in CASE_CENTER_URLS
        for section in _parse_case_center_sections(fixed_pages[url], url=url)
    )
    fees_catalog = parse_fee_catalog(
        fees_document.content,
        consolidation_from=fees_document.consolidation_from,
        currency_date=fees_document.currency_date,
        last_amendment=fees_document.last_amendment,
    )

    actual_counts = {
        "forms": len(forms),
        "locations": len(locations),
        "scheduling pages": scheduling_page_count,
        "scheduling rows": len(scheduling),
        "Calendly rows": len(calendly),
        "filing sections": len(filing_sections),
        "fee-waiver sections": len(fee_waiver_sections),
        "Case Center sections": len(case_center_sections),
        "fee provisions": len(fees_catalog.provisions),
    }
    expected_counts = {
        "forms": expected.forms,
        "locations": expected.locations,
        "scheduling pages": expected.scheduling_pages,
        "scheduling rows": expected.scheduling_rows,
        "Calendly rows": expected.calendly_rows,
        "filing sections": expected.filing_sections,
        "fee-waiver sections": expected.fee_waiver_sections,
        "Case Center sections": expected.case_center_sections,
        "fee provisions": expected.fee_provisions,
    }
    mismatches = tuple(
        f"expected {expected} {name}; found {actual_counts[name]}"
        for name, expected in expected_counts.items()
        if actual_counts[name] != expected
    )
    if mismatches:
        raise RuntimeError("; ".join(mismatches))

    forms_authority = _forms_authority(
        forms,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    scheduling_authority = _scheduling_authority(
        scheduling,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    calendly_authority = _calendly_authority(
        calendly,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    filing_authority = _filing_authority(
        filing_sections,
        source_updated=_source_updated(filing_html),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    fee_waiver_authority = _fee_waiver_authority(
        fee_waiver_sections,
        source_updated=_source_updated(fee_waiver_html),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    case_center_authority = _case_center_authority(
        case_center_sections,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    fees_authority = fee_authority(
        fees_catalog,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    manifest = _manifest(
        reviewed_on=reviewed_on,
        forms_html=forms_html,
        locations_html=locations_html,
        calendly_html=calendly_html,
        location_snapshots=location_snapshots,
        guidance_pages=guidance_pages,
        forms_authority=forms_authority,
        scheduling_authority=scheduling_authority,
        calendly_authority=calendly_authority,
        filing_authority=filing_authority,
        fee_waiver_authority=fee_waiver_authority,
        case_center_authority=case_center_authority,
        fees_authority=fees_authority,
    )
    files = (
        (
            "authorities/rules-of-civil-procedure-forms-catalog.yaml",
            _yaml(forms_authority).encode("utf-8"),
        ),
        (
            "authorities/scj-civil-scheduling-directory.yaml",
            _yaml(scheduling_authority).encode("utf-8"),
        ),
        (
            "authorities/scj-civil-estates-calendly-directory.yaml",
            _yaml(calendly_authority).encode("utf-8"),
        ),
        (
            "authorities/ontario-civil-online-filing-guidance.yaml",
            _yaml(filing_authority).encode("utf-8"),
        ),
        (
            "authorities/ontario-court-fee-waiver-guidance.yaml",
            _yaml(fee_waiver_authority).encode("utf-8"),
        ),
        (
            "authorities/scj-case-center-guidance.yaml",
            _yaml(case_center_authority).encode("utf-8"),
        ),
        (
            "authorities/oreg-293-92-superior-court-fees.yaml",
            _yaml(fees_authority).encode("utf-8"),
        ),
        ("manifests/operational-sources-v1.json", manifest.encode("utf-8")),
    )
    summary = (
        f"{len(forms)} forms, {len(scheduling)} civil scheduling rows across "
        f"{scheduling_page_count} pages, {len(calendly)} civil/estates Calendly "
        f"rows, {len(filing_sections)} filing sections, "
        f"{len(fee_waiver_sections)} fee-waiver sections, "
        f"{len(case_center_sections)} Case Center sections, "
        f"{len(fees_catalog.provisions)} fee provisions"
    )
    return _GeneratedCatalogs(
        files=files,
        source_snapshots=(*fixed_snapshots, *location_snapshots),
        summary=summary,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-root", type=Path, default=ROOT)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--proposal-output", type=Path)
    parser.add_argument("--generated-at", type=datetime.fromisoformat)
    parser.add_argument("--authority-output", type=Path)
    parser.add_argument("--manifest-output", type=Path)
    parser.add_argument("--verified-on", type=date.fromisoformat)
    parser.add_argument(
        "--verification-status",
        choices=("needs_review", "verified"),
    )
    parser.add_argument("--expected-form-count", type=int, default=188)
    parser.add_argument("--expected-location-count", type=int, default=65)
    parser.add_argument("--expected-scheduling-page-count", type=int, default=51)
    parser.add_argument("--expected-scheduling-row-count", type=int, default=312)
    parser.add_argument("--expected-calendly-count", type=int, default=29)
    parser.add_argument("--expected-filing-section-count", type=int, default=21)
    parser.add_argument("--expected-fee-waiver-section-count", type=int, default=13)
    parser.add_argument("--expected-case-center-section-count", type=int, default=35)
    parser.add_argument("--expected-fee-provision-count", type=int, default=75)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    authority_output = args.authority_output or args.source_root / "authorities"
    manifest_output = (
        args.manifest_output
        or args.source_root / "manifests" / "operational-sources-v1.json"
    )
    reviewed_on = args.verified_on
    verification_status = args.verification_status
    if args.check:
        if args.proposal_output is not None or args.generated_at is not None:
            parser.error("--check does not accept proposal transaction options")
        if reviewed_on is None or verification_status is None:
            committed_date, committed_status = _committed_generation_metadata(
                authority_output,
                manifest_output,
            )
            reviewed_on = reviewed_on or committed_date
            verification_status = verification_status or committed_status
    else:
        if args.authority_output is not None or args.manifest_output is not None:
            parser.error("direct output paths are available only with --check")
        if args.proposal_output is None or args.generated_at is None:
            parser.error("staging requires --proposal-output and --generated-at")
        if reviewed_on is None or verification_status is None:
            parser.error("staging requires --verified-on and --verification-status")
    if reviewed_on is None or verification_status is None:
        raise AssertionError("operational generation metadata is unresolved")
    generated = _generate_catalogs(
        reviewed_on=reviewed_on,
        verification_status=verification_status,
        expected=_ExpectedCounts(
            forms=args.expected_form_count,
            locations=args.expected_location_count,
            scheduling_pages=args.expected_scheduling_page_count,
            scheduling_rows=args.expected_scheduling_row_count,
            calendly_rows=args.expected_calendly_count,
            filing_sections=args.expected_filing_section_count,
            fee_waiver_sections=args.expected_fee_waiver_section_count,
            case_center_sections=args.expected_case_center_section_count,
            fee_provisions=args.expected_fee_provision_count,
        ),
    )
    expected = {
        (
            manifest_output
            if relative == "manifests/operational-sources-v1.json"
            else authority_output / relative.removeprefix("authorities/")
        ): content
        for relative, content in generated.files
    }
    if args.check:
        differences = _differences(expected)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        if args.proposal_output is None or args.generated_at is None:
            raise AssertionError("operational proposal inputs are unresolved")
        proposal = stage_source_proposal(
            repository_root=args.repository_root,
            source_root=args.source_root,
            destination=args.proposal_output,
            family_id="operational-catalogues",
            candidate_files=dict(generated.files),
            source_snapshots=generated.source_snapshots,
            generated_at=args.generated_at,
            reviewed_on=reviewed_on,
            verification_status=VerificationStatus(verification_status),
        )
        print(f"proposal: {proposal.proposal_digest} ({proposal.directory})")
    print(generated.summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())

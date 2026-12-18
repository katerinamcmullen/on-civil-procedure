"""Parse the Federal Court forms catalogue and Rules schedule metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlparse
from xml.etree import ElementTree

from ._court_forms import CourtFormDownload
from ._official_html import HtmlNode, direct_nodes, nodes, parse_html, text

_CATALOG_HEADERS = (
    "Category Order",
    "Category",
    "SubCategory",
    "SubCategory Order",
    "Title",
    "Form Number",
    "Format",
)
_FORM_NUMBER = re.compile(r"FORM\s+(\d+(?:\.\d+)?[A-Z]?)\Z")
_IMMIGRATION_FORM = re.compile(
    r"FORM\s+(IR-\d+)\s+\((?:RULE|SUBRULE|SUBRULES)\s+"
    r"(?P<rule>\d+(?:\.\d+)?)",
    re.I,
)
_RULE_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_URL_SAFE = ":/?#[]@!$&'()*+,;=%"


@dataclass(frozen=True, slots=True)
class FederalCourtFormRow:
    category: str
    subcategory: str
    title: str
    number: str
    downloads: tuple[CourtFormDownload, ...]
    paused: bool


@dataclass(frozen=True, slots=True)
class ScheduledFederalCourtForm:
    number: str
    title: str | None
    rule_numbers: tuple[str, ...]
    repealed: bool


@dataclass(frozen=True, slots=True)
class FederalCourtAdministrativeForm:
    title: str
    download: CourtFormDownload


def parse_fca_administrative_form_catalog(
    html: str,
    *,
    source_url: str,
) -> tuple[FederalCourtAdministrativeForm, ...]:
    """Return forms without prescribed numbers from the FCA forms page."""

    root = parse_html(html)
    headings = tuple(text(item) for item in nodes(root, tag="h1"))
    if headings.count("Forms") != 1:
        raise ValueError("Federal Court of Appeal forms page has no unique heading")
    forms: list[FederalCourtAdministrativeForm] = []
    for table in nodes(root, tag="table"):
        if _table_headers(table) != ("Title", "Number"):
            continue
        for table_row in nodes(table, tag="tr"):
            cells = _direct_cells(table_row)
            if len(cells) != 2 or cells[0].tag != "td":
                continue
            if text(cells[1]) != "Form":
                continue
            links = tuple(
                link.attrs["href"]
                for link in nodes(cells[1], tag="a")
                if link.attrs.get("href")
            )
            if len(links) != 1:
                raise ValueError("unnumbered Federal Court of Appeal form has no unique download")
            forms.append(
                FederalCourtAdministrativeForm(
                    title=text(cells[0]),
                    download=_fca_pdf_download(source_url, links[0]),
                )
            )
    if not forms:
        raise ValueError("Federal Court of Appeal page has no administrative forms")
    if len({item.title for item in forms}) != len(forms):
        raise ValueError("Federal Court of Appeal page repeats an administrative form")
    return tuple(forms)


def parse_federal_court_form_catalog(
    html: str,
    *,
    source_url: str,
) -> tuple[FederalCourtFormRow, ...]:
    """Return every active and paused row in the court's forms table."""

    root = parse_html(html)
    headings = tuple(text(item) for item in nodes(root, tag="h1"))
    if headings.count("Forms") != 1:
        raise ValueError("Federal Court forms page has no unique Forms heading")
    tables = tuple(nodes(root, tag="table"))
    matching = tuple(
        table for table in tables if _table_headers(table) == _CATALOG_HEADERS
    )
    if len(matching) != 1:
        near_match = next(
            (
                _table_headers(table)
                for table in tables
                if _table_headers(table)[:1] == ("Category Order",)
            ),
            None,
        )
        if near_match is not None:
            raise ValueError(f"unexpected Federal Court form headers: {near_match!r}")
        raise ValueError("Federal Court forms page has no unique forms table")

    rows: list[FederalCourtFormRow] = []
    header_seen = False
    for table_row in nodes(matching[0], tag="tr"):
        cells = _direct_cells(table_row)
        values = tuple(text(cell) for cell in cells)
        if values == _CATALOG_HEADERS:
            header_seen = True
            continue
        if not header_seen or not cells or cells[0].tag != "td":
            continue
        if len(cells) != len(_CATALOG_HEADERS):
            raise ValueError("Federal Court form row does not have seven cells")
        for value, label in ((values[0], "category"), (values[2], "subcategory")):
            if not value.isdecimal():
                raise ValueError(f"Federal Court form {label} order is not numeric")
        if not values[1] or not values[4] or not values[5]:
            raise ValueError("Federal Court form row is missing identity text")
        downloads = tuple(
            download
            for link in nodes(cells[6], tag="a")
            if (href := link.attrs.get("href"))
            and (download := _download(source_url, href)) is not None
        )
        if not downloads:
            raise ValueError(f"Federal Court form {values[5]} has no download")
        rows.append(
            FederalCourtFormRow(
                category=values[1],
                subcategory=values[3],
                title=values[4],
                number=values[5],
                downloads=downloads,
                paused="PAUSED AS OF" in values[1].upper(),
            )
        )

    keys = tuple((row.category, row.number, row.title) for row in rows)
    if len(keys) != len(set(keys)):
        raise ValueError("Federal Court forms table contains duplicate rows")
    urls = tuple(download.url for row in rows for download in row.downloads)
    if len(urls) != len(set(urls)):
        raise ValueError("Federal Court forms table repeats a download")
    return tuple(rows)


def parse_federal_courts_scheduled_forms(
    xml: bytes | str,
) -> tuple[ScheduledFederalCourtForm, ...]:
    """Return the numbered form metadata embedded in the Rules schedules."""

    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as error:
        raise ValueError("Federal Courts Rules XML is invalid") from error
    forms: list[ScheduledFederalCourtForm] = []
    for schedule in root.findall("Schedule"):
        for group in schedule.findall("FormGroup"):
            heading = group.find("ScheduleFormHeading")
            if heading is None:
                raise ValueError("Federal Courts Rules form has no heading")
            titles = tuple(
                value
                for item in heading.findall("TitleText")
                if (value := _element_text(item))
            )
            label_match = _FORM_NUMBER.fullmatch(_element_text(heading.find("Label")))
            inline_match = (
                _IMMIGRATION_FORM.match(titles[0])
                if label_match is None and len(titles) == 1
                else None
            )
            if label_match is None and inline_match is None:
                raise ValueError("Federal Courts Rules form has an invalid heading")
            if label_match is not None:
                number = label_match.group(1)
                origins = tuple(
                    value
                    for item in heading.findall("OriginatingRef")
                    if (value := _element_text(item))
                )
                rule_numbers = tuple(
                    dict.fromkeys(
                        number
                        for origin in origins
                        for number in _RULE_NUMBER.findall(origin)
                    )
                )
                title = titles[0] if titles else None
            else:
                assert inline_match is not None
                number = inline_match.group(1).upper()
                rule_numbers = (inline_match.group("rule"),)
                title = titles[0]
            repealed = group.find(".//Repealed") is not None
            if not repealed and (title is None or not rule_numbers):
                raise ValueError(
                    f"current Federal Courts Form {number} lacks title or rule metadata"
                )
            forms.append(
                ScheduledFederalCourtForm(
                    number=number,
                    title=title,
                    rule_numbers=rule_numbers,
                    repealed=repealed,
                )
            )
    numbers = tuple(item.number for item in forms)
    if not numbers:
        raise ValueError("Federal Courts Rules XML has no scheduled forms")
    if len(numbers) != len(set(numbers)):
        raise ValueError("Federal Courts Rules XML repeats a form number")
    return tuple(forms)


def _table_headers(table: HtmlNode) -> tuple[str, ...]:
    for row in nodes(table, tag="tr"):
        cells = _direct_cells(row)
        if cells and all(cell.tag == "th" for cell in cells):
            return tuple(text(cell) for cell in cells)
    return ()


def _direct_cells(row: HtmlNode) -> tuple[HtmlNode, ...]:
    return tuple(
        child for child in direct_nodes(row) if child.tag in {"td", "th"}
    )


def _download(base_url: str, href: str) -> CourtFormDownload | None:
    absolute = quote(urljoin(base_url, href), safe=_URL_SAFE)
    parsed = urlparse(absolute)
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Federal Court form download has an invalid port") from error
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.fct-cf.ca"
        or port not in {None, 443}
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Federal Court form download left the official host")
    path = parsed.path.casefold()
    if path.endswith(".rtf"):
        return CourtFormDownload(format="RTF", url=absolute)
    if path.endswith(".pdf"):
        return CourtFormDownload(format="PDF", url=absolute)
    return None


def _fca_pdf_download(base_url: str, href: str) -> CourtFormDownload:
    absolute = quote(urljoin(base_url, href), safe=_URL_SAFE)
    parsed = urlparse(absolute)
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Federal Court of Appeal form has an invalid port") from error
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.fca-caf.ca"
        or port not in {None, 443}
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.casefold().endswith(".pdf")
    ):
        raise ValueError("Federal Court of Appeal form left the official PDF host")
    return CourtFormDownload(format="PDF", url=absolute)


def _element_text(element: ElementTree.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())

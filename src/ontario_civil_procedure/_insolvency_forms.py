"""Parse official federal insolvency and Ontario Commercial List form pages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from ._court_forms import CourtFormDownload, preferred_form_download
from ._official_html import HtmlNode, direct_nodes, nodes, parse_html, text

OSB_CURRENT_CAPTION = "Forms for person to which the 2009 amendments apply"
COMMERCIAL_PAGE_TITLE = "Commercial List Forms and Model Orders"

_OSB_HEADERS = ("Form", "PDF", "Description")
_COMMERCIAL_CATEGORIES = {
    "Request Forms": 3,
    "Trial Hearing Requirements Checklist": 1,
    "Model Orders": 10,
    "Guide Concerning Commercial List E-Service": 1,
}
_TRANSITION_DATE = "September 16, 2024"
_TRANSITION_FORMS = frozenset({"31", "65", "78", "79"})


@dataclass(frozen=True, slots=True)
class OsbFormRow:
    number: str
    title: str
    estate_scope: str
    landing_url: str
    download: CourtFormDownload


@dataclass(frozen=True, slots=True)
class CommercialDocument:
    category: str
    title: str
    download: CourtFormDownload


def parse_osb_form_catalog(html: str, *, source_url: str) -> tuple[OsbFormRow, ...]:
    """Return the current official OSB prescribed-form table."""

    root = parse_html(html)
    tables = tuple(
        table
        for table in nodes(root, tag="table")
        if (caption := next(nodes(table, tag="caption"), None)) is not None
        and text(caption) == OSB_CURRENT_CAPTION
    )
    if len(tables) != 1:
        raise ValueError("OSB current forms table is not unique")
    table = tables[0]
    rows = tuple(nodes(table, tag="tr"))
    headers = tuple(
        text(cell)
        for row in rows
        for cells in (_direct_cells(row),)
        if cells and cells[0].tag == "th"
        for cell in cells
    )
    if headers != _OSB_HEADERS:
        raise ValueError(f"unexpected OSB forms table headers: {headers!r}")

    parsed: list[OsbFormRow] = []
    for row in rows:
        cells = _direct_cells(row)
        if not cells or cells[0].tag != "td":
            continue
        if len(cells) != 3:
            raise ValueError("OSB form row does not have three cells")
        form_links = tuple(nodes(cells[0], tag="a"))
        pdf_links = tuple(nodes(cells[1], tag="a"))
        if len(form_links) != 1 or len(pdf_links) != 1:
            raise ValueError("OSB form row does not have one landing page and PDF")
        matched = re.fullmatch(r"Form\s+(\d+(?:\.\d+)*)", text(cells[0]), re.I)
        if matched is None:
            raise ValueError(f"unexpected OSB form number: {text(cells[0])!r}")
        number = matched.group(1)
        title = text(cells[2])
        if not title:
            raise ValueError(f"OSB Form {number} has no description")
        parsed.append(
            OsbFormRow(
                number=number,
                title=title,
                estate_scope=_estate_scope(number, title),
                landing_url=_https_url(source_url, form_links[0].attrs.get("href")),
                download=CourtFormDownload(
                    "PDF",
                    _https_url(source_url, pdf_links[0].attrs.get("href")),
                ),
            )
        )
    if not parsed:
        raise ValueError("OSB current forms table has no rows")
    keys = tuple((row.number, row.download.url) for row in parsed)
    if len(keys) != len(set(keys)):
        raise ValueError("OSB current forms table repeats a form document")
    for number in _TRANSITION_FORMS - {"31"}:
        scoped = tuple(row.estate_scope for row in parsed if row.number == number)
        if len(scoped) != 2 or not any("before" in value for value in scoped):
            raise ValueError(f"OSB Form {number} transition versions changed")
    return tuple(parsed)


def parse_commercial_documents(
    html: str,
    *,
    source_url: str,
) -> tuple[CommercialDocument, ...]:
    """Return the bounded form, model-order, and guide links on the court page."""

    root = parse_html(html)
    page_titles = tuple(
        heading
        for heading in nodes(root, tag="h1")
        if text(heading) == COMMERCIAL_PAGE_TITLE
    )
    if len(page_titles) != 1:
        raise ValueError("Commercial List forms page title changed")

    documents: list[CommercialDocument] = []
    for heading in nodes(root, tag="h3"):
        category = text(heading)
        expected = _COMMERCIAL_CATEGORIES.get(category)
        if expected is None:
            continue
        link_list = _next_direct_sibling(heading, "ul")
        links = tuple(nodes(link_list, tag="a"))
        if len(links) != expected:
            raise ValueError(f"Commercial List {category} link count changed")
        for link in links:
            title = text(link)
            url = _https_url(source_url, link.attrs.get("href"))
            suffix = PurePosixPath(urlparse(url).path).suffix.casefold()
            formats = {".doc": "Microsoft Word", ".docx": "Microsoft Word", ".pdf": "PDF"}
            if suffix not in formats:
                raise ValueError(f"unsupported Commercial List document: {url}")
            documents.append(
                CommercialDocument(
                    category=category,
                    title=title,
                    download=CourtFormDownload(formats[suffix], url),
                )
            )
    if {item.category for item in documents} != set(_COMMERCIAL_CATEGORIES):
        raise ValueError("Commercial List document categories changed")
    urls = tuple(item.download.url for item in documents)
    if len(urls) != len(set(urls)):
        raise ValueError("Commercial List document page repeats a download")
    return tuple(documents)


def parse_osb_standalone_form(
    html: str,
    *,
    source_url: str,
    expected_title: str,
    number: str,
    title: str,
    estate_scope: str,
    expected_downloads: int,
) -> OsbFormRow:
    """Return one OSB administrative form from its official page."""

    root = parse_html(html)
    headings = tuple(
        text(node)
        for node in nodes(root, tag="h1")
        if node.attrs.get("id") == "wb-cont"
    )
    if headings != (expected_title,):
        raise ValueError("OSB standalone form title changed")
    downloads: list[CourtFormDownload] = []
    for link in nodes(root, tag="a"):
        href = link.attrs.get("href")
        if not href or title.casefold() not in text(link).casefold():
            continue
        url = _https_url(source_url, href)
        suffix = PurePosixPath(urlparse(url).path).suffix.casefold()
        format_name = {
            ".docx": "Microsoft Word",
            ".pdf": "PDF",
        }.get(suffix)
        if format_name is not None:
            downloads.append(CourtFormDownload(format_name, url))
    unique = tuple(dict.fromkeys(downloads))
    if len(unique) != expected_downloads:
        raise ValueError("OSB standalone form downloads changed")
    return OsbFormRow(
        number=number,
        title=title,
        estate_scope=estate_scope,
        landing_url=source_url,
        download=preferred_form_download(unique),
    )


def parse_bankruptcy_request_documents(
    html: str,
    *,
    source_url: str,
) -> tuple[CommercialDocument, ...]:
    """Find the two Toronto bankruptcy request forms named in Part H."""

    expected = {
        "Toronto Bankruptcy Request Form": "bankruptcy-request-EN.docx",
        "Special Appointment Request Form": "special-appointment-request-form-EN.docx",
    }
    discovered: dict[str, set[str]] = {label: set() for label in expected}
    root = parse_html(html)
    for link in nodes(root, tag="a"):
        label = next(
            (
                candidate
                for candidate in expected
                if candidate.casefold() in text(link).casefold()
            ),
            None,
        )
        if label is None:
            continue
        url = _office_document_url(source_url, link.attrs.get("href"))
        if PurePosixPath(urlparse(url).path).name == expected[label]:
            discovered[label].add(url)
    if any(len(urls) != 1 for urls in discovered.values()):
        raise ValueError("Toronto bankruptcy request-form links changed")
    return tuple(
        CommercialDocument(
            category="Bankruptcy Request Forms",
            title=label,
            download=CourtFormDownload("Microsoft Word", next(iter(urls))),
        )
        for label, urls in discovered.items()
    )


def _estate_scope(number: str, title: str) -> str:
    if "filed before September 16, 2024" in title:
        return f"Estates filed before {_TRANSITION_DATE}"
    if number in _TRANSITION_FORMS:
        return f"Estates filed on or after {_TRANSITION_DATE}"
    return "Persons to which the 2009 amendments apply"


def _direct_cells(row: HtmlNode) -> tuple[HtmlNode, ...]:
    return tuple(
        child for child in direct_nodes(row) if child.tag in {"td", "th"}
    )


def _next_direct_sibling(node: HtmlNode, tag: str) -> HtmlNode:
    parent = node.parent
    if parent is None:
        raise ValueError("official page heading has no parent")
    passed = False
    for child in parent.children:
        if child is node:
            passed = True
            continue
        if not passed or not isinstance(child, HtmlNode):
            continue
        if child.tag == tag:
            return child
        if text(child):
            break
    raise ValueError(f"official page heading has no following {tag}")


def _office_document_url(base: str, href: str | None) -> str:
    url = _https_url(base, href)
    if urlparse(url).hostname != "view.officeapps.live.com":
        return url
    source = parse_qs(urlparse(url).query).get("src", ())
    if len(source) != 1:
        raise ValueError("Office document viewer has no unique source")
    return _https_url(base, unquote(source[0]))


def _https_url(base: str, href: str | None) -> str:
    if not href:
        raise ValueError("official document link has no URL")
    absolute = urljoin(base, href.strip())
    parsed = urlparse(absolute)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"official document link is not HTTPS: {absolute}")
    return absolute

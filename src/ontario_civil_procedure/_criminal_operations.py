"""Parse current Ontario Court of Justice operational criminal-form sources."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, urljoin, urlparse, urlunparse

from ._court_forms import CourtFormDownload
from ._official_html import HtmlNode, direct_nodes, nodes, parse_html, text

_ENGLISH_HEADERS = ("#", "Name of Form", "Form", "Rule/Practice Direction/Guide")
_FRENCH_HEADERS = (
    "#",
    "Nom du formulaire",
    "Formulaire",
    "Directive de pratique/Guide",
)
_DOWNLOAD_SUFFIXES = {
    "PDF": frozenset({".pdf"}),
    "Microsoft Word": frozenset({".doc", ".docx"}),
}


@dataclass(frozen=True, slots=True)
class OcjCriminalFormListing:
    number: int
    title: str
    downloads: tuple[CourtFormDownload, ...]
    reference_label: str | None
    reference_url: str | None


def parse_ocj_criminal_form_listings(
    html: str,
    *,
    source_url: str,
) -> tuple[OcjCriminalFormListing, ...]:
    """Return the ordered rows from the OCJ criminal-court forms page."""

    return _parse_ocj_criminal_form_listings(
        html,
        source_url=source_url,
        page_title="Criminal Court Forms",
        headers=_ENGLISH_HEADERS,
    )


def parse_ocj_french_criminal_form_listings(
    html: str,
    *,
    source_url: str,
) -> tuple[OcjCriminalFormListing, ...]:
    """Return the ordered rows from the French OCJ criminal-forms page."""

    return _parse_ocj_criminal_form_listings(
        html,
        source_url=source_url,
        page_title="Formulaires de la Cour criminelle",
        headers=_FRENCH_HEADERS,
    )


def _parse_ocj_criminal_form_listings(
    html: str,
    *,
    source_url: str,
    page_title: str,
    headers: tuple[str, ...],
) -> tuple[OcjCriminalFormListing, ...]:
    root = parse_html(html)
    _require_page_title(root, page_title)

    tables = tuple(
        table
        for table in nodes(root, tag="table")
        if _table_headers(table) == headers
    )
    if len(tables) != 1:
        raise ValueError("OCJ criminal forms page has no unique forms table")

    listings: list[OcjCriminalFormListing] = []
    for row in nodes(tables[0], tag="tr"):
        cells = _direct_cells(row)
        if tuple(text(cell) for cell in cells) == headers:
            continue
        if not cells:
            continue
        if len(cells) != len(headers):
            raise ValueError("OCJ criminal form row does not have four cells")
        number = text(cells[0])
        if not number.isdecimal():
            raise ValueError("OCJ criminal form row has no numeric position")
        downloads = tuple(
            _download(source_url, link)
            for link in nodes(cells[2], tag="a")
        )
        if not downloads:
            raise ValueError("OCJ criminal form row has no official download")
        reference_links = tuple(nodes(cells[3], tag="a"))
        if len(reference_links) > 1:
            raise ValueError("OCJ criminal form row has multiple source references")
        reference = reference_links[0] if reference_links else None
        listings.append(
            OcjCriminalFormListing(
                number=int(number),
                title=text(cells[1]),
                downloads=downloads,
                reference_label=text(reference) if reference is not None else None,
                reference_url=(
                    _absolute_https(source_url, _href(reference))
                    if reference is not None
                    else None
                ),
            )
        )

    numbers = tuple(item.number for item in listings)
    if not numbers:
        raise ValueError("OCJ criminal forms table has no records")
    if numbers != tuple(range(1, len(listings) + 1)):
        raise ValueError("OCJ criminal form rows are not consecutively numbered")
    return tuple(listings)


def parse_expanded_surety_downloads(
    html: str,
    *,
    source_url: str,
) -> tuple[CourtFormDownload, ...]:
    """Return both current forms linked from the Expanded Surety protocol."""

    root = parse_html(html)
    _require_page_title(root, "Expanded Surety Declaration Provincial Protocol")
    expected = {
        "Expanded Surety Declaration Form (Dynamic PDF)": "Dynamic PDF",
        "Expanded Surety Declaration Form (Static PDF)": "Static PDF",
    }
    found = tuple(
        CourtFormDownload(
            expected[label],
            _absolute_https(source_url, _href(link)),
        )
        for link in nodes(root, tag="a")
        if (label := text(link)) in expected
    )
    if tuple(item.format for item in found) != tuple(expected.values()):
        raise ValueError("Expanded Surety form links changed")
    if any(
        PurePosixPath(urlparse(item.url).path).suffix.casefold() != ".pdf"
        for item in found
    ):
        raise ValueError("Expanded Surety form link is not a PDF")
    return found


def parse_written_consent_release_downloads(
    html: str,
    *,
    source_url: str,
) -> tuple[CourtFormDownload, ...]:
    """Return the current form and local process documents for the pilot."""

    root = parse_html(html)
    _require_page_title(root, "Written Consent Release Pilot Project Practice Direction")
    expected = {
        "Proposed Consent Release Form": "PDF",
        "Thunder Bay Process for the Written Consent Release": "Microsoft Word",
        "Brantford Process for the Written Consent Release": "PDF",
    }
    found = tuple(
        CourtFormDownload(
            expected[label],
            _download_url(source_url, _href(link)),
        )
        for link in nodes(root, tag="a")
        if (label := text(link)) in expected
    )
    if tuple(item.format for item in found) != tuple(expected.values()):
        raise ValueError("written consent release links changed")
    return found


def _require_page_title(root: HtmlNode, expected: str) -> None:
    headings = tuple(text(item) for item in nodes(root, tag="h1"))
    if headings != (expected,):
        raise ValueError(f"official page title changed: {headings!r}")


def _table_headers(table: HtmlNode) -> tuple[str, ...]:
    return next(
        (
            tuple(text(cell) for cell in _direct_cells(row))
            for row in nodes(table, tag="tr")
            if _direct_cells(row)
        ),
        (),
    )


def _direct_cells(row: HtmlNode) -> tuple[HtmlNode, ...]:
    return tuple(
        child
        for child in direct_nodes(row)
        if child.tag in {"td", "th"}
    )


def _download(base: str, link: HtmlNode) -> CourtFormDownload:
    label = text(link)
    format_name = "Microsoft Word" if label == "Word" else label
    allowed = _DOWNLOAD_SUFFIXES.get(format_name)
    if allowed is None:
        raise ValueError(f"unexpected OCJ criminal form format: {label!r}")
    url = _download_url(base, _href(link))
    if PurePosixPath(urlparse(url).path).suffix.casefold() not in allowed:
        raise ValueError(f"OCJ criminal form format does not match its URL: {url}")
    return CourtFormDownload(format_name, url)


def _download_url(base: str, href: str) -> str:
    url = _absolute_https(base, href)
    parsed = urlparse(url)
    if parsed.hostname != "view.officeapps.live.com":
        return url
    targets = parse_qs(parsed.query).get("src", ())
    if len(targets) != 1:
        raise ValueError("Office viewer form link has no unique source URL")
    target = urlparse(targets[0])
    if target.scheme == "http" and target.hostname == "ontariocourtforms.on.ca":
        target = target._replace(scheme="https")
    return _absolute_https(base, urlunparse(target))


def _absolute_https(base: str, href: str) -> str:
    absolute = quote(
        urljoin(base, href.strip()),
        safe=":/?#[]@!$&'()*+,;=%",
    )
    parsed = urlparse(absolute)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"official form link is not HTTPS: {absolute}")
    return absolute


def _href(link: HtmlNode) -> str:
    href = link.attrs.get("href", "").strip()
    if not href:
        raise ValueError("official form link has no href")
    return href

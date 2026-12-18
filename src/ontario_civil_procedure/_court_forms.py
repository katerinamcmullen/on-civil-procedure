"""Parse official Ontario court-form catalogues and extract linked documents."""

from __future__ import annotations

import hashlib
import re
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import PurePosixPath
from typing import Protocol, cast
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree

from ._official_html import HtmlNode as _Node
from ._official_html import classes as _classes
from ._official_html import direct_nodes, parse_html
from ._official_html import nodes as _nodes
from ._official_html import text as _text

_FORM_HEADERS = (
    "Form Number",
    "Form Title",
    "Version Date",
    "Effective Date",
    "HTML/PDF Form",
    "MS Word Form",
)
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
_WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MAX_WORD_XML_BYTES = 16 * 1024 * 1024
_MAX_XFA_XML_BYTES = 16 * 1024 * 1024
_MAX_PDF_PAGES = 200
_MAX_ACROFORM_FIELDS = 2_000
_MAX_CHOICE_OPTIONS = 1_000
_MAX_CHOICE_TEXT_CHARS = 256 * 1024
_DEFAULT_TEXT_PART_CHARS = 2200


@dataclass(frozen=True, slots=True)
class CourtFormDownload:
    format: str
    url: str


@dataclass(frozen=True, slots=True)
class CourtFormRow:
    number: str
    title: str
    version_date: date | None
    effective_date: date | None
    effective_until: date | None
    effective_note: str
    downloads: tuple[CourtFormDownload, ...]
    future: bool
    listing_note: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractedCourtForm:
    download: CourtFormDownload
    source_sha256: str
    source_bytes: int
    items: tuple[str, ...]

    @property
    def text_sha256(self) -> str:
        return hashlib.sha256("\n".join(self.items).encode("utf-8")).hexdigest()


class _PdfPage(Protocol):
    def extract_text(self) -> str: ...


class _PdfReader(Protocol):
    pages: Sequence[_PdfPage]

    def get_fields(self) -> Mapping[str, Mapping[str, object]] | None: ...


def chunk_court_form_items(
    items: tuple[str, ...],
    *,
    max_chars: int = _DEFAULT_TEXT_PART_CHARS,
) -> tuple[str, ...]:
    """Group adjacent extracted items without changing their text or order."""

    if max_chars < 1:
        raise ValueError("court-form text part size must be positive")
    parts: list[str] = []
    current: list[str] = []
    current_chars = 0
    for item in items:
        added_chars = len(item) + (1 if current else 0)
        if current and current_chars + added_chars > max_chars:
            parts.append("\n".join(current))
            current = []
            current_chars = 0
            added_chars = len(item)
        current.append(item)
        current_chars += added_chars
    if current:
        parts.append("\n".join(current))
    return tuple(parts)


def parse_court_form_catalog(
    html: str,
    *,
    source_url: str,
    allowed_missing_download_numbers: tuple[str, ...] = (),
) -> tuple[CourtFormRow, ...]:
    """Return every row in a standard Ontario Court Services forms table."""

    root = parse_html(html)
    available_tables = tuple(_nodes(root, tag="table"))
    table_headers = tuple(_table_headers(table) for table in available_tables)
    tables = tuple(
        table
        for table, headers in zip(available_tables, table_headers, strict=True)
        if headers == _FORM_HEADERS
    )
    if not tables:
        near_match = next(
            (headers for headers in table_headers if headers[:1] == ("Form Number",)),
            None,
        )
        if near_match is not None:
            raise ValueError(f"unexpected forms table headers: {near_match!r}")
        raise ValueError("no Ontario court-form table was found")

    rows: list[CourtFormRow] = []
    for table in tables:
        header_seen = False
        for table_row in _nodes(table, tag="tr"):
            cells = _direct_cells(table_row)
            if tuple(_text(cell) for cell in cells) == _FORM_HEADERS:
                header_seen = True
                continue
            if not header_seen:
                continue
            if not cells or cells[0].tag != "td":
                continue
            if len(cells) != len(_FORM_HEADERS):
                raise ValueError("court-form row does not have six cells")
            downloads = tuple(
                CourtFormDownload(
                    _download_format(url := _absolute_https(source_url, href)),
                    url,
                )
                for cell in cells[4:]
                for link in _nodes(cell, tag="a")
                if (href := link.attrs.get("href"))
            )
            number = _text(cells[0])
            if not downloads and number not in allowed_missing_download_numbers:
                raise ValueError(f"Form {number} has no official download")
            effective_note = _text(cells[3])
            effective_date, effective_until = _optional_english_period(
                effective_note
            )
            rows.append(
                CourtFormRow(
                    number=number,
                    title=_text(cells[1]),
                    version_date=_english_date(_text(cells[2])),
                    effective_date=effective_date,
                    effective_until=effective_until,
                    effective_note=effective_note,
                    downloads=downloads,
                    future="notyeteffective" in _classes(table_row),
                )
            )

    keys = tuple((row.number, row.version_date) for row in rows)
    if len(keys) != len(set(keys)):
        raise ValueError("court-form tables contain duplicate form/version rows")
    return tuple(rows)


def parse_linked_court_form_page(
    html: str,
    *,
    source_url: str,
    expected_page_title: str,
    expected_section_title: str,
    expected_effective_note: str,
    row: CourtFormRow,
) -> tuple[CourtFormRow, ...]:
    """Verify and return one form linked from an official court page."""

    if len(row.downloads) != 1:
        raise ValueError("linked court-form row must identify one download")
    root = parse_html(html)
    main = tuple(_nodes(root, tag="main"))
    if len(main) != 1:
        raise ValueError("linked court-form page has no unique main content")
    headings = tuple(_text(node) for node in _nodes(main[0], tag="h1"))
    if headings != (expected_page_title,):
        raise ValueError("linked court-form page title changed")
    sections = tuple(
        node
        for node in _nodes(main[0], tag="h3")
        if _text(node) == expected_section_title
    )
    if len(sections) != 1:
        raise ValueError("linked court-form section changed")
    notes = tuple(
        node
        for node in _nodes(main[0], tag="p")
        if _text(node).startswith(expected_effective_note)
    )
    if len(notes) != 1:
        raise ValueError("linked court-form effective note changed")
    expected_url = row.downloads[0].url
    downloads = tuple(
        _absolute_https(source_url, href)
        for link in _nodes(main[0], tag="a")
        if (href := link.attrs.get("href"))
        and _absolute_https(source_url, href) == expected_url
    )
    if downloads != (expected_url,):
        raise ValueError("linked court-form download changed")
    return (row,)


def parse_listed_court_form_page(
    html: str,
    *,
    source_url: str,
    expected_page_title: str,
    rows: tuple[CourtFormRow, ...],
) -> tuple[CourtFormRow, ...]:
    """Verify current forms listed on an official court index page."""

    root = parse_html(html)
    headings = tuple(
        node
        for node in _nodes(root, tag="h1")
        if _text(node) == expected_page_title
    )
    if len(headings) != 1:
        raise ValueError("listed court-form page title changed")
    for row in rows:
        contexts: list[str] = []
        for download in row.downloads:
            matches = tuple(
                link
                for link in _nodes(root, tag="a")
                if (href := link.attrs.get("href"))
                and urlparse(urljoin(source_url, href)).scheme == "https"
                and _absolute_https(source_url, href) == download.url
            )
            if len(matches) != 1:
                raise ValueError(f"listed court-form download changed: {row.number}")
            context = matches[0].parent
            while context is not None and context.tag not in {"li", "p"}:
                context = context.parent
            contexts.append(_text(context or matches[0]))
        visible = " ".join(contexts)
        if row.title not in visible:
            raise ValueError(f"listed court-form title changed: {row.number}")
        if row.listing_note is not None and row.listing_note not in visible:
            raise ValueError(f"listed court-form note changed: {row.number}")
    return rows


def parse_untabled_court_form_page(
    html: str,
    *,
    source_url: str,
    expected_page_title: str,
    expected_form_title: str,
) -> tuple[CourtFormRow, ...]:
    """Return one undated form linked from an official non-table page."""

    root = parse_html(html)
    main = tuple(
        node for node in _nodes(root) if node.attrs.get("id") == "main"
    )
    if len(main) != 1:
        raise ValueError("court-form page has no unique main content")
    headings = tuple(_text(node) for node in _nodes(main[0], tag="h1"))
    if headings != (expected_page_title,):
        raise ValueError("court-form page title changed")

    downloads: list[CourtFormDownload] = []
    for link in _nodes(main[0], tag="a"):
        href = link.attrs.get("href")
        suffix = PurePosixPath(urlparse(href or "").path).suffix.casefold()
        if not href or suffix not in {".doc", ".docx", ".htm", ".html", ".pdf"}:
            continue
        if link.attrs.get("title") != expected_form_title:
            raise ValueError("untabled court-form link title changed")
        url = _absolute_https(source_url, href)
        downloads.append(CourtFormDownload(_download_format(url), url))
    unique_downloads = tuple(dict.fromkeys(downloads))
    if not unique_downloads:
        raise ValueError("untabled court-form page has no official download")
    return (
        CourtFormRow(
            number="Unnumbered",
            title=expected_form_title,
            version_date=None,
            effective_date=None,
            effective_until=None,
            effective_note="Not stated at the official source",
            downloads=unique_downloads,
            future=False,
        ),
    )


def preferred_form_download(
    downloads: tuple[CourtFormDownload, ...],
) -> CourtFormDownload:
    """Choose the most reliably extractable official representation."""

    def priority(download: CourtFormDownload) -> tuple[int, str]:
        suffix = PurePosixPath(urlparse(download.url).path).suffix.casefold()
        priorities = {
            ".docx": 0,
            ".pdf": 1,
            ".html": 2,
            ".htm": 2,
            ".php": 2,
            ".doc": 3,
        }
        return priorities[suffix], download.url

    return min(downloads, key=priority)


def extract_court_form(
    download: CourtFormDownload,
    body: bytes,
    *,
    reviewed_text: str | None = None,
) -> ExtractedCourtForm:
    """Extract ordered visible text while retaining the exact document digest."""

    suffix = PurePosixPath(urlparse(download.url).path).suffix.casefold()
    if reviewed_text is not None:
        items = _deduplicated_items(reviewed_text.splitlines())
    elif suffix == ".docx":
        items = _docx_items(body)
    elif suffix == ".pdf":
        items = _pdf_items(body)
    elif suffix in {".htm", ".html", ".php"}:
        items = _html_items(body)
    elif suffix == ".doc":
        items = ()
    else:
        raise ValueError(f"unsupported court-form document: {download.url}")
    if not items:
        if suffix == ".doc":
            raise ValueError(
                "legacy Word document requires reviewed extracted text: "
                f"{download.url}"
            )
        raise ValueError(f"official form contains no extractable text: {download.url}")
    return ExtractedCourtForm(
        download=download,
        source_sha256=hashlib.sha256(body).hexdigest(),
        source_bytes=len(body),
        items=items,
    )


def extract_pdf_choice_items(body: bytes) -> tuple[str, ...]:
    """Return user-facing choices stored outside a PDF's visible text layer."""

    reader = _pdf_reader(body)
    try:
        fields = reader.get_fields() or {}
    except Exception as error:
        raise ValueError("official PDF form-field extraction failed") from error
    if len(fields) > _MAX_ACROFORM_FIELDS:
        raise ValueError("official PDF exceeds its form-field extraction bound")

    items: list[str] = []
    total_chars = 0
    for field in fields.values():
        if str(field.get("/FT")) != "/Ch":
            continue
        raw_options = field.get("/Opt")
        if not isinstance(raw_options, list):
            continue
        if len(raw_options) > _MAX_CHOICE_OPTIONS:
            raise ValueError("official PDF choice field exceeds its option bound")
        label = _normalize_inline(str(field.get("/TU") or field.get("/T") or ""))
        if not label:
            raise ValueError("official PDF choice field has no user-facing label")
        options = _deduplicated_items(
            _pdf_choice_label(option) for option in raw_options
        )
        if not options:
            continue
        item = f"{label} options: {', '.join(options)}"
        total_chars += len(item)
        if total_chars > _MAX_CHOICE_TEXT_CHARS:
            raise ValueError("official PDF choices exceed their text extraction bound")
        items.append(item)
    return _deduplicated_items(items)


def _table_headers(table: _Node) -> tuple[str, ...]:
    headers = tuple(
        tuple(_text(cell) for cell in _direct_cells(row))
        for row in _nodes(table, tag="tr")
    )
    return next(
        (header for header in headers if header[:1] == ("Form Number",)),
        headers[0] if headers else (),
    )


def _direct_cells(row: _Node) -> tuple[_Node, ...]:
    return tuple(
        child
        for child in direct_nodes(row)
        if child.tag in {"td", "th"}
    )


def _absolute_https(base: str, href: str) -> str:
    absolute = urljoin(base, href.strip())
    parsed = urlparse(absolute)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"official catalogue link is not HTTPS: {absolute}")
    return absolute


def _download_format(url: str) -> str:
    suffix = PurePosixPath(urlparse(url).path).suffix.casefold()
    formats = {
        ".doc": "Microsoft Word",
        ".docx": "Microsoft Word",
        ".htm": "HTML",
        ".html": "HTML",
        ".pdf": "PDF",
    }
    try:
        return formats[suffix]
    except KeyError as error:
        raise ValueError(f"unexpected court-form download format: {url}") from error


def _optional_english_period(value: str) -> tuple[date | None, date | None]:
    if value.casefold() in {"", "n/a", "not applicable"}:
        return None, None
    start, separator, end = value.partition(" to ")
    if not separator:
        return _english_date(value), None
    return _english_date(start), _english_date(end)


def _english_date(value: str) -> date:
    matched = re.fullmatch(
        r"([A-Za-z]+)\.?\s+(\d{1,2}),\s+(\d{4})",
        value,
    )
    if matched is None:
        raise ValueError(f"unexpected English date: {value!r}")
    month = _MONTHS.get(matched.group(1).casefold())
    if month is None:
        raise ValueError(f"unexpected English month: {matched.group(1)!r}")
    return date(int(matched.group(3)), month, int(matched.group(2)))


def _docx_items(body: bytes) -> tuple[str, ...]:
    try:
        archive = zipfile.ZipFile(BytesIO(body))
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("official DOCX is not a valid ZIP document") from error
    with archive:
        names = set(archive.namelist())
        if "word/document.xml" not in names:
            raise ValueError("official DOCX has no word/document.xml")
        ordered_names = (
            *sorted(
                name for name in names if re.fullmatch(r"word/header\d+\.xml", name)
            ),
            "word/document.xml",
            *(name for name in ("word/footnotes.xml", "word/endnotes.xml") if name in names),
            *sorted(
                name for name in names if re.fullmatch(r"word/footer\d+\.xml", name)
            ),
        )
        if sum(archive.getinfo(name).file_size for name in ordered_names) > (
            _MAX_WORD_XML_BYTES
        ):
            raise ValueError("official DOCX XML exceeds its extraction bound")
        items: list[str] = []
        for name in ordered_names:
            info = archive.getinfo(name)
            items.extend(_word_xml_items(archive.read(info)))
    return _deduplicated_items(items)


def _word_xml_items(value: bytes) -> tuple[str, ...]:
    try:
        root = ElementTree.fromstring(value)
    except ElementTree.ParseError as error:
        raise ValueError("official DOCX contains invalid WordprocessingML") from error
    paragraph_tag = f"{{{_WORD_NAMESPACE}}}p"
    text_tag = f"{{{_WORD_NAMESPACE}}}t"
    tab_tag = f"{{{_WORD_NAMESPACE}}}tab"
    break_tags = {
        f"{{{_WORD_NAMESPACE}}}br",
        f"{{{_WORD_NAMESPACE}}}cr",
    }
    instruction_tag = f"{{{_WORD_NAMESPACE}}}instrText"
    items: list[str] = []
    for paragraph in root.iter(paragraph_tag):
        pieces: list[str] = []
        for element in paragraph.iter():
            if element.tag == text_tag and element.text:
                pieces.append(element.text)
            elif element.tag == tab_tag:
                pieces.append(" ")
            elif element.tag in break_tags:
                pieces.append("\n")
            elif (
                element.tag == instruction_tag
                and element.text
                and "FORMCHECKBOX" in element.text
            ):
                pieces.append("[ ]")
        item = _normalize_block("".join(pieces))
        if item:
            items.append(item)
    return tuple(items)


def _pdf_items(body: bytes) -> tuple[str, ...]:
    reader = _pdf_reader(body)
    try:
        xfa_items = _xfa_items(reader)
        if xfa_items is not None:
            return xfa_items
        lines: list[str] = []
        for page in reader.pages:
            for raw_line in (page.extract_text() or "").splitlines():
                line = _normalize_inline(raw_line)
                if line:
                    lines.append(line)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("official PDF text extraction failed") from error
    return _deduplicated_items(lines)


def _pdf_reader(body: bytes) -> _PdfReader:
    try:
        from pypdf import PdfReader
    except ImportError as error:  # pragma: no cover - dependency failure is explicit
        raise RuntimeError(
            "PDF form extraction requires the pypdf dev dependency"
        ) from error
    try:
        reader = PdfReader(BytesIO(body), strict=True)
        if len(reader.pages) > _MAX_PDF_PAGES:
            raise ValueError("official PDF exceeds its page extraction bound")
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("official PDF parsing failed") from error
    return cast(_PdfReader, reader)


def _pdf_choice_label(value: object) -> str:
    if isinstance(value, list):
        if len(value) != 2:
            raise ValueError("official PDF choice has an unexpected value pair")
        value = value[1]
    return _normalize_inline(str(value))


def _xfa_items(reader: object) -> tuple[str, ...] | None:
    trailer = getattr(reader, "trailer", None)
    if trailer is None:
        return None
    root = trailer.get("/Root")
    if root is None:
        return None
    root = root.get_object()
    acroform = root.get("/AcroForm")
    if acroform is None:
        return None
    acroform = acroform.get_object()
    xfa = acroform.get("/XFA")
    if xfa is None:
        return None
    xfa = xfa.get_object()
    if not isinstance(xfa, list) or len(xfa) % 2:
        raise ValueError("official XFA form has an unexpected packet structure")
    templates = tuple(
        xfa[index + 1].get_object().get_data()
        for index in range(0, len(xfa), 2)
        if str(xfa[index]) == "template"
    )
    if len(templates) != 1:
        raise ValueError("official XFA form has no unique template packet")
    template = templates[0]
    if len(template) > _MAX_XFA_XML_BYTES:
        raise ValueError("official XFA template exceeds its extraction bound")
    return _xfa_template_items(template)


def _xfa_template_items(value: bytes) -> tuple[str, ...]:
    try:
        root = ElementTree.fromstring(value)
    except ElementTree.ParseError as error:
        raise ValueError("official XFA form contains invalid template XML") from error
    parent = {child: node for node in root.iter() for child in node}

    def local_name(node: ElementTree.Element) -> str:
        return node.tag.rsplit("}", 1)[-1]

    def is_hidden_field(node: ElementTree.Element) -> bool:
        while node in parent:
            node = parent[node]
            if local_name(node) == "field" and node.attrib.get("presence") == "hidden":
                return True
        return False

    items: list[str] = []
    for node in root.iter():
        name = local_name(node)
        if name == "value" and not is_hidden_field(node):
            items.extend(
                child.text or ""
                for child in node
                if local_name(child) == "text"
            )
        elif name == "exData" and not is_hidden_field(node):
            blocks = tuple(
                child
                for child in node.iter()
                if local_name(child) in {"p", "li", "tr"}
            )
            if blocks:
                items.extend("".join(block.itertext()) for block in blocks)
            else:
                items.append("".join(node.itertext()))
    return _deduplicated_items(items)


def _html_items(body: bytes) -> tuple[str, ...]:
    try:
        html = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("official HTML form is not UTF-8") from error
    root = parse_html(html)
    items = [
        _text(node)
        for node in _nodes(root)
        if node.tag in {"h1", "h2", "h3", "p", "li", "tr"}
    ]
    return _deduplicated_items(items)


def _deduplicated_items(values: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        normalized = _normalize_block(value)
        if normalized and (not result or result[-1] != normalized):
            result.append(normalized)
    return tuple(result)


def _normalize_block(value: str) -> str:
    return "\n".join(
        line
        for raw_line in value.replace("\xa0", " ").splitlines()
        if (line := _normalize_inline(raw_line))
    )


def _normalize_inline(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())

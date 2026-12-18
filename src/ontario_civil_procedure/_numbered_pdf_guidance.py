"""Extract recursively structured guidance from a numbered official PDF."""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

from ._official_html import GuidanceSection

_TOC_HEADING = re.compile(r"^(.*?)\s*\.{4,}\s*\d+\s*$")
_TOC_SPACED_HEADING = re.compile(r"^\s*(.*?)\s{2,}\d+\s*$")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(.*)$")
_LIST_ITEM = re.compile(
    r"^(?:\((?P<parenthesized>[a-z]+)\)|(?P<plain>[a-z]+)[.)])\s+(?P<text>.*)$",
    re.I,
)
_LATER_INLINE_ITEM = re.compile(r"[,;]\s+\([a-z]\)\s+", re.I)
_FOOTNOTE_START = re.compile(r"^(?P<number>[1-9]|1\d|2\d)\s+(?P<text>\D.*)$")
_BRACKETED_FOOTNOTE = re.compile(r"^\[(?P<number>\d+)\]\s+")


@dataclass(slots=True)
class _SectionBuilder:
    heading: str
    page_number: int
    fragments: list[str]
    list_ranges: list[tuple[int, int]]
    footnotes: list[str]


@dataclass(frozen=True, slots=True)
class _LayoutLine:
    text: str
    indent: int


def parse_numbered_pdf_guidance(
    value: bytes,
    *,
    source_url: str,
    title: str,
    expected_page_count: int,
    toc_page_count: int,
    expected_paragraphs: tuple[str, ...],
    repeated_headers: tuple[str, ...] = (),
) -> tuple[GuidanceSection, ...]:
    """Extract sections and nested paragraph fragments from one bounded PDF."""

    try:
        from pypdf import PdfReader
    except ImportError as error:  # pragma: no cover - dependency failure is explicit
        raise RuntimeError(
            "numbered PDF guidance extraction requires the pypdf dev dependency"
        ) from error
    try:
        reader = PdfReader(BytesIO(value), strict=True)
        pages = tuple(
            page.extract_text(extraction_mode="layout") or "" for page in reader.pages
        )
    except Exception as error:
        raise ValueError("official guidance PDF text extraction failed") from error
    if len(pages) != expected_page_count:
        raise ValueError(f"official guidance PDF page count changed: {len(pages)}")
    if " ".join(title.split()) not in " ".join(pages[0].split()):
        raise ValueError("official guidance PDF title changed")
    return structure_numbered_pdf_pages(
        pages,
        source_url=source_url,
        title=title,
        toc_page_count=toc_page_count,
        expected_paragraphs=expected_paragraphs,
        repeated_headers=repeated_headers,
    )


def structure_numbered_pdf_pages(
    pages: tuple[str, ...],
    *,
    source_url: str,
    title: str,
    toc_page_count: int,
    expected_paragraphs: tuple[str, ...],
    repeated_headers: tuple[str, ...] = (),
) -> tuple[GuidanceSection, ...]:
    """Structure already-extracted PDF pages for deterministic parser checks."""

    if not 0 < toc_page_count < len(pages):
        raise ValueError("numbered PDF guidance has an invalid contents-page count")
    if not expected_paragraphs or len(expected_paragraphs) != len(
        set(expected_paragraphs)
    ):
        raise ValueError("numbered PDF guidance requires unique expected paragraphs")
    headings = _contents_headings(pages[:toc_page_count], ignored_headings=(title,))
    if not headings:
        raise ValueError("numbered PDF guidance has no table-of-contents headings")

    expected_position = 0
    sections: list[_SectionBuilder] = []
    current: _SectionBuilder | None = None
    fragment_lines: list[str] = []
    loose_lines: list[str] = []
    fragment_list_indent: int | None = None
    root_indent: int | None = None
    root_text_indent: int | None = None
    active_list_start: int | None = None
    headers = {title.casefold(), *(item.casefold() for item in repeated_headers)}

    def flush_fragment() -> None:
        nonlocal fragment_lines, fragment_list_indent
        if fragment_lines:
            if current is None:
                raise ValueError("numbered PDF paragraph precedes its heading")
            current.fragments.append(_join_lines(fragment_lines))
            fragment_lines = []
            fragment_list_indent = None

    def flush_loose() -> None:
        nonlocal loose_lines
        if loose_lines:
            if current is None:
                raise ValueError("numbered PDF text precedes its heading")
            current.fragments.append(_join_lines(loose_lines))
            loose_lines = []

    def close_list() -> None:
        nonlocal active_list_start
        if active_list_start is None:
            return
        if current is None:
            raise ValueError("numbered PDF list precedes its heading")
        stop = len(current.fragments)
        if active_list_start == stop:
            raise ValueError("numbered PDF list has no items")
        current.list_ranges.append((active_list_start, stop))
        active_list_start = None

    def finish_content() -> None:
        flush_fragment()
        flush_loose()
        close_list()

    for page_number, page in enumerate(pages[toc_page_count:], toc_page_count + 1):
        lines, footnotes = _page_lines(page, headers)
        page_section_text: list[tuple[_SectionBuilder, list[str]]] = []
        position = 0
        while position < len(lines):
            heading, consumed = _body_heading(
                tuple(line.text for line in lines), position, headings
            )
            if heading is not None:
                finish_content()
                current = _SectionBuilder(heading, page_number, [], [], [])
                sections.append(current)
                root_indent = None
                root_text_indent = None
                _retain_page_text(
                    page_section_text,
                    current,
                    tuple(line.text for line in lines[position : position + consumed]),
                )
                position += consumed
                continue
            line = lines[position]
            position += 1
            if current is not None:
                _retain_page_text(page_section_text, current, (line.text,))

            numbered = _NUMBERED.fullmatch(line.text)
            expected = (
                expected_paragraphs[expected_position]
                if expected_position < len(expected_paragraphs)
                else None
            )
            if numbered is not None and numbered.group(1) == expected:
                finish_content()
                fragment_lines = [line.text]
                root_indent = line.indent
                root_text_indent = None
                expected_position += 1
                continue
            labeled = _normalized_list_item(line.text)
            starts_sequence = labeled is not None and labeled.startswith(
                ("(a) ", "(i) ")
            )
            if labeled is not None and (
                active_list_start is not None or starts_sequence
            ):
                flush_fragment()
                flush_loose()
                if current is None:
                    raise ValueError("numbered PDF list precedes its heading")
                if active_list_start is None:
                    active_list_start = len(current.fragments)
                fragment_lines = [labeled]
                fragment_list_indent = line.indent
                continue
            if fragment_lines:
                returns_to_parent = fragment_list_indent is not None and (
                    line.indent < fragment_list_indent
                    or (
                        root_text_indent is not None and line.indent <= root_text_indent
                    )
                )
                if returns_to_parent:
                    flush_fragment()
                    close_list()
                    loose_lines = [line.text]
                else:
                    fragment_lines.append(line.text)
                    if fragment_list_indent is None and root_indent is not None:
                        root_text_indent = (
                            line.indent
                            if root_text_indent is None
                            else min(root_text_indent, line.indent)
                        )
            else:
                loose_lines.append(line.text)
        if footnotes:
            for footnote in footnotes:
                number_match = _BRACKETED_FOOTNOTE.match(footnote)
                if number_match is None:
                    raise ValueError("numbered PDF has a malformed footnote")
                number = number_match.group("number")
                owners = tuple(
                    builder
                    for builder, text in page_section_text
                    if _has_footnote_reference(" ".join(text), number)
                )
                if len(owners) != 1:
                    raise ValueError(
                        f"numbered PDF footnote {number} has {len(owners)} section owners"
                    )
                owners[0].footnotes.append(footnote)
    finish_content()

    seen = expected_paragraphs[:expected_position]
    if seen != expected_paragraphs:
        missing = expected_paragraphs[expected_position:]
        raise ValueError(
            "numbered PDF guidance paragraphs changed; missing " + ", ".join(missing)
        )
    result = tuple(
        GuidanceSection(
            path=(title, section.heading),
            fragments=tuple((*section.fragments, *section.footnotes)),
            url=f"{source_url}#page={section.page_number}",
            list_ranges=tuple(section.list_ranges),
        )
        for section in sections
        if section.fragments
    )
    if not result:
        raise ValueError("numbered PDF guidance has no usable sections")
    return result


def _contents_headings(
    pages: tuple[str, ...], *, ignored_headings: tuple[str, ...] = ()
) -> dict[str, str]:
    headings: dict[str, str] = {}
    ignored = {_heading_key(value) for value in ignored_headings}
    for page in pages:
        pending: list[str] = []
        for raw_line in page.splitlines():
            line = " ".join(raw_line.split())
            if not line:
                pending = []
                continue
            if line.casefold() in {"contents", "table of contents"}:
                pending = []
                continue
            match = _TOC_HEADING.fullmatch(line) or _TOC_SPACED_HEADING.fullmatch(
                raw_line
            )
            if match is None:
                pending = [*pending[-1:], line]
                continue
            heading = " ".join(match.group(1).split())
            heading = " ".join(part for part in (*pending, heading) if part).strip()
            pending = []
            if not heading:
                continue
            if re.match(r"^\d+(?:\.\d+)*\.\s+", heading):
                continue
            key = _heading_key(heading)
            if key in ignored:
                continue
            if key in headings:
                raise ValueError(f"numbered PDF repeats contents heading: {heading}")
            headings[key] = heading
    return headings


def _body_heading(
    lines: tuple[str, ...],
    position: int,
    headings: dict[str, str],
) -> tuple[str | None, int]:
    for count in range(min(3, len(lines) - position), 0, -1):
        candidate = " ".join(lines[position : position + count])
        heading = headings.get(_heading_key(candidate))
        if heading is None:
            without_footnote = re.sub(r"(?<=\D)\d{1,2}$", "", candidate)
            heading = headings.get(_heading_key(without_footnote))
        if heading is not None:
            return heading, count
    return None, 0


def _heading_key(value: str) -> str:
    return " ".join(value.split()).rstrip(".").casefold()


def _has_footnote_reference(text: str, number: str) -> bool:
    return re.search(rf"(?<![\d\s/–-]){re.escape(number)}(?!\d)", text) is not None


def _retain_page_text(
    sections: list[tuple[_SectionBuilder, list[str]]],
    builder: _SectionBuilder,
    values: tuple[str, ...],
) -> None:
    for existing, text in sections:
        if existing is builder:
            text.extend(values)
            return
    sections.append((builder, list(values)))


def _is_repeated_header(line: str, headers: set[str]) -> bool:
    folded = line.casefold()
    if folded in headers or line.isdecimal():
        return True
    return any(
        folded.startswith(f"{header} ")
        and folded.removeprefix(f"{header} ").isdecimal()
        for header in headers
    )


def _normalized_list_item(line: str) -> str | None:
    match = _LIST_ITEM.fullmatch(line)
    if match is None:
        return None
    label = match.group("parenthesized") or match.group("plain")
    if label is None or (
        len(label) > 1
        and label.casefold() not in {"ii", "iii", "iv", "vi", "vii", "viii", "ix"}
    ):
        return None
    text = match.group("text")
    if _LATER_INLINE_ITEM.search(text):
        return None
    return f"({label.casefold()}) {text}"


def _page_lines(
    page: str,
    headers: set[str],
) -> tuple[tuple[_LayoutLine, ...], tuple[str, ...]]:
    lines = tuple(
        _LayoutLine(
            " ".join(raw_line.replace("\uf0b7", "•").split()),
            len(raw_line.expandtabs()) - len(raw_line.expandtabs().lstrip()),
        )
        for raw_line in page.splitlines()
        if raw_line.strip()
        and not _is_repeated_header(" ".join(raw_line.split()), headers)
    )
    footnote_position = next(
        (
            index
            for index, line in enumerate(lines)
            if line.indent == 0 and _FOOTNOTE_START.fullmatch(line.text)
        ),
        None,
    )
    if footnote_position is None:
        return lines, ()

    footnotes: list[str] = []
    current: list[str] = []
    for line in lines[footnote_position:]:
        match = _FOOTNOTE_START.fullmatch(line.text) if line.indent == 0 else None
        if match is not None:
            if current:
                footnotes.append(_join_lines(current))
            current = [f"[{match.group('number')}] {match.group('text')}"]
        elif current:
            current.append(line.text)
    if current:
        footnotes.append(_join_lines(current))
    return lines[:footnote_position], tuple(footnotes)


def _join_lines(lines: list[str]) -> str:
    value = lines[0]
    for line in lines[1:]:
        if line.startswith("•"):
            value = f"{value}\n{line}"
        elif value.endswith("-"):
            value += line
        else:
            value = f"{value} {line}"
    return value

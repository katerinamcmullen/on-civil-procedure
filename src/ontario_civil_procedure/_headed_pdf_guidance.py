"""Extract ordered, recursively structured guidance from explicitly headed PDFs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

from ._official_html import GuidanceSection


@dataclass(frozen=True, slots=True)
class PdfHeading:
    marker: str
    label: str
    level: int

    def __post_init__(self) -> None:
        if self.level < 1:
            raise ValueError("PDF heading level must be positive")


@dataclass(frozen=True, slots=True)
class _LayoutLine:
    raw: str
    text: str
    indent: int
    blank_before: bool


@dataclass(slots=True)
class _SectionBuilder:
    path: tuple[str, ...]
    page_number: int
    fragments: list[str]
    outline_levels: list[int | None]
    fragment_urls: list[str]


@dataclass(frozen=True, slots=True)
class _Marker:
    family: str
    text: str
    indent: int


_DECIMAL_MARKER = re.compile(
    r"^(?P<indent>\s*)(?P<label>\d+(?:\.\d+)*)(?:\.\s*|\s{2,})"
    r"(?P<text>\S.*)$"
)
_ALPHA_MARKER = re.compile(
    r"^(?P<indent>\s*)(?:\((?P<paren>[a-z]+)\)|(?P<plain>[a-z]+)[.)])"
    r"(?P<text>\s+\S.*)$",
    re.I,
)
_BULLET_MARKER = re.compile(r"^(?P<indent>\s*)(?P<label>[-•▪])(?P<text>\s+\S.*)$")
_CIRCLE_MARKER = re.compile(r"^(?P<indent>\s*)o(?P<text>\s{2,}\S.*)$")
_ROMAN_LABELS = frozenset({"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"})
_FOOTNOTE_START = re.compile(r"^\s*\d{1,3} [^ \d].*$")


def parse_headed_pdf_guidance(
    value: bytes,
    *,
    source_url: str,
    title: str,
    title_marker: str,
    expected_page_count: int,
    first_page: int,
    last_page: int,
    headings: tuple[PdfHeading, ...] = (),
    ignored_blocks: tuple[str, ...] = (),
    text_replacements: tuple[tuple[str, str], ...] = (),
) -> tuple[GuidanceSection, ...]:
    """Split a reviewed PDF at its outline while preserving reading order."""

    try:
        from pypdf import PdfReader
    except ImportError as error:  # pragma: no cover - update environment guard
        raise RuntimeError(
            "headed PDF guidance extraction requires the pypdf dev dependency"
        ) from error
    try:
        reader = PdfReader(BytesIO(value), strict=True)
        pages = tuple(
            page.extract_text(extraction_mode="layout") or "" for page in reader.pages
        )
    except Exception as error:
        raise ValueError("official headed PDF text extraction failed") from error
    return structure_headed_pdf_pages(
        pages,
        source_url=source_url,
        title=title,
        title_marker=title_marker,
        expected_page_count=expected_page_count,
        first_page=first_page,
        last_page=last_page,
        headings=headings,
        ignored_blocks=ignored_blocks,
        text_replacements=text_replacements,
    )


def structure_headed_pdf_pages(
    pages: tuple[str, ...],
    *,
    source_url: str,
    title: str,
    title_marker: str,
    expected_page_count: int,
    first_page: int,
    last_page: int,
    headings: tuple[PdfHeading, ...] = (),
    ignored_blocks: tuple[str, ...] = (),
    text_replacements: tuple[tuple[str, str], ...] = (),
) -> tuple[GuidanceSection, ...]:
    """Structure already-extracted layout text for deterministic parser checks."""

    if len(pages) != expected_page_count:
        raise ValueError(f"official headed PDF page count changed: {len(pages)}")
    if not 1 <= first_page <= last_page <= len(pages):
        raise ValueError("official headed PDF page range is invalid")
    if _normalize(title_marker) not in _normalize(pages[0]):
        raise ValueError("official headed PDF title changed")
    ignored = tuple(re.compile(pattern, re.I) for pattern in ignored_blocks)

    hierarchy: dict[int, str] = {}
    expected_heading = 0
    sections: list[_SectionBuilder] = []
    current: _SectionBuilder | None = None
    fragment_lines: list[str] = []
    fragment_level: int | None = None
    fragment_url: str | None = None
    content_lines: list[str] = []
    active_families: list[str] = []
    active_indents: list[int] = []

    def ensure_section(page_number: int) -> _SectionBuilder:
        nonlocal current
        if current is None:
            path = tuple(hierarchy[index] for index in sorted(hierarchy))
            current = _SectionBuilder(
                (title, *(path or ("Overview",))),
                page_number,
                [],
                [],
                [],
            )
        return current

    def flush_fragment() -> None:
        nonlocal fragment_lines, fragment_level, fragment_url
        if not fragment_lines:
            return
        if current is None:
            raise ValueError("headed PDF text precedes its section")
        if fragment_url is None:
            raise ValueError("headed PDF fragment lost its source page")
        current.fragments.append(_join_lines(fragment_lines))
        current.outline_levels.append(fragment_level)
        current.fragment_urls.append(fragment_url)
        fragment_lines = []
        fragment_level = None
        fragment_url = None

    def finish_section() -> None:
        nonlocal current
        flush_fragment()
        if current is not None and not current.fragments:
            sections.remove(current)
        current = None

    for page_number in range(first_page, last_page + 1):
        lines = _page_lines(
            pages[page_number - 1],
            ignored,
            text_replacements,
        )
        position = 0
        while position < len(lines):
            remaining = headings[expected_heading:]
            heading, remainder, consumed = _heading_from_lines(
                lines,
                position,
                remaining[:1],
            )
            if heading is None:
                later, _later_remainder, _later_consumed = _heading_from_lines(
                    lines,
                    position,
                    remaining[1:],
                )
                if later is not None:
                    raise ValueError("official headed PDF outline changed")
            else:
                finish_section()
                hierarchy[heading.level] = heading.label
                for level in tuple(hierarchy):
                    if level > heading.level:
                        del hierarchy[level]
                expected_heading += 1
                active_families = []
                active_indents = []
                current = _SectionBuilder(
                    (
                        title,
                        *(hierarchy[index] for index in sorted(hierarchy)),
                    ),
                    page_number,
                    [],
                    [],
                    [],
                )
                sections.append(current)
                if remainder:
                    fragment_lines = [remainder]
                    fragment_url = f"{source_url}#page={page_number}"
                    content_lines.append(remainder)
                position += consumed
                continue

            line = lines[position]
            position += 1
            first_line_on_page = position == 1
            section = ensure_section(page_number)
            if section not in sections:
                sections.append(section)
            marker = _marker(line)
            if marker is not None:
                flush_fragment()
                level = _outline_level(marker, active_families)
                if level > len(active_families):
                    raise ValueError("official headed PDF list skips a parent level")
                active_families = [*active_families[:level], marker.family]
                active_indents = [*active_indents[:level], marker.indent]
                fragment_lines = [marker.text]
                fragment_level = level
                fragment_url = f"{source_url}#page={page_number}"
                content_lines.append(marker.text)
                continue

            returns_to_parent = (
                fragment_level is not None
                and active_indents
                and line.indent <= active_indents[-1]
            )
            continues_prior_page = (
                first_line_on_page
                and page_number > first_page
                and fragment_level is not None
                and active_indents
                and line.indent > active_indents[-1] + 4
            )
            if (
                (line.blank_before and not continues_prior_page) or returns_to_parent
            ) and fragment_lines:
                flush_fragment()
                nested_level = _unlabelled_outline_level(
                    line,
                    active_families,
                    active_indents,
                )
                if nested_level is None:
                    active_families = []
                    active_indents = []
                elif nested_level is not None:
                    active_families = [
                        *active_families[:nested_level],
                        "unlabelled",
                    ]
                    active_indents = [*active_indents[:nested_level], line.indent]
                fragment_level = nested_level
                fragment_url = f"{source_url}#page={page_number}"
            elif not fragment_lines:
                fragment_url = f"{source_url}#page={page_number}"
            fragment_lines.append(line.text)
            content_lines.append(line.text)

    finish_section()
    if expected_heading != len(headings):
        missing = headings[expected_heading:]
        raise ValueError(
            "official headed PDF lost headings: "
            + ", ".join(item.marker for item in missing)
        )
    if not sections:
        raise ValueError("official headed PDF has no usable sections")

    result = tuple(
        GuidanceSection(
            path=section.path,
            fragments=tuple(section.fragments),
            url=f"{source_url}#page={section.page_number}",
            outline_levels=tuple(section.outline_levels),
            fragment_urls=tuple(section.fragment_urls),
        )
        for section in sections
    )
    output_lines = [fragment for section in result for fragment in section.fragments]
    if _conservation_text(content_lines) != _conservation_text(output_lines):
        raise ValueError("official headed PDF text order or content was not conserved")
    return result


def _page_lines(
    page: str,
    ignored: tuple[re.Pattern[str], ...],
    text_replacements: tuple[tuple[str, str], ...],
) -> tuple[_LayoutLine, ...]:
    lines: list[_LayoutLine] = []
    blank_before = True
    in_footnotes = False
    for raw in page.splitlines():
        if not raw.strip():
            blank_before = True
            continue
        cleaned = raw.replace("\uf0b7", "•").replace("\uf0a7", "▪")
        cleaned = re.sub(r"\s{4,}REMARK\s*$", "", cleaned)
        text = _normalize(cleaned)
        for old, new in text_replacements:
            text = text.replace(old, new)
        if not text or any(pattern.fullmatch(text) for pattern in ignored):
            continue
        if _FOOTNOTE_START.fullmatch(cleaned) and blank_before:
            in_footnotes = True
        if in_footnotes:
            continue
        lines.append(
            _LayoutLine(
                raw=cleaned,
                text=text,
                indent=len(cleaned.expandtabs()) - len(cleaned.expandtabs().lstrip()),
                blank_before=blank_before,
            )
        )
        blank_before = False
    return tuple(lines)


def _marker(line: _LayoutLine) -> _Marker | None:
    raw = line.raw
    if match := _DECIMAL_MARKER.fullmatch(raw):
        return _Marker(
            "decimal",
            f"{match.group('label')}. {_normalize(match.group('text'))}",
            line.indent,
        )
    if match := _ALPHA_MARKER.fullmatch(raw):
        label = (match.group("paren") or match.group("plain")).casefold()
        if len(label) > 1 and label not in _ROMAN_LABELS:
            return None
        family = "roman" if label in _ROMAN_LABELS else "alpha"
        return _Marker(
            family,
            f"({label}) {_normalize(match.group('text'))}",
            line.indent,
        )
    if match := _BULLET_MARKER.fullmatch(raw):
        label = match.group("label")
        family = "square" if label == "▪" else "bullet"
        return _Marker(
            family,
            f"{label} {_normalize(match.group('text'))}",
            line.indent,
        )
    if match := _CIRCLE_MARKER.fullmatch(raw):
        return _Marker(
            "circle",
            f"o {_normalize(match.group('text'))}",
            line.indent,
        )
    return None


def _outline_level(marker: _Marker, active: list[str]) -> int:
    if marker.family == "decimal":
        return 0
    if marker.family == "alpha":
        return 1 if active and active[0] == "decimal" else 0
    if marker.family == "roman":
        if len(active) > 1 and active[1] in {"alpha", "bullet"}:
            return 2
        return 1 if active and active[0] == "decimal" else 0
    if marker.family == "bullet":
        return 1 if active and active[0] == "decimal" else 0
    if marker.family == "circle":
        return 2 if len(active) > 1 else (1 if active else 0)
    if marker.family == "square":
        return 3 if len(active) > 2 else (1 if active else 0)
    raise AssertionError(f"unknown PDF list family: {marker.family}")


def _unlabelled_outline_level(
    line: _LayoutLine,
    active_families: list[str],
    active_indents: list[int],
) -> int | None:
    if not active_families or not active_indents:
        return None
    if line.text.startswith("**") and active_families[0] == "decimal":
        return 1
    for level in range(len(active_indents) - 1, -1, -1):
        if line.indent > active_indents[level] + 4:
            return level + 1
    return None


def _heading_at_start(
    value: str,
    headings: tuple[PdfHeading, ...],
) -> tuple[PdfHeading | None, str]:
    folded = value.casefold()
    matches = tuple(
        heading
        for heading in headings
        if folded == heading.marker.casefold()
        or folded.startswith(f"{heading.marker.casefold()} ")
    )
    if not matches:
        return None, ""
    heading = max(matches, key=lambda item: len(item.marker))
    return heading, value[len(heading.marker) :].strip()


def _heading_from_lines(
    lines: tuple[_LayoutLine, ...],
    position: int,
    headings: tuple[PdfHeading, ...],
) -> tuple[PdfHeading | None, str, int]:
    for count in range(1, min(3, len(lines) - position) + 1):
        heading, remainder = _heading_at_start(
            " ".join(line.text for line in lines[position : position + count]),
            headings,
        )
        if heading is not None:
            return heading, remainder, count
    return None, "", 0


def _join_lines(lines: list[str]) -> str:
    value = lines[0]
    for line in lines[1:]:
        if value.endswith("-") and line[:1].islower():
            value += line
        else:
            value = f"{value} {line}"
    return value


def _conservation_text(values: list[str]) -> str:
    value = " ".join(" ".join(values).split())
    return re.sub(r"-\s+(?=[a-z])", "-", value)


def _normalize(value: str) -> str:
    normalized = " ".join(value.replace("\xa0", " ").split())
    normalized = re.sub(r"\s+([,.;:])", r"\1", normalized)
    return re.sub(r"(?<=\d)-\s+(?=[A-Za-z])", "-", normalized)

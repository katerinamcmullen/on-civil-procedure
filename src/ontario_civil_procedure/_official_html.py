"""Small HTML helpers for deterministic official-source ingestion."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Iterator
from urllib.parse import quote, urldefrag, urljoin, urlparse

_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_INVISIBLE_TEXT_TAGS = {"noscript", "script", "style", "svg", "template"}
_HIDDEN_TAGS = {
    "aside",
    "footer",
    "form",
    "header",
    "nav",
    "noscript",
    "script",
    "style",
    "svg",
    "template",
}
_WALK_HIDDEN_TAGS = _HIDDEN_TAGS | {"button"}
_WALK_HIDDEN_CLASSES = {"modal-footer"}
_WALK_HIDDEN_IDS = {"toc_container"}
_IGNORED_FRAGMENTS = {
    "close",
    "close modal",
    "content area here",
    "information",
    "more if needed",
    "quick jump to...",
    "read full article",
}
_URL_SAFE_CHARACTERS = ":/?#[]@!$&'()*+,;=%"
_TEXT_BLOCK_TAGS = {"blockquote", "caption", "dd", "dt", "li", "p", "tr"}
_BLOCK_TAGS = _TEXT_BLOCK_TAGS | {
    "article",
    "button",
    "details",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "main",
    "ol",
    "section",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "ul",
}
_CONTENT_IDS = ("main-content", "theme-main", "ocoa-right-wrapper", "content")


@dataclass
class HtmlNode:
    tag: str
    attrs: dict[str, str]
    parent: HtmlNode | None
    children: list[HtmlNode | str] = field(default_factory=list)


class _TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = HtmlNode("document", {}, None)
        self._stack = [self.root]

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        node = HtmlNode(
            tag.casefold(),
            {name.casefold(): value or "" for name, value in attrs},
            self._stack[-1],
        )
        self._stack[-1].children.append(node)
        if node.tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.handle_starttag(tag, attrs)
        if tag.casefold() not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.casefold()
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == normalized:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored_depth = 0
        self.parts: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        elif tag == "img" and self._ignored_depth == 0:
            values = dict(attrs)
            self.parts.append(
                f"[image {values.get('src') or ''} {values.get('alt') or ''}]"
            )

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth = max(0, self._ignored_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._ignored_depth == 0 and data.strip():
            self.parts.append(data)


@dataclass(frozen=True)
class GuidanceSection:
    path: tuple[str, ...]
    fragments: tuple[str, ...]
    url: str
    list_ranges: tuple[tuple[int, int], ...] = ()
    outline_levels: tuple[int | None, ...] = ()
    fragment_urls: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.outline_levels and len(self.outline_levels) != len(self.fragments):
            raise ValueError("guidance outline levels must align with fragments")
        if any(level is not None and level < 0 for level in self.outline_levels):
            raise ValueError("guidance outline levels cannot be negative")
        if self.fragment_urls and len(self.fragment_urls) != len(self.fragments):
            raise ValueError("guidance fragment URLs must align with fragments")


def parse_html(value: str) -> HtmlNode:
    parser = _TreeParser()
    parser.feed(value)
    parser.close()
    return parser.root


def official_page_digest(value: str) -> str:
    """Hash normalized visible text while ignoring transient page scripts."""

    parser = _VisibleTextParser()
    parser.feed(value)
    parser.close()
    visible_text = " ".join(" ".join(parser.parts).split())
    return hashlib.sha256(visible_text.encode()).hexdigest()


def nodes(node: HtmlNode, *, tag: str | None = None) -> Iterator[HtmlNode]:
    for child in node.children:
        if not isinstance(child, HtmlNode):
            continue
        if tag is None or child.tag == tag:
            yield child
        yield from nodes(child, tag=tag)


def classes(node: HtmlNode) -> set[str]:
    return set(node.attrs.get("class", "").split())


def text(node: HtmlNode) -> str:
    parts: list[str] = []

    def collect(current: HtmlNode) -> None:
        if current.tag in _INVISIBLE_TEXT_TAGS:
            return
        for child in current.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                collect(child)

    collect(node)
    return " ".join(" ".join(parts).replace("\xa0", " ").split())


def exact_text(node: HtmlNode) -> str:
    """Return source text without inserting spaces around inline markup."""

    parts: list[str] = []

    def collect(current: HtmlNode) -> None:
        if current.tag in _INVISIBLE_TEXT_TAGS:
            return
        for child in current.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                collect(child)

    collect(node)
    return " ".join("".join(parts).replace("\xa0", " ").split())


def first_descendant(
    node: HtmlNode,
    *,
    tag: str | None = None,
    node_id: str | None = None,
    class_name: str | None = None,
) -> HtmlNode | None:
    for candidate in nodes(node):
        if tag is not None and candidate.tag != tag:
            continue
        if node_id is not None and candidate.attrs.get("id") != node_id:
            continue
        if class_name is not None and class_name not in classes(candidate):
            continue
        return candidate
    return None


def direct_nodes(node: HtmlNode) -> tuple[HtmlNode, ...]:
    return tuple(child for child in node.children if isinstance(child, HtmlNode))


def slug(value: str, *, maximum: int = 100) -> str:
    ascii_value = (
        unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    )
    normalized = re.sub(r"[^a-z0-9]+", "-", ascii_value.casefold()).strip("-")
    if not normalized:
        normalized = hashlib.sha256(value.encode()).hexdigest()[:12]
    if len(normalized) <= maximum:
        return normalized
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:10]
    return f"{normalized[: maximum - 11].rstrip('-')}-{digest}"


def rich_text(node: HtmlNode, *, base_url: str) -> str:
    parts: list[str] = []

    def collect(current: HtmlNode) -> None:
        if current.tag in _INVISIBLE_TEXT_TAGS:
            return
        if current.tag == "a":
            parts.extend(_link_parts(current, base_url=base_url))
            return
        for child in current.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                collect(child)

    collect(node)
    return " ".join(" ".join(parts).replace("\xa0", " ").split())


def _ordered_content(
    node: HtmlNode,
    *,
    base_url: str,
) -> Iterator[str | HtmlNode]:
    """Yield inline runs and nested blocks in their source order."""

    parts: list[str] = []

    def flush() -> str:
        value = " ".join(" ".join(parts).replace("\xa0", " ").split())
        parts.clear()
        return value

    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
            continue
        if child.tag in _INVISIBLE_TEXT_TAGS:
            continue
        contains_block = child.tag in _BLOCK_TAGS or any(
            descendant.tag in _BLOCK_TAGS for descendant in nodes(child)
        )
        if contains_block:
            if value := flush():
                yield value
            if child.tag in _BLOCK_TAGS:
                yield child
            else:
                yield from _ordered_content(child, base_url=base_url)
            continue
        if child.tag == "a":
            parts.extend(_link_parts(child, base_url=base_url))
        elif value := rich_text(child, base_url=base_url):
            parts.append(value)
    if value := flush():
        yield value


def _link_parts(node: HtmlNode, *, base_url: str) -> tuple[str, ...]:
    label = text(node)
    href = node.attrs.get("href", "").strip()
    parts = [label] if label else []
    if href and "\\" not in href:
        absolute = quote(urljoin(base_url, href), safe=_URL_SAFE_CHARACTERS)
        if urlparse(absolute).scheme == "https" and absolute not in label:
            parts.append(f"[{absolute}]")
    return tuple(parts)


def _table_fragments(node: HtmlNode, *, base_url: str) -> tuple[str, ...]:
    """Render table rows while carrying row-spanning cells into later rows."""

    rows = tuple(
        row
        for row in nodes(node, tag="tr")
        if not _inside_nested_table(row, table=node)
    )
    pending: dict[int, tuple[int, str]] = {}
    rendered: list[list[str]] = []
    maximum_columns = 0
    for row in rows:
        values: dict[int, str] = {}
        next_pending: dict[int, tuple[int, str]] = {}
        for column, (remaining, value) in pending.items():
            values[column] = value
            if remaining > 1:
                next_pending[column] = (remaining - 1, value)

        column = 0
        for cell in (child for child in direct_nodes(row) if child.tag in {"td", "th"}):
            value = rich_text(cell, base_url=base_url) or "—"
            colspan = _table_span(cell, "colspan")
            rowspan = _table_span(cell, "rowspan")
            while any(
                occupied in values for occupied in range(column, column + colspan)
            ):
                column += 1
            for occupied in range(column, column + colspan):
                values[occupied] = value
                if rowspan > 1:
                    next_pending[occupied] = (rowspan - 1, value)
            column += colspan

        width = max(values, default=-1) + 1
        if width:
            rendered.append([values.get(index, "—") for index in range(width)])
            maximum_columns = max(maximum_columns, width)
        pending = next_pending
    return tuple(
        " | ".join((*row, *("—" for _ in range(maximum_columns - len(row)))))
        for row in rendered
    )


def _inside_nested_table(node: HtmlNode, *, table: HtmlNode) -> bool:
    parent = node.parent
    while parent is not None and parent is not table:
        if parent.tag == "table":
            return True
        parent = parent.parent
    return False


def _table_span(node: HtmlNode, attribute: str) -> int:
    value = node.attrs.get(attribute, "1")
    return int(value) if value.isdigit() and 1 <= int(value) <= 100 else 1


def _heading_text(node: HtmlNode) -> str:
    """Read a heading without absorbing navigation blocks nested inside it."""

    parts: list[str] = []

    def collect(current: HtmlNode) -> None:
        for child in current.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag not in _INVISIBLE_TEXT_TAGS | _BLOCK_TAGS:
                collect(child)

    collect(node)
    return " ".join(" ".join(parts).replace("\xa0", " ").split())


def parse_ontario_guidance_sections(
    html: str,
    *,
    url: str,
) -> tuple[GuidanceSection, ...]:
    root = parse_html(html)
    bodies = tuple(node for node in nodes(root) if "body-field" in classes(node))
    if not bodies:
        raise ValueError(f"Ontario guidance content was not found: {url}")
    body = max(bodies, key=lambda node: len(text(node)))
    hierarchy: dict[int, str] = {}
    path: tuple[str, ...] = ("Overview",)
    fragments: list[str] = []
    sections: list[GuidanceSection] = []

    def finish() -> None:
        if fragments:
            sections.append(
                GuidanceSection(
                    path=path,
                    fragments=tuple(fragments),
                    url=url,
                )
            )
            fragments.clear()

    for node in direct_nodes(body):
        if node.tag in _HIDDEN_TAGS:
            continue
        heading = node.tag in {"h2", "h3", "h4"}
        if heading:
            finish()
            level = int(node.tag[1])
            hierarchy[level] = text(node)
            for child_level in tuple(hierarchy):
                if child_level > level:
                    del hierarchy[child_level]
            path = tuple(hierarchy[item] for item in sorted(hierarchy) if item <= level)
            continue
        rendered = rich_text(node, base_url=url)
        if rendered:
            fragments.append(rendered)
    finish()
    retained = tuple(
        section
        for section in sections
        if section.path[-1].casefold() not in {"find a lawyer", "related information"}
    )
    if not retained:
        raise ValueError(f"Ontario guidance page has no usable sections: {url}")
    return retained


def document_urls(html: str, *, root_url: str) -> tuple[str, ...]:
    """Return a government document's root and linked chapter pages in order."""

    root = parse_html(html)
    prefix = root_url.rstrip("/")
    discovered = [prefix]
    seen = {prefix}
    for link in nodes(root, tag="a"):
        href = link.attrs.get("href", "").strip()
        if not href:
            continue
        absolute = urldefrag(urljoin(root_url, href)).url.rstrip("/")
        if absolute != prefix and not absolute.startswith(prefix + "/"):
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        discovered.append(absolute)
    return tuple(discovered)


def chunk_section(
    section: GuidanceSection,
    *,
    maximum: int = 5_000,
) -> tuple[GuidanceSection, ...]:
    chunks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    current_length = 0
    for index, fragment in enumerate(section.fragments):
        added = len(fragment) + (1 if current else 0)
        safe_boundary = (
            not section.outline_levels
            or section.outline_levels[index] in {None, 0}
        )
        if current and current_length + added > maximum and safe_boundary:
            chunks.append(current)
            current = []
            current_length = 0
        current.append((index, fragment))
        current_length += len(fragment) + (1 if current_length else 0)
    if current:
        chunks.append(current)
    if len(chunks) == 1:
        return (section,)
    result: list[GuidanceSection] = []
    for part, chunk in enumerate(chunks, start=1):
        start = chunk[0][0]
        stop = chunk[-1][0] + 1
        fragment_urls = (
            section.fragment_urls[start:stop] if section.fragment_urls else ()
        )
        list_ranges = tuple(
            (max(interval_start, start) - start, min(interval_stop, stop) - start)
            for interval_start, interval_stop in section.list_ranges
            if max(interval_start, start) < min(interval_stop, stop)
        )
        result.append(
            GuidanceSection(
                path=(*section.path, f"part {part}"),
                fragments=tuple(fragment for _index, fragment in chunk),
                url=fragment_urls[0] if fragment_urls else section.url,
                list_ranges=list_ranges,
                outline_levels=(
                    section.outline_levels[start:stop]
                    if section.outline_levels
                    else ()
                ),
                fragment_urls=fragment_urls,
            )
        )
    return tuple(result)


def parse_page_sections(
    html: str,
    *,
    url: str,
    button_headings: bool = False,
    list_labels: bool = False,
) -> tuple[GuidanceSection, ...]:
    """Split an official page into heading-scoped, searchable text records."""

    root = parse_html(html)
    content = next(
        (
            candidate
            for node_id in _CONTENT_IDS
            if (candidate := first_descendant(root, node_id=node_id)) is not None
        ),
        None,
    )
    if content is None:
        candidates = tuple(nodes(root, tag="main"))
        if not candidates:
            candidates = tuple(nodes(root, tag="article"))
        if not candidates:
            candidates = tuple(nodes(root, tag="div"))
        if not candidates:
            raise ValueError(f"official page content was not found: {url}")
        content = max(candidates, key=lambda node: len(text(node)))

    title = next(
        (
            value
            for heading in nodes(content, tag="h1")
            if (value := _heading_text(heading))
        ),
        None,
    )
    if title is None:
        raise ValueError(f"official page title was not found: {url}")

    hierarchy: dict[int, str] = {}
    path: tuple[str, ...] = (title, "Overview")
    section_url = url
    fragments: list[str] = []
    list_ranges: list[tuple[int, int]] = []
    sections: list[GuidanceSection] = []
    reached_title = False

    def finish() -> None:
        if fragments:
            sections.append(
                GuidanceSection(
                    path=path,
                    fragments=tuple(fragments),
                    url=section_url,
                    list_ranges=tuple(sorted(list_ranges)),
                )
            )
            fragments.clear()
            list_ranges.clear()

    def add_fragment(value: str) -> None:
        normalized = value.casefold()
        if normalized in _IGNORED_FRAGMENTS:
            return
        if normalized == "expand all collapse all":
            return
        if normalized.startswith("print all [https://www.ontario.ca/"):
            return
        if re.fullmatch(r"date modified:\s*\d{4}-\d{2}-\d{2}", normalized):
            return
        if re.fullmatch(r"\[\d+\]", value):
            return
        if fragments and fragments[-1] == value:
            return
        fragments.append(value)

    def add_node_fragment(node: HtmlNode, value: str) -> None:
        marker = _ordered_list_marker(node) if list_labels else None
        add_fragment(f"{marker} {value}" if marker is not None else value)

    def visit(node: HtmlNode) -> None:
        nonlocal path, reached_title, section_url
        if node.tag == "button" and button_headings and reached_title:
            heading_text = _heading_text(node)
            if not heading_text:
                return
            finish()
            level = 5
            hierarchy[level] = heading_text
            for child_level in tuple(hierarchy):
                if child_level > level:
                    del hierarchy[child_level]
            path = (title, *(hierarchy[item] for item in sorted(hierarchy)))
            anchor = node.attrs.get("id", "")
            section_url = f"{urldefrag(url).url}#{anchor}" if anchor else url
            return
        if (
            node.tag in _WALK_HIDDEN_TAGS
            or classes(node) & _WALK_HIDDEN_CLASSES
            or node.attrs.get("id") in _WALK_HIDDEN_IDS
        ):
            return
        if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading_text = _heading_text(node)
            if not heading_text:
                return
            if node.tag == "h1" and heading_text == title:
                reached_title = True
                return
            if not reached_title:
                return
            finish()
            level = int(node.tag[1])
            hierarchy[level] = heading_text
            for child_level in tuple(hierarchy):
                if child_level > level:
                    del hierarchy[child_level]
            path = (title, *(hierarchy[item] for item in sorted(hierarchy)))
            anchor = node.attrs.get("id") or next(
                (
                    candidate.attrs["id"]
                    for candidate in nodes(node)
                    if candidate.attrs.get("id")
                ),
                "",
            )
            section_url = f"{urldefrag(url).url}#{anchor}" if anchor else url
            return
        if not reached_title:
            for child in direct_nodes(node):
                visit(child)
            return
        if node.tag == "ol" and list_labels:
            start = len(fragments)
            for child in direct_nodes(node):
                visit(child)
            if len(fragments) > start:
                list_ranges.append((start, len(fragments)))
            return
        if node.tag == "table":
            for row in _table_fragments(node, base_url=url):
                add_fragment(row)
            return
        children = direct_nodes(node)
        nested_blocks = tuple(child for child in children if child.tag in _BLOCK_TAGS)
        if not nested_blocks and (rendered := rich_text(node, base_url=url)):
            add_node_fragment(node, rendered)
            return
        for item in _ordered_content(node, base_url=url):
            if isinstance(item, str):
                add_node_fragment(node, item)
            else:
                visit(item)

    visit(content)
    finish()
    retained = tuple(
        section
        for section in sections
        if section.path[-1].casefold()
        not in {
            "on this page",
            "on this page skip this page navigation",
            "related information",
        }
    )
    if not retained:
        raise ValueError(f"official page has no usable sections: {url}")
    return retained


def _ordered_list_marker(node: HtmlNode) -> str | None:
    parent = node.parent
    if node.tag != "li" or parent is None or parent.tag != "ol":
        return None
    style = parent.attrs.get("type", "1")
    if style not in {"a", "A", "i", "I"}:
        return None
    siblings = tuple(child for child in direct_nodes(parent) if child.tag == "li")
    try:
        ordinal = siblings.index(node) + int(parent.attrs.get("start", "1"))
    except (ValueError, TypeError):
        raise ValueError("official page ordered list has an invalid start") from None
    if ordinal < 1:
        raise ValueError("official page ordered list starts before one")
    if style.casefold() == "a":
        if ordinal > 26:
            raise ValueError("official page alphabetic list exceeds z")
        label = chr(ord("a") + ordinal - 1)
    else:
        numerals = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")
        if ordinal > len(numerals):
            raise ValueError("official page roman list exceeds parser bound")
        label = numerals[ordinal - 1]
    return f"({label})"

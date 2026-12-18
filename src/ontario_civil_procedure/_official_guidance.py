"""Generate reviewed records from deterministic official guidance pages."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from typing import Protocol
from urllib.parse import urldefrag

import yaml

from ._artifacts import canonical_bytes
from ._official_html import (
    GuidanceSection,
    chunk_section,
    document_urls,
    official_page_digest,
    parse_page_sections,
    slug,
)
from ._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from .model import Authority, VerificationStatus


@dataclass(frozen=True, slots=True)
class GuidanceSectionWindow:
    root: str
    start_prefix: str | None = None
    stop_prefix: str | None = None

    def __post_init__(self) -> None:
        if self.start_prefix is None and self.stop_prefix is None:
            raise ValueError("a guidance section window requires a boundary")


@dataclass(frozen=True, slots=True)
class GuidanceSourceSpec:
    key: str
    authority_id: str
    title: str
    citation: str
    url: str
    minimum_records: int
    kind: str = "court_guidance"
    effective_on: date | None = None
    document_page_count: int = 1
    linked_urls: tuple[str, ...] = ()
    included_roots: tuple[str, ...] = ()
    excluded_roots: tuple[str, ...] = ()
    section_windows: tuple[GuidanceSectionWindow, ...] = ()
    maximum_section_depth: int | None = None
    button_headings: bool = False
    list_labels: bool = False
    table_columns: tuple[str, ...] = ()
    structured_paragraphs: bool = True

    @property
    def prefix(self) -> str:
        return f"provision.{self.key}"

    @property
    def output_path(self) -> str:
        return f"authorities/{self.key}.yaml"

    def __post_init__(self) -> None:
        if self.linked_urls and self.document_page_count != len(self.linked_urls) + 1:
            raise ValueError("explicit guidance pages do not match document_page_count")
        if self.maximum_section_depth is not None and self.maximum_section_depth < 1:
            raise ValueError("maximum guidance section depth must be positive")
        if self.table_columns and (
            len(self.table_columns) < 2
            or any(not column.strip() for column in self.table_columns)
        ):
            raise ValueError("a guidance table requires at least two named columns")


@dataclass(frozen=True, slots=True)
class GuidanceFamilySpec:
    sources: tuple[GuidanceSourceSpec, ...]
    manifest_path: str
    fetch_policy: SourceFetchPolicy
    max_requests: int = 256
    max_bytes: int = 256 * 1024 * 1024
    timeout_seconds: float = 600
    max_workers: int = 8

    def __post_init__(self) -> None:
        if not self.sources:
            raise ValueError("an official guidance family requires sources")
        for label, values in (
            ("source key", tuple(item.key for item in self.sources)),
            ("authority id", tuple(item.authority_id for item in self.sources)),
            ("output path", tuple(item.output_path for item in self.sources)),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"official guidance family repeats a {label}")


@dataclass(frozen=True, slots=True)
class GeneratedGuidanceFamily:
    files: tuple[tuple[str, bytes], ...]
    snapshots: tuple[SourceSnapshot, ...]
    record_counts: tuple[tuple[str, int], ...]

    @property
    def total_records(self) -> int:
        return sum(count for _key, count in self.record_counts)


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


class _Fetcher(Protocol):
    def __call__(
        self,
        url: str,
        *,
        policy: SourceFetchPolicy,
        budget: SourceFetchBudget,
    ) -> SourceSnapshot: ...


def build_guidance_authority(
    source: GuidanceSourceSpec,
    sections: tuple[GuidanceSection, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    """Build one validated authority from already-reviewed guidance sections."""

    return Authority.model_validate(
        _authority(
            source,
            sections,
            verified_on=verified_on,
            verification_status=verification_status,
        )
    )


def generate_guidance_family(
    family: GuidanceFamilySpec,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
    fetcher: _Fetcher = fetch_https_source,
) -> GeneratedGuidanceFamily:
    """Fetch and compile one official guidance family behind one interface."""

    urls_by_key, snapshots = _fetch_sources(family, fetcher)
    files: list[tuple[str, bytes]] = []
    counts: list[tuple[str, int]] = []
    authorities: list[tuple[GuidanceSourceSpec, dict[str, object]]] = []
    for source in family.sources:
        sections = _sections(source, urls_by_key[source.key], snapshots)
        authority = _authority(
            source,
            sections,
            verified_on=verified_on,
            verification_status=verification_status,
        )
        authorities.append((source, authority))
        files.append((source.output_path, _yaml(authority)))
        provisions = authority["provisions"]
        if not isinstance(provisions, list):
            raise TypeError("authority provisions must be a list")
        counts.append((source.key, len(provisions)))
    files.append(
        (
            family.manifest_path,
            _manifest(
                verified_on=verified_on,
                verification_status=verification_status,
                urls_by_key=urls_by_key,
                snapshots=snapshots,
                authorities=tuple(authorities),
                counts=tuple(counts),
            ),
        )
    )
    ordered_snapshots = tuple(
        snapshots[url] for source in family.sources for url in urls_by_key[source.key]
    )
    return GeneratedGuidanceFamily(
        files=tuple(files),
        snapshots=ordered_snapshots,
        record_counts=tuple(counts),
    )


def _fetch_sources(
    family: GuidanceFamilySpec,
    fetcher: _Fetcher,
) -> tuple[dict[str, tuple[str, ...]], dict[str, SourceSnapshot]]:
    budget = SourceFetchBudget(
        max_requests=family.max_requests,
        max_bytes=family.max_bytes,
        timeout_seconds=family.timeout_seconds,
    )

    def fetch(url: str) -> SourceSnapshot:
        return fetcher(url, policy=family.fetch_policy, budget=budget)

    with ThreadPoolExecutor(max_workers=family.max_workers) as executor:
        roots = tuple(executor.map(fetch, (item.url for item in family.sources)))

    urls_by_key: dict[str, tuple[str, ...]] = {}
    snapshots = {snapshot.requested_url: snapshot for snapshot in roots}
    child_urls: list[str] = []
    for source, snapshot in zip(family.sources, roots, strict=True):
        urls: tuple[str, ...]
        if source.linked_urls:
            urls = (source.url, *source.linked_urls)
        elif source.document_page_count == 1:
            urls = (source.url,)
        else:
            urls = document_urls(snapshot.text, root_url=source.url)
            if len(urls) != source.document_page_count:
                raise RuntimeError(
                    f"expected {source.document_page_count} pages for "
                    f"{source.title}; found {len(urls)}"
                )
        urls_by_key[source.key] = urls
        child_urls.extend(url for url in urls[1:] if url not in snapshots)

    child_urls = list(dict.fromkeys(child_urls))
    with ThreadPoolExecutor(max_workers=family.max_workers) as executor:
        children = tuple(executor.map(fetch, child_urls))
    snapshots.update((snapshot.requested_url, snapshot) for snapshot in children)
    return urls_by_key, snapshots


def _sections(
    source: GuidanceSourceSpec,
    urls: tuple[str, ...],
    snapshots: dict[str, SourceSnapshot],
) -> tuple[GuidanceSection, ...]:
    sections = tuple(
        section
        for url in urls
        for section in parse_page_sections(
            snapshots[url].text,
            url=url,
            button_headings=source.button_headings,
            list_labels=source.list_labels,
        )
    )
    if source.table_columns:
        sections = tuple(
            structured
            for section in sections
            for structured in _table_row_sections(section, source.table_columns)
        )
    included = {value.casefold() for value in source.included_roots}
    if included:
        sections = tuple(
            section
            for section in sections
            if not included.isdisjoint(
                component.casefold() for component in section.path
            )
        )
    excluded = {value.casefold() for value in source.excluded_roots}
    if excluded:
        sections = tuple(
            section
            for section in sections
            if excluded.isdisjoint(component.casefold() for component in section.path)
        )
    sections = tuple(
        _window_section(section, source.section_windows) for section in sections
    )
    if source.maximum_section_depth is not None:
        sections = _fold_deep_sections(sections, source.maximum_section_depth)
    return sections


def _table_row_sections(
    section: GuidanceSection,
    columns: tuple[str, ...],
) -> tuple[GuidanceSection, ...]:
    header_text = " | ".join(columns)
    headers = tuple(
        index
        for index, fragment in enumerate(section.fragments)
        if fragment == header_text
    )
    if not headers:
        raise RuntimeError(
            "structured guidance table has no declared row header: "
            + " — ".join(section.path)
        )

    process_starts = tuple(index - 2 for index in headers)
    if any(index < 0 for index in process_starts):
        raise RuntimeError("structured guidance table lost its process heading")
    prefix = section.fragments[: process_starts[0]]
    result = (
        [GuidanceSection(path=section.path, fragments=prefix, url=section.url)]
        if prefix
        else []
    )
    root_path = section.path[:-1]
    for position, (process_start, header) in enumerate(
        zip(process_starts, headers, strict=True)
    ):
        title = section.fragments[process_start]
        download = section.fragments[process_start + 1]
        if "[https://" not in download:
            raise RuntimeError(
                f"structured guidance table {title!r} lost its related link"
            )
        stop = (
            process_starts[position + 1]
            if position + 1 < len(process_starts)
            else len(section.fragments)
        )
        rows = section.fragments[header + 1 : stop]
        if not rows:
            raise RuntimeError(f"structured guidance table {title!r} has no rows")
        process_path = (*root_path, title)
        result.append(
            GuidanceSection(
                path=process_path,
                fragments=(download, header_text, *rows),
                url=section.url,
                outline_levels=(None, None, *(0 for _row in rows)),
            )
        )
    return tuple(result)


def _fold_deep_sections(
    sections: tuple[GuidanceSection, ...],
    maximum_depth: int,
) -> tuple[GuidanceSection, ...]:
    retained: list[GuidanceSection] = []
    positions: dict[tuple[str, ...], int] = {}
    for section in sections:
        if len(section.path) <= maximum_depth:
            positions[section.path] = len(retained)
            retained.append(section)
            continue
        parent_path = section.path[:maximum_depth]
        parent_position = positions.get(parent_path)
        if parent_position is None:
            raise RuntimeError(
                "guidance subsection has no retained parent: "
                + " — ".join(section.path)
            )
        parent = retained[parent_position]
        nested = "\n".join(
            (" — ".join(section.path[maximum_depth:]), *section.fragments)
        )
        retained[parent_position] = GuidanceSection(
            path=parent.path,
            fragments=(*parent.fragments, nested),
            url=parent.url,
            list_ranges=parent.list_ranges,
            outline_levels=(
                *(parent.outline_levels or (None,) * len(parent.fragments)),
                None,
            )
            if parent.outline_levels or section.outline_levels
            else (),
            fragment_urls=(
                *(parent.fragment_urls or (parent.url,) * len(parent.fragments)),
                section.fragment_urls[0]
                if section.fragment_urls
                else section.url,
            )
            if parent.fragment_urls or section.fragment_urls
            else (),
        )
    return tuple(retained)


def _window_section(
    section: GuidanceSection,
    windows: tuple[GuidanceSectionWindow, ...],
) -> GuidanceSection:
    matching = tuple(
        window
        for window in windows
        if window.root.casefold() == section.path[-1].casefold()
    )
    if not matching:
        return section
    selected: set[int] = set()
    for window in matching:
        start = _fragment_boundary(
            section, window.start_prefix, default=0, boundary="start"
        )
        stop = _fragment_boundary(
            section,
            window.stop_prefix,
            default=len(section.fragments),
            boundary="stop",
        )
        if start >= stop:
            raise RuntimeError(
                f"invalid guidance section window for {' — '.join(section.path)}"
            )
        selected.update(range(start, stop))
    indices = tuple(sorted(selected))
    positions = {source: target for target, source in enumerate(indices)}
    list_ranges = tuple(
        (positions[start], positions[stop - 1] + 1)
        for start, stop in section.list_ranges
        if all(index in positions for index in range(start, stop))
    )
    return GuidanceSection(
        path=section.path,
        fragments=tuple(section.fragments[index] for index in indices),
        url=section.url,
        list_ranges=list_ranges,
        outline_levels=tuple(section.outline_levels[index] for index in indices)
        if section.outline_levels
        else (),
        fragment_urls=tuple(section.fragment_urls[index] for index in indices)
        if section.fragment_urls
        else (),
    )


def _fragment_boundary(
    section: GuidanceSection,
    prefix: str | None,
    *,
    default: int,
    boundary: str,
) -> int:
    if prefix is None:
        return default
    normalized = prefix.casefold()
    for index, fragment in enumerate(section.fragments):
        if fragment.casefold().startswith(normalized):
            return index
    raise RuntimeError(
        f"guidance {boundary} boundary {prefix!r} was not found in "
        f"{' — '.join(section.path)}"
    )


def _unique_id(prefix: str, value: str, used: set[str]) -> str:
    base = f"{prefix}.{slug(value)}"
    candidate = base
    ordinal = 2
    while candidate in used:
        candidate = f"{base}-{ordinal}"
        ordinal += 1
    used.add(candidate)
    return candidate


def _authority(
    source: GuidanceSourceSpec,
    sections: tuple[GuidanceSection, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, object]:
    used: set[str] = set()
    used_pinpoints: dict[str, int] = {}
    provisions: list[dict[str, object]] = []
    parent_record_count = 0
    for section in sections:
        structured = (
            _structured_section(section)
            if source.structured_paragraphs
            else _StructuredSection(section, ())
        )
        parent_records: list[tuple[str, str]] = []
        parent_sections = chunk_section(structured.section)
        for parent in parent_sections:
            text = "\n".join(parent.fragments)
            provision_id = _unique_id(
                source.prefix,
                f"{parent.url.removeprefix(source.url)}-{'-'.join(parent.path)}",
                used,
            )
            provisions.append(
                {
                    "provision_id": provision_id,
                    "authority_id": source.authority_id,
                    "pinpoint": " — ".join(parent.path),
                    "text": text,
                    "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                    "official_locator": parent.url,
                    "as_of_date": verified_on,
                    "verified_on": verified_on,
                    "verification_status": verification_status.value,
                    "official_source": urldefrag(parent.url).url,
                    **(
                        {"effective_on": source.effective_on}
                        if source.effective_on is not None
                        else {}
                    ),
                }
            )
            parent_record_count += 1
            parent_records.append((provision_id, text))
        for paragraph in structured.paragraphs:
            matching_parents = tuple(
                provision_id
                for provision_id, text in parent_records
                if paragraph.text in text
            )
            if len(matching_parents) != 1:
                raise RuntimeError(
                    "guidance paragraph was separated from its parent section"
                )
            provisions.extend(
                _paragraph_provisions(
                    source=source,
                    section=section,
                    paragraphs=(paragraph,),
                    parent_provision_id=matching_parents[0],
                    used=used,
                    used_pinpoints=used_pinpoints,
                    verified_on=verified_on,
                    verification_status=verification_status,
                )
            )
    if parent_record_count < source.minimum_records:
        raise RuntimeError(
            f"expected at least {source.minimum_records} records for "
            f"{source.title}; found {parent_record_count}"
        )
    return {
        "authority_id": source.authority_id,
        "provision_id_prefix": source.prefix,
        "authority_kind": source.kind,
        "title": source.title,
        "citation": source.citation,
        "official_url": source.url,
        "provisions": provisions,
        "as_of_date": verified_on,
        "verified_on": verified_on,
        "verification_status": verification_status.value,
        "official_source": source.url,
        **(
            {"effective_on": source.effective_on}
            if source.effective_on is not None
            else {}
        ),
    }


_NUMBERED_PARAGRAPH = re.compile(r"^(?P<number>\d+(?:\.\d+)*)(?:\.(?=\s)|(?=\s))\s+")
_LABELED_PARAGRAPH = re.compile(r"^\((?P<label>[a-z]+)\)(?:\s|$)", re.I)
_ROMAN_LABELS = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")


@dataclass(frozen=True, slots=True)
class _StructuredParagraph:
    kind: str
    label: str
    own_text: str
    locator: str
    children: tuple[_StructuredParagraph, ...] = ()
    trailing_text: str = ""

    @property
    def text(self) -> str:
        return "\n".join(
            item
            for item in (
                self.own_text,
                *(child.text for child in self.children),
                self.trailing_text,
            )
            if item
        )

    @property
    def pinpoint_label(self) -> str:
        if self.kind.startswith("item-"):
            return f"item {self.label}"
        return self.label if self.kind == "decimal" else f"({self.label})"


@dataclass(slots=True)
class _ParagraphBuilder:
    kind: str
    label: str
    own_text: str
    locator: str
    children: list[_ParagraphBuilder]
    trailing_text: str


@dataclass(frozen=True, slots=True)
class _ParagraphBlock:
    label: str
    kinds: tuple[str, ...]
    text: str
    locator: str
    trailing_text: str = ""
    starts_list: bool = False
    list_owner: int | None = None
    outline_level: int | None = None


@dataclass(frozen=True, slots=True)
class _LocatedFragment:
    text: str
    locator: str


@dataclass(frozen=True, slots=True)
class _StructuredSection:
    section: GuidanceSection
    paragraphs: tuple[_StructuredParagraph, ...]


def _structured_section(section: GuidanceSection) -> _StructuredSection:
    prefix, blocks, suffix = _paragraph_blocks(section)
    if not blocks:
        return _StructuredSection(section, ())
    paragraphs = tuple(_freeze_paragraph(item) for item in _paragraph_tree(blocks))
    if section.outline_levels:
        return _StructuredSection(section, paragraphs)
    grouped_fragments = (
        *(item.text for item in prefix),
        *(paragraph.text for paragraph in paragraphs),
        *(item.text for item in suffix),
    )
    fragment_urls = (
        *(item.locator for item in prefix),
        *(paragraph.locator for paragraph in paragraphs),
        *(item.locator for item in suffix),
    )
    grouped = GuidanceSection(
        path=section.path,
        fragments=grouped_fragments,
        url=fragment_urls[0],
        fragment_urls=fragment_urls,
    )
    return _StructuredSection(grouped, paragraphs)


def _paragraph_blocks(
    section: GuidanceSection,
) -> tuple[
    tuple[_LocatedFragment, ...],
    tuple[_ParagraphBlock, ...],
    tuple[_LocatedFragment, ...],
]:
    prefix: list[_LocatedFragment] = []
    suffix: list[_LocatedFragment] = []
    blocks: list[_ParagraphBlock] = []
    current_label: str | None = None
    current_kinds: tuple[str, ...] = ()
    current_fragments: list[str] = []
    current_locator = section.url
    current_starts_list = False
    current_list_owner: int | None = None
    current_outline_level: int | None = None
    structured_content_ended = False
    ranges_by_start: dict[int, list[tuple[int, int]]] = {}
    ranges_by_stop: dict[int, list[tuple[int, int]]] = {}
    for interval in section.list_ranges:
        ranges_by_start.setdefault(interval[0], []).append(interval)
        ranges_by_stop.setdefault(interval[1], []).append(interval)
    range_owners: dict[tuple[int, int], int | None] = {}
    continuation_target: int | None = None
    outline_counters: dict[int, int] = {}

    def finish_current() -> int | None:
        nonlocal current_fragments, current_kinds, current_label
        nonlocal current_list_owner, current_locator, current_outline_level
        nonlocal current_starts_list
        if current_label is None:
            return None
        blocks.append(
            _ParagraphBlock(
                current_label,
                current_kinds,
                "\n".join(current_fragments),
                current_locator,
                starts_list=current_starts_list,
                list_owner=current_list_owner,
                outline_level=current_outline_level,
            )
        )
        current_label = None
        current_kinds = ()
        current_fragments = []
        current_starts_list = False
        current_list_owner = None
        current_outline_level = None
        return len(blocks) - 1

    outline_levels = section.outline_levels or (None,) * len(section.fragments)
    fragment_urls = section.fragment_urls or (section.url,) * len(section.fragments)
    for index, (fragment, outline_level, fragment_url) in enumerate(
        zip(section.fragments, outline_levels, fragment_urls, strict=True)
    ):
        starts_list = False
        list_owner: int | None = None
        for interval in sorted(
            ranges_by_stop.get(index, ()), key=lambda item: item[0], reverse=True
        ):
            finish_current()
            continuation_target = range_owners[interval]
        for interval in sorted(
            ranges_by_start.get(index, ()), key=lambda item: item[1], reverse=True
        ):
            owner = finish_current()
            list_owner = owner if owner is not None else continuation_target
            range_owners[interval] = list_owner
            continuation_target = None
            starts_list = True
        if _footnote_number(fragment) is not None:
            finish_current()
            structured_content_ended = True
            suffix.append(_LocatedFragment(fragment, fragment_url))
            continue
        if structured_content_ended:
            suffix.append(_LocatedFragment(fragment, fragment_url))
            continue
        marker = _paragraph_marker(fragment)
        if (
            section.outline_levels
            and outline_level is None
            and current_outline_level is not None
        ):
            finish_current()
            continuation_target = None
            outline_counters.clear()
        if outline_level is not None:
            finish_current()
            continuation_target = None
            for level in tuple(outline_counters):
                if level > outline_level:
                    del outline_counters[level]
            if marker is None:
                ordinal = outline_counters.get(outline_level, 0) + 1
                outline_counters[outline_level] = ordinal
                marker = (str(ordinal), (f"item-{outline_level}",))
            current_label, current_kinds = marker
            current_fragments = [fragment]
            current_locator = fragment_url
            current_outline_level = outline_level
            continue
        if marker is None:
            if current_label is None:
                if continuation_target is None:
                    prefix.append(_LocatedFragment(fragment, fragment_url))
                else:
                    block = blocks[continuation_target]
                    blocks[continuation_target] = replace(
                        block,
                        trailing_text="\n".join(
                            item for item in (block.trailing_text, fragment) if item
                        ),
                    )
            else:
                current_fragments.append(fragment)
            continue
        finish_current()
        continuation_target = None
        current_label, current_kinds = marker
        current_fragments = [fragment]
        current_locator = fragment_url
        current_starts_list = starts_list
        current_list_owner = list_owner
    finish_current()
    return tuple(prefix), tuple(blocks), tuple(suffix)


def _footnote_number(fragment: str) -> str | None:
    if bracketed := re.match(r"^\[(?P<number>\d+)\]\s+", fragment):
        return bracketed.group("number")
    match = _NUMBERED_PARAGRAPH.match(fragment)
    if match is None or "." in (number := match.group("number")):
        return None
    return number if f"#fnref{number}]" in fragment else None


def _paragraph_marker(fragment: str) -> tuple[str, tuple[str, ...]] | None:
    labeled = _LABELED_PARAGRAPH.match(fragment)
    if labeled is not None:
        label = labeled.group("label").casefold()
        if len(label) > 1 and label not in _ROMAN_LABELS:
            return None
        kinds = ["alpha"]
        if label in _ROMAN_LABELS:
            kinds.insert(0, "roman")
        return label, tuple(kinds)
    numbered = _NUMBERED_PARAGRAPH.match(fragment)
    if numbered is None:
        return None
    label = numbered.group("number")
    if f"#fnref{label}]" in fragment:
        return None
    if "." not in label:
        number = int(label)
        if number > 500 or 1900 <= number <= 2100:
            return None
    return label, ("decimal",)


def _paragraph_tree(blocks: tuple[_ParagraphBlock, ...]) -> list[_ParagraphBuilder]:
    roots: list[_ParagraphBuilder] = []
    levels: list[_ParagraphBuilder] = []
    levels_by_block: dict[int, tuple[_ParagraphBuilder, ...]] = {}
    for block_index, block in enumerate(blocks):
        if block.outline_level is not None:
            level = block.outline_level
            if level > len(levels):
                raise RuntimeError("guidance outline skips a parent level")
            builder = _ParagraphBuilder(
                _new_paragraph_kind(block),
                block.label,
                block.text,
                block.locator,
                [],
                block.trailing_text,
            )
            if level == 0:
                roots.append(builder)
                levels = [builder]
            else:
                parent = levels[level - 1]
                parent.children.append(builder)
                levels = [*levels[:level], builder]
            levels_by_block[block_index] = tuple(levels)
            continue
        if block.starts_list:
            if block.list_owner is None:
                levels = []
            else:
                try:
                    levels = list(levels_by_block[block.list_owner])
                except KeyError as error:
                    raise RuntimeError(
                        "guidance list has no parent paragraph"
                    ) from error
        continuation = next(
            (
                index
                for index in range(len(levels) - 1, -1, -1)
                if levels[index].kind in block.kinds
                and _next_label(levels[index].kind, levels[index].label) == block.label
            ),
            None,
        )
        if continuation is not None:
            kind = levels[continuation].kind
            builder = _ParagraphBuilder(
                kind,
                block.label,
                block.text,
                block.locator,
                [],
                block.trailing_text,
            )
            siblings = roots if continuation == 0 else levels[continuation - 1].children
            siblings.append(builder)
            levels = [*levels[:continuation], builder]
            levels_by_block[block_index] = tuple(levels)
            continue

        kind = _new_paragraph_kind(block)
        existing_level = next(
            (
                index
                for index in range(len(levels) - 1, -1, -1)
                if levels[index].kind == kind
            ),
            None,
        )
        builder = _ParagraphBuilder(
            kind,
            block.label,
            block.text,
            block.locator,
            [],
            block.trailing_text,
        )
        if existing_level is not None:
            siblings = (
                roots if existing_level == 0 else levels[existing_level - 1].children
            )
            siblings.append(builder)
            levels = [*levels[:existing_level], builder]
        elif kind == "decimal" or not levels:
            roots.append(builder)
            levels = [builder]
        else:
            levels[-1].children.append(builder)
            levels.append(builder)
        levels_by_block[block_index] = tuple(levels)
    return roots


def _new_paragraph_kind(block: _ParagraphBlock) -> str:
    if len(block.kinds) == 1 and block.kinds[0].startswith("item-"):
        return block.kinds[0]
    if block.kinds == ("decimal",):
        return "decimal"
    if block.label == "i" or len(block.label) > 1:
        return "roman"
    return "alpha"


def _next_label(kind: str, label: str) -> str | None:
    if kind == "alpha":
        return chr(ord(label) + 1) if len(label) == 1 and label < "z" else None
    if kind == "roman":
        try:
            return _ROMAN_LABELS[_ROMAN_LABELS.index(label) + 1]
        except (ValueError, IndexError):
            return None
    parts = label.split(".")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        return None
    return ".".join(parts)


def _freeze_paragraph(builder: _ParagraphBuilder) -> _StructuredParagraph:
    return _StructuredParagraph(
        kind=builder.kind,
        label=builder.label,
        own_text=builder.own_text,
        locator=builder.locator,
        children=tuple(_freeze_paragraph(item) for item in builder.children),
        trailing_text=builder.trailing_text,
    )


def _paragraph_provisions(
    *,
    source: GuidanceSourceSpec,
    section: GuidanceSection,
    paragraphs: tuple[_StructuredParagraph, ...],
    parent_provision_id: str,
    used: set[str],
    used_pinpoints: dict[str, int],
    verified_on: date,
    verification_status: VerificationStatus,
    parent_labels: tuple[_StructuredParagraph, ...] = (),
    pinpoint_parent: str | None = None,
) -> tuple[dict[str, object], ...]:
    values = []
    for paragraph in paragraphs:
        id_labels = (*[item.label for item in parent_labels], paragraph.label)
        if not parent_labels and paragraph.kind == "decimal":
            candidate_pinpoint = paragraph.label
        elif pinpoint_parent is not None:
            candidate_pinpoint = f"{pinpoint_parent} — {paragraph.pinpoint_label}"
        else:
            candidate_pinpoint = " — ".join(
                (
                    *section.path,
                    paragraph.pinpoint_label,
                )
            )
        pinpoint = _unique_derived_pinpoint(candidate_pinpoint, used_pinpoints)
        provision_id = _unique_id(
            source.prefix,
            (
                f"paragraph-{paragraph.label}"
                if not parent_labels and paragraph.kind == "decimal"
                else f"{'-'.join(section.path)}-label-{'-'.join(id_labels)}"
            ),
            used,
        )
        values.append(
            _child_provision(
                source=source,
                provision_id=provision_id,
                parent_provision_id=parent_provision_id,
                pinpoint=pinpoint,
                text=paragraph.text,
                locator=paragraph.locator,
                verified_on=verified_on,
                verification_status=verification_status,
            )
        )
        values.extend(
            _paragraph_provisions(
                source=source,
                section=section,
                paragraphs=paragraph.children,
                parent_provision_id=provision_id,
                used=used,
                used_pinpoints=used_pinpoints,
                verified_on=verified_on,
                verification_status=verification_status,
                parent_labels=(*parent_labels, paragraph),
                pinpoint_parent=pinpoint,
            )
        )
    return tuple(values)


def _unique_derived_pinpoint(candidate: str, used: dict[str, int]) -> str:
    ordinal = used.get(candidate, 0) + 1
    used[candidate] = ordinal
    if ordinal == 1:
        return candidate
    parent, separator, label = candidate.rpartition(" — ")
    if not separator:
        return f"list {ordinal} — {candidate}"
    return f"{parent} — list {ordinal} — {label}"


def _child_provision(
    *,
    source: GuidanceSourceSpec,
    provision_id: str,
    parent_provision_id: str,
    pinpoint: str,
    text: str,
    locator: str,
    verified_on: date,
    verification_status: VerificationStatus,
) -> dict[str, object]:
    return {
        "provision_id": provision_id,
        "authority_id": source.authority_id,
        "parent_provision_id": parent_provision_id,
        "pinpoint": pinpoint,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "official_locator": locator,
        "as_of_date": verified_on,
        "verified_on": verified_on,
        "verification_status": verification_status.value,
        "official_source": urldefrag(locator).url,
        **(
            {"effective_on": source.effective_on}
            if source.effective_on is not None
            else {}
        ),
    }


def _manifest(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
    urls_by_key: dict[str, tuple[str, ...]],
    snapshots: dict[str, SourceSnapshot],
    authorities: tuple[tuple[GuidanceSourceSpec, dict[str, object]], ...],
    counts: tuple[tuple[str, int], ...],
) -> bytes:
    manifest_sources = []
    for source, authority in authorities:
        provisions = authority["provisions"]
        if not isinstance(provisions, list):
            raise TypeError("authority provisions must be a list")
        for url in urls_by_key[source.key]:
            page_records = tuple(
                provision
                for provision in provisions
                if urldefrag(str(provision["official_locator"])).url == url
            )
            manifest_sources.append(
                {
                    "authority_id": source.authority_id,
                    "url": url,
                    **(
                        {"included_roots": list(source.included_roots)}
                        if source.included_roots
                        else {}
                    ),
                    **(
                        {"excluded_roots": list(source.excluded_roots)}
                        if source.excluded_roots
                        else {}
                    ),
                    **(
                        {
                            "section_windows": [
                                {
                                    "root": window.root,
                                    **(
                                        {"start_prefix": window.start_prefix}
                                        if window.start_prefix is not None
                                        else {}
                                    ),
                                    **(
                                        {"stop_prefix": window.stop_prefix}
                                        if window.stop_prefix is not None
                                        else {}
                                    ),
                                }
                                for window in source.section_windows
                            ]
                        }
                        if source.section_windows
                        else {}
                    ),
                    **(
                        {"maximum_section_depth": source.maximum_section_depth}
                        if source.maximum_section_depth is not None
                        else {}
                    ),
                    **({"button_headings": True} if source.button_headings else {}),
                    **({"list_labels": True} if source.list_labels else {}),
                    **(
                        {"table_columns": list(source.table_columns)}
                        if source.table_columns
                        else {}
                    ),
                    **(
                        {"structured_paragraphs": False}
                        if not source.structured_paragraphs
                        else {}
                    ),
                    **(
                        {"effective_on": source.effective_on.isoformat()}
                        if source.effective_on is not None
                        else {}
                    ),
                    "visible_content_sha256": official_page_digest(snapshots[url].text),
                    "extracted_content_sha256": hashlib.sha256(
                        canonical_bytes(
                            [
                                {
                                    "pinpoint": provision["pinpoint"],
                                    "text_sha256": provision["text_sha256"],
                                }
                                for provision in page_records
                            ]
                        )
                    ).hexdigest(),
                    "record_ids": [
                        provision["provision_id"] for provision in page_records
                    ],
                }
            )
    return (
        canonical_bytes(
            {
                "schema_version": "1",
                "verified_on": verified_on.isoformat(),
                "verification_status": verification_status.value,
                "question_specific_metadata_added": False,
                "sources": manifest_sources,
                "record_counts": dict(counts),
            }
        )
        + b"\n"
    )


def _yaml(value: object) -> bytes:
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode("utf-8")

"""Turn a current e-Laws statute or regulation into recursive provisions."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, TypeAlias

from pydantic import HttpUrl

from ._artifacts import text_sha256
from ._elaws import ElawsDocument, ElawsDocumentIdentity
from ._elaws_html import ElawsParagraph, parse_elaws_paragraphs
from ._rule_structure import subtree_text
from .model import Authority, AuthorityKind, Provision, VerificationStatus

RootKind: TypeAlias = Literal["rule", "section"]
SubdivisionKind: TypeAlias = Literal[
    "subrule",
    "subsection",
    "clause",
    "subclause",
    "paragraph",
    "subparagraph",
    "item",
    "definition",
]

_NUMBER = r"\d+(?:\.\d+)*"
_TOC_NUMBER = re.compile(rf"^(?P<number>{_NUMBER})\.?$")
_SECTION_PREFIX = re.compile(rf"^(?P<number>{_NUMBER})\.?(?:\s|$)")
_REPEALED_SECTION = re.compile(
    rf"^{_NUMBER}\.?\s+(?:repealed|revoked):", re.I
)
_BARE_SECTION = re.compile(rf"^{_NUMBER}\.?$")
_BODY_PROVISION_PREFIX = re.compile(
    rf"^{_NUMBER}(?:\s*[-,]\s*{_NUMBER})*(?:\.|\s|$)"
)
_PARENTHETICAL = re.compile(
    r"^(?P<label>\([^)]+\)(?:(?:\s*[-,]\s*)\([^)]+\))*)(?:\s|$)"
)
_NUMERIC_PARENTHETICAL = re.compile(
    rf"^\({_NUMBER}\)(?:(?:\s*[-,]\s*)\({_NUMBER}\))*$"
)
_NUMBERED = re.compile(r"^(?P<label>\d+(?:\.\d+)*\.)(?:\s|$)")
_ROMAN = re.compile(r"^(?P<label>[ivxlcdm]+\.)(?:\s|$)", re.I)
_CAPITAL = re.compile(r"^(?P<label>[A-Z]+\.)(?:\s|$)")
_DEFINITION = re.compile(r'^[“"](?P<label>.+?)[”"](?:,|\s|$)')
_ATTACHED_MATERIAL = re.compile(r"^(?:SCHEDULE|ANNEX|APPENDIX)(?:\s|$)", re.I)
_HEADING_CLASSES = frozenset({"headnote", "headnoteitalic", "ruleb"})
_BOUNDARY_CLASSES = frozenset(
    {"heading1", "headingx", "partnum", "pheading1", "pheadingx", "schedule"}
)


class ElawsLegislationParseError(ValueError):
    """A current e-Laws body did not have one unambiguous recursive shape."""


@dataclass(frozen=True, slots=True)
class ElawsAuthoritySpec:
    identity: ElawsDocumentIdentity
    authority_id: str
    provision_id_prefix: str
    authority_kind: AuthorityKind
    title: str
    root_kind: RootKind

    def __post_init__(self) -> None:
        if self.authority_kind not in {
            AuthorityKind.RULES,
            AuthorityKind.REGULATION,
            AuthorityKind.STATUTE,
        }:
            raise ValueError("e-Laws authority kind is unsupported")
        if not self.authority_id or not self.provision_id_prefix or not self.title:
            raise ValueError("e-Laws authority specification is incomplete")

    @property
    def official_url(self) -> HttpUrl:
        return HttpUrl(f"https://www.ontario.ca/laws/{self.identity.alias}")

    @property
    def first_subdivision_kind(self) -> Literal["subrule", "subsection"]:
        return "subrule" if self.root_kind == "rule" else "subsection"


@dataclass(frozen=True, slots=True)
class _TocEntry:
    number: str
    title: str | None
    anchor: str | None


@dataclass(frozen=True, slots=True)
class _AddressPart:
    kind: SubdivisionKind
    label: str


@dataclass(slots=True)
class _Node:
    key: str
    kind: SubdivisionKind
    label: str
    level: int
    parent_key: str | None
    address: tuple[_AddressPart, ...]
    heading: str | None = None
    heading_source_lines: tuple[int, ...] = ()
    source_lines: list[int] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _ParsedSection:
    number: str
    title: str | None
    anchor: str | None
    text: str
    nodes: tuple[_Node, ...]


def build_elaws_authority(
    document: ElawsDocument,
    spec: ElawsAuthoritySpec,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    """Build one exact current authority from a validated e-Laws document."""

    if (
        document.alias != spec.identity.alias
        or document.title != spec.identity.title
        or document.citation != spec.identity.citation
        or document.document_source != spec.identity.document_source
    ):
        raise ValueError("e-Laws document does not match its authority specification")
    sections = _sections(document.content, spec)
    provisions = tuple(
        provision
        for section in sections
        for provision in _materialize_section(
            section,
            spec=spec,
            as_of_date=document.currency_date,
            verified_on=verified_on,
            verification_status=verification_status,
        )
    )
    return Authority(
        authority_id=spec.authority_id,
        provision_id_prefix=spec.provision_id_prefix,
        authority_kind=spec.authority_kind,
        title=spec.title,
        citation=spec.identity.citation,
        official_url=spec.official_url,
        consolidation_from=document.consolidation_from,
        currency_date=document.currency_date,
        last_amendment=document.last_amendment,
        provisions=provisions,
        as_of_date=document.currency_date,
        verified_on=verified_on,
        verification_status=verification_status,
        official_source=spec.official_url,
    )


def _sections(document: str, spec: ElawsAuthoritySpec) -> tuple[_ParsedSection, ...]:
    paragraphs = parse_elaws_paragraphs(document)
    toc = _toc_entries(paragraphs)
    if toc:
        body_starts = tuple(
            (index, matched.group("number"))
            for index, paragraph in enumerate(paragraphs)
            if _class_name(paragraph) == "section"
            and (matched := _SECTION_PREFIX.match(paragraph.text)) is not None
            and not _inactive_section(paragraph.text)
        )
        current_numbers = tuple(entry.number for entry in toc)
        if tuple(
            number for _index, number in body_starts[: len(current_numbers)]
        ) != current_numbers:
            raise ElawsLegislationParseError(
                "current e-Laws TOC and body provisions do not match"
            )
        starts = tuple(
            (index, entry)
            for (index, _number), entry in zip(
                body_starts[: len(current_numbers)], toc, strict=True
            )
        )
    else:
        starts = _body_entries(paragraphs)
    boundaries = tuple(
        index
        for index, paragraph in enumerate(paragraphs)
        if _class_name(paragraph) == "section"
        and _BODY_PROVISION_PREFIX.match(paragraph.text) is not None
    )
    sections = tuple(
        _parse_section(
            paragraphs[start:_next_boundary(boundaries, start, len(paragraphs))],
            entry,
            spec=spec,
        )
        for start, entry in starts
    )
    if not sections:
        raise ElawsLegislationParseError("no current e-Laws provisions were found")
    return sections


def _toc_entries(paragraphs: tuple[ElawsParagraph, ...]) -> tuple[_TocEntry, ...]:
    entries: list[_TocEntry] = []
    seen: set[str] = set()
    for index, paragraph in enumerate(paragraphs):
        if _class_name(paragraph) != "tocid":
            continue
        matched = _TOC_NUMBER.fullmatch(paragraph.text)
        if matched is None:
            continue
        number = matched.group("number")
        if number in seen or len(paragraph.anchors) != 1:
            raise ElawsLegislationParseError(
                f"e-Laws TOC provision {number} is repeated or has no unique anchor"
            )
        title = _toc_title(paragraphs, index, number)
        seen.add(number)
        entries.append(_TocEntry(number, title, paragraph.anchors[0]))
    return tuple(entries)


def _body_entries(
    paragraphs: tuple[ElawsParagraph, ...],
) -> tuple[tuple[int, _TocEntry], ...]:
    entries: list[tuple[int, _TocEntry]] = []
    seen: set[str] = set()
    for index, paragraph in enumerate(paragraphs):
        if _class_name(paragraph) != "section":
            continue
        matched = _SECTION_PREFIX.match(paragraph.text)
        if matched is None or _inactive_section(paragraph.text):
            continue
        number = matched.group("number")
        if number in seen:
            raise ElawsLegislationParseError(
                f"e-Laws body provision {number} is repeated"
            )
        title = _preceding_headnote(paragraphs, index)
        anchor = _body_anchor(paragraph, number)
        seen.add(number)
        entries.append((index, _TocEntry(number, title, anchor)))
    return tuple(entries)


def _body_anchor(paragraph: ElawsParagraph, number: str) -> str | None:
    if not paragraph.anchors:
        return None
    if len(paragraph.anchors) == 1:
        return paragraph.anchors[0]
    section_anchor = f"s{number}"
    if section_anchor in paragraph.anchors:
        return section_anchor
    raise ElawsLegislationParseError(
        f"e-Laws body provision {number} has no unique section anchor"
    )


def _preceding_headnote(
    paragraphs: tuple[ElawsParagraph, ...],
    index: int,
) -> str | None:
    for paragraph in reversed(paragraphs[:index]):
        if not paragraph.text:
            continue
        if _class_name(paragraph) in _HEADING_CLASSES:
            return paragraph.text
        break
    return None


def _inactive_section(text: str) -> bool:
    return (
        _REPEALED_SECTION.match(text) is not None
        or _BARE_SECTION.fullmatch(text) is not None
    )


def _toc_title(
    paragraphs: tuple[ElawsParagraph, ...],
    index: int,
    number: str,
) -> str:
    for paragraph in paragraphs[index + 1 :]:
        class_name = _class_name(paragraph)
        if class_name == "table" and paragraph.text:
            return paragraph.text
        if class_name.startswith("toc"):
            break
    raise ElawsLegislationParseError(f"e-Laws TOC title is missing for {number}")


def _parse_section(
    raw_content: tuple[ElawsParagraph, ...],
    entry: _TocEntry,
    *,
    spec: ElawsAuthoritySpec,
) -> _ParsedSection:
    raw_content = _trim_next_provision_headings(raw_content)
    content = tuple(
        paragraph
        for paragraph in raw_content
        if paragraph.text and _is_current_content(paragraph)
    )
    if not content:
        raise ElawsLegislationParseError(
            f"e-Laws provision {entry.number} has no current text"
        )
    opening = _SECTION_PREFIX.match(content[0].text)
    if opening is None or opening.group("number") != entry.number:
        raise ElawsLegislationParseError(
            f"e-Laws provision {entry.number} has the wrong body number"
        )
    root_lines: list[int] = []
    nodes: list[_Node] = []
    nodes_by_key: dict[str, _Node] = {}
    stack: list[_Node] = []
    pending_headings: list[tuple[str, int]] = []
    parse_subdivisions = True
    for offset, paragraph in enumerate(content, start=1):
        class_name = _class_name(paragraph)
        if class_name in _BOUNDARY_CLASSES:
            root_lines.extend(line for _text, line in pending_headings)
            pending_headings.clear()
            root_lines.append(offset)
            stack.clear()
            if _ATTACHED_MATERIAL.match(paragraph.text) is not None:
                parse_subdivisions = False
            continue
        if class_name in _HEADING_CLASSES and parse_subdivisions:
            pending_headings.append((paragraph.text, offset))
            continue
        if not parse_subdivisions:
            root_lines.extend(line for _text, line in pending_headings)
            pending_headings.clear()
            root_lines.append(offset)
            continue
        if offset == 1:
            remainder = content[0].text[opening.end() :].lstrip()
            start = _parenthetical_start(remainder, spec)
        else:
            start = _subdivision_start(paragraph, spec)
        if start is not None:
            kind, level, label = start
            parent = _structural_parent(kind, stack, spec)
            if parent is not None:
                level = parent.level + 1
            while stack and stack[-1].level >= level:
                stack.pop()
            parent = stack[-1] if stack else None
            node = _start_node(
                kind=kind,
                level=level,
                label=label,
                parent=parent,
                headings=tuple(pending_headings),
                source_line=offset,
            )
            pending_headings.clear()
            if node.key in nodes_by_key:
                raise ElawsLegislationParseError(
                    f"e-Laws provision {entry.number} repeats {node.key}"
                )
            nodes.append(node)
            nodes_by_key[node.key] = node
            stack.append(node)
            continue
        if pending_headings:
            root_lines.extend(line for _text, line in pending_headings)
            pending_headings.clear()
        if class_name == "section":
            root_lines.append(offset)
            stack.clear()
            continue
        owner = _continuation_owner(class_name, stack)
        if owner is None:
            root_lines.append(offset)
        else:
            owner.source_lines.append(offset)
    root_lines.extend(line for _text, line in pending_headings)
    claimed = [*root_lines]
    for node in nodes:
        claimed.extend(node.source_lines)
        claimed.extend(node.heading_source_lines)
    if sorted(claimed) != list(range(1, len(content) + 1)):
        raise ElawsLegislationParseError(
            f"e-Laws provision {entry.number} does not own each source line once"
        )
    text = "\n".join(paragraph.text for paragraph in content)
    return _ParsedSection(entry.number, entry.title, entry.anchor, text, tuple(nodes))


def _subdivision_start(
    paragraph: ElawsParagraph,
    spec: ElawsAuthoritySpec,
) -> tuple[SubdivisionKind, int, str] | None:
    class_name = _class_name(paragraph)
    if class_name in {"firstdef", "definition"}:
        matched = _DEFINITION.match(paragraph.text)
        if matched is None:
            return None
        return "definition", 2, matched.group("label")
    if class_name in {"subpara", "subsubpara"}:
        parenthetical = _PARENTHETICAL.match(paragraph.text)
        if parenthetical is not None:
            return (
                "subclause" if class_name == "subpara" else "item",
                3 if class_name == "subpara" else 4,
                parenthetical.group("label"),
            )
    parenthetical_start = _parenthetical_start(paragraph.text, spec)
    if parenthetical_start is not None:
        kind, level, label = parenthetical_start
        if class_name == "defclause":
            return "clause", 3, label
        if class_name in {"subclause", "subsubclause"}:
            return (
                "subclause" if class_name == "subclause" else "item",
                3 if class_name == "subclause" else 4,
                label,
            )
        return kind, level, label
    numbered = _NUMBERED.match(paragraph.text)
    if numbered is not None:
        return "paragraph", 2, numbered.group("label")
    roman = _ROMAN.match(paragraph.text)
    if roman is not None:
        return "subparagraph", 3, roman.group("label")
    capital = _CAPITAL.match(paragraph.text)
    if capital is not None:
        return "item", 4, capital.group("label")
    return None


def _parenthetical_start(
    text: str,
    spec: ElawsAuthoritySpec,
) -> tuple[SubdivisionKind, int, str] | None:
    matched = _PARENTHETICAL.match(text)
    if matched is None:
        return None
    label = matched.group("label")
    if _NUMERIC_PARENTHETICAL.fullmatch(label) is not None:
        return spec.first_subdivision_kind, 1, label
    return "clause", 2, label


def _start_node(
    *,
    kind: SubdivisionKind,
    level: int,
    label: str,
    parent: _Node | None,
    headings: tuple[tuple[str, int], ...],
    source_line: int,
) -> _Node:
    parent_key = parent.key if parent is not None else None
    key = _node_key(parent_key, kind, label)
    return _Node(
        key=key,
        kind=kind,
        label=label,
        level=level,
        parent_key=parent_key,
        address=(
            *((parent.address if parent is not None else ())),
            _AddressPart(kind, label),
        ),
        heading="\n".join(text for text, _line in headings) or None,
        heading_source_lines=tuple(line for _text, line in headings),
        source_lines=[source_line],
    )


def _continuation_owner(class_name: str, stack: list[_Node]) -> _Node | None:
    kind = {
        "ssubsection": {"subsection", "subrule"},
        "sclause": {"clause", "subclause"},
        "sdefinition": {"definition"},
        "definition": {"definition"},
    }.get(class_name)
    if kind is None:
        return stack[-1] if stack else None
    return next(
        (candidate for candidate in reversed(stack) if candidate.kind in kind),
        None,
    )


def _structural_parent(
    kind: SubdivisionKind,
    stack: list[_Node],
    spec: ElawsAuthoritySpec,
) -> _Node | None:
    allowed: dict[SubdivisionKind, set[SubdivisionKind]] = {
        spec.first_subdivision_kind: set(),
        "clause": {spec.first_subdivision_kind, "definition"},
        "subclause": {"clause"},
        "paragraph": {spec.first_subdivision_kind, "definition"},
        "subparagraph": {"paragraph"},
        "item": {"subparagraph", "subclause"},
        "definition": {spec.first_subdivision_kind},
        **(
            {"subrule": set()}
            if spec.first_subdivision_kind == "subsection"
            else {"subsection": set()}
        ),
    }
    return next(
        (candidate for candidate in reversed(stack) if candidate.kind in allowed[kind]),
        None,
    )


def _materialize_section(
    section: _ParsedSection,
    *,
    spec: ElawsAuthoritySpec,
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[Provision, ...]:
    locator = HttpUrl(
        f"{spec.official_url}#{section.anchor}"
        if section.anchor is not None
        else str(spec.official_url)
    )
    root_id = f"{spec.provision_id_prefix}-{section.number}"
    provisions = [
        Provision(
            provision_id=root_id,
            authority_id=spec.authority_id,
            pinpoint=f"{spec.root_kind} {section.number}",
            heading=section.title,
            text=section.text,
            text_sha256=text_sha256(section.text),
            official_locator=locator,
            as_of_date=as_of_date,
            verified_on=verified_on,
            verification_status=verification_status,
            official_source=locator,
        )
    ]
    for node in section.nodes:
        text = subtree_text(
            section.text,
            node.key,
            section.nodes,
            lambda candidate: candidate.heading_source_lines,
        )
        provision_id = f"{root_id}.{node.key}"
        parent_id = (
            f"{root_id}.{node.parent_key}"
            if node.parent_key is not None
            else root_id
        )
        provisions.append(
            Provision(
                provision_id=provision_id,
                authority_id=spec.authority_id,
                parent_provision_id=parent_id,
                pinpoint=_pinpoint(spec.root_kind, section.number, node.address),
                heading=node.heading,
                text=text,
                text_sha256=text_sha256(text),
                official_locator=locator,
                as_of_date=as_of_date,
                verified_on=verified_on,
                verification_status=verification_status,
                official_source=locator,
            )
        )
    return tuple(provisions)


def _pinpoint(
    root_kind: RootKind,
    number: str,
    address: tuple[_AddressPart, ...],
) -> str:
    value = f"{root_kind} {number}"
    for part in address:
        if part.kind == "definition":
            value += f", definition of “{part.label}”"
        elif part.label.startswith("("):
            value += f" {part.label}"
        else:
            value += f", {part.kind} {part.label.removesuffix('.')}"
    return value


def _node_key(
    parent_key: str | None,
    kind: SubdivisionKind,
    label: str,
) -> str:
    normalized = unicodedata.normalize("NFKD", label)
    ascii_label = normalized.encode("ascii", "ignore").decode().casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_label).strip("-")
    if not slug:
        slug = hashlib.sha256(label.encode()).hexdigest()[:12]
    elif len(slug) > 40:
        slug = f"{slug[:27]}-{hashlib.sha256(label.encode()).hexdigest()[:12]}"
    segment = f"{kind}-{slug}"
    return f"{parent_key}.{segment}" if parent_key is not None else segment


def _class_name(paragraph: ElawsParagraph) -> str:
    primary = paragraph.class_name.split(maxsplit=1)[0].casefold()
    return primary.removesuffix("-e")


def _next_boundary(
    boundaries: tuple[int, ...],
    start: int,
    default: int,
) -> int:
    return next((index for index in boundaries if index > start), default)


def _trim_next_provision_headings(
    content: tuple[ElawsParagraph, ...],
) -> tuple[ElawsParagraph, ...]:
    end = len(content)
    while end and (
        not content[end - 1].text
        or _class_name(content[end - 1]) in _HEADING_CLASSES | _BOUNDARY_CLASSES
        or not _is_current_content(content[end - 1])
    ):
        end -= 1
    return content[:end]


def _is_current_content(paragraph: ElawsParagraph) -> bool:
    class_name = _class_name(paragraph)
    return not (
        class_name == "pnote"
        or class_name.startswith("y")
        or class_name.startswith("footnoteleft")
        or class_name.startswith("toc")
    )

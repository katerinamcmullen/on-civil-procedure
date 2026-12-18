"""Build recursive authorities from official federal Justice Laws XML."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, TypeAlias
from urllib.parse import urljoin
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from pydantic import HttpUrl

from ._artifacts import text_sha256
from ._official_html import classes as html_classes
from ._official_html import first_descendant, parse_html
from ._official_html import nodes as html_nodes
from ._official_html import text as html_text
from ._source_fetch import SourceSnapshot
from .model import Authority, AuthorityKind, Provision, VerificationStatus

RootKind: TypeAlias = Literal["section", "rule"]

_LIMS = "{http://justice.gc.ca/lims}"
_CURRENT_RE = re.compile(
    r"(?:Act|Regulations are) current to (?P<current>\d{4}-\d{2}-\d{2})"
    r"\s+and\s+last amended\s+on\s+(?P<amended>\d{4}-\d{2}-\d{2})",
    re.I,
)
_FORM_HEADING_RE = re.compile(
    r"\bFORM\s+(?:NO\.?\s+)?"
    r"(?P<number>(?:[A-Z]+-)?\d+(?:\.\d+)*(?:[A-Z]+)?)\b",
    re.I,
)
_TARIFF_HEADING_RE = re.compile(r"^TARIFF\s+(?P<label>[A-Z0-9.]+)\b", re.I)
_NUMBERED_TABLE_RE = re.compile(
    r"^TABLE\s+(?P<label>\d+(?:\.\d+)*[A-Z]?)\b"
    r"(?:\s*[—–-]\s*(?P<title>.+))?$",
    re.I,
)
_PROVISION_TAGS = frozenset(
    {
        "Subsection",
        "Paragraph",
        "Subparagraph",
        "Clause",
        "Subclause",
        "Definition",
    }
)
_CONTINUATION_TAGS = frozenset(
    {
        "ContinuedDefinition",
        "ContinuedParagraph",
        "ContinuedSectionSubsection",
    }
)
_LAYOUT_TAGS = frozenset(
    {
        "BillPiece",
        "Caption",
        "FormGroup",
        "Heading",
        "Provision",
        "ReadAsText",
        "SectionPiece",
        "SignatureBlock",
        "TableGroup",
    }
)
_IGNORED_TAGS = frozenset(
    {
        "Footnote",
        "Language",
        "PageBreak",
    }
)
_SEGMENTS = {
    "Section": "section",
    "Subsection": "subsection",
    "Paragraph": "paragraph",
    "Subparagraph": "subparagraph",
    "Clause": "clause",
    "Subclause": "subclause",
    "Definition": "definition",
    "TableGroup": "table",
    "TableRow": "item",
}


class JusticeLawsParseError(ValueError):
    """An official federal source did not have the expected current shape."""


@dataclass(frozen=True, slots=True)
class JusticeLawsAuthoritySpec:
    authority_id: str
    provision_id_prefix: str
    authority_kind: AuthorityKind
    title: str
    citation: str
    index_url: str
    xml_url: str
    root_kind: RootKind = "section"
    rule_query_prefixes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.authority_kind not in {
            AuthorityKind.RULES,
            AuthorityKind.REGULATION,
            AuthorityKind.STATUTE,
        }:
            raise ValueError("Justice Laws authority kind is unsupported")
        if not all(
            (
                self.authority_id,
                self.provision_id_prefix,
                self.title,
                self.citation,
                self.index_url,
                self.xml_url,
            )
        ):
            raise ValueError("Justice Laws authority specification is incomplete")
        normalized_prefixes = tuple(
            " ".join(prefix.casefold().split())
            for prefix in self.rule_query_prefixes
        )
        if len(normalized_prefixes) != len(set(normalized_prefixes)):
            raise ValueError("Justice Laws rule query prefixes must be unique")
        if (
            self.rule_query_prefixes
            and self.authority_kind is not AuthorityKind.RULES
        ):
            raise ValueError("Justice Laws rule query prefixes require Rules")

    @property
    def official_url(self) -> HttpUrl:
        return HttpUrl(self.index_url)


@dataclass(slots=True)
class _ParsedNode:
    tag: str
    label: str
    heading: str | None
    text: str
    children: list[_ParsedNode] = field(default_factory=list)


def build_justice_laws_authority(
    index_snapshot: SourceSnapshot,
    xml_snapshot: SourceSnapshot,
    spec: JusticeLawsAuthoritySpec,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    """Build one current federal authority from its bound index and XML."""

    if index_snapshot.requested_url != spec.index_url:
        raise ValueError("Justice Laws index snapshot has the wrong URL")
    if xml_snapshot.requested_url != spec.xml_url:
        raise ValueError("Justice Laws XML snapshot has the wrong URL")
    currency_date, last_amendment = _currency(index_snapshot.text)
    try:
        root = ElementTree.fromstring(xml_snapshot.text.lstrip("\ufeff"))
    except ElementTree.ParseError as error:
        raise JusticeLawsParseError("Justice Laws XML is malformed") from error
    _validate_identity(root, spec, last_amendment)
    schedule_locators = _schedule_locators(index_snapshot.text, spec)

    provisions: list[Provision] = []
    body = root.find("Body")
    if body is None:
        raise JusticeLawsParseError("Justice Laws XML has no current body")
    for section in body.findall("Section"):
        if _wholly_repealed(section):
            continue
        provisions.extend(
            _materialize_section(
                section,
                spec=spec,
                as_of_date=currency_date,
                verified_on=verified_on,
                verification_status=verification_status,
            )
        )
    schedules = tuple(
        schedule
        for schedule in root.findall("Schedule")
        if schedule.get("id") not in {"RelatedProvs", "NifProvs"}
        and not _wholly_repealed(schedule)
    )
    for position, schedule in enumerate(schedules, start=1):
        provisions.extend(
            _materialize_schedule(
                schedule,
                position=position,
                spec=spec,
                schedule_locators=schedule_locators,
                as_of_date=currency_date,
                verified_on=verified_on,
                verification_status=verification_status,
            )
        )
    if not provisions:
        raise JusticeLawsParseError("Justice Laws XML has no current provisions")
    return Authority(
        authority_id=spec.authority_id,
        provision_id_prefix=spec.provision_id_prefix,
        rule_query_prefixes=spec.rule_query_prefixes,
        authority_kind=spec.authority_kind,
        title=spec.title,
        citation=spec.citation,
        official_url=spec.official_url,
        currency_date=currency_date,
        last_amendment=last_amendment.isoformat(),
        provisions=tuple(provisions),
        as_of_date=currency_date,
        verified_on=verified_on,
        verification_status=verification_status,
        official_source=spec.official_url,
    )


def _currency(value: str) -> tuple[date, date]:
    root = parse_html(value)
    notice = first_descendant(root, node_id="assentedDate")
    matched = _CURRENT_RE.search(html_text(notice)) if notice is not None else None
    if matched is None:
        raise JusticeLawsParseError("Justice Laws currency notice has changed")
    return (
        date.fromisoformat(matched.group("current")),
        date.fromisoformat(matched.group("amended")),
    )


def _validate_identity(
    root: Element,
    spec: JusticeLawsAuthoritySpec,
    last_amendment: date,
) -> None:
    expected_root = (
        "Statute" if spec.authority_kind is AuthorityKind.STATUTE else "Regulation"
    )
    if root.tag != expected_root:
        raise JusticeLawsParseError("Justice Laws document kind is wrong")
    identification = root.find("Identification")
    if identification is None:
        raise JusticeLawsParseError("Justice Laws identity is missing")
    title_tags = (
        ("ShortTitle",) if root.tag == "Statute" else ("ShortTitle", "LongTitle")
    )
    source_titles = {
        title
        for tag in title_tags
        if (title := _normalized(identification.findtext(tag, "")))
    }
    if spec.title not in source_titles:
        raise JusticeLawsParseError("Justice Laws title is wrong")
    if root.tag == "Statute":
        chapter = identification.find("Chapter")
        consolidated = (
            chapter.find("ConsolidatedNumber") if chapter is not None else None
        )
        identifier = _normalized(consolidated.text or "") if consolidated is not None else ""
        if consolidated is not None and consolidated.get("official") == "no":
            annual = identification.find("Chapter/AnnualStatuteId")
            year = _normalized(
                identification.findtext("Chapter/AnnualStatuteId/YYYY", "")
            )
            number = _normalized(
                identification.findtext(
                    "Chapter/AnnualStatuteId/AnnualStatuteNumber",
                    "",
                )
            )
            statute_series = (
                "R.S.C.,"
                if annual is not None and annual.get("revised-statute") == "yes"
                else "S.C."
            )
            citation_matches = bool(year and number) and spec.citation == (
                f"{statute_series} {year}, c. {number}"
            )
        else:
            citation_matches = spec.citation.endswith(f"c. {identifier}")
    else:
        identifier = _normalized(identification.findtext("InstrumentNumber", ""))
        citation_matches = identifier == spec.citation
    if not identifier or not citation_matches:
        raise JusticeLawsParseError("Justice Laws citation is wrong")
    xml_amendment = root.get(f"{_LIMS}lastAmendedDate")
    if xml_amendment != last_amendment.isoformat():
        raise JusticeLawsParseError(
            "Justice Laws index and XML disagree on the last amendment"
        )


def _materialize_section(
    element: Element,
    *,
    spec: JusticeLawsAuthoritySpec,
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[Provision, ...]:
    number = _direct_text(element, "Label")
    if not number:
        raise JusticeLawsParseError("Justice Laws section has no number")
    root_id = f"{spec.provision_id_prefix}.{spec.root_kind}-{_id_label(number)}"
    locator = HttpUrl(f"{spec.index_url}section-{number}.html")
    parsed = _parsed_node(element, tag="Section", label=number)
    records = [
        _provision(
            provision_id=root_id,
            authority_id=spec.authority_id,
            parent_id=None,
            pinpoint=f"{spec.root_kind} {number}",
            heading=parsed.heading,
            text=parsed.text,
            locator=locator,
            as_of_date=as_of_date,
            verified_on=verified_on,
            verification_status=verification_status,
        )
    ]
    _materialize_children(
        parsed.children,
        records=records,
        spec=spec,
        parent_id=root_id,
        parent_pinpoint=f"{spec.root_kind} {number}",
        locator=locator,
        as_of_date=as_of_date,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return tuple(records)


def _materialize_children(
    children: list[_ParsedNode],
    *,
    records: list[Provision],
    spec: JusticeLawsAuthoritySpec,
    parent_id: str,
    parent_pinpoint: str,
    locator: HttpUrl,
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
) -> None:
    occurrences: dict[str, int] = {}
    for child in children:
        segment = _node_segment(child)
        base_id = f"{parent_id}.{segment}"
        ordinal = occurrences.get(base_id, 0) + 1
        occurrences[base_id] = ordinal
        provision_id = base_id if ordinal == 1 else f"{base_id}-{ordinal}"
        pinpoint = _child_pinpoint(parent_pinpoint, child)
        records.append(
            _provision(
                provision_id=provision_id,
                authority_id=spec.authority_id,
                parent_id=parent_id,
                pinpoint=pinpoint,
                heading=child.heading,
                text=child.text,
                locator=locator,
                as_of_date=as_of_date,
                verified_on=verified_on,
                verification_status=verification_status,
            )
        )
        _materialize_children(
            child.children,
            records=records,
            spec=spec,
            parent_id=provision_id,
            parent_pinpoint=pinpoint,
            locator=locator,
            as_of_date=as_of_date,
            verified_on=verified_on,
            verification_status=verification_status,
        )


def _materialize_schedule(
    element: Element,
    *,
    position: int,
    spec: JusticeLawsAuthoritySpec,
    schedule_locators: dict[str, HttpUrl],
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[Provision, ...]:
    heading = _schedule_heading(element)
    heading_node = element.find("ScheduleFormHeading")
    form_number = _schedule_form_number(heading_node)
    if form_number is not None:
        root_id = f"{spec.provision_id_prefix}.form-{_id_label(form_number)}"
        pinpoint = f"Form {form_number}"
        title = (
            _direct_text(heading_node, "TitleText")
            if heading_node is not None
            else ""
        )
        record_heading = title or heading
    else:
        schedule_segment, pinpoint = _schedule_identity(heading, position)
        root_id = f"{spec.provision_id_prefix}.{schedule_segment}"
        record_heading = heading
    text = _render(element)
    locator = _schedule_locator(element, schedule_locators, spec)
    records = [
        _provision(
            provision_id=root_id,
            authority_id=spec.authority_id,
            parent_id=None,
            pinpoint=pinpoint,
            heading=record_heading,
            text=text,
            locator=locator,
            as_of_date=as_of_date,
            verified_on=verified_on,
            verification_status=verification_status,
        )
    ]
    if form_number is not None:
        return tuple(records)
    form_groups = tuple(element.findall("FormGroup"))
    form_numbers = tuple(
        _schedule_form_number(form_group.find("ScheduleFormHeading"))
        for form_group in form_groups
    )
    if form_groups and not any(form_numbers):
        return tuple(records)
    for form_group, number in zip(form_groups, form_numbers, strict=True):
        form_heading = form_group.find("ScheduleFormHeading")
        if number is None:
            raise JusticeLawsParseError("Justice Laws schedule form has no number")
        title = (
            _direct_text(form_heading, "TitleText")
            if form_heading is not None
            else ""
        )
        form_id = f"{root_id}.form-{_id_label(number)}"
        form_text = _render(form_group)
        records.append(
            _provision(
                provision_id=form_id,
                authority_id=spec.authority_id,
                parent_id=root_id,
                pinpoint=f"Schedule, Form {number}",
                heading=title or f"Form {number}",
                text=form_text,
                locator=locator,
                as_of_date=as_of_date,
                verified_on=verified_on,
                verification_status=verification_status,
            )
        )
    _materialize_children(
        _schedule_nodes(element),
        records=records,
        spec=spec,
        parent_id=root_id,
        parent_pinpoint=pinpoint,
        locator=locator,
        as_of_date=as_of_date,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return tuple(records)


def _schedule_nodes(element: Element) -> list[_ParsedNode]:
    children = _schedule_children(element)
    sections = tuple(child for child in children if child.tag == "Section")
    section_labels = tuple(_direct_text(section, "Label") for section in sections)
    sections_are_stable = bool(sections) and all(section_labels) and (
        len(section_labels) == len(set(section_labels))
    )
    labels = iter(section_labels)
    nodes: list[_ParsedNode] = []
    for child in children:
        if child.tag == "Section":
            label = next(labels)
            if sections_are_stable:
                nodes.append(_parsed_node(child, tag="Section", label=label))
        elif (table := _table_node(child)) is not None:
            nodes.append(table)
    return nodes


def _schedule_children(element: Element) -> list[Element]:
    children: list[Element] = []
    for child in element:
        if _wholly_repealed(child):
            continue
        if child.tag in {"Section", "TableGroup"}:
            children.append(child)
        else:
            children.extend(_schedule_children(child))
    return children


def _table_node(element: Element) -> _ParsedNode | None:
    caption_node = element.find("Caption")
    caption = (
        _normalized("".join(caption_node.itertext()))
        if caption_node is not None
        else ""
    )
    matched = _NUMBERED_TABLE_RE.fullmatch(caption)
    if matched is None:
        return None
    table = element.find("table")
    if table is None:
        return None
    title_node = table.find("title")
    title = (
        _normalized("".join(title_node.itertext()))
        if title_node is not None
        else ""
    )
    label = matched.group("label").upper()
    title = title or matched.group("title") or ""
    rows: list[_ParsedNode] = []
    for row in table.findall("tgroup/tbody/row"):
        cells = tuple(
            _normalized("".join(entry.itertext())) for entry in row.findall("entry")
        )
        if not cells or not cells[0] or len(cells[0]) > 20:
            return None
        row_label = cells[0]
        rows.append(
            _ParsedNode(
                tag="TableRow",
                label=row_label,
                heading=None,
                text=_table_row_text(table, cells),
            )
        )
    if not rows:
        return None
    return _ParsedNode(
        tag="TableGroup",
        label=label,
        heading=title or None,
        text=_render(element),
        children=rows,
    )


def _table_row_text(table: Element, cells: tuple[str, ...]) -> str:
    header_rows = tuple(
        tuple(
            _normalized("".join(entry.itertext()))
            for entry in row.findall("entry")
        )
        for row in table.findall("tgroup/thead/row")
    )
    headers: tuple[str, ...] = ()
    for row in reversed(header_rows):
        if len(row) == len(cells):
            headers = row
            break
    if not headers and header_rows:
        trailing = header_rows[-1]
        missing = len(cells) - len(trailing)
        if missing > 0 and len(header_rows[0]) >= missing:
            headers = (*header_rows[0][:missing], *trailing)
    if len(headers) != len(cells):
        return " | ".join(cell for cell in cells if cell)
    values = []
    for position, (header, cell) in enumerate(zip(headers, cells, strict=True)):
        if not cell:
            continue
        if position == 0 and header.casefold() in {"item", "no.", "number"}:
            values.append(f"{header} {cell}")
        else:
            values.append(f"{header}: {cell}")
    return " | ".join(values)


def _parsed_node(element: Element, *, tag: str, label: str) -> _ParsedNode:
    children: list[_ParsedNode] = []
    for child in element:
        if child.tag == "TableGroup":
            if (table := _table_node(child)) is not None:
                children.append(table)
            continue
        if child.tag not in _PROVISION_TAGS or _wholly_repealed(child):
            continue
        child_label = (
            _definition_term(child)
            if child.tag == "Definition"
            else _direct_text(child, "Label")
        )
        parsed = _parsed_node(child, tag=child.tag, label=child_label)
        if child_label:
            children.append(parsed)
            continue
        if child.tag == "Definition" and parsed.children:
            children.extend(parsed.children)
            continue
        if not children or children[-1].tag != child.tag:
            raise JusticeLawsParseError(
                "Justice Laws unlabeled subdivision has no preceding owner"
            )
        owner = children[-1]
        owner.text = "\n".join((owner.text, parsed.text))
        owner.children.extend(parsed.children)
    heading = _direct_text(element, "MarginalNote") or None
    return _ParsedNode(tag, label, heading, _render(element), children)


def _provision(
    *,
    provision_id: str,
    authority_id: str,
    parent_id: str | None,
    pinpoint: str,
    heading: str | None,
    text: str,
    locator: HttpUrl,
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Provision:
    if not text:
        raise JusticeLawsParseError(f"Justice Laws provision is empty: {pinpoint}")
    return Provision(
        provision_id=provision_id,
        authority_id=authority_id,
        parent_provision_id=parent_id,
        pinpoint=pinpoint,
        heading=heading,
        text=text,
        text_sha256=text_sha256(text),
        official_locator=locator,
        as_of_date=as_of_date,
        verified_on=verified_on,
        verification_status=verification_status,
        official_source=locator,
    )


def _render(element: Element) -> str:
    lines = _render_lines(element)
    return "\n".join(line for line in lines if line)


def _render_lines(element: Element) -> list[str]:
    lines: list[str] = []
    own = _own_line(element)
    if own:
        lines.append(own)
    for child in element:
        if child.tag in {"Label", "MarginalNote", "Text", "TitleText"}:
            continue
        if child.tag == "ScheduleFormHeading":
            heading = _joined_fields(child, ("Label", "TitleText", "Text"))
            if heading:
                lines.append(heading)
            continue
        if child.tag == "HistoricalNote":
            note = _normalized(" ".join(child.itertext()))
            if note:
                lines.append(f"Historical note: {note}")
            continue
        if child.tag == "Repealed":
            repealed = _normalized(" ".join(child.itertext())) or "Repealed"
            lines.append(f"[{repealed}]")
            continue
        if child.tag in _PROVISION_TAGS | _CONTINUATION_TAGS | _LAYOUT_TAGS:
            lines.extend(_render_lines(child))
            continue
        if child.tag in _IGNORED_TAGS:
            continue
        if child.tag in {"Leader", "LeaderRightJustified"}:
            lines.append("__________")
            continue
        nested = _normalized(" ".join(child.itertext()))
        if nested:
            lines.append(nested)
    return lines


def _own_line(element: Element) -> str:
    if element.tag in {"Schedule", "FormGroup", "ReadAsText", "TableGroup"}:
        return ""
    if element.tag == "Heading":
        return _joined_fields(element, ("Label", "TitleText", "Text"))
    if element.tag == "SignatureBlock":
        return ""
    label = _direct_text(element, "Label")
    body = _direct_text(element, "Text")
    if element.tag in _CONTINUATION_TAGS:
        return body
    if element.tag == "Caption":
        return _normalized(" ".join(element.itertext()))
    return " ".join(part for part in (label, body) if part)


def _direct_text(element: Element | None, tag: str) -> str:
    if element is None:
        return ""
    child = element.find(tag)
    return _normalized("".join(child.itertext())) if child is not None else ""


def _joined_fields(element: Element, tags: tuple[str, ...]) -> str:
    return " ".join(value for tag in tags if (value := _direct_text(element, tag)))


def _normalized(value: str) -> str:
    normalized = " ".join(value.replace("\xa0", " ").split())
    return re.sub(r"(?<=\w)\[", " [", normalized)


def _definition_term(element: Element) -> str:
    text_node = element.find("Text")
    if text_node is None:
        return ""
    term = text_node.findtext("DefinedTermEn", "")
    if term:
        return _normalized(term)
    visible = _normalized("".join(text_node.itertext()))
    matched = re.match(r"(?P<term>.+?)\s+(?:includes?|means?)\b", visible, re.I)
    return matched.group("term") if matched is not None else ""


def _node_segment(node: _ParsedNode) -> str:
    return f"{_SEGMENTS[node.tag]}-{_id_label(node.label)}"


def _id_label(value: str) -> str:
    normalized = value.strip().strip("()").casefold()
    normalized = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if not normalized:
        raise JusticeLawsParseError("Justice Laws label has no stable identifier")
    if len(normalized) > 36:
        from hashlib import sha256

        normalized = f"{normalized[:23].rstrip('-')}-{sha256(value.encode()).hexdigest()[:12]}"
    return normalized


def _child_pinpoint(parent: str, node: _ParsedNode) -> str:
    if node.tag == "Definition":
        return f"{parent}, definition of “{node.label}”"
    if node.tag == "Section":
        return f"{parent}, section {node.label}"
    if node.tag == "TableGroup":
        return f"{parent}, Table {node.label}"
    if node.tag == "TableRow":
        kind = "row" if node.label.startswith("row ") else "item"
        return f"{parent}, {kind} {node.label.removeprefix('row ')}"
    kind = _SEGMENTS[node.tag]
    if node.tag == "Subsection":
        return f"{parent} {node.label}"
    return f"{parent}, {kind} {node.label}"


def _schedule_heading(element: Element) -> str:
    heading = element.find("ScheduleFormHeading")
    return (
        _joined_fields(heading, ("Label", "TitleText", "Text"))
        if heading is not None
        else "Schedule"
    )


def _schedule_form_number(heading: Element | None) -> str | None:
    if heading is None:
        return None
    for field_name in ("Label", "TitleText"):
        matched = _FORM_HEADING_RE.search(_direct_text(heading, field_name))
        if matched is not None:
            return matched.group("number").upper()
    return None


def _schedule_label(heading: str, position: int) -> str:
    matched = re.match(r"SCHEDULE\s+(?P<label>[A-Z0-9.]+)\b", heading, re.I)
    if matched is not None:
        return matched.group("label").casefold()
    return "schedule" if position == 1 else str(position)


def _schedule_identity(heading: str, position: int) -> tuple[str, str]:
    tariff = _TARIFF_HEADING_RE.match(heading)
    if tariff is not None:
        label = tariff.group("label").upper()
        return f"tariff-{_id_label(label)}", f"Tariff {label}"
    label = _schedule_label(heading, position)
    segment = "schedule" if label == "schedule" else f"schedule-{_id_label(label)}"
    pinpoint = "Schedule" if label == "schedule" else f"Schedule {label}"
    return segment, pinpoint


def _schedule_locators(
    index_html: str,
    spec: JusticeLawsAuthoritySpec,
) -> dict[str, HttpUrl]:
    candidates: dict[str, set[str]] = {}
    for node in html_nodes(parse_html(index_html), tag="span"):
        if "scheduleLabel" not in html_classes(node):
            continue
        link = node.parent
        href = link.attrs.get("href") if link is not None and link.tag == "a" else None
        key = _normalized(html_text(node)).casefold()
        if href and key:
            candidates.setdefault(key, set()).add(urljoin(spec.index_url, href))
    return {
        key: HttpUrl(next(iter(urls)))
        for key, urls in candidates.items()
        if len(urls) == 1
    }


def _schedule_locator(
    element: Element,
    schedule_locators: dict[str, HttpUrl],
    spec: JusticeLawsAuthoritySpec,
) -> HttpUrl:
    heading_node = element.find("ScheduleFormHeading")
    heading = _schedule_heading(element).casefold()
    label = _direct_text(heading_node, "Label").casefold()
    form_number = _schedule_form_number(heading_node)
    keys = [label]
    if form_number is not None:
        keys.append(f"form {form_number}".casefold())
    keys.extend(
        key
        for key in schedule_locators
        if heading == key or heading.startswith(f"{key} ")
    )
    for key in sorted(filter(None, keys), key=len, reverse=True):
        if locator := schedule_locators.get(key):
            return locator
    return spec.official_url


def _wholly_repealed(element: Element) -> bool:
    return (
        element.find("Repealed") is not None
        or element.find("Text/Repealed") is not None
    )

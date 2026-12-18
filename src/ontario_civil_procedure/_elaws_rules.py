"""Parse the official e-Laws Rules page into a reviewable ordered catalog."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date

from ._elaws_html import ElawsParagraph as _Paragraph
from ._elaws_html import parse_elaws_paragraphs as _paragraphs
from ._elaws_rule_structure import (
    OfficialRuleStructure,
    RuleStructureParseError,
    parse_rule_structure,
)
from ._official_rules import (
    OfficialProvision,
    OfficialRuleGroup,
    OfficialRulesCatalog,
)
from .model import ProvisionStatus

RULES_URL = "https://www.ontario.ca/laws/regulation/900194"

_NUMBER = r"\d+(?:\.\d+)*"
_RULE_HEADING = re.compile(rf"^RULE\s+({_NUMBER})\s*:?\s+(.+)$", re.I)
_REVOKED_RULE_HEADING = re.compile(
    rf"^RULE\s+({_NUMBER}(?:\s*,\s*{_NUMBER})*)\s+Revoked\b",
    re.I,
)
_SECTION_PREFIX = re.compile(rf"^({_NUMBER}(?:\s*,\s*{_NUMBER})*)")
_TOC_NUMBER = re.compile(rf"^(?P<number>{_NUMBER})\.?$")
_MISSTYLED_REVOKED_PROVISION = re.compile(
    rf"^(?P<number>{_NUMBER})\s+Revoked\b",
    re.I,
)
_TARIFF_A_HEADING = re.compile(r"^TARIFF A(?:\s|$)", re.I)
_TARIFF_PART_HEADING = re.compile(r"^PART\s+([IVXLCDM]+)(?:\s|$)", re.I)
_TARIFF_ITEM_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?\s")
_BOUNDARY_CLASSES = {
    "section",
    "section-e",
    "Pheading1-e",
    "rulec-e",
    "Pheadingx-e",
    "headingx-e",
    "partheading-e",
    "tableheading-e",
}
_HEADING_CLASSES = {"headnote-e", "headnoteitalic-e"}


class ElawsParseError(ValueError):
    """The official document did not satisfy the expected legal structure."""


@dataclass(frozen=True, slots=True)
class OfficialTariffItem:
    pinpoint: str
    text: str
    text_sha256: str
    official_locator: str


def parse_rules_catalog(
    rules_html: str,
    *,
    consolidation_from: date,
    last_amendment: str,
    currency_date: date,
    rules_url: str = RULES_URL,
) -> OfficialRulesCatalog:
    paragraphs = _paragraphs(rules_html)
    toc_groups = _toc_groups(paragraphs, rules_url)
    groups = _body_groups(paragraphs, rules_url)
    toc_entries = _toc_entries(paragraphs)
    provisions = _body_provisions(paragraphs, toc_entries, rules_url)
    grouped = _group_provisions(groups, provisions)
    catalog = OfficialRulesCatalog(
        consolidation_from=consolidation_from,
        last_amendment=last_amendment,
        currency_date=currency_date,
        groups=grouped,
    )
    _validate_catalog(catalog, toc_groups, toc_entries)
    return catalog


def parse_tariff_a_item_29(
    rules_html: str,
    *,
    rules_url: str = RULES_URL,
) -> OfficialTariffItem:
    """Return exact Tariff A, Part II, item 29 text or refuse the structure."""

    paragraphs = _paragraphs(rules_html)
    headings = tuple(
        index
        for index, paragraph in enumerate(paragraphs)
        if paragraph.class_name == "partnum-e"
        and _TARIFF_A_HEADING.match(paragraph.text)
    )
    if len(headings) != 1:
        raise ElawsParseError("Tariff A heading is missing or repeated")
    heading_index = headings[0]
    heading = paragraphs[heading_index]
    if len(heading.anchors) != 1:
        raise ElawsParseError("Tariff A heading has no unique locator")

    end = next(
        (
            index
            for index in range(heading_index + 1, len(paragraphs))
            if paragraphs[index].class_name == "partnum-e"
        ),
        len(paragraphs),
    )
    parts = tuple(
        (index, matched.group(1).upper())
        for index in range(heading_index + 1, end)
        if paragraphs[index].class_name == "partheading-e"
        and (matched := _TARIFF_PART_HEADING.match(paragraphs[index].text))
        is not None
    )
    if tuple(part for _index, part in parts) != ("I", "II"):
        raise ElawsParseError("Tariff A parts are missing, repeated, or misordered")
    part_ii_index = parts[1][0]
    numbered_items: list[tuple[int, tuple[int, ...], _Paragraph]] = []
    for index in range(part_ii_index + 1, end):
        paragraph = paragraphs[index]
        if paragraph.class_name != "paragraph-e":
            continue
        matched = _TARIFF_ITEM_NUMBER.match(paragraph.text)
        if matched is None:
            raise ElawsParseError("Tariff A Part II contains an unnumbered item")
        numbered_items.append(
            (
                index,
                tuple(int(part) for part in matched.group(1).split(".")),
                paragraph,
            )
        )
    if not numbered_items or any(
        current[1] <= previous[1]
        for previous, current in zip(numbered_items, numbered_items[1:], strict=False)
    ):
        raise ElawsParseError("Tariff A Part II items are missing or misordered")
    items = tuple(
        item for item in numbered_items if item[1] == (29,)
    )
    if len(items) != 1:
        raise ElawsParseError("Tariff A Part II item 29 is missing or repeated")
    item_index, _number, item = items[0]
    numbered_position = numbered_items.index(items[0])
    next_item_index = (
        numbered_items[numbered_position + 1][0]
        if numbered_position + 1 < len(numbered_items)
        else end
    )
    if any(
        paragraph.text.strip()
        for paragraph in paragraphs[item_index + 1 : next_item_index]
    ):
        raise ElawsParseError(
            "Tariff A Part II item 29 has unsupported child content"
        )
    text = item.text
    return OfficialTariffItem(
        pinpoint="Tariff A, Part II, item 29",
        text=text,
        text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        official_locator=f"{rules_url}#{heading.anchors[0]}",
    )


def _toc_groups(
    paragraphs: tuple[_Paragraph, ...],
    rules_url: str,
) -> tuple[OfficialRuleGroup, ...]:
    groups: list[OfficialRuleGroup] = []
    for paragraph in paragraphs:
        if paragraph.class_name != "TOCheadCenter-e":
            continue
        match = _RULE_HEADING.match(paragraph.text)
        if match is None or not paragraph.anchors:
            raise ElawsParseError(f"invalid Rule heading: {paragraph.text}")
        groups.append(
            OfficialRuleGroup(
                number=match.group(1),
                title=match.group(2),
                order=len(groups) + 1,
                status=ProvisionStatus.IN_FORCE,
                official_locator=f"{rules_url}#{paragraph.anchors[0]}",
                provisions=(),
            )
        )
    if not groups:
        raise ElawsParseError("no Rule headings were found")
    return tuple(groups)


def _body_groups(
    paragraphs: tuple[_Paragraph, ...],
    rules_url: str,
) -> tuple[OfficialRuleGroup, ...]:
    groups: list[OfficialRuleGroup] = []
    for paragraph in paragraphs:
        headings: tuple[tuple[str, str, ProvisionStatus], ...]
        if paragraph.class_name in {"Pheading1-e", "rulec-e"}:
            match = _RULE_HEADING.match(paragraph.text)
            if match is None or not paragraph.anchors:
                raise ElawsParseError(f"invalid body Rule heading: {paragraph.text}")
            headings = ((match.group(1), match.group(2), ProvisionStatus.IN_FORCE),)
            locator = f"{rules_url}#{paragraph.anchors[0]}"
        elif paragraph.class_name == "headingx-e":
            match = _REVOKED_RULE_HEADING.match(paragraph.text)
            if match is None:
                continue
            headings = tuple(
                (number, "Revoked", ProvisionStatus.REVOKED)
                for number in re.findall(r"\d+(?:\.\d+)?", match.group(1))
            )
            locator = rules_url
        else:
            continue
        base_order = len(groups)
        groups.extend(
            OfficialRuleGroup(
                number=number,
                title=title,
                order=base_order + offset + 1,
                status=status,
                official_locator=locator,
                provisions=(),
            )
            for offset, (number, title, status) in enumerate(headings)
        )
    if not groups:
        raise ElawsParseError("no body Rule headings were found")
    return tuple(groups)


def _toc_entries(
    paragraphs: tuple[_Paragraph, ...],
) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for index, paragraph in enumerate(paragraphs):
        if paragraph.class_name != "TOCid-e":
            continue
        number = _TOC_NUMBER.fullmatch(paragraph.text)
        if number is None:
            continue
        title = _next_toc_title(paragraphs, index)
        if not paragraph.anchors:
            raise ElawsParseError(f"TOC entry {paragraph.text} has no locator")
        canonical_number = number.group("number")
        if canonical_number in entries:
            raise ElawsParseError(f"duplicate TOC entry: {paragraph.text}")
        entries[canonical_number] = (title, paragraph.anchors[0])
    if not entries:
        raise ElawsParseError("no numbered TOC entries were found")
    return entries


def _next_toc_title(paragraphs: tuple[_Paragraph, ...], index: int) -> str:
    for candidate in paragraphs[index + 1 :]:
        if candidate.class_name == "table-e":
            if not candidate.text:
                break
            return candidate.text
        if candidate.class_name in {"TOCid-e", "TOCheadCenter-e"}:
            break
    raise ElawsParseError(f"TOC title missing after {paragraphs[index].text}")


def _body_provisions(
    paragraphs: tuple[_Paragraph, ...],
    toc_entries: dict[str, tuple[str, str]],
    rules_url: str,
) -> tuple[OfficialProvision, ...]:
    provisions: list[OfficialProvision] = []
    for index, paragraph in enumerate(paragraphs):
        if paragraph.class_name == "headingx-e":
            match = _REVOKED_RULE_HEADING.match(paragraph.text)
            if match is not None:
                for number in re.findall(r"\d+(?:\.\d+)?", match.group(1)):
                    provisions.append(
                        OfficialProvision(
                            number=number,
                            title="Revoked",
                            order=len(provisions) + 1,
                            status=ProvisionStatus.REVOKED,
                            text=paragraph.text,
                            text_sha256=hashlib.sha256(
                                paragraph.text.encode()
                            ).hexdigest(),
                            official_locator=rules_url,
                        )
                    )
            continue
        if not _is_body_provision_start(paragraph):
            continue
        match = _SECTION_PREFIX.match(paragraph.text)
        if match is None:
            raise ElawsParseError(f"number missing from section: {paragraph.text[:80]}")
        numbers = tuple(re.findall(_NUMBER, match.group(1)))
        end = _next_body_boundary(paragraphs, index)
        body_content = list(paragraphs[index:end])
        while body_content and body_content[-1].class_name in _HEADING_CLASSES:
            body_content.pop()
        for number in numbers:
            toc = toc_entries.get(number)
            status = (
                ProvisionStatus.IN_FORCE if toc is not None else ProvisionStatus.REVOKED
            )
            title = toc[0] if toc is not None else "Revoked"
            opening_headings = (
                _secondary_opening_headings(paragraphs, index, title)
                if toc is not None
                else ()
            )
            content = (*opening_headings, *body_content)
            text = "\n".join(
                candidate.text for candidate in content if candidate.text
            )
            if status is ProvisionStatus.REVOKED and not re.search(
                r"\brevoked\b",
                text,
                re.I,
            ):
                raise ElawsParseError(
                    f"body-only provision {number} is not identified as revoked"
                )
            anchor = paragraph.anchors[0] if paragraph.anchors else None
            locator = f"{rules_url}#{anchor}" if anchor else rules_url
            structure = _parse_structure(content, number)
            provisions.append(
                OfficialProvision(
                    number=number,
                    title=title,
                    order=len(provisions) + 1,
                    status=status,
                    text=text,
                    text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                    official_locator=locator,
                    root_source_lines=structure.root_source_lines,
                    passages=structure.passages,
                )
            )
    return tuple(provisions)


def _secondary_opening_headings(
    paragraphs: tuple[_Paragraph, ...],
    index: int,
    title: str,
) -> tuple[_Paragraph, ...]:
    start = index
    while start > 0 and paragraphs[start - 1].class_name in _HEADING_CLASSES:
        start -= 1
    headings = paragraphs[start:index]
    if not headings or title not in {heading.text for heading in headings}:
        raise ElawsParseError(
            f"body heading before {paragraphs[index].text[:40]} does not match the TOC"
        )
    return tuple(heading for heading in headings if heading.text != title)


def _next_body_boundary(
    paragraphs: tuple[_Paragraph, ...],
    index: int,
) -> int:
    for position in range(index + 1, len(paragraphs)):
        if (
            paragraphs[position].class_name in _BOUNDARY_CLASSES
            or _is_misstyled_revoked_provision(paragraphs[position])
        ):
            return position
    return len(paragraphs)


def _is_body_provision_start(paragraph: _Paragraph) -> bool:
    return paragraph.class_name in {"section", "section-e"} or (
        _is_misstyled_revoked_provision(paragraph)
    )


def _is_misstyled_revoked_provision(paragraph: _Paragraph) -> bool:
    return (
        paragraph.class_name == "subsection-e"
        and _MISSTYLED_REVOKED_PROVISION.match(paragraph.text) is not None
    )


def _parse_structure(
    content: tuple[_Paragraph, ...],
    number: str,
) -> OfficialRuleStructure:
    try:
        return parse_rule_structure(content, number)
    except RuleStructureParseError as error:
        raise ElawsParseError(str(error)) from error


def _group_provisions(
    groups: tuple[OfficialRuleGroup, ...],
    provisions: tuple[OfficialProvision, ...],
) -> tuple[OfficialRuleGroup, ...]:
    members: dict[str, list[OfficialProvision]] = {group.number: [] for group in groups}
    numbers = tuple(members)
    for provision in provisions:
        candidates = tuple(
            number
            for number in numbers
            if provision.number == number or provision.number.startswith(f"{number}.")
        )
        if not candidates:
            raise ElawsParseError(f"provision {provision.number} has no Rule heading")
        owner = max(candidates, key=lambda item: (item.count("."), len(item)))
        members[owner].append(provision)
    return tuple(
        OfficialRuleGroup(
            number=group.number,
            title=group.title,
            order=group.order,
            status=group.status,
            official_locator=group.official_locator,
            provisions=tuple(members[group.number]),
        )
        for group in groups
    )


def _validate_catalog(
    catalog: OfficialRulesCatalog,
    toc_groups: tuple[OfficialRuleGroup, ...],
    toc_entries: dict[str, tuple[str, str]],
) -> None:
    provisions = tuple(
        provision for group in catalog.groups for provision in group.provisions
    )
    numbers = tuple(provision.number for provision in provisions)
    if len(set(numbers)) != len(numbers):
        raise ElawsParseError("the body contains duplicate provision numbers")
    orders = tuple(provision.order for provision in provisions)
    if orders != tuple(range(1, len(provisions) + 1)):
        raise ElawsParseError("provision order is not contiguous")
    if any(not group.provisions for group in catalog.groups):
        empty = ", ".join(
            group.number for group in catalog.groups if not group.provisions
        )
        raise ElawsParseError(f"Rule headings have no provisions: {empty}")
    current_groups = {
        group.number: (group.title, group.official_locator)
        for group in catalog.groups
        if group.status is ProvisionStatus.IN_FORCE
    }
    expected_groups = {
        group.number: (group.title, group.official_locator) for group in toc_groups
    }
    if current_groups != expected_groups:
        raise ElawsParseError("current Rule headings do not match the official TOC")
    in_force = {
        provision.number
        for provision in provisions
        if provision.status is ProvisionStatus.IN_FORCE
    }
    if in_force != set(toc_entries):
        missing = sorted(set(toc_entries) - in_force)
        extra = sorted(in_force - set(toc_entries))
        raise ElawsParseError(
            f"TOC/body mismatch; missing={missing!r}; extra={extra!r}"
        )
    if (
        catalog.consolidation_from is not None
        and catalog.consolidation_from > catalog.currency_date
    ):
        raise ElawsParseError("consolidation start is later than the currency date")
    if any(
        passage.kind == "amendment"
        and (
            passage.effective_on is None
            or passage.effective_on <= catalog.currency_date
        )
        for provision in provisions
        for passage in provision.passages
    ):
        raise ElawsParseError(
            "prospective amendment is not later than the currency date"
        )

"""Extract numbered procedural checklists from bounded table PDFs."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Protocol, cast

from ._official_html import GuidanceSection

_NUMBER = re.compile(r"(?P<number>\d+)\.")
_PHASE_AND_NUMBER = re.compile(r"(?P<phase>.+ phase)\s+(?P<number>\d+)\.", re.I)


@dataclass(frozen=True, slots=True)
class _Box:
    x: float
    bottom: float
    top: float
    text: str


@dataclass(slots=True)
class _Item:
    number: int
    phase: str
    page: int
    bottom: float
    top: float
    description: list[str] = field(default_factory=list)
    target: list[str] = field(default_factory=list)


class _TextContainer(Protocol):
    x0: float
    y0: float
    y1: float

    def get_text(self) -> str: ...


def parse_numbered_pdf_checklist(
    value: bytes,
    *,
    source_url: str,
    title: str,
    expected_page_count: int,
    expected_phases: tuple[str, ...],
    expected_items: tuple[int, ...],
    overview_text: str,
) -> tuple[GuidanceSection, ...]:
    """Extract page-located checklist rows without flattening the date column."""

    pages = _pdf_boxes(value)
    if len(pages) != expected_page_count:
        raise ValueError(f"official checklist PDF page count changed: {len(pages)}")
    first_page_text = " ".join(box.text for box in pages[0])
    if title not in first_page_text:
        raise ValueError("official checklist PDF title changed")
    overview = tuple(
        box for box in pages[0] if box.text == overview_text
    )
    if len(overview) != 1:
        raise ValueError("official checklist scheduling caveat changed")

    items: list[_Item] = []
    phase: str | None = None
    for page_number, boxes in enumerate(pages, start=1):
        headers = tuple(box for box in boxes if box.text == "Item no. Description")
        if len(headers) != 1:
            raise ValueError(
                f"official checklist page {page_number} has no unique table header"
            )
        header_bottom = headers[0].bottom
        body = tuple(box for box in boxes if box.top < header_bottom + 1)
        events: list[tuple[float, int, str, int | None, _Box]] = []
        for box in body:
            if box.x < 85 and box.text.casefold().endswith("phase"):
                events.append((box.top, 0, box.text, None, box))
                continue
            merged = _PHASE_AND_NUMBER.fullmatch(box.text)
            if box.x < 85 and merged is not None:
                events.append((box.top, 0, merged.group("phase"), None, box))
                number_box = _Box(
                    x=90,
                    bottom=box.bottom,
                    top=min(box.top, box.bottom + 11.5),
                    text=f"{merged.group('number')}.",
                )
                events.append(
                    (
                        number_box.top,
                        1,
                        "",
                        int(merged.group("number")),
                        number_box,
                    )
                )
                continue
            numbered = _NUMBER.fullmatch(box.text)
            if 85 <= box.x <= 115 and numbered is not None:
                events.append(
                    (box.top, 1, "", int(numbered.group("number")), box)
                )

        page_items: list[_Item] = []
        for _top, kind, phase_value, number, box in sorted(
            events,
            key=lambda item: (-item[0], item[1]),
        ):
            if kind == 0:
                phase = phase_value
                continue
            if phase is None or number is None:
                raise ValueError("official checklist item precedes its phase")
            item = _Item(
                number=number,
                phase=phase,
                page=page_number,
                bottom=box.bottom,
                top=box.top,
            )
            items.append(item)
            page_items.append(item)

        descriptions = tuple(
            box
            for box in body
            if 120 <= box.x < 385
            and box.text not in {"Description", "Date for completion/filing"}
        )
        for box in descriptions:
            matching = tuple(
                item
                for item in page_items
                if box.bottom - 1 <= item.top <= box.top + 1
            )
            if len(matching) == 1:
                matching[0].description.append(box.text)
                continue
            previous = items[: -len(page_items)] if page_items else items
            if (
                not matching
                and previous
                and (not page_items or box.top > page_items[0].top)
            ):
                previous[-1].description.append(box.text)
                continue
            raise ValueError(
                "official checklist description could not be assigned on page "
                f"{page_number}: {box.text!r}"
            )

        targets = tuple(
            box
            for box in body
            if 385 <= box.x < 550 and box.text != "Date for completion/filing"
        )
        for box in targets:
            matching = tuple(
                item
                for item in page_items
                if not (item.top < box.bottom - 1 or item.bottom > box.top + 1)
            )
            if not matching:
                raise ValueError(
                    f"official checklist target could not be assigned on page {page_number}"
                )
            for item in matching:
                item.target.append(box.text)

    if tuple(item.number for item in items) != expected_items:
        raise ValueError("official checklist item sequence changed")
    phases = tuple(dict.fromkeys(item.phase for item in items))
    if phases != expected_phases:
        raise ValueError("official checklist phases changed")
    if any(not item.description for item in items):
        raise ValueError("official checklist contains an item without a description")

    sections = [
        GuidanceSection(
            path=(title, "Scheduling caveat"),
            fragments=(overview_text,),
            url=f"{source_url}#page=1",
        )
    ]
    grouped: dict[tuple[str, int], list[str]] = {}
    for item in items:
        fragment = f"{item.number}. {' '.join(item.description)}"
        if item.target:
            fragment += f"\nTarget date: {' '.join(dict.fromkeys(item.target))}"
        grouped.setdefault((item.phase, item.page), []).append(fragment)
    sections.extend(
        GuidanceSection(
            path=(title, phase_name, f"page {page_number}"),
            fragments=tuple(fragments),
            url=f"{source_url}#page={page_number}",
        )
        for (phase_name, page_number), fragments in grouped.items()
    )
    return tuple(sections)


def _pdf_boxes(value: bytes) -> tuple[tuple[_Box, ...], ...]:
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LTTextContainer
    except ImportError as error:  # pragma: no cover - update environment guard
        raise RuntimeError(
            "numbered checklist extraction requires the pdfminer.six dev dependency"
        ) from error
    try:
        pages = []
        for layout in extract_pages(BytesIO(value)):
            boxes = tuple(
                _Box(
                    x=float(item.x0),
                    bottom=float(item.y0),
                    top=float(item.y1),
                    text=" ".join(item.get_text().split()),
                )
                for item in cast(Iterable[object], layout)
                if isinstance(item, LTTextContainer)
                and cast(_TextContainer, item).get_text().strip()
            )
            pages.append(boxes)
    except Exception as error:
        raise ValueError("official checklist PDF text extraction failed") from error
    return tuple(pages)

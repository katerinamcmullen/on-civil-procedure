"""Parse the paragraph stream shared by current e-Laws documents."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser


@dataclass(frozen=True, slots=True)
class ElawsParagraph:
    class_name: str
    text: str
    anchors: tuple[str, ...]


class _ParagraphParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[ElawsParagraph] = []
        self._class_name: str | None = None
        self._text: list[str] = []
        self._anchors: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        attributes = dict(attrs)
        if tag.casefold() == "p":
            self._finish_paragraph()
            self._class_name = attributes.get("class", "")
            return
        if self._class_name is None:
            return
        if tag.casefold() == "a":
            anchor = attributes.get("name")
            href = attributes.get("href") or ""
            if anchor:
                self._anchors.append(anchor)
            elif href.startswith("#"):
                self._anchors.append(href[1:])
        elif tag.casefold() == "br":
            self._text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "p":
            self._finish_paragraph()

    def handle_data(self, data: str) -> None:
        if self._class_name is not None:
            self._text.append(data)

    def close(self) -> None:
        super().close()
        self._finish_paragraph()

    def _finish_paragraph(self) -> None:
        if self._class_name is None:
            return
        self.paragraphs.append(
            ElawsParagraph(
                class_name=self._class_name,
                text=normalize_elaws_text("".join(self._text)),
                anchors=tuple(item for item in self._anchors if item),
            )
        )
        self._class_name = None
        self._text = []
        self._anchors = []


def parse_elaws_paragraphs(document: str) -> tuple[ElawsParagraph, ...]:
    parser = _ParagraphParser()
    parser.feed(document)
    parser.close()
    return tuple(parser.paragraphs)


def normalize_elaws_text(value: str) -> str:
    return " ".join(value.replace("\u00ad", "").split())

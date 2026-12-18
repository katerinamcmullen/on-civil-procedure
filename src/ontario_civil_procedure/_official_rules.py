"""Source-neutral reviewed Rule catalog values."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date

from ._elaws_rule_structure import OfficialPassage
from .model import ProvisionStatus


@dataclass(frozen=True, slots=True)
class OfficialProvision:
    number: str
    title: str
    order: int
    status: ProvisionStatus
    text: str
    text_sha256: str
    official_locator: str
    root_source_lines: tuple[int, ...] = ()
    passages: tuple[OfficialPassage, ...] = ()


@dataclass(frozen=True, slots=True)
class OfficialRuleGroup:
    number: str
    title: str
    order: int
    status: ProvisionStatus
    official_locator: str
    provisions: tuple[OfficialProvision, ...]


@dataclass(frozen=True, slots=True)
class OfficialRulesCatalog:
    consolidation_from: date | None
    last_amendment: str | None
    currency_date: date
    groups: tuple[OfficialRuleGroup, ...]

    @property
    def provision_count(self) -> int:
        return sum(len(group.provisions) for group in self.groups)

    @property
    def passage_count(self) -> int:
        return sum(
            len(provision.passages)
            for group in self.groups
            for provision in group.provisions
        )

    @property
    def content_digest(self) -> str:
        """Fingerprint the official legal text independently of currency date."""

        return _json_sha256(self._content_payload())

    @property
    def digest(self) -> str:
        return _json_sha256(
            {
                **self._content_payload(),
                "currency_date": self.currency_date.isoformat(),
            }
        )

    def _content_payload(self) -> dict[str, object]:
        return {
            "consolidation_from": (
                self.consolidation_from.isoformat()
                if self.consolidation_from is not None
                else None
            ),
            "last_amendment": self.last_amendment,
            "groups": [
                {
                    "number": group.number,
                    "title": group.title,
                    "order": group.order,
                    "status": group.status.value,
                    "official_locator": group.official_locator,
                    "provisions": [
                        {
                            "number": provision.number,
                            "title": provision.title,
                            "order": provision.order,
                            "status": provision.status.value,
                            "text": provision.text,
                            "text_sha256": provision.text_sha256,
                            "official_locator": provision.official_locator,
                            "root_source_lines": provision.root_source_lines,
                            "passages": [
                                {
                                    "key": passage.key,
                                    "kind": passage.kind,
                                    "label": passage.label,
                                    "parent_key": passage.parent_key,
                                    "pinpoint": passage.pinpoint,
                                    "heading": passage.heading,
                                    "heading_source_line": (
                                        passage.heading_source_line
                                    ),
                                    "text": passage.text,
                                    "text_sha256": passage.text_sha256,
                                    "source_lines": passage.source_lines,
                                    "effective_on": (
                                        passage.effective_on.isoformat()
                                        if passage.effective_on is not None
                                        else None
                                    ),
                                }
                                for passage in provision.passages
                            ],
                        }
                        for provision in group.provisions
                    ],
                }
                for group in self.groups
            ],
        }


def _json_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()

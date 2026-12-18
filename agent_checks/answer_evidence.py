"""Resolve answer citations to reviewed text for source-bound grading."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from ontario_civil_procedure.model import CompiledRelease, Provision

from .benchmark_scoring import (
    _form_identifiers,
    _is_rules_source,
    _normalized_pinpoint,
    _normalized_source,
    _pinpoint_matches,
    _rule_group_members,
    _top_level_rule_number,
)
from .source_evaluation import has_source_url, normalized_text

# A broad citation can supply a short guide, but never an entire rules corpus.
SHORT_AUTHORITY_CHARACTERS = 24_000
_RULE_REFERENCES = re.compile(
    r"\b(?:sub)?rules?\s+(\d+(?:\.\d+)*"
    r"(?:\s+|[,;–-]|\b(?:and|or|to)\b|\([^()\n]*\)|\d+(?:\.\d+)*)*)",
    re.IGNORECASE,
)
_INLINE_CITATION = re.compile(r"\[([^\]\n]*)\]\(\s*<?(https?://[^\s<>]+?)>?\s*\)")


class AnswerEvidenceIndex:
    def __init__(self, release: CompiledRelease) -> None:
        self.authorities = release.authorities
        self.provisions = {
            str(p.provision_id): p for a in release.authorities for p in a.provisions
        }
        self.children: dict[str, list[str]] = defaultdict(list)
        self.roots: dict[str, list[Provision]] = defaultdict(list)
        for provision in self.provisions.values():
            if provision.parent_provision_id is None:
                self.roots[str(provision.authority_id)].append(provision)
            else:
                self.children[str(provision.parent_provision_id)].append(
                    str(provision.provision_id)
                )
        self.rule_roots = {
            (authority_id, number): str(p.provision_id)
            for authority_id, roots in self.roots.items()
            for p in roots
            if (number := _top_level_rule_number(p.pinpoint)) is not None
        }

    def resolve(
        self,
        required_provision_ids: Iterable[str],
        responses: Iterable[dict[str, Any]],
    ) -> dict[str, Any]:
        """Use the union of a pair's citations; selection is not validation.

        URLs select the authority, never an answer's claimed title. Enclosing
        provisions retain exceptions and allow the judge to detect wrong
        subrule pinpoints. Unknown sources and incomplete rule groups are
        listed for review; resolved context does not certify a citation.
        """
        selected = {self._root(value) for value in required_provision_ids}
        citations: set[tuple[str, str, str]] = set()
        for response in responses:
            citations.update(
                (
                    str(source.get("title", "")),
                    str(source.get("url", "")),
                    str(source.get("pinpoint", "")),
                )
                for source in response.get("sources", [])
                if isinstance(source, dict)
            )
            citations.update(
                ("", url, label)
                for label, url in _INLINE_CITATION.findall(
                    str(response.get("answer", ""))
                )
            )
        resolutions = []
        for title, url, pinpoint in sorted(citations):
            matched: set[str] = set()
            missing_rules: set[str] = set()
            review_reasons: set[str] = set()
            authority_found = False
            for authority in self.authorities:
                roots = self.roots[str(authority.authority_id)]
                if has_source_url([url], str(authority.official_url)):
                    authority_found = True
                    source = _normalized_source(authority.title)
                    actual = _normalized_pinpoint(pinpoint)
                    if _is_rules_source(source):
                        members = _rule_group_members(actual)
                        if members:
                            missing_rules.update(
                                number
                                for number in members
                                if (str(authority.authority_id), number)
                                not in self.rule_roots
                            )
                        elif re.search(r"\d", actual):
                            review_reasons.add("rule_group_not_parsed")
                    found = {
                        str(p.provision_id)
                        for p in roots
                        if _pinpoint_matches(
                            source, actual, _normalized_pinpoint(p.pinpoint)
                        )
                    }
                    if "form" in source:
                        forms = _form_identifiers(
                            re.sub(r"\bfw-a-(\d+)\b", r"form \1", actual)
                        )
                        found.update(
                            str(p.provision_id)
                            for p in roots
                            if forms
                            & _form_identifiers(_normalized_pinpoint(p.pinpoint))
                        )
                    # Guides and small instruments often have descriptive
                    # citations rather than numeric pinpoints.
                    if not found:
                        full = self._text_ids(str(p.provision_id) for p in roots)
                        if (
                            sum(
                                len(self.provisions[value].text or "") for value in full
                            )
                            <= SHORT_AUTHORITY_CHARACTERS
                        ):
                            found.update(str(p.provision_id) for p in roots)
                    matched.update(found)
                # Specific form downloads and section anchors can identify a
                # record even when its catalogue has another URL.
                for provision in authority.provisions:
                    if (
                        provision.official_locator is not None
                        and url != str(authority.official_url)
                        and url == str(provision.official_locator)
                    ):
                        authority_found = True
                        matched.add(self._root(str(provision.provision_id)))
            matched = {value for value in matched if self._text_ids([value])}
            selected.update(matched)
            if not authority_found:
                review_reasons.add("authority_not_found")
            elif not matched:
                review_reasons.add("pinpoint_not_resolved")
            if missing_rules:
                review_reasons.add("rule_members_not_found")
            resolutions.append(
                {
                    "title": title,
                    "url": url,
                    "pinpoint": pinpoint,
                    "context_root_ids": sorted(matched),
                    "unresolved_rule_members": sorted(missing_rules),
                    "review_reasons": sorted(review_reasons),
                }
            )
        # Follow one step of explicit references within the same authority.
        # These often define applicability; stop here rather than recursively
        # expanding the rules corpus.
        referenced = {
            target
            for provision_id in self._text_ids(selected)
            for provision in (self.provisions[provision_id],)
            for match in _RULE_REFERENCES.finditer(provision.text or "")
            for number in _rule_group_members(match.group(1))
            if (target := self.rule_roots.get((str(provision.authority_id), number)))
            is not None
        } - selected
        selected.update(referenced)
        return {
            "provision_ids": self._text_ids(selected),
            "citation_resolution": resolutions,
            "citations_needing_review": [
                citation for citation in resolutions if citation["review_reasons"]
            ],
            "cross_referenced_rule_ids": sorted(referenced),
        }

    def _root(self, provision_id: str) -> str:
        provision = self.provisions[provision_id]
        while provision.parent_provision_id is not None:
            provision = self.provisions[str(provision.parent_provision_id)]
        return str(provision.provision_id)

    def _text_ids(self, roots: Iterable[str]) -> list[str]:
        selected: set[str] = set()

        def visit(provision_id: str, ancestor_texts: tuple[str, ...]) -> None:
            provision = self.provisions[provision_id]
            text = normalized_text(provision.text)
            if text and not any(text in ancestor for ancestor in ancestor_texts):
                selected.add(provision_id)
                ancestor_texts = (*ancestor_texts, text)
            for child in self.children[provision_id]:
                visit(child, ancestor_texts)

        for root in roots:
            visit(root, ())
        return sorted(selected)

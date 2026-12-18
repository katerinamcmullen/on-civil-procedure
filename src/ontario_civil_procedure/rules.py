"""Confirm one exact Rules catalog record without deciding its application."""

from __future__ import annotations

import re

from ._packet_grounding import group_propositions, propositions_for_provisions
from ._rule_structure import (
    RULE_NUMBER_PATTERN,
    NamedRuleReference,
    address_covers,
    canonical_rule_number,
    is_rule_passage_id,
    named_reference_matches,
    named_rule_reference,
    rule_pinpoint_parts,
    rule_reference_parts,
)
from .model import AuthorityKind, CatalogRuleGroup, Provision
from .packets import (
    NearbyRuleHeading,
    RuleConfirmationResult,
    RuleNavigation,
    RuleNavigationChoice,
)
from .registry import (
    RecordNotFound,
    Registry,
    RegistryQueryError,
    RegistryQueryFailure,
)

_EXACT_RULE = re.compile(
    rf"^(?:(?:rule|r\.)\s*)?(?P<number>{RULE_NUMBER_PATTERN})$",
    re.I,
)
_QUALIFIED_RULE = re.compile(
    r"^(?P<prefix>.+?)\s+(?P<query>(?:rule\b|r\.)\s*.+)$",
    re.I,
)
_QUERY_RULE_NUMBER = re.compile(
    rf"\b(?:rule|r\.)\s*(?P<number>{RULE_NUMBER_PATTERN})\b",
    re.I,
)
_NON_RULE_SECTION = re.compile(r"\b(?:sections?|subsections?|ss?\.)\s*\d", re.I)
_SUBDIVISION_LIMIT = 20
_NEARBY_RULE_LIMIT = 6
_RULE_NAVIGATION_LIMIT = 20


def confirm_rule(
    registry: Registry,
    rule_ref_or_query: str,
) -> RuleConfirmationResult:
    """Resolve one exact Rule group or provision without deciding application."""

    stripped, authority_id = _qualified_query(registry, rule_ref_or_query)
    reference = rule_reference_parts(stripped)
    if reference is not None:
        return _confirmation(
            registry,
            provision=_exact_subdivision(
                registry,
                *reference,
                authority_id=authority_id,
            ),
        )
    named_reference = named_rule_reference(stripped)
    if named_reference is not None:
        return _confirmation(
            registry,
            provision=_exact_named_subdivision(
                registry,
                named_reference,
                authority_id=authority_id,
            ),
        )
    exact = _EXACT_RULE.fullmatch(stripped)
    if exact is not None:
        number = canonical_rule_number(exact.group("number"))
        try:
            group = registry.rule_group(number, authority_id=authority_id)
        except RecordNotFound:
            pass
        else:
            return _confirmation(registry, rule_group=group)
    try:
        provision = _resolve_provision(
            registry,
            stripped,
            authority_id=authority_id,
        )
    except RecordNotFound:
        if exact is None:
            raise
        provisions, truncated = (
            registry._rule_prefix_provisions(
                authority_id, number, limit=_RULE_NAVIGATION_LIMIT,
            ) if authority_id is not None else ((), False)
        )
        unresolved_reference = None
        if not provisions and "." in number:
            prefix = number.rsplit(".", 1)[0]
            if authority_id is None:
                try:
                    group = registry.rule_group(prefix)
                except RecordNotFound:
                    raise RecordNotFound("provision", stripped) from None
                authority_id = group.provisions[0].authority_id
            provisions, truncated = registry._rule_prefix_provisions(
                authority_id, prefix, limit=_RULE_NAVIGATION_LIMIT,
            )
            number = prefix
            unresolved_reference = rule_ref_or_query
        if not provisions:
            raise
        assert authority_id is not None
        return RuleConfirmationResult(
            authority=registry.authority(authority_id),
            unresolved_reference=unresolved_reference,
            rule_navigation=RuleNavigation(
                prefix=number,
                choices=tuple(_navigation_choice(item) for item in provisions),
                truncated=truncated,
            ),
        )
    return _confirmation(registry, provision=provision)


def _confirmation(
    registry: Registry,
    *,
    provision: Provision | None = None,
    rule_group: CatalogRuleGroup | None = None,
) -> RuleConfirmationResult:
    if provision is not None:
        provisions: tuple[Provision, ...] = (provision,)
        subdivisions, subdivisions_truncated = registry._provision_children(
            provision.provision_id,
            limit=_SUBDIVISION_LIMIT,
        )
    else:
        assert rule_group is not None
        provisions = rule_group.provisions
        subdivisions = ()
        subdivisions_truncated = False
    grounding_provisions = list(provisions)
    if (
        provision is not None
        and is_rule_passage_id(
            provision.provision_id,
            provision.parent_provision_id,
        )
        and provision.parent_provision_id is not None
    ):
        ancestor = provision
        while ancestor.parent_provision_id is not None:
            ancestor = registry.provision(ancestor.parent_provision_id)
            grounding_provisions.append(ancestor)
    propositions = propositions_for_provisions(
        registry,
        tuple(grounding_provisions),
    )
    nearby_rules, nearby_rules_truncated = (
        _nearby_rule_headings(registry, grounding_provisions[-1])
        if provision is not None
        else ((), False)
    )
    return RuleConfirmationResult(
        provision=provision,
        rule_group=rule_group,
        subdivisions=subdivisions,
        subdivisions_truncated=subdivisions_truncated,
        nearby_rules=nearby_rules,
        nearby_rules_truncated=nearby_rules_truncated,
        authority=registry.authority(provisions[0].authority_id),
        propositions=group_propositions(propositions),
        issue_ids=tuple(
            sorted(
                {
                    issue_id
                    for proposition in propositions
                    for issue_id in proposition.issue_ids
                }
            )
        ),
    )


def _navigation_choice(provision: Provision) -> RuleNavigationChoice:
    catalog = provision.catalog
    return RuleNavigationChoice(
        provision_id=provision.provision_id,
        pinpoint=provision.pinpoint,
        heading=provision.heading or (catalog.title if catalog is not None else None),
        status=catalog.status if catalog is not None else None,
        official_locator=(
            provision.official_locator
            or (catalog.rule_official_locator if catalog is not None else None)
        ),
    )


def _nearby_rule_headings(
    registry: Registry,
    provision: Provision,
) -> tuple[tuple[NearbyRuleHeading, ...], bool]:
    if provision.catalog is None:
        return (), False
    group = registry.rule_group(
        provision.catalog.rule_number,
        authority_id=provision.authority_id,
    )
    selected_index = next(
        index
        for index, item in enumerate(group.provisions)
        if item.provision_id == provision.provision_id
    )
    nearest = sorted(
        (index for index in range(len(group.provisions)) if index != selected_index),
        key=lambda index: (abs(index - selected_index), index),
    )
    headings = []
    for index in sorted(nearest[:_NEARBY_RULE_LIMIT]):
        item = group.provisions[index]
        assert item.catalog is not None
        headings.append(
            NearbyRuleHeading(
                provision_id=item.provision_id,
                pinpoint=item.pinpoint,
                title=item.catalog.title,
                status=item.catalog.status,
                official_locator=item.official_locator
                or item.catalog.rule_official_locator,
            )
        )
    return tuple(headings), len(nearest) > _NEARBY_RULE_LIMIT


def _resolve_provision(
    registry: Registry,
    query: str,
    *,
    authority_id: str | None,
) -> Provision:
    stripped = query.strip()
    reference = rule_reference_parts(stripped)
    if reference is not None:
        return _exact_subdivision(
            registry,
            *reference,
            authority_id=authority_id,
        )
    named_reference = named_rule_reference(stripped)
    if named_reference is not None:
        return _exact_named_subdivision(
            registry,
            named_reference,
            authority_id=authority_id,
        )
    exact = _EXACT_RULE.fullmatch(stripped)
    if exact is not None:
        return _rule_provision_for_number(
            registry,
            canonical_rule_number(exact.group("number")),
            authority_id=authority_id,
        )
    if _NON_RULE_SECTION.search(stripped) is not None:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "confirm_rule accepts Rules references, not statutory sections; "
            "use search_palace and get_authority",
        )
    reference_number = _query_rule_number(stripped)
    if authority_id is None:
        result = registry.search(stripped, record_kinds={"provision"}, limit=20)
        provisions = tuple(registry.provision(hit.record_id) for hit in result.hits)
    else:
        selection = registry._search_authority_provisions(
            authority_id,
            stripped,
            limit=20,
        )
        provisions = tuple(
            registry.provision(provision_id)
            for provision_id in selection.matched_provision_ids
        )
    for provision in provisions:
        if registry.authority(provision.authority_id).authority_kind is not (
            AuthorityKind.RULES
        ):
            continue
        pinpoint_number = _query_rule_number(provision.pinpoint)
        if (
            reference_number is not None
            and pinpoint_number != reference_number
        ):
            continue
        if provision.catalog is not None or is_rule_passage_id(
            provision.provision_id,
            provision.parent_provision_id,
        ):
            return provision
    raise RecordNotFound("provision", stripped)


def _catalog_provision(registry: Registry, provision_id: str) -> Provision:
    provision = registry.provision(provision_id)
    if provision.catalog is None:
        raise RecordNotFound("provision", provision_id)
    return provision


def _exact_subdivision(
    registry: Registry,
    number: str,
    labels: tuple[str, ...],
    *,
    authority_id: str | None,
) -> Provision:
    parent = _rule_provision_for_number(
        registry,
        number,
        authority_id=authority_id,
    )
    matches = tuple(
        provision_id
        for provision_id, passage_pinpoint in registry._rule_passage_pinpoints(
            parent.authority_id
        )
        if (pinpoint := rule_pinpoint_parts(passage_pinpoint)) is not None
        and pinpoint[0] == number
        and address_covers(
            pinpoint[1],
            labels,
        )
    )
    if len(matches) == 1:
        return registry.provision(matches[0])
    raise RecordNotFound(
        "provision",
        f"{parent.provision_id} {' '.join(labels)}",
    )


def _exact_named_subdivision(
    registry: Registry,
    reference: NamedRuleReference,
    *,
    authority_id: str | None,
) -> Provision:
    number = reference.number
    parent = _rule_provision_for_number(
        registry,
        number,
        authority_id=authority_id,
    )
    matches = tuple(
        provision_id
        for provision_id, pinpoint in registry._rule_passage_pinpoints(
            parent.authority_id
        )
        if named_reference_matches(reference, pinpoint)
    )
    if len(matches) == 1:
        return registry.provision(matches[0])
    raise RecordNotFound(
        "provision",
        f"rule {number} {reference.kind} {reference.label}",
    )


def _rule_provision_for_number(
    registry: Registry,
    number: str,
    *,
    authority_id: str | None,
) -> Provision:
    parts = number.split(".")
    for length in range(len(parts), 0, -1):
        try:
            group = registry.rule_group(
                ".".join(parts[:length]),
                authority_id=authority_id,
            )
        except RecordNotFound:
            continue
        matches = tuple(
            provision
            for provision in group.provisions
            if provision.pinpoint.casefold() == f"rule {number}".casefold()
        )
        if len(matches) == 1:
            return matches[0]
    return registry._rule_provision(number, authority_id=authority_id)


def _qualified_query(registry: Registry, query: str) -> tuple[str, str | None]:
    stripped = query.strip()
    if (
        _EXACT_RULE.fullmatch(stripped) is not None
        or rule_reference_parts(stripped) is not None
        or named_rule_reference(stripped) is not None
    ):
        return stripped, None
    qualified = _QUALIFIED_RULE.fullmatch(stripped)
    if qualified is not None:
        authority_id = registry._rule_authority_id(qualified.group("prefix"))
        if authority_id is not None:
            return qualified.group("query"), authority_id
    for boundary in re.finditer(r"\s+(?=\d)", stripped):
        reference = stripped[boundary.end():]
        if (
            _EXACT_RULE.fullmatch(reference) is None
            and rule_reference_parts(reference) is None
            and named_rule_reference(reference) is None
        ):
            continue
        authority_id = registry._rule_authority_id(stripped[:boundary.start()])
        if authority_id is not None:
            return reference, authority_id
    return stripped, None


def _query_rule_number(query: str) -> str | None:
    matched = _QUERY_RULE_NUMBER.search(query)
    if matched is None:
        return None
    return canonical_rule_number(matched.group("number"))

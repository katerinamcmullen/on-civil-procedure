"""Retrieve one exact authority and its reviewed propositions."""

from __future__ import annotations

from collections.abc import Collection

from ._packet_grounding import group_propositions, propositions_for_provisions
from .packets import AuthorityResult
from .registry import RecordNotFound, Registry, RegistryQueryError, RegistryQueryFailure


def get_authority(
    registry: Registry,
    authority_id: str,
    *,
    query: str | None = None,
    provision_ids: Collection[str] = (),
    limit: int = 20,
) -> AuthorityResult:
    """Retrieve provisions by authority ID or unambiguous title/citation."""

    if not 1 <= limit <= 20:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_BOUNDS,
            "authority provision limit must be between 1 and 20",
        )
    selected_ids = tuple(dict.fromkeys(provision_ids))
    if len(selected_ids) > 20:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_BOUNDS,
            "authority provision selection cannot exceed 20 ids",
        )
    if query is not None and selected_ids:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "authority query and exact provision ids cannot be combined",
        )
    try:
        authority = registry.authority(authority_id)
    except RecordNotFound:
        reference_ids = registry._authority_reference_ids(authority_id)
        truncated = False
        if not reference_ids:
            matches = registry.search(
                authority_id, record_kinds={"authority"}, limit=5,
            )
            reference_ids = tuple(hit.record_id for hit in matches.hits)
            truncated = matches.truncated
        choices = tuple(registry.authority(item) for item in reference_ids)
        if len(choices) == 1 and not truncated:
            authority = choices[0]
        elif choices:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_QUERY,
                "Ambiguous authority; choose an authority_id: "
                + "; ".join(
                    f"{item.authority_id}: {item.title}" for item in choices[:5]
                ),
            ) from None
        else:
            raise
    authority_id = authority.authority_id
    missing_ids = []
    if selected_ids:
        for provision_id in selected_ids:
            try:
                provision = registry.provision(provision_id)
            except RecordNotFound:
                missing_ids.append(provision_id)
            else:
                if provision.authority_id != authority_id:
                    missing_ids.append(provision_id)
        selected_ids = tuple(item for item in selected_ids if item not in missing_ids)
        if not selected_ids:
            return AuthorityResult(
                authority=authority,
                missing_provision_ids=tuple(missing_ids),
                total_provisions=registry.authority_excerpt(
                    authority_id, limit=1,
                ).total_provisions,
                truncated=False,
            )
    search = (
        registry._search_authority_provisions(authority_id, query, limit=limit)
        if query is not None
        else None
    )
    if search is not None and not search.provision_ids:
        total = registry.authority_excerpt(authority_id, limit=1).total_provisions
        return AuthorityResult(
            authority=authority,
            total_provisions=total,
            truncated=False,
        )

    excerpt = registry.authority_excerpt(
        authority_id,
        provision_ids=(
            search.provision_ids
            if search is not None
            else selected_ids
        ),
        limit=limit,
    )
    provisions = excerpt.provisions
    if search is not None:
        provisions_by_id = {
            provision.provision_id: provision for provision in excerpt.provisions
        }
        provisions = tuple(
            provisions_by_id[provision_id]
            for provision_id in search.provision_ids
        )
    propositions = propositions_for_provisions(registry, provisions)
    return AuthorityResult(
        authority=excerpt.authority,
        missing_provision_ids=tuple(missing_ids),
        provisions=provisions,
        matched_provision_ids=(
            search.matched_provision_ids if search is not None else ()
        ),
        propositions=group_propositions(propositions),
        total_provisions=excerpt.total_provisions,
        truncated=(
            search.truncated
            if search is not None
            else len(excerpt.provisions) < excerpt.total_provisions
        ),
    )

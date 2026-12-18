"""Retrieve exact calculation metadata; never evaluate caller facts."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import HttpUrl

from .model import (
    AuthorityMetadata,
    CalculationCalendar,
    ContractModel,
    DeadlineFormula,
    ProvisionStatus,
    VerifiedRecord,
)
from .registry import Registry, RegistryQueryError, RegistryQueryFailure


class _CalculationProvision(VerifiedRecord):
    provision_id: str
    authority_id: str
    pinpoint: str
    official_locator: HttpUrl | None
    text_sha256: str | None
    provision_status: ProvisionStatus | None


class CalculationBasis(ContractModel):
    schema_version: Literal["calculation-basis/1"] = "calculation-basis/1"
    release_ref: str
    release_digest: str
    basis_digest: str
    formula: DeadlineFormula
    calendar: CalculationCalendar
    authorities: tuple[AuthorityMetadata, ...]
    provisions: tuple[_CalculationProvision, ...]


def get_calculation_basis(
    registry: Registry,
    formula_ref: str,
    release_ref: str,
) -> CalculationBasis:
    """Return an immutable profile pinned to an exact release id and digest.

    ``release_ref`` is ``<release_id>@<release_digest>``. Review and effective
    dates are returned as authored, including missing dates and needs-review
    statuses. Retrieval does not approve application or current-source fitness.
    """

    expected = f"{registry.release_id}@{registry.release_digest}"
    if release_ref != expected:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "calculation basis requires this registry's exact release reference",
        )
    formula = registry.deadline(formula_ref)
    calendar = registry.calendar(formula.calendar_id)
    refs = (*formula.governing_refs, *calendar.governing_refs)
    authorities = tuple(
        registry.authority(ref)
        for ref in sorted({item.authority_id for item in refs})
    )
    provisions = tuple(
        registry.provision(ref)
        for ref in sorted({item.provision_id for item in refs if item.provision_id is not None})
    )
    provision_metadata = tuple(
        _CalculationProvision(
            provision_id=item.provision_id,
            authority_id=item.authority_id,
            pinpoint=item.pinpoint,
            official_locator=item.official_locator,
            text_sha256=item.text_sha256,
            provision_status=item.catalog.status if item.catalog else None,
            as_of_date=item.as_of_date,
            verified_on=item.verified_on,
            verification_status=item.verification_status,
            official_source=item.official_source,
            effective_on=item.effective_on,
            effective_until=item.effective_until,
        )
        for item in provisions
    )
    payload = {
        "schema_version": "calculation-basis/1",
        "release_ref": expected,
        "release_digest": registry.release_digest,
        "formula": formula.model_dump(mode="json"),
        "calendar": calendar.model_dump(mode="json"),
        "authorities": [item.model_dump(mode="json") for item in authorities],
        "provisions": [item.model_dump(mode="json") for item in provision_metadata],
    }
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return CalculationBasis.model_validate({
        **payload,
        "basis_digest": "sha256:" + hashlib.sha256(canonical).hexdigest(),
    })

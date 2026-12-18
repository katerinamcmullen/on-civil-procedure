from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from ontario_civil_procedure import Registry, get_authority
from ontario_civil_procedure._elaws import (
    ELAWS_CURRENCY_URL,
    ElawsDocument,
    ElawsDocumentIdentity,
    ElawsSourceError,
    read_elaws_document,
)
from ontario_civil_procedure._elaws_legislation import (
    ElawsAuthoritySpec,
    build_elaws_authority,
)
from ontario_civil_procedure._source_fetch import SourceSnapshot
from ontario_civil_procedure.model import Authority, AuthorityKind, VerificationStatus


@pytest.mark.parametrize(
    "amendment",
    ("2006, c. 19, Sched. C, s. 1 (1)", "2006, c.19, Sched.C, s.1 (1)"),
)
def test_official_amendment_spacing_preserves_citation(amendment: str) -> None:
    identity = ElawsDocumentIdentity(
        "statute/90a03",
        "Absentees Act, R.S.O. 1990, c. A.3",
        "R.S.O. 1990, c. A.3",
        "elaws/90a03_e.html",
        0,
    )
    comments = {
        "consolidationPeriod": "June 22, 2006",
        "comment": f"Last amendment: {amendment}.",
    }
    envelope = {
        "alias": identity.alias,
        "state": "current",
        "title": identity.title,
        "volume": 0,
        "docSource": identity.document_source,
        "dateFrom": "2006-06-22T04:00:00.000Z",
        "comments": comments,
        "content": '<p class="section">1 Fixture section.</p>',
    }

    def snapshot(url: str, text: str) -> SourceSnapshot:
        digest = hashlib.sha256(text.encode()).hexdigest()
        return SourceSnapshot(
            url, (), url, digest, len(text.encode()), "application/json", digest, text
        )

    currency = snapshot(ELAWS_CURRENCY_URL, "September 3, 2026\n")
    document = read_elaws_document(
        snapshot(identity.source_url, json.dumps(envelope)),
        currency,
        expected=identity,
    )
    assert document.last_amendment == amendment
    comments["comment"] = "Last amendment: 2006, c.unknown."
    with pytest.raises(ElawsSourceError, match="last amendment"):
        read_elaws_document(
            snapshot(identity.source_url, json.dumps(envelope)),
            currency,
            expected=identity,
        )


def test_recursive_legislation_is_publicly_navigable(
    ontario_registry: Path,
) -> None:
    definition_id = "provision.oreg-258-98-1.02.subrule-1.definition-holiday"
    first_clause_id = f"{definition_id}.clause-a"

    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            "authority.oreg-258-98-small-claims-court-rules",
            provision_ids=(definition_id, first_clause_id),
        )

    provisions = {item.provision_id: item for item in result.provisions}
    definition = provisions[definition_id]
    first_clause = provisions[first_clause_id]
    assert first_clause.parent_provision_id == definition_id
    assert first_clause.text == "(a) any Saturday or Sunday,"
    assert definition.text is not None
    assert first_clause.text in definition.text
    assert "(b) New Year’s Day," in definition.text


def test_statute_definitions_keep_their_recursive_identity(
    ontario_registry: Path,
) -> None:
    section_id = "provision.evidence-act-34.1"
    subsection_id = f"{section_id}.subsection-1"
    definition_id = f"{subsection_id}.definition-electronic-record"

    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            "authority.evidence-act",
            provision_ids=(section_id, subsection_id, definition_id),
        )

    provisions = {item.provision_id: item for item in result.provisions}
    assert provisions[subsection_id].parent_provision_id == section_id
    definition = provisions[definition_id]
    assert definition.parent_provision_id == subsection_id
    assert definition.pinpoint == (
        "section 34.1 (1), definition of “electronic record”"
    )
    assert definition.text is not None
    assert definition.text.startswith("“electronic record” means data")


def test_current_toc_bounds_attached_schedule_without_losing_its_text() -> None:
    authority = _fixture_authority(
        """
        <p class="tocid"><a name="BK1">1.</a></p>
        <p class="table">First provision</p>
        <p class="tocid"><a name="BK2">2.</a></p>
        <p class="table">Provision with schedule</p>
        <p class="section">1 (1) Repealed: fixture amendment.</p>
        <p class="headnote">Primary heading</p>
        <p class="headnote">Exception</p>
        <p class="subsection">(2) Limited case.</p>
        <p class="section">1.5</p>
        <p class="section">2 Main text.</p>
        <p class="schedule">SCHEDULE</p>
        <p class="paranoindt">1. Attached schedule paragraph.</p>
        <p class="section">99 Omitted commencement provision.</p>
        """
    )

    provisions = {item.provision_id: item for item in authority.provisions}
    subsection = provisions["provision.fixture-1.subsection-2"]
    assert subsection.heading == "Primary heading\nException"
    assert subsection.text == "(2) Limited case."
    scheduled = provisions["provision.fixture-2"]
    assert scheduled.text == (
        "2 Main text.\nSCHEDULE\n1. Attached schedule paragraph."
    )
    assert "provision.fixture-2.paragraph-1" not in provisions
    assert "provision.fixture-99" not in provisions


def test_legacy_body_uses_unique_section_anchor_among_layout_anchors() -> None:
    authority = _fixture_authority(
        """
        <p class="section"><a name="P1_10"></a><a name="s1"></a>1. First.</p>
        <p class="section"><a name="P2_20"></a><a name="s2"></a>2. Second.</p>
        """
    )

    provisions = {item.provision_id: item for item in authority.provisions}
    assert str(provisions["provision.fixture-1"].official_locator).endswith("#s1")
    assert str(provisions["provision.fixture-2"].official_locator).endswith("#s2")


def _fixture_authority(content: str) -> Authority:
    identity = ElawsDocumentIdentity(
        alias="statute/90f01",
        title="Fixture Act, R.S.O. 1990, c. F.1",
        citation="R.S.O. 1990, c. F.1",
        document_source="elaws/90f01_e.html",
        wire_volume=0,
    )
    document = ElawsDocument(
        alias=identity.alias,
        title=identity.title,
        citation=identity.citation,
        document_source=identity.document_source,
        consolidation_from=date(2026, 8, 31),
        currency_date=date(2026, 8, 31),
        last_amendment="No amendments",
        content=content,
    )
    return build_elaws_authority(
        document,
        ElawsAuthoritySpec(
            identity=identity,
            authority_id="authority.fixture",
            provision_id_prefix="provision.fixture",
            authority_kind=AuthorityKind.STATUTE,
            title="Fixture Act",
            root_kind="section",
        ),
        verified_on=date(2026, 8, 31),
        verification_status=VerificationStatus.VERIFIED,
    )

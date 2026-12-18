from __future__ import annotations

from types import SimpleNamespace

import pytest

import agent_checks.preliminary_source_preflight as preflight
from ontario_civil_procedure._elaws import ELAWS_RULES_IDENTITY


def _bind_one_rules_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        preflight,
        "_required_authorities",
        lambda *_args: {"ontario_civil": {"authority.rules-of-civil-procedure"}},
    )
    monkeypatch.setattr(
        preflight,
        "_accepted_snapshots",
        lambda *_args: (
            (),
            (),
            ((ELAWS_RULES_IDENTITY, "accepted-catalog", "accepted-content"),),
            {("ontario_civil", "authority.rules-of-civil-procedure")},
        ),
    )


def test_source_preflight_accepts_metadata_drift_when_rules_text_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_one_rules_source(monkeypatch)
    monkeypatch.setattr(
        preflight,
        "_read_live_rules_catalog",
        lambda *_args: SimpleNamespace(
            digest="new-catalog",
            content_digest="accepted-content",
        ),
    )

    receipt = preflight.verify_live_holdout_sources(  # type: ignore[arg-type]
        SimpleNamespace(cases=()),
        {},
    )

    assert receipt["verified_against_live_official_sources"] is True


def test_source_preflight_refuses_changed_rules_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_one_rules_source(monkeypatch)
    monkeypatch.setattr(
        preflight,
        "_read_live_rules_catalog",
        lambda *_args: SimpleNamespace(
            digest="new-catalog",
            content_digest="new-content",
        ),
    )

    with pytest.raises(ValueError, match="official Rules source drifted"):
        preflight.verify_live_holdout_sources(  # type: ignore[arg-type]
            SimpleNamespace(cases=()),
            {},
        )

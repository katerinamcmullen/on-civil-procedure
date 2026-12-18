from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from ontario_civil_procedure import ReleaseCompilationError, compile_release

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def _copy_fixture(tmp_path: Path) -> Path:
    target = tmp_path / "release"
    shutil.copytree(FIXTURE, target)
    return target


def _rewrite(path: Path, change) -> None:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(value)
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")


def test_the_synthetic_release_compiles_through_the_public_seam() -> None:
    release = compile_release(FIXTURE)

    assert release.manifest.content_kind.value == "synthetic"
    assert [item.issue_id for item in release.issues] == [
        "issue.review-score",
        "issue.submit-score",
    ]
    assert release.propositions[0].authority_refs[0].provision_id == (
        "provision.handbook-2-1"
    )
    assert release.deadlines[0].calculation_allowed is True
    premises = {item.premise_id: item for item in release.premises}
    assert premises["premise.email-is-enough"].practitioner_phrasings == (
        "email delivery satisfies the score-card requirement",
    )
    assert premises["premise.email-is-enough"].public_phrasings == (
        "an email is enough to submit my score",
    )
    assert premises["premise.email-after-waiver"].conditions[0].fact_key == (
        "staff-waiver"
    )


def test_generated_record_bundles_compile_through_the_public_seam(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    form = yaml.safe_load(
        (source / "forms" / "score-card.yaml").read_text(encoding="utf-8")
    )
    form.update(
        form_id="form.score-card-copy",
        form_number="FL-1-copy",
        title="Official score card copy",
    )
    (source / "forms" / "generated-forms.yaml").write_text(
        yaml.safe_dump([form], sort_keys=False),
        encoding="utf-8",
    )

    release = compile_release(source)

    assert {item.form_id for item in release.forms} >= {
        "form.score-card",
        "form.score-card-copy",
    }


def test_nested_provisions_may_end_at_a_top_level_provision(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)

    def add_nested_provisions(value) -> None:
        common = {
            "authority_id": "authority.filing-league-handbook",
            "official_locator": (
                "https://example.invalid/filing-league/handbook#nested"
            ),
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (
                "https://example.invalid/filing-league/handbook#nested"
            ),
        }
        value["provisions"].extend(
            [
                {
                    **common,
                    "provision_id": "provision.handbook-nested-root",
                    "pinpoint": "section N",
                },
                {
                    **common,
                    "provision_id": "provision.handbook-nested-root.child",
                    "parent_provision_id": "provision.handbook-nested-root",
                    "pinpoint": "section N (1)",
                },
            ]
        )

    _rewrite(
        source / "authorities" / "filing-league-handbook.yaml",
        add_nested_provisions,
    )

    release = compile_release(source)
    provisions = {
        provision.provision_id: provision
        for authority in release.authorities
        for provision in authority.provisions
    }

    assert provisions[
        "provision.handbook-nested-root.child"
    ].parent_provision_id == "provision.handbook-nested-root"


def test_compilation_reports_independent_dangling_references_together(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "propositions" / "score-card-required.yaml",
        lambda value: value["authority_refs"][0].update(
            provision_id="provision.missing"
        ),
    )
    _rewrite(
        source / "palace" / "submit-score.yaml",
        lambda value: value["edges"][-1].update(target_id="issue.missing"),
    )
    _rewrite(
        source / "deadlines" / "score-card-window.yaml",
        lambda value: value.update(calendar_id="calendar.missing"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    dangling = [
        issue for issue in caught.value.issues if issue.code == "dangling_reference"
    ]
    assert {(issue.record_id, issue.field) for issue in dangling} >= {
        ("proposition.score-card-required", "authority_refs.0.provision_id"),
        ("issue.submit-score", "edges.2.target_id"),
        ("deadline.score-card-window", "calendar_id"),
    }


def test_compilation_refuses_duplicate_yaml_keys(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    proposition = source / "propositions" / "score-card-required.yaml"
    text = proposition.read_text(encoding="utf-8")
    proposition.write_text(
        text.replace(
            "statement: A participant submits a round result with the official score card.",
            "statement: A participant submits a round result with the official score card.\n"
            "statement: This duplicate must not shadow the reviewed value.",
        ),
        encoding="utf-8",
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "invalid_yaml" and "duplicate key" in issue.message
        for issue in caught.value.issues
    )


def test_palace_relations_refuse_the_wrong_target_kind(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "palace" / "submit-score.yaml",
        lambda value: value["edges"][0].update(target_kind="issue"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "invalid_edge_target"
        and issue.record_id == "issue.submit-score"
        and issue.field == "edges.0.target_kind"
        for issue in caught.value.issues
    )


def test_proposition_membership_is_authored_once_on_the_proposition(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "palace" / "submit-score.yaml",
        lambda value: value["edges"].insert(
            0,
            {
                "relation": "supported_by",
                "target_kind": "proposition",
                "target_id": "proposition.score-card-required",
            },
        ),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "derived_proposition_membership"
        and issue.record_id == "issue.submit-score"
        for issue in caught.value.issues
    )


def test_form_membership_is_authored_once_on_the_form(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "palace" / "submit-score.yaml",
        lambda value: value["edges"].insert(
            0,
            {
                "relation": "uses_form",
                "target_kind": "form",
                "target_id": "form.score-card",
            },
        ),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "derived_form_membership"
        and issue.record_id == "issue.submit-score"
        for issue in caught.value.issues
    )


def test_a_formula_cannot_remain_calculable_with_an_unverified_calendar(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "calendars" / "league-2026.yaml",
        lambda value: value.update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "unsafe_calculable_formula"
        and "calendar needs review" in issue.message
        for issue in caught.value.issues
    )

    basis_source = _copy_fixture(tmp_path / "basis")
    _rewrite(
        basis_source / "authorities" / "filing-league-handbook.yaml",
        lambda value: value.update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as basis_caught:
        compile_release(basis_source)

    assert any(
        issue.code == "unverified_calendar_basis"
        and issue.record_id == "calendar.filing-league-2026"
        for issue in basis_caught.value.issues
    )


def test_verified_knowledge_closes_over_verified_reviewed_dependencies(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "propositions" / "score-card-required.yaml",
        lambda value: value.update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "unverified_premise_dependency"
        and issue.record_id == "premise.email-is-enough"
        for issue in caught.value.issues
    )

    source = _copy_fixture(tmp_path / "partial-room")

    def make_partial(value) -> None:
        value["coverage"] = "partial"
        value["completeness_items"] = []

    _rewrite(source / "palace" / "submit-score.yaml", make_partial)

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "unreviewed_proposition_room"
        and issue.record_id == "proposition.score-card-required"
        for issue in caught.value.issues
    )


def test_verified_proposition_cannot_predate_its_current_authority_basis(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    proposition = source / "propositions" / "score-card-required.yaml"
    _rewrite(proposition, lambda value: value.update(as_of_date="2025-12-31"))

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "stale_proposition_basis"
        and issue.record_id == "proposition.score-card-required"
        and issue.field == "authority_refs.0"
        for issue in caught.value.issues
    )


def test_currency_roll_without_new_consolidation_keeps_dependencies_current(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"

    def roll_publisher_currency(value) -> None:
        value.update(
            consolidation_from="2026-01-01",
            currency_date="2026-01-02",
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        )
        for provision in value["provisions"]:
            provision.update(as_of_date="2026-01-02", verified_on="2026-01-02")

    _rewrite(authority_path, roll_publisher_currency)

    def anchor_the_authority(value) -> None:
        value["authority_refs"] = [
            {
                "authority_id": "authority.filing-league-handbook",
                "pinpoint": "fictional handbook as a whole",
            }
        ]

    _rewrite(
        source / "propositions" / "score-card-required.yaml",
        anchor_the_authority,
    )

    release = compile_release(source)

    authority = release.authorities[0]
    assert authority.currency_date is not None
    assert authority.currency_date.isoformat() == "2026-01-02"
    assert authority.consolidation_from is not None
    assert authority.consolidation_from.isoformat() == "2026-01-01"
    assert {item.as_of_date.isoformat() for item in authority.provisions} == {
        "2026-01-02"
    }
    assert release.propositions[0].as_of_date.isoformat() == "2026-01-01"


def test_new_consolidation_makes_older_downstream_records_stale(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"

    def advance_consolidation(value) -> None:
        value.update(
            consolidation_from="2026-01-02",
            currency_date="2026-01-03",
            as_of_date="2026-01-03",
            verified_on="2026-01-03",
        )
        for provision in value["provisions"]:
            provision.update(as_of_date="2026-01-03", verified_on="2026-01-03")

    _rewrite(authority_path, advance_consolidation)

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    stale_dependencies = {
        (issue.code, issue.record_id)
        for issue in caught.value.issues
        if issue.code.startswith("stale_")
    }
    assert stale_dependencies >= {
        ("stale_proposition_basis", "proposition.score-card-required"),
        ("stale_form_basis", "form.score-card"),
        ("stale_calendar_basis", "calendar.filing-league-2026"),
        ("stale_deadline_basis", "deadline.score-card-window"),
        ("stale_room_dependency", "issue.submit-score"),
    }
    assert all(
        "(2026-01-02)" in issue.message
        for issue in caught.value.issues
        if issue.code.startswith("stale_")
    )


def test_verified_proposition_refuses_a_mixed_unverified_basis(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    authority = source / "authorities" / "filing-league-handbook.yaml"

    def add_unreviewed_provision(value) -> None:
        value["provisions"].append(
            {
                "provision_id": "provision.handbook-2-2",
                "authority_id": "authority.filing-league-handbook",
                "pinpoint": "section 2.2",
                "official_locator": (
                    "https://example.invalid/filing-league/handbook#section-2-2"
                ),
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "needs_review",
                "official_source": (
                    "https://example.invalid/filing-league/handbook#section-2-2"
                ),
            }
        )

    _rewrite(authority, add_unreviewed_provision)
    _rewrite(
        source / "propositions" / "score-card-required.yaml",
        lambda value: value["authority_refs"].append(
            {
                "authority_id": "authority.filing-league-handbook",
                "provision_id": "provision.handbook-2-2",
            }
        ),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "unverified_proposition_basis"
        and issue.record_id == "proposition.score-card-required"
        for issue in caught.value.issues
    )


def test_verified_premise_cannot_predate_its_proposition_basis(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    proposition = source / "propositions" / "score-card-required.yaml"
    _rewrite(
        proposition,
        lambda value: value.update(
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        ),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    stale_premises = {
        issue.record_id
        for issue in caught.value.issues
        if issue.code == "stale_premise_basis"
    }
    assert stale_premises == {
        "premise.email-after-waiver",
        "premise.email-is-enough",
    }


def test_nonconsolidated_authority_uses_as_of_date_as_dependency_basis(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    authority = source / "authorities" / "filing-league-handbook.yaml"

    def advance_authority(value) -> None:
        value.update(as_of_date="2026-01-02", verified_on="2026-01-02")
        value["provisions"][0].update(
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        )

    _rewrite(authority, advance_authority)

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    stale_dependencies = {
        (issue.code, issue.record_id, issue.field)
        for issue in caught.value.issues
        if issue.code in {"stale_form_basis", "stale_deadline_basis"}
    }
    assert stale_dependencies >= {
        ("stale_form_basis", "form.score-card", "rule_refs.0"),
        (
            "stale_deadline_basis",
            "deadline.score-card-window",
            "governing_refs.0",
        ),
    }
    assert any(
        issue.code == "stale_calendar_basis"
        and issue.record_id == "calendar.filing-league-2026"
        for issue in caught.value.issues
    )

    calendar_source = _copy_fixture(tmp_path / "calendar")
    _rewrite(
        calendar_source / "calendars" / "league-2026.yaml",
        lambda value: value.update(
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        ),
    )

    with pytest.raises(ReleaseCompilationError) as calendar_caught:
        compile_release(calendar_source)

    assert any(
        issue.code == "stale_deadline_basis"
        and issue.record_id == "deadline.score-card-window"
        and issue.field == "calendar_id"
        for issue in calendar_caught.value.issues
    )


def test_verified_form_and_room_refuse_unverified_dependencies(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    authority = source / "authorities" / "filing-league-handbook.yaml"
    _rewrite(
        authority,
        lambda value: value["provisions"][0].update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert {(issue.code, issue.record_id) for issue in caught.value.issues} >= {
        ("unverified_form_basis", "form.score-card"),
        ("unverified_room_dependency", "issue.submit-score"),
    }

    proposition_source = _copy_fixture(tmp_path / "proposition")
    _rewrite(
        proposition_source / "propositions" / "score-card-required.yaml",
        lambda value: value.update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as proposition_caught:
        compile_release(proposition_source)

    assert any(
        issue.code == "unverified_room_dependency"
        and issue.record_id == "issue.submit-score"
        and issue.field == "issue_ids.0"
        for issue in proposition_caught.value.issues
    )

    form_source = _copy_fixture(tmp_path / "form")
    _rewrite(
        form_source / "forms" / "score-card.yaml",
        lambda value: value.update(verification_status="needs_review"),
    )

    with pytest.raises(ReleaseCompilationError) as form_caught:
        compile_release(form_source)

    assert any(
        issue.code == "unverified_room_dependency"
        and issue.record_id == "issue.submit-score"
        and issue.field == "issue_ids.0"
        for issue in form_caught.value.issues
    )


def test_verified_room_cannot_predate_its_attached_rule_basis(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "palace" / "submit-score.yaml",
        lambda value: value.update(as_of_date="2025-12-31"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "stale_room_dependency"
        and issue.record_id == "issue.submit-score"
        and issue.field == "edges.0.target_id"
        for issue in caught.value.issues
    )

    proposition_source = _copy_fixture(tmp_path / "proposition")
    _rewrite(
        proposition_source / "propositions" / "score-card-required.yaml",
        lambda value: value.update(
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        ),
    )

    with pytest.raises(ReleaseCompilationError) as proposition_caught:
        compile_release(proposition_source)

    assert any(
        issue.code == "stale_room_dependency"
        and issue.record_id == "issue.submit-score"
        and issue.field == "issue_ids.0"
        for issue in proposition_caught.value.issues
    )

    form_source = _copy_fixture(tmp_path / "form")
    _rewrite(
        form_source / "forms" / "score-card.yaml",
        lambda value: value.update(
            as_of_date="2026-01-02",
            verified_on="2026-01-02",
        ),
    )

    with pytest.raises(ReleaseCompilationError) as form_caught:
        compile_release(form_source)

    assert any(
        issue.code == "stale_room_dependency"
        and issue.record_id == "issue.submit-score"
        and issue.field == "issue_ids.0"
        for issue in form_caught.value.issues
    )


def test_form_stage_memberships_must_be_unique(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "forms" / "score-card.yaml",
        lambda value: value["issue_ids"].append("issue.submit-score"),
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "invalid_record"
        and issue.record_id == "form.score-card"
        and "duplicate form issue ids" in issue.message
        for issue in caught.value.issues
    )


def test_provision_and_rule_group_use_their_authority_currency_date(
    tmp_path: Path,
) -> None:
    provision_source = _copy_fixture(tmp_path / "provision")
    _rewrite(
        provision_source / "authorities" / "filing-league-handbook.yaml",
        lambda value: value["provisions"][0].update(
            as_of_date="2025-12-31",
        ),
    )

    with pytest.raises(ReleaseCompilationError) as provision_caught:
        compile_release(provision_source)

    assert any(
        issue.code == "provision_currency_mismatch"
        and issue.record_id == "provision.handbook-2-1"
        for issue in provision_caught.value.issues
    )

    catalog_source = _copy_fixture(tmp_path / "catalog")
    catalog_dir = catalog_source / "rule_groups"
    catalog_dir.mkdir()
    catalog = {
        "rule_group_id": "rule-group.handbook-2",
        "authority_id": "authority.filing-league-handbook",
        "number": "2",
        "title": "Synthetic filing",
        "order": 1,
        "status": "in_force",
        "official_locator": "https://example.invalid/filing-league/handbook#rule-2",
        "provisions": [
            {
                "number": "2.2",
                "title": "Synthetic filing method",
                "order": 1,
                "status": "in_force",
                "text": "2.2 A participant may use the synthetic filing route.",
                "text_sha256": (
                    "7695526b0ec84a29675fe8917fa3641d2ffffa1f98dc0000fb11932205c0c0ce"
                ),
                "official_locator": (
                    "https://example.invalid/filing-league/handbook#rule-2-2"
                ),
            }
        ],
        "as_of_date": "2026-01-02",
        "verified_on": "2026-01-02",
        "verification_status": "verified",
        "official_source": "https://example.invalid/filing-league/handbook#rule-2",
    }
    (catalog_dir / "001-rule-2.yaml").write_text(
        yaml.safe_dump(catalog, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ReleaseCompilationError) as catalog_caught:
        compile_release(catalog_source)

    assert any(
        issue.code == "catalog_currency_mismatch"
        and issue.record_id == "rule-group.handbook-2"
        for issue in catalog_caught.value.issues
    )


def test_compilation_refuses_a_false_provision_text_digest(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    authority = source / "authorities" / "filing-league-handbook.yaml"

    def falsify_digest(value) -> None:
        value["provisions"][0]["text"] = "Actual synthetic handbook text."
        value["provisions"][0]["text_sha256"] = "a" * 64

    _rewrite(authority, falsify_digest)

    with pytest.raises(ReleaseCompilationError) as caught:
        compile_release(source)

    assert any(
        issue.code == "invalid_record"
        and issue.record_id == "authority.filing-league-handbook"
        and "text_sha256 does not match" in issue.message
        for issue in caught.value.issues
    )

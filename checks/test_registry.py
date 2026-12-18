from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest
import yaml

from ontario_civil_procedure import (
    RecordNotFound,
    Registry,
    RegistryClosedError,
    RegistryIntegrityError,
    RegistryIntegrityFailure,
    ReleaseCompilationError,
    build_release,
)

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _refresh_registry_digest(registry_path: Path, manifest_path: Path) -> None:
    manifest = json.loads(manifest_path.read_bytes())
    manifest["registry_file_sha256"] = f"sha256:{_sha256(registry_path)}"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
        encoding="utf-8",
    )


def _release_with_rule_catalog(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    opening_heading = "Fictional opening scope"
    opening_text = "\n".join(
        (
            "1.01 (1) A late roster correction must use the official card.",
            (
                "“correction” means a fictional definition in subrule (1). "
                "O. Reg. 999/25, s. 1."
            ),
            "The fictional definition then resumes.",
        )
    )
    subrule_text = "\n".join(
        (
            "(2) A golden badge correction uses the fictional appeal card:",
            "(a) a fictional detail remains with subrule (2).",
            "1. A fictional numbered detail also remains with subrule (2).",
        )
    )
    amendment_text = "\n".join(
        (
            "Note: On February 1, 2026, fictional subrule 1.01 (2) of the "
            "Regulation is replaced.",
            "(9) Prospective fictional replacement text.",
        )
    )
    later_text = "(3) A later fictional correction remains current."
    direct_clause_text = (
        "1.02 (a) A violet ribbon correction uses the fictional direct card."
    )
    text = "\n".join(
        (
            opening_heading,
            opening_text,
            subrule_text,
            amendment_text,
            later_text,
        )
    )
    group = {
        "rule_group_id": "rule-group.filing-league-1",
        "authority_id": "authority.filing-league-handbook",
        "number": "1",
        "title": "ROSTER CORRECTIONS",
        "order": 1,
        "status": "in_force",
        "official_locator": "https://example.invalid/handbook#rule-1",
        "provisions": [
            {
                "number": "1.01",
                "title": "Late correction",
                "order": 1,
                "status": "in_force",
                "text": text,
                "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                "official_locator": "https://example.invalid/handbook#rule-1-01",
                "passages": [
                    {
                        "key": "subrule-1",
                        "kind": "subrule",
                        "label": "(1)",
                        "pinpoint": "rule 1.01 (1)",
                        "heading": opening_heading,
                        "heading_source_line": 1,
                        "text": opening_text.splitlines()[0],
                        "text_sha256": hashlib.sha256(
                            opening_text.splitlines()[0].encode()
                        ).hexdigest(),
                        "source_lines": [2],
                    },
                    {
                        "key": "subrule-1.definition-correction",
                        "kind": "definition",
                        "label": "correction",
                        "parent_key": "subrule-1",
                        "pinpoint": "rule 1.01 (1), definition “correction”",
                        "text": "\n".join(opening_text.splitlines()[1:]),
                        "text_sha256": hashlib.sha256(
                            "\n".join(opening_text.splitlines()[1:]).encode()
                        ).hexdigest(),
                        "source_lines": [3, 4],
                    },
                    {
                        "key": "subrule-2",
                        "kind": "subrule",
                        "label": "(2)",
                        "pinpoint": "rule 1.01 (2)",
                        "text": subrule_text.splitlines()[0],
                        "text_sha256": hashlib.sha256(
                            subrule_text.splitlines()[0].encode()
                        ).hexdigest(),
                        "source_lines": [5],
                    },
                    {
                        "key": "subrule-2.clause-a",
                        "kind": "clause",
                        "label": "(a)",
                        "parent_key": "subrule-2",
                        "pinpoint": "rule 1.01 (2) (a)",
                        "text": subrule_text.splitlines()[1],
                        "text_sha256": hashlib.sha256(
                            subrule_text.splitlines()[1].encode()
                        ).hexdigest(),
                        "source_lines": [6],
                    },
                    {
                        "key": "subrule-2.paragraph-1",
                        "kind": "paragraph",
                        "label": "1.",
                        "parent_key": "subrule-2",
                        "pinpoint": "rule 1.01 (2), paragraph 1",
                        "text": subrule_text.splitlines()[2],
                        "text_sha256": hashlib.sha256(
                            subrule_text.splitlines()[2].encode()
                        ).hexdigest(),
                        "source_lines": [7],
                    },
                    {
                        "key": "amendment-2026-02-01-1",
                        "kind": "amendment",
                        "pinpoint": (
                            "amendment to fictional subrule 1.01 (2) "
                            "effective 2026-02-01"
                        ),
                        "text": amendment_text,
                        "text_sha256": hashlib.sha256(
                            amendment_text.encode()
                        ).hexdigest(),
                        "source_lines": [8, 9],
                        "effective_on": "2026-02-01",
                    },
                    {
                        "key": "subrule-3",
                        "kind": "subrule",
                        "label": "(3)",
                        "pinpoint": "rule 1.01 (3)",
                        "text": later_text,
                        "text_sha256": hashlib.sha256(
                            later_text.encode()
                        ).hexdigest(),
                        "source_lines": [10],
                    },
                ],
            },
            {
                "number": "1.02",
                "title": "Direct clause correction",
                "order": 2,
                "status": "in_force",
                "text": direct_clause_text,
                "text_sha256": hashlib.sha256(
                    direct_clause_text.encode()
                ).hexdigest(),
                "official_locator": "https://example.invalid/handbook#rule-1-02",
                "passages": [
                    {
                        "key": "clause-a",
                        "kind": "clause",
                        "label": "(a)",
                        "pinpoint": "rule 1.02 (a)",
                        "text": direct_clause_text,
                        "text_sha256": hashlib.sha256(
                            direct_clause_text.encode()
                        ).hexdigest(),
                        "source_lines": [1],
                    }
                ],
            },
        ],
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-02",
        "verification_status": "verified",
        "official_source": "https://example.invalid/handbook#rule-1",
    }
    catalog_dir = source / "rule_groups"
    catalog_dir.mkdir()
    (catalog_dir / "rule-1.yaml").write_text(
        yaml.safe_dump(group, sort_keys=False),
        encoding="utf-8",
    )
    return source


def test_registry_round_trips_every_record_kind_read_only(tmp_path: Path) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    before = {
        path.name: _sha256(path)
        for path in (
            artifacts.release_json,
            artifacts.manifest_json,
            artifacts.registry_sqlite,
        )
    }

    with Registry.open(artifacts.directory) as registry:
        assert registry.release_id == "release.fictional-filing-league-v1"
        authority = registry.authority("authority.filing-league-handbook")
        provision = registry.provision("provision.handbook-2-1")
        assert provision.authority_id == authority.authority_id
        assert registry.proposition(
            "proposition.score-card-required"
        ).statement.startswith("A participant submits")
        assert registry.premise("premise.email-is-enough").determination.value == (
            "contradicted"
        )
        assert registry.issue("issue.submit-score").coverage.value == "reviewed"
        assert registry.form("form.score-card").form_number == "FL-1"
        assert registry.deadline("deadline.score-card-window").calculation_allowed
        assert registry.calendar("calendar.filing-league-2026").starts_on.year == 2026
        registry.issue_neighborhood("issue.submit-score")
        registry.search("email score submission")

        with pytest.raises(RecordNotFound) as caught:
            registry.issue("issue.unknown")
        assert caught.value.record_kind == "issue"
        assert caught.value.record_id == "issue.unknown"

    with pytest.raises(RegistryClosedError):
        registry.issue("issue.submit-score")

    after = {
        path.name: _sha256(path)
        for path in (
            artifacts.release_json,
            artifacts.manifest_json,
            artifacts.registry_sqlite,
        )
    }
    assert before == after
    assert not Path(f"{artifacts.registry_sqlite}-wal").exists()
    assert not Path(f"{artifacts.registry_sqlite}-shm").exists()


def test_rule_catalog_compiles_into_ordered_searchable_provisions(
    tmp_path: Path,
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    artifacts = build_release(source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        authority = registry.authority("authority.filing-league-handbook")
        group = registry.rule_group(
            "1",
            authority_id="authority.filing-league-handbook",
        )
        result = registry.search("late roster correction official card")
        title_result = registry.search(
            "roster corrections late correction",
            record_kinds={"provision"},
        )

        assert group.authority_id == authority.authority_id
        assert group.provisions[0].provision_id == ("provision.filing-league-1.01")
        assert group.provisions[0].catalog is not None
        assert group.provisions[0].catalog.order == 1
        assert group.title == "ROSTER CORRECTIONS"
        assert group.status.value == "in_force"
        assert [item.provision_id for item in group.provisions] == [
            "provision.filing-league-1.01",
            "provision.filing-league-1.02",
        ]
        assert result.hits[0].record_id == (
            "provision.filing-league-1.01.subrule-1"
        )
        assert "provision.filing-league-1.01" not in {
            hit.record_id for hit in result.hits
        }
        assert title_result.hits
        assert {hit.record_id for hit in title_result.hits} == {
            "provision.filing-league-1.01.subrule-1",
            "provision.filing-league-1.01.subrule-1.definition-correction",
            "provision.filing-league-1.01.subrule-2",
            "provision.filing-league-1.01.subrule-2.clause-a",
            "provision.filing-league-1.01.subrule-2.paragraph-1",
            "provision.filing-league-1.01.subrule-3",
            "provision.filing-league-1.02",
            "provision.filing-league-1.02.clause-a",
        }
        assert title_result.hits[0].record_id.startswith(
            "provision.filing-league-1.01.subrule-"
        )
        assert title_result.hits[0].display_label.endswith("— Late correction")

        opening = registry.provision(
            "provision.filing-league-1.01.subrule-1"
        )
        definition = registry.provision(
            "provision.filing-league-1.01.subrule-1.definition-correction"
        )
        subrule = registry.provision(
            "provision.filing-league-1.01.subrule-2"
        )
        paragraph = registry.provision(
            "provision.filing-league-1.01.subrule-2.paragraph-1"
        )
        amendment = registry.provision(
            "provision.filing-league-1.01.amendment-2026-02-01-1"
        )
        clause = registry.provision(
            "provision.filing-league-1.01.subrule-2.clause-a"
        )
        passage_result = registry.search("golden badge fictional appeal card")
        direct_clause_result = registry.search(
            "violet ribbon fictional direct card"
        )
        all_provisions = registry.authority_excerpt(
            "authority.filing-league-handbook",
            limit=None,
        ).provisions

        assert opening.parent_provision_id == "provision.filing-league-1.01"
        assert opening.heading == "Fictional opening scope"
        assert opening.text is not None
        assert opening.text.startswith("1.01 (1)")
        assert definition.parent_provision_id == opening.provision_id
        assert subrule.parent_provision_id == "provision.filing-league-1.01"
        assert subrule.pinpoint == "rule 1.01 (2)"
        assert clause.parent_provision_id == subrule.provision_id
        assert clause.pinpoint == "rule 1.01 (2) (a)"
        assert paragraph.parent_provision_id == subrule.provision_id
        assert passage_result.hits[0].record_id == subrule.provision_id
        assert direct_clause_result.hits[0].record_id == (
            "provision.filing-league-1.02"
        )
        assert amendment.parent_provision_id == subrule.parent_provision_id
        assert amendment.effective_on == date(2026, 2, 1)
        assert [item.provision_id for item in all_provisions[:8]] == [
            "provision.filing-league-1.01",
            "provision.filing-league-1.01.subrule-1",
            "provision.filing-league-1.01.subrule-1.definition-correction",
            "provision.filing-league-1.01.subrule-2",
            "provision.filing-league-1.01.subrule-2.clause-a",
            "provision.filing-league-1.01.subrule-2.paragraph-1",
            "provision.filing-league-1.01.amendment-2026-02-01-1",
            "provision.filing-league-1.01.subrule-3",
        ]


@pytest.mark.parametrize(
    ("passage_index", "changes"),
    (
        (0, {"key": "subrule-3"}),
        (0, {"pinpoint": "rule 1.02 (1)"}),
        (5, {"key": "amendment-2026-02-01-9"}),
        (
            5,
            {
                "pinpoint": (
                    "amendment to fictional subrule 1.02 (2) "
                    "effective 2026-02-01"
                )
            },
        ),
        (
            5,
            {
                "pinpoint": (
                    "amendment to fictional clause 1.01 (2) (a) "
                    "effective 2026-02-01"
                )
            },
        ),
    ),
)
def test_rule_catalog_refuses_inconsistent_passage_identity(
    tmp_path: Path,
    passage_index: int,
    changes: dict[str, object],
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    catalog_path = source / "rule_groups" / "rule-1.yaml"
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    catalog["provisions"][0]["passages"][passage_index].update(changes)
    catalog_path.write_text(
        yaml.safe_dump(catalog, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        build_release(source, tmp_path / "release")

    assert any(issue.code == "invalid_record" for issue in caught.value.issues)


@pytest.mark.parametrize("mutation", ("lines", "passages"))
def test_rule_catalog_refuses_passage_source_order_drift(
    tmp_path: Path,
    mutation: str,
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    catalog_path = source / "rule_groups" / "rule-1.yaml"
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    passages = catalog["provisions"][0]["passages"]
    if mutation == "lines":
        passage = passages[1]
        lines = passage["text"].splitlines()
        passage["text"] = "\n".join(reversed(lines))
        passage["text_sha256"] = hashlib.sha256(
            passage["text"].encode()
        ).hexdigest()
    else:
        passages.reverse()
    catalog_path.write_text(
        yaml.safe_dump(catalog, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ReleaseCompilationError) as caught:
        build_release(source, tmp_path / "release")

    assert any(issue.code == "invalid_record" for issue in caught.value.issues)


def test_registry_requires_the_validated_open_seam() -> None:
    with pytest.raises(TypeError, match=r"Registry\.open"):
        Registry()


def test_registry_refuses_mismatched_or_unsupported_artifacts(
    tmp_path: Path,
) -> None:
    release_tamper = build_release(FIXTURE, tmp_path / "release-tamper")
    release_tamper.release_json.write_bytes(
        release_tamper.release_json.read_bytes() + b" "
    )

    with pytest.raises(RegistryIntegrityError) as caught_release:
        Registry.open(release_tamper.directory)
    assert caught_release.value.reason is RegistryIntegrityFailure.DIGEST_MISMATCH

    database_tamper = build_release(FIXTURE, tmp_path / "database-tamper")
    database_tamper.registry_sqlite.write_bytes(
        database_tamper.registry_sqlite.read_bytes() + b"tamper"
    )

    with pytest.raises(RegistryIntegrityError) as caught_database:
        Registry.open(database_tamper.directory)
    assert caught_database.value.reason is RegistryIntegrityFailure.DIGEST_MISMATCH

    version_tamper = build_release(FIXTURE, tmp_path / "version-tamper")
    manifest = json.loads(version_tamper.manifest_json.read_text(encoding="utf-8"))
    manifest["registry_schema_version"] = "registry-schema-v999"
    version_tamper.manifest_json.write_text(
        json.dumps(manifest, separators=(",", ":"), sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(RegistryIntegrityError) as caught_version:
        Registry.open(version_tamper.directory)
    assert caught_version.value.reason is RegistryIntegrityFailure.UNSUPPORTED_VERSION


@pytest.mark.parametrize("mutation", ["missing", "absolute", "bad_digest"])
def test_registry_refuses_invalid_manifest_sources(
    tmp_path: Path,
    mutation: str,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    manifest = json.loads(artifacts.manifest_json.read_bytes())
    if mutation == "missing":
        del manifest["sources"]
    elif mutation == "absolute":
        manifest["sources"][0]["path"] = "/private/source.yaml"
    else:
        manifest["sources"][0]["sha256"] = "not-a-digest"
    artifacts.manifest_json.write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(RegistryIntegrityError) as caught:
        Registry.open(artifacts.directory)

    assert caught.value.reason is RegistryIntegrityFailure.MANIFEST_INVALID


@pytest.mark.parametrize(
    "raw_manifest",
    [
        b'{"schema_version":"artifact-manifest-v1","value":NaN}',
        b"\xff",
        b'{"schema_version":"artifact-manifest-v1","value":"\\ud800"}',
    ],
)
def test_registry_bounds_canonical_json_failures(
    tmp_path: Path,
    raw_manifest: bytes,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    artifacts.manifest_json.write_bytes(raw_manifest)

    with pytest.raises(RegistryIntegrityError) as caught:
        Registry.open(artifacts.directory)

    assert caught.value.reason is RegistryIntegrityFailure.MANIFEST_INVALID


@pytest.mark.parametrize("mutation", ["schema", "search_index"])
def test_registry_refuses_rebound_schema_or_search_drift(
    tmp_path: Path,
    mutation: str,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    connection = sqlite3.connect(artifacts.registry_sqlite)
    try:
        if mutation == "schema":
            connection.execute("PRAGMA user_version = 999")
        else:
            connection.execute(
                "INSERT INTO search_fts(search_fts) VALUES ('delete-all')"
            )
        connection.commit()
    finally:
        connection.close()
    _refresh_registry_digest(artifacts.registry_sqlite, artifacts.manifest_json)

    with pytest.raises(RegistryIntegrityError) as caught:
        Registry.open(artifacts.directory)

    assert caught.value.reason is RegistryIntegrityFailure.DATABASE_INVALID

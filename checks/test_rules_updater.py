from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
import yaml

import ontario_civil_procedure._source_review as source_review
from ontario_civil_procedure import RecordNotFound, confirm_rule
from ontario_civil_procedure._artifacts import (
    canonical_bytes,
    digest,
    read_canonical_json,
)
from ontario_civil_procedure._elaws_rules import (
    RULES_URL,
    ElawsParseError,
    OfficialRulesCatalog,
    parse_rules_catalog,
)
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release
from scripts import update_rules_catalog

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"
PROJECT_ROOT = Path(__file__).parents[1]

TARIFF_HTML = """
<p class="partnum-e"><a name="TARIFFA"></a>TARIFF A — FICTIONAL TEST SCHEDULE</p>
<p class="partheading-e">PART I — FICTIONAL FEES</p>
<p class="paranoindt-e">Fictional Part I content.</p>
<p class="partheading-e">PART II — FICTIONAL DISBURSEMENTS</p>
<p class="paragraph-e">28. Fictional preceding item.</p>
<p class="paragraph-e">29. Fictional interpreter test allowance.</p>
<p class="paragraph-e">29.1 Fictional translation test allowance.</p>
<p class="partnum-e">TARIFF B — FICTIONAL NEXT SCHEDULE</p>
"""

RULES_HTML = """
<table>
  <tr><td><p class="TOCheadCenter-e"><a href="#BK1">RULE 1 GENERAL</a></p></td></tr>
  <tr><td><p class="TOCid-e"><a href="#BK2">1.01</a></p></td>
      <td><p class="table-e">Current provision</p></td></tr>
  <tr><td><p class="TOCheadCenter-e"><a href="#BK3">RULE 1.1 SPECIFIC</a></p></td></tr>
  <tr><td><p class="TOCid-e"><a href="#BK4">1.1.01</a></p></td>
      <td><p class="table-e">Nested provision</p></td></tr>
</table>
<p class="Pheading1-e"><a name="BK1"></a>RULE 1 GENERAL</p>
<p class="headnote-e">Current provision</p>
<p class="section"><a name="BK2"></a><strong>1.01</strong> Current text.</p>
<p class="subsection-e">(2) More current text.</p>
<p class="headnote-e">Revoked provision</p>
<p class="section"><strong>1.02</strong> Revoked: O. Reg. 1/20.</p>
<p class="Pheading1-e"><a name="BK3"></a>RULE 1.1 SPECIFIC</p>
<p class="headnote-e">Nested provision</p>
<p class="section"><a name="BK4"></a><strong>1.1.01</strong> Nested text.</p>
<p class="headingx-e"><strong>RULE 2</strong> Revoked: O. Reg. 1/20.</p>
<p class="tableheading-e"><a name="BK5"></a>TABLE</p>
""" + TARIFF_HTML

CURRENCY_TEXT = "August 3, 2026\n"

FAMILY_STYLE_RULES_HTML = """
<table>
  <tr><td><p class="TOCheadCenter-e"><a href="#RULE1">RULE 1: GENERAL</a></p></td></tr>
  <tr><td><p class="TOCid-e"><a href="#RULE1TEXT">1.</a></p></td>
      <td><p class="table-e">General</p></td></tr>
  <tr><td><p class="TOCheadCenter-e"><a href="#RULE13">RULE 1.3: ACCESS TO COURT FILES</a></p></td></tr>
  <tr><td><p class="TOCid-e"><a href="#RULE13TEXT">1.3</a></p></td>
      <td><p class="table-e">Access to court files</p></td></tr>
</table>
<p class="Pheading1-e"><a name="RULE1"></a>RULE 1: GENERAL</p>
<p class="headnote-e">General</p>
<p class="section"><a name="RULE1TEXT"></a><strong>1.</strong>
  (1) Current whole-number rule text.</p>
<p class="rulec-e"><a name="RULE13"></a>RULE 1.3: ACCESS TO COURT FILES</p>
<p class="headnote-e">Access to court files</p>
<p class="section"><a name="RULE13TEXT"></a><strong>1.3</strong>
  (1) Current inserted rule text.</p>
"""


STRUCTURED_RULES_HTML = """
<table>
  <tr><td><p class="TOCheadCenter-e"><a href="#RULE4">RULE 4 DOCUMENTS</a></p></td></tr>
  <tr><td><p class="TOCid-e"><a href="#RULE4061">4.06.1</a></p></td>
      <td><p class="table-e">Fictional factum</p></td></tr>
</table>
<p class="Pheading1-e"><a name="RULE4"></a>RULE 4 DOCUMENTS</p>
<p class="headnote-e">Fictional factum</p>
<p class="section"><a name="RULE4061"></a><strong>4.06.1</strong>
  (1) Current fictional opening text.</p>
<p class="headnoteitalic-e">Current fictional details</p>
<p class="subsection-e">(2) Current fictional detail:</p>
<p class="ruleb-e">Fictional child route</p>
<p class="clause-e">(a) current fictional child text begins,</p>
<p class="subclause-e">(i) with a nested fictional condition,</p>
<p class="Sclause-e">and the fictional clause then resumes.</p>
<p class="paragraph-e">1. A fictional numbered detail.</p>
<p class="firstdef-e">“fictional term” means a source-defined test concept.</p>
<p class="defclause-e">(a) a nested fictional definition condition.</p>
<p class="Pnote-e">Note: On September 1, 2026, subrule 4.06.1 (2) of the
  Regulation is revoked and the following substituted: (See: O. Reg. 999/26,
  s. 1)</p>
<p class="Ysubsection-e">(2) Prospective fictional replacement text.
  O. Reg. 999/26, s. 1.</p>
<p class="headnoteitalic-e">Later fictional detail</p>
<p class="subsection-e">(3) Later current fictional text.</p>
<p class="tableheading-e">TABLE</p>
""" + TARIFF_HTML


def _rules_envelope(rules_html: str) -> str:
    return json.dumps(
        {
            "alias": "regulation/900194",
            "comments": {
                "comment": (
                    '<p class="comment-e">Last amendment: '
                    "<span><a><span>3/26</span></a></span>.</p>"
                ),
                "consolidationPeriod": "February 1, 2026",
            },
            "content": rules_html,
            "dateFrom": "2026-02-01T05:00:00.000Z",
            "docSource": "elaws/900194_e.html",
            "state": "current",
            "title": "RULES OF CIVIL PROCEDURE",
            "volume": "R.R.O. 1990, Reg. 194",
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _complete_rules_html(*, changed_text: str | None = None) -> str:
    toc: list[str] = []
    body: list[str] = []
    for number in range(1, 91):
        heading_anchor = f"RULE{number}"
        provision_anchor = f"PROVISION{number}"
        text = (
            changed_text
            if number == 40 and changed_text is not None
            else f"Rule {number} fixture text."
        )
        toc.extend(
            (
                f'<p class="TOCheadCenter-e"><a href="#{heading_anchor}">'
                f"RULE {number} FIXTURE {number}</a></p>",
                f'<p class="TOCid-e"><a href="#{provision_anchor}">'
                f"{number}.01</a></p>",
                f'<p class="table-e">Fixture provision {number}</p>',
            )
        )
        body.extend(
            (
                f'<p class="Pheading1-e"><a name="{heading_anchor}"></a>'
                f"RULE {number} FIXTURE {number}</p>",
                f'<p class="headnote-e">Fixture provision {number}</p>',
                f'<p class="section"><a name="{provision_anchor}"></a>'
                f"<strong>{number}.01</strong> {text}</p>",
            )
        )
    return "\n".join(
        (
            *toc,
            *body,
            '<p class="tableheading-e">TABLE</p>',
            TARIFF_HTML,
        )
    )


def _complete_rules_html_with_structured_rule() -> str:
    current = (
        '<p class="section"><a name="PROVISION4"></a>'
        "<strong>4.01</strong> Rule 4 fixture text.</p>"
    )
    structured = "\n".join(
        (
            '<p class="headnoteitalic-e">Fictional opening scope</p>',
            '<p class="section"><a name="PROVISION4"></a>'
            "<strong>4.01</strong> (1) Current fictional opening text.</p>",
            '<p class="headnoteitalic-e">Current fictional details</p>',
            '<p class="subsection-e">(2) Current fictional detail:</p>',
            '<p class="ruleb-e">Fictional child route</p>',
            '<p class="clause-e">(a) current fictional child text begins,</p>',
            '<p class="subclause-e">(i) with a nested fictional condition,</p>',
            '<p class="Sclause-e">and the fictional clause then resumes.</p>',
            '<p class="paragraph-e">1. A fictional numbered detail.</p>',
            (
                '<p class="firstdef-e">“fictional term” means a '
                "source-defined test concept.</p>"
            ),
            (
                '<p class="defclause-e">(a) a nested fictional definition '
                "condition.</p>"
            ),
            (
                '<p class="Pnote-e">Note: On September 1, 2026, subrule '
                "4.01 (2) of the Regulation is revoked and the following "
                "substituted: (See: O. Reg. 999/26, s. 1)</p>"
            ),
            (
                '<p class="Ysubsection-e">(2) Prospective fictional '
                "replacement text. O. Reg. 999/26, s. 1.</p>"
            ),
            '<p class="headnoteitalic-e">Later fictional detail</p>',
            '<p class="subsection-e">(3) Later current fictional text.</p>',
            '<p class="subsection-e">(4)-(6) Revoked fictional composite text.</p>',
            (
                '<p class="subsection-e">(7.1)-(7.3) Revoked fictional '
                "decimal composite text.</p>"
            ),
        )
    )
    return _complete_rules_html().replace(current, structured)


def _complete_rules_html_with_current_tail_after_amendment() -> str:
    return _complete_rules_html_with_structured_rule().replace(
        '<p class="headnoteitalic-e">Later fictional detail</p>',
        "\n".join(
            (
                (
                    '<p class="paragraph-e">7. A fictional current tail after '
                    "the amendment.</p>"
                ),
                '<p class="headnoteitalic-e">Later fictional detail</p>',
            )
        ),
    )


def _complete_rules_html_with_misstyled_revoked_rule() -> str:
    current = (
        '<p class="section"><a name="PROVISION38"></a>'
        "<strong>38.01</strong> Rule 38 fixture text.</p>"
    )
    hidden_revoked = (
        f'{current}\n<p class="subsection-e">38.01.1 Revoked: '
        "O. Reg. 999/01, s. 8.</p>"
    )
    return _complete_rules_html().replace(current, hidden_revoked)


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repository), *arguments),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def test_rules_parser_accepts_family_rule_heading_and_number_shapes() -> None:
    catalog = parse_rules_catalog(
        FAMILY_STYLE_RULES_HTML,
        consolidation_from=date(2026, 5, 1),
        last_amendment="O. Reg. 228/25",
        currency_date=date(2026, 8, 26),
        rules_url="https://www.ontario.ca/laws/regulation/990114",
    )

    assert [(group.number, group.title) for group in catalog.groups] == [
        ("1", "GENERAL"),
        ("1.3", "ACCESS TO COURT FILES"),
    ]
    assert [
        provision.number
        for group in catalog.groups
        for provision in group.provisions
    ] == ["1", "1.3"]
    assert catalog.groups[0].provisions[0].passages[0].pinpoint == "rule 1 (1)"


def _install_source_fetch(
    monkeypatch: pytest.MonkeyPatch,
    *,
    rules_html: str,
    currency_text: str = CURRENCY_TEXT,
    document_envelope: str | None = None,
    document_content_type: str = "application/json",
    currency_content_type: str = "application/json",
) -> list[object]:
    budgets: list[object] = []

    def fetch(
        url: str,
        *,
        policy: object,
        budget: object,
    ) -> update_rules_catalog.SourceSnapshot:
        del policy
        budgets.append(budget)
        if url == update_rules_catalog.ELAWS_CURRENCY_URL:
            text = currency_text
            content_type = currency_content_type
        elif url == update_rules_catalog.ELAWS_RULES_URL:
            text = document_envelope or _rules_envelope(rules_html)
            content_type = document_content_type
        else:
            raise AssertionError(f"unexpected Rules source URL: {url}")
        raw = text.encode("utf-8")
        sha256 = hashlib.sha256(raw).hexdigest()
        return update_rules_catalog.SourceSnapshot(
            requested_url=url,
            redirect_urls=(),
            final_url=url,
            raw_sha256=sha256,
            raw_byte_length=len(raw),
            content_type=content_type,
            text_sha256=sha256,
            text=text,
        )

    monkeypatch.setattr(update_rules_catalog, "fetch_https_source", fetch)
    return budgets


def _copy_runtime(repository: Path) -> None:
    paths = _git(
        PROJECT_ROOT,
        "ls-files",
        "src/ontario_civil_procedure",
        "pyproject.toml",
        "uv.lock",
    ).splitlines()
    paths.extend((".gitattributes", "scripts/update_rules_catalog.py"))
    for relative in paths:
        source = PROJECT_ROOT / relative
        target = repository / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _rules_authority(
    *,
    currency: str = "2026-08-03",
    consolidation: str = "2026-02-01",
    last_amendment: str = "O. Reg. 3/26",
    citation: str = "R.R.O. 1990, Reg. 194",
    nested_status: str | None = None,
) -> bytes:
    value: dict[str, object] = {
        "authority_id": "authority.rules-of-civil-procedure",
        "provision_id_prefix": "provision.rules",
        "authority_kind": "rules",
        "title": "Rules of Civil Procedure",
        "citation": citation,
        "official_url": RULES_URL,
        "consolidation_from": consolidation,
        "currency_date": currency,
        "last_amendment": last_amendment,
        "as_of_date": currency,
        "verified_on": "2026-08-06",
        "verification_status": "verified",
        "official_source": RULES_URL,
        "provisions": [
            {
                "provision_id": "provision.rules-tariff-a-part-ii-item-29",
                "authority_id": "authority.rules-of-civil-procedure",
                "pinpoint": "Tariff A, Part II, item 29",
                "text": "29. Fictional interpreter test allowance.",
                "text_sha256": hashlib.sha256(
                    b"29. Fictional interpreter test allowance."
                ).hexdigest(),
                "official_locator": f"{RULES_URL}#TARIFFA",
                "as_of_date": currency,
                "verified_on": "2026-08-06",
                "verification_status": "verified",
                "official_source": f"{RULES_URL}#TARIFFA",
            }
        ],
    }
    if nested_status is not None:
        provisions = value["provisions"]
        assert isinstance(provisions, list)
        provisions.append(
            {
                "provision_id": "provision.rules-fixture-review-status",
                "authority_id": "authority.rules-of-civil-procedure",
                "parent_provision_id": "provision.rules-1.01",
                "pinpoint": "fictional review-status fixture",
                "official_locator": f"{RULES_URL}#PROVISION1",
                "as_of_date": currency,
                "verified_on": "2026-08-06",
                "verification_status": nested_status,
                "official_source": f"{RULES_URL}#PROVISION1",
            }
        )
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        sort_keys=False,
    ).encode("utf-8")


def _legacy_record(
    generated: update_rules_catalog._GeneratedRules,
    authority: bytes,
) -> bytes:
    files = {
        **dict(generated.files),
        "authorities/rules-of-civil-procedure.yaml": authority,
    }
    return canonical_bytes(
        {
            "schema_version": "source-review-legacy-v1",
            "record_kind": "legacy_baseline",
            "family_id": "rules-catalogue",
            "recorded_at": "2026-08-06T15:30:00Z",
            "accepted_files": [
                {
                    "path": relative,
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "bytes": len(content),
                }
                for relative, content in sorted(files.items())
            ],
            "evidence_gaps": [
                "fictional Rules fixture has no historical fetch evidence"
            ],
        }
    )


def _rules_repository(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    *,
    nested_authority_status: str | None = None,
) -> tuple[Path, Path]:
    repository = root / "repository"
    source = repository / "data" / "release"
    source.parent.mkdir(parents=True)
    shutil.copytree(FIXTURE, source)
    _install_source_fetch(monkeypatch, rules_html=_complete_rules_html())
    generated = update_rules_catalog._generate_rules(
        verified_on=date(2026, 8, 6),
        verification_status="verified",
        expected=update_rules_catalog._ExpectedCounts(rules=90, provisions=90),
    )
    for relative, content in generated.files:
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    authority = _rules_authority(nested_status=nested_authority_status)
    authority_path = source / "authorities" / "rules-of-civil-procedure.yaml"
    authority_path.write_bytes(authority)
    review_record = source / "manifests" / "source-review-rules-v1.json"
    review_record.parent.mkdir(exist_ok=True)
    review_record.write_bytes(_legacy_record(generated, authority))
    _copy_runtime(repository)
    _git(repository.parent, "init", "-b", "main", str(repository))
    _git(repository, "config", "user.email", "fixture@example.invalid")
    _git(repository, "config", "user.name", "Fixture Reviewer")
    _git(repository, "add", ".")
    _git(repository, "commit", "-m", "Rules fixture baseline")
    return repository, source


def _run_updater(
    monkeypatch: pytest.MonkeyPatch,
    source: Path,
    rules_html: str,
    *,
    currency_text: str = CURRENCY_TEXT,
    document_envelope: str | None = None,
    document_content_type: str = "application/json",
    currency_content_type: str = "application/json",
    expected_rule_count: int = 3,
    expected_provision_count: int = 4,
    repository_root: Path | None = None,
    proposal_output: Path | None = None,
    authority_candidate: Path | None = None,
    check: bool = False,
    direct_output: bool = False,
    fetch_failure: bool = False,
    reviewed_on: str = "2026-08-06",
    explicit_metadata: bool = True,
) -> int:
    budgets = _install_source_fetch(
        monkeypatch,
        rules_html=rules_html,
        currency_text=currency_text,
        document_envelope=document_envelope,
        document_content_type=document_content_type,
        currency_content_type=currency_content_type,
    )
    if fetch_failure:
        def fail_fetch(
            url: str,
            *,
            policy: object,
            budget: object,
        ) -> update_rules_catalog.SourceSnapshot:
            del url, policy, budget
            raise RuntimeError("fixture Rules fetch failed")

        monkeypatch.setattr(update_rules_catalog, "fetch_https_source", fail_fetch)
    arguments = [
        "--source-root",
        str(source),
        "--expected-rule-count",
        str(expected_rule_count),
        "--expected-provision-count",
        str(expected_provision_count),
    ]
    if explicit_metadata:
        arguments.extend(
            (
                "--verified-on",
                reviewed_on,
                "--verification-status",
                "verified",
            )
        )
    if direct_output:
        arguments.extend(("--output", str(source / "rule_groups")))
    if check:
        arguments.append("--check")
    else:
        arguments.extend(
            (
                "--repository-root",
                str(repository_root or source.parent),
                "--proposal-output",
                str(proposal_output or source.parent / "proposal"),
                "--generated-at",
                "2026-08-06T15:30:00+00:00",
            )
        )
        if authority_candidate is not None:
            arguments.extend(
                ("--rules-authority-candidate", str(authority_candidate))
            )
    result = update_rules_catalog.main(
        arguments
    )
    assert len(budgets) == 2
    assert budgets[0] is budgets[1]
    return result


def test_rules_generation_keeps_ordered_current_and_revoked_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_source_fetch(monkeypatch, rules_html=RULES_HTML)
    generated = update_rules_catalog._generate_rules(
        verified_on=date(2026, 8, 6),
        verification_status="verified",
        expected=update_rules_catalog._ExpectedCounts(rules=3, provisions=4),
    )
    groups = [
        yaml.safe_load(content.decode("utf-8"))
        for _relative, content in generated.files
    ]
    assert [group["number"] for group in groups] == ["1", "1.1", "2"]
    provisions = [item for group in groups for item in group["provisions"]]
    assert [item["number"] for item in provisions] == [
        "1.01",
        "1.02",
        "1.1.01",
        "2",
    ]
    assert provisions[0]["text"] == "1.01 Current text.\n(2) More current text."
    assert (
        provisions[0]["text_sha256"]
        == hashlib.sha256(provisions[0]["text"].encode()).hexdigest()
    )
    assert [item["status"] for item in provisions] == [
        "in_force",
        "revoked",
        "in_force",
        "revoked",
    ]
    assert {str(group["as_of_date"]) for group in groups} == {"2026-08-03"}


def test_rules_updater_compiles_current_and_prospective_passages(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    assert _run_updater(
        monkeypatch,
        source,
        _complete_rules_html_with_structured_rule(),
        expected_rule_count=90,
        expected_provision_count=90,
        repository_root=repository,
        proposal_output=proposal,
    ) == 0

    with Registry.open(proposal / "artifacts" / "candidate") as registry:
        parent = registry.provision("provision.rules-4.01")
        opening = registry.provision("provision.rules-4.01.subrule-1")
        current = registry.provision("provision.rules-4.01.subrule-2")
        clause = registry.provision(
            "provision.rules-4.01.subrule-2.clause-a"
        )
        subclause = registry.provision(
            "provision.rules-4.01.subrule-2.clause-a.subclause-i"
        )
        paragraph = registry.provision(
            "provision.rules-4.01.subrule-2.paragraph-1"
        )
        definition = registry.provision(
            "provision.rules-4.01.subrule-2.definition-fictional-term"
        )
        definition_clause = registry.provision(
            "provision.rules-4.01.subrule-2.definition-fictional-term.clause-a"
        )
        composite = registry.provision("provision.rules-4.01.subrule-4-to-6")
        decimal_composite = registry.provision(
            "provision.rules-4.01.subrule-7-1-to-7-3"
        )
        exact = confirm_rule(registry, "rule 4.01 (2)")
        exact_clause = confirm_rule(registry, "rule 4.01 (2) (a)")
        exact_subclause = confirm_rule(registry, "rule 4.01 (2) (a) (i)")
        exact_paragraph = confirm_rule(
            registry,
            "paragraph 1 of subrule 4.01 (2)",
        )
        exact_definition = confirm_rule(
            registry,
            "definition of “fictional term” in rule 4.01",
        )
        exact_definition_clause = confirm_rule(
            registry,
            "rule 4.01 (2), definition “fictional term” (a)",
        )
        covered = confirm_rule(registry, "rule 4.01 (5)")
        decimal_covered = confirm_rule(registry, "rule 4.01 (7.2)")
        current_search = registry.search(
            "current fictional child text",
            record_kinds={"provision"},
        )
        heading_search = registry.search(
            "current fictional details",
            record_kinds={"provision"},
        )
        future_search = registry.search(
            "prospective fictional replacement text",
            record_kinds={"provision"},
        )
        palace_result = search_palace(
            registry,
            "current fictional child text",
        )
        all_provisions = registry.authority_excerpt(
            "authority.rules-of-civil-procedure",
            limit=None,
        ).provisions
        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "rule 4.01 (99)")
        children = tuple(
            provision
            for provision in all_provisions
            if provision.parent_provision_id == parent.provision_id
        )
        group = registry.rule_group("4")
    amendments = tuple(
        child for child in children if child.effective_on is not None
    )

    assert parent.text == "\n".join(
        (
            "Fictional opening scope",
            "4.01 (1) Current fictional opening text.",
            "Current fictional details",
            "(2) Current fictional detail:",
            "Fictional child route",
            "(a) current fictional child text begins,",
            "(i) with a nested fictional condition,",
            "and the fictional clause then resumes.",
            "1. A fictional numbered detail.",
            "“fictional term” means a source-defined test concept.",
            "(a) a nested fictional definition condition.",
            (
                "Note: On September 1, 2026, subrule 4.01 (2) of the "
                "Regulation is revoked and the following substituted: "
                "(See: O. Reg. 999/26, s. 1)"
            ),
            (
                "(2) Prospective fictional replacement text. "
                "O. Reg. 999/26, s. 1."
            ),
            "Later fictional detail",
            "(3) Later current fictional text.",
            "(4)-(6) Revoked fictional composite text.",
            "(7.1)-(7.3) Revoked fictional decimal composite text.",
        )
    )
    assert opening.heading == "Fictional opening scope"
    assert opening.text == "4.01 (1) Current fictional opening text."
    assert current.heading == "Current fictional details"
    assert current.text == "\n".join(
        (
            "(2) Current fictional detail:",
            "Fictional child route",
            "(a) current fictional child text begins,",
            "(i) with a nested fictional condition,",
            "and the fictional clause then resumes.",
            "1. A fictional numbered detail.",
            "“fictional term” means a source-defined test concept.",
            "(a) a nested fictional definition condition.",
        )
    )
    assert "Prospective" not in current.text
    assert exact.provision == current
    assert exact_clause.provision == clause
    assert exact_subclause.provision == subclause
    assert exact_paragraph.provision == paragraph
    assert exact_definition.provision == definition
    assert exact_definition_clause.provision == definition_clause
    assert clause.parent_provision_id == current.provision_id
    assert clause.heading == "Fictional child route"
    assert subclause.parent_provision_id == clause.provision_id
    assert paragraph.parent_provision_id == current.provision_id
    assert definition.parent_provision_id == current.provision_id
    assert definition_clause.parent_provision_id == definition.provision_id
    assert clause.text == "\n".join(
        (
            "(a) current fictional child text begins,",
            "(i) with a nested fictional condition,",
            "and the fictional clause then resumes.",
        )
    )
    assert covered.provision == composite
    assert decimal_covered.provision == decimal_composite
    assert current_search.hits[0].record_id == clause.provision_id
    assert heading_search.hits[0].record_id == current.provision_id
    assert parent.provision_id not in {hit.record_id for hit in current_search.hits}
    assert future_search.hits[0].record_id == amendments[0].provision_id
    assert parent.provision_id not in {hit.record_id for hit in future_search.hits}
    source_hit = next(
        hit
        for hit in palace_result.source_hits
        if hit.provision.provision_id == current.provision_id
    )
    assert source_hit.source_reference.pinpoint == "4.01 (2)"
    assert source_hit.source_reference.citation.endswith("Rule 4.01 (2)")
    assert [child.pinpoint for child in children if child.effective_on is None] == [
        "rule 4.01 (1)",
        "rule 4.01 (2)",
        "rule 4.01 (3)",
        "rule 4.01 (4)-(6)",
        "rule 4.01 (7.1)-(7.3)",
    ]
    assert len(amendments) == 1
    assert amendments[0].effective_on == date(2026, 9, 1)
    assert amendments[0].text is not None
    assert amendments[0].text.startswith("Note: On September 1, 2026")
    assert amendments[0].text.endswith("O. Reg. 999/26, s. 1.")
    parent_position = all_provisions.index(parent)
    assert [
        provision.provision_id
        for provision in all_provisions[parent_position + 1 : parent_position + 12]
    ] == [
        "provision.rules-4.01.subrule-1",
        "provision.rules-4.01.subrule-2",
        "provision.rules-4.01.subrule-2.clause-a",
        "provision.rules-4.01.subrule-2.clause-a.subclause-i",
        "provision.rules-4.01.subrule-2.paragraph-1",
        "provision.rules-4.01.subrule-2.definition-fictional-term",
        "provision.rules-4.01.subrule-2.definition-fictional-term.clause-a",
        "provision.rules-4.01.amendment-2026-09-01-1",
        "provision.rules-4.01.subrule-3",
        "provision.rules-4.01.subrule-4-to-6",
        "provision.rules-4.01.subrule-7-1-to-7-3",
    ]
    assert [provision.provision_id for provision in group.provisions] == [
        parent.provision_id
    ]


def test_rules_updater_round_trips_composite_citations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    last_composite = (
        '<p class="subsection-e">(7.1)-(7.3) Revoked fictional decimal '
        "composite text.</p>"
    )
    rules_html = _complete_rules_html_with_structured_rule().replace(
        last_composite,
        "\n".join(
            (
                last_composite,
                '<p class="subsection-e">(8), (9) Fictional list.</p>',
                '<p class="subsection-e">(10) Fictional nested list:</p>',
                '<p class="clause-e">(o), (p) Fictional clause list.</p>',
            )
        ),
        1,
    )

    assert _run_updater(
        monkeypatch,
        source,
        rules_html,
        expected_rule_count=90,
        expected_provision_count=90,
        repository_root=repository,
        proposal_output=proposal,
    ) == 0

    expected = {
        "rule 4.01 (4)-(6)": "provision.rules-4.01.subrule-4-to-6",
        "rule 4.01 (8), (9)": "provision.rules-4.01.subrule-8-and-9",
        "rule 4.01 (10) (o), (p)": (
            "provision.rules-4.01.subrule-10.clause-o-and-p"
        ),
        "rule 4.01 (5)": "provision.rules-4.01.subrule-4-to-6",
        "rule 4.01 (9)": "provision.rules-4.01.subrule-8-and-9",
        "rule 4.01 (10) (p)": (
            "provision.rules-4.01.subrule-10.clause-o-and-p"
        ),
    }
    with Registry.open(proposal / "artifacts" / "candidate") as registry:
        for citation, provision_id in expected.items():
            result = confirm_rule(registry, citation)
            assert result.provision is not None
            assert result.provision.provision_id == provision_id


@pytest.mark.parametrize(
    "attack",
    ("current-tail-into-amendment", "heading-into-amendment"),
)
def test_rules_updater_binds_passage_boundaries_to_source_snapshots(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    attack: str,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    rules_html = (
        _complete_rules_html_with_current_tail_after_amendment()
        if attack == "current-tail-into-amendment"
        else _complete_rules_html_with_structured_rule()
    )
    canonical_catalog_files = update_rules_catalog._catalog_files

    def forge_catalog_files(
        catalog: OfficialRulesCatalog,
        *,
        verified_on: date,
        verification_status: str,
    ) -> dict[str, str]:
        files = canonical_catalog_files(
            catalog,
            verified_on=verified_on,
            verification_status=verification_status,
        )
        for name, content in files.items():
            group = yaml.safe_load(content)
            provision = next(
                (
                    item
                    for item in group["provisions"]
                    if item["number"] == "4.01"
                ),
                None,
            )
            if provision is None:
                continue
            passages = provision["passages"]
            amendment = next(
                item for item in passages if item["kind"] == "amendment"
            )
            if attack == "current-tail-into-amendment":
                tail = next(
                    item
                    for item in passages
                    if item["pinpoint"] == "rule 4.01 (2), paragraph 7"
                )
                passages.remove(tail)
                amendment["text"] += f"\n{tail['text']}"
                amendment["source_lines"].extend(tail["source_lines"])
            else:
                later = next(
                    item
                    for item in passages
                    if item["pinpoint"] == "rule 4.01 (3)"
                )
                heading = later.pop("heading")
                heading_source_line = later.pop("heading_source_line")
                amendment["text"] += f"\n{heading}"
                amendment["source_lines"].append(heading_source_line)
            amendment["text_sha256"] = hashlib.sha256(
                amendment["text"].encode()
            ).hexdigest()
            files[name] = yaml.safe_dump(
                group,
                allow_unicode=True,
                sort_keys=False,
                width=100,
            )
            return files
        raise AssertionError("structured Rule fixture was not generated")

    monkeypatch.setattr(
        update_rules_catalog,
        "_catalog_files",
        forge_catalog_files,
    )

    with pytest.raises(
        ValueError,
        match="candidate Rule groups differ from the supplied source snapshots",
    ):
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )

    assert not proposal.exists()


def test_rules_updater_compiles_a_misstyled_revoked_rule_separately(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    assert _run_updater(
        monkeypatch,
        source,
        _complete_rules_html_with_misstyled_revoked_rule(),
        expected_rule_count=90,
        expected_provision_count=91,
        repository_root=repository,
        proposal_output=proposal,
    ) == 0

    with Registry.open(proposal / "artifacts" / "candidate") as registry:
        current = registry.provision("provision.rules-38.01")
        revoked = registry.provision("provision.rules-38.01.1")
        group = registry.rule_group("38")

    assert current.text == "38.01 Rule 38 fixture text."
    assert revoked.text == "38.01.1 Revoked: O. Reg. 999/01, s. 8."
    assert revoked.catalog is not None
    assert revoked.catalog.status.value == "revoked"
    assert [provision.provision_id for provision in group.provisions] == [
        current.provision_id,
        revoked.provision_id,
    ]


@pytest.mark.parametrize(
    ("rules_html", "message"),
    (
        (
            STRUCTURED_RULES_HTML.replace('class="Pnote-e"', 'class="note-e"'),
            "prospective text without an amendment note",
        ),
        (
            STRUCTURED_RULES_HTML.replace(
                "Note: On September 1, 2026,",
                "Note: At a later date,",
            ),
            "unsupported amendment note",
        ),
        (
            STRUCTURED_RULES_HTML.replace(
                "September 1, 2026",
                "August 1, 2026",
            ),
            "prospective amendment is not later than the currency date",
        ),
        (
            STRUCTURED_RULES_HTML.replace(
                'class="subsection-e">(2)',
                'class="clause-e">(2)',
            ),
            "current numbered subrule marker has an unsupported source class",
        ),
        (
            STRUCTURED_RULES_HTML.replace(
                "(2) Current fictional detail:",
                "(2)Current fictional detail:",
            ),
            "current subrule has an unsupported numbered source shape",
        ),
        (
            STRUCTURED_RULES_HTML.replace(
                '<p class="tableheading-e">TABLE</p>',
                "\n".join(
                    (
                        '<p class="subsection-e">(4)-(6) Fictional range.</p>',
                        '<p class="subsection-e">(5) Fictional overlap.</p>',
                        '<p class="tableheading-e">TABLE</p>',
                    )
                ),
                1,
            ),
            "overlapping sibling subdivisions",
        ),
    ),
)
def test_rules_updater_refuses_ambiguous_structure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    rules_html: str,
    message: str,
) -> None:
    proposal = tmp_path / "proposal"

    with pytest.raises(ElawsParseError, match=message):
        _run_updater(
            monkeypatch,
            tmp_path / "source",
            rules_html,
            expected_rule_count=1,
            expected_provision_count=1,
            proposal_output=proposal,
        )

    assert not proposal.exists()


@pytest.mark.parametrize(
    "tariff_html",
    (
        TARIFF_HTML.replace(
            "29. Fictional interpreter test allowance.",
            "30. Fictional interpreter test allowance.",
        ),
        TARIFF_HTML.replace(
            '<p class="partnum-e">TARIFF B',
            (
                '<p class="paragraph-e">29. Duplicate fictional item.</p>'
                '<p class="partnum-e">TARIFF B'
            ),
        ),
        TARIFF_HTML.replace("PART II", "PART III"),
        TARIFF_HTML.replace('<a name="TARIFFA"></a>', ""),
        TARIFF_HTML.replace(
            (
                '<p class="paragraph-e">28. Fictional preceding item.</p>\n'
                '<p class="paragraph-e">29. Fictional interpreter test allowance.</p>'
            ),
            (
                '<p class="paragraph-e">29. Fictional interpreter test allowance.</p>\n'
                '<p class="paragraph-e">28. Fictional preceding item.</p>'
            ),
        ),
        TARIFF_HTML.replace(
            '<p class="paragraph-e">29. Fictional interpreter test allowance.</p>',
            (
                '<p class="paragraph-e">29. Fictional interpreter test allowance.</p>\n'
                '<p class="subpara-e">1. Fictional child content.</p>'
            ),
        ),
    ),
)
def test_rules_updater_refuses_changed_tariff_structure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tariff_html: str,
) -> None:
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match="Tariff A"):
        _run_updater(
            monkeypatch,
            tmp_path / "source",
            RULES_HTML.replace(TARIFF_HTML, tariff_html),
            proposal_output=proposal,
        )

    assert not proposal.exists()


@pytest.mark.parametrize(
    ("field", "replacement", "message"),
    (
        ("alias", "statute/900194", "alias"),
        ("state", "repealed", "state"),
        ("title", "WRONG RULES", "title"),
        ("volume", "O. Reg. 194/90", "volume"),
        ("docSource", "elaws/wrong_e.html", "docSource"),
        ("dateFrom", "2026-02-31T05:00:00.000Z", "dateFrom"),
        ("comments.consolidationPeriod", "February 2, 2026", "consolidationPeriod"),
        ("comments.comment", "<p>Last amendment: unknown.</p>", "last amendment"),
        ("content", "", "content"),
    ),
)
def test_rules_updater_refuses_wrong_elaws_document_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    field: str,
    replacement: str,
    message: str,
) -> None:
    value = json.loads(_rules_envelope(RULES_HTML))
    assert isinstance(value, dict)
    if field.startswith("comments."):
        comments = value["comments"]
        assert isinstance(comments, dict)
        comments[field.removeprefix("comments.")] = replacement
    else:
        value[field] = replacement
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match=message):
        _run_updater(
            monkeypatch,
            tmp_path / "source",
            RULES_HTML,
            document_envelope=json.dumps(value),
            proposal_output=proposal,
        )

    assert not proposal.exists()


@pytest.mark.parametrize(
    ("currency_text", "document_type", "currency_type", "message"),
    (
        (CURRENCY_TEXT, "text/html", "application/json", "content type"),
        (CURRENCY_TEXT, "application/json", "text/plain", "content type"),
        (
            "August 3, 2026\ntrailing",
            "application/json",
            "application/json",
            "currency response",
        ),
        (
            "August 3, 2026",
            "application/json",
            "application/json",
            "currency response",
        ),
    ),
)
def test_rules_updater_refuses_wrong_elaws_wire_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    currency_text: str,
    document_type: str,
    currency_type: str,
    message: str,
) -> None:
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match=message):
        _run_updater(
            monkeypatch,
            tmp_path / "source",
            RULES_HTML,
            currency_text=currency_text,
            document_content_type=document_type,
            currency_content_type=currency_type,
            proposal_output=proposal,
        )

    assert not proposal.exists()


def test_rules_updater_stages_all_groups_into_direct_source_search(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    marker = "Rule 40 proposal-only search marker."
    rules_html = _complete_rules_html(changed_text=marker)

    assert (
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
        == 0
    )
    assert (
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            check=True,
        )
        == 1
    )
    assert _git(repository, "status", "--short") == ""
    candidate = proposal / "candidate"
    assert len(tuple((candidate / "rule_groups").glob("*.yaml"))) == 90
    manifest = read_canonical_json(proposal / "proposal.json")
    snapshots = {
        snapshot["requested_url"]: snapshot
        for snapshot in manifest["source_snapshots"]
    }
    expected_snapshots = {
        update_rules_catalog.ELAWS_RULES_URL: _rules_envelope(rules_html),
        update_rules_catalog.ELAWS_CURRENCY_URL: CURRENCY_TEXT,
    }
    assert set(snapshots) == set(expected_snapshots)
    for url, text in expected_snapshots.items():
        raw = text.encode("utf-8")
        sha256 = hashlib.sha256(raw).hexdigest()
        assert snapshots[url] == {
            "requested_url": url,
            "redirect_urls": [],
            "final_url": url,
            "raw_sha256": sha256,
            "raw_byte_length": len(raw),
            "content_type": "application/json",
            "text_sha256": sha256,
        }

    baseline_artifacts = build_release(source, tmp_path / "baseline")
    with Registry.open(baseline_artifacts.directory) as registry:
        baseline = search_palace(registry, marker, limit=5)
    assert not any(
        marker in (hit.provision.text or "") for hit in baseline.source_hits
    )

    candidate_source = tmp_path / "candidate-source"
    shutil.copytree(source, candidate_source)
    for path in candidate.rglob("*"):
        if not path.is_file():
            continue
        target = candidate_source / path.relative_to(candidate)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    artifacts = build_release(candidate_source, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        result = search_palace(registry, marker, limit=5)
        tariff = registry.authority_excerpt(
            "authority.rules-of-civil-procedure",
            provision_ids=("provision.rules-tariff-a-part-ii-item-29",),
        )
    assert any(
        marker in (hit.provision.text or "") for hit in result.source_hits
    )
    assert tariff.provisions[0].text == (
        "29. Fictional interpreter test allowance."
    )


def test_rules_updater_fails_closed_on_unexplained_body_only_provision(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    proposal = tmp_path / "proposal"
    with pytest.raises(ValueError, match="not identified as revoked"):
        _run_updater(
            monkeypatch,
            tmp_path / "source",
            RULES_HTML.replace("Revoked: O. Reg. 1/20.", "Still in force.", 1),
            proposal_output=proposal,
        )
    assert not proposal.exists()


def test_rules_updater_stages_same_count_text_changes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    changed = "Rule 40 same-count changed text."

    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(changed_text=changed),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
        == 0
    )

    diff = read_canonical_json(proposal / "diff.json")
    assert diff["summary"]["substantive"] > 0
    assert changed in json.dumps(diff["substantive"])


def test_rules_currency_change_requires_reviewed_authority_companion(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    changed_currency = CURRENCY_TEXT.replace("August 3, 2026", "August 4, 2026")
    rules_html = _complete_rules_html()

    with pytest.raises(RuntimeError, match="requires --rules-authority-candidate"):
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            currency_text=changed_currency,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
    assert not proposal.exists()

    authority_candidate = tmp_path / "rules-authority.yaml"
    authority_candidate.write_bytes(_rules_authority(currency="2026-08-04"))
    assert (
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            currency_text=changed_currency,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            authority_candidate=authority_candidate,
        )
        == 0
    )
    assert (
        proposal
        / "candidate"
        / "authorities"
        / "rules-of-civil-procedure.yaml"
    ).read_bytes() == authority_candidate.read_bytes()


def test_rules_identity_change_requires_matching_authority_companion(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    envelope = json.loads(_rules_envelope(_complete_rules_html()))
    assert isinstance(envelope, dict)
    comments = envelope["comments"]
    assert isinstance(comments, dict)
    comments["comment"] = "<p>Last amendment: <span>4/26</span>.</p>"
    changed_envelope = json.dumps(envelope)

    with pytest.raises(RuntimeError, match="changed Rules source identity"):
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            document_envelope=changed_envelope,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
    assert not proposal.exists()

    authority_candidate = tmp_path / "rules-authority.yaml"
    authority_candidate.write_bytes(_rules_authority(last_amendment="O. Reg. 4/26"))
    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            document_envelope=changed_envelope,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            authority_candidate=authority_candidate,
        )
        == 0
    )


def test_rules_authority_candidate_keeps_canonical_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    candidate = tmp_path / "rules-authority.yaml"
    candidate.write_bytes(_rules_authority(citation="Fictional wrong citation"))
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match="canonical identity"):
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            authority_candidate=candidate,
        )

    assert not proposal.exists()


def test_rules_authority_candidate_matches_exact_tariff_item(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    changes = (
        ("pinpoint", "Tariff A, fictional wrong pinpoint"),
        ("text", "29. Fictional changed candidate text."),
        ("text_sha256", "0" * 64),
        ("official_locator", f"{RULES_URL}#WRONG"),
        ("official_source", f"{RULES_URL}#WRONG"),
        ("as_of_date", date(2026, 8, 2)),
        ("parent_provision_id", "provision.rules-1.01"),
    )

    for index, (field, replacement) in enumerate(changes):
        value = yaml.safe_load(_rules_authority())
        tariff = value["provisions"][0]
        tariff[field] = replacement
        candidate = tmp_path / f"tariff-candidate-{index}.yaml"
        candidate.write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        proposal = tmp_path / f"tariff-proposal-{index}"

        with pytest.raises(ValueError, match="Tariff A Part II item 29"):
            _run_updater(
                monkeypatch,
                source,
                _complete_rules_html(),
                expected_rule_count=90,
                expected_provision_count=90,
                repository_root=repository,
                proposal_output=proposal,
                authority_candidate=candidate,
            )

        assert not proposal.exists()


def test_rules_authority_candidate_requires_one_tariff_item(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)

    for count in (0, 2):
        value = yaml.safe_load(_rules_authority())
        tariff = value["provisions"][0]
        value["provisions"] = [dict(tariff) for _ in range(count)]
        candidate = tmp_path / f"tariff-count-{count}.yaml"
        candidate.write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        proposal = tmp_path / f"tariff-count-proposal-{count}"

        with pytest.raises(ValueError, match="must contain one Tariff A"):
            _run_updater(
                monkeypatch,
                source,
                _complete_rules_html(),
                expected_rule_count=90,
                expected_provision_count=90,
                repository_root=repository,
                proposal_output=proposal,
                authority_candidate=candidate,
            )

        assert not proposal.exists()


def test_rules_authority_candidate_reconciles_nested_source_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    changes = (
        ("as_of_date", date(2026, 8, 2), "provision dates"),
        ("verified_on", date(2026, 8, 5), "review metadata"),
        ("verification_status", "needs_review", "review metadata"),
    )

    for index, (field, replacement, message) in enumerate(changes):
        value = yaml.safe_load(_rules_authority(nested_status="verified"))
        value["provisions"][1][field] = replacement
        candidate = tmp_path / f"nested-candidate-{index}.yaml"
        candidate.write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        proposal = tmp_path / f"nested-proposal-{index}"

        with pytest.raises(ValueError, match=message):
            _run_updater(
                monkeypatch,
                source,
                _complete_rules_html(),
                expected_rule_count=90,
                expected_provision_count=90,
                repository_root=repository,
                proposal_output=proposal,
                authority_candidate=candidate,
            )

        assert not proposal.exists()


@pytest.mark.parametrize(
    "mutation",
    ("changed", "missing", "extra", "reordered", "extra-field"),
)
def test_rules_authority_candidate_preserves_existing_companion_provisions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mutation: str,
) -> None:
    repository, source = _rules_repository(
        monkeypatch,
        tmp_path,
        nested_authority_status="verified",
    )
    value = yaml.safe_load(_rules_authority(nested_status="verified"))
    provisions = value["provisions"]
    if mutation == "changed":
        provisions[1]["official_locator"] = f"{RULES_URL}#WRONG"
    elif mutation == "missing":
        provisions.pop()
    elif mutation == "extra":
        extra = dict(provisions[1])
        extra["provision_id"] = "provision.rules-fictional-extra"
        provisions.append(extra)
    elif mutation == "reordered":
        provisions.reverse()
    else:
        provisions[1]["fictional_extra_field"] = True
    candidate = tmp_path / f"companion-{mutation}.yaml"
    candidate.write_text(
        yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    proposal = tmp_path / f"companion-proposal-{mutation}"

    with pytest.raises(ValueError, match="existing companion provisions"):
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            authority_candidate=candidate,
        )

    assert not proposal.exists()


def test_rules_same_currency_later_review_keeps_unchanged_authority(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            reviewed_on="2026-08-07",
        )
        == 0
    )
    authority = proposal / "candidate" / "authorities" / (
        "rules-of-civil-procedure.yaml"
    )
    assert authority.read_bytes() == (
        source / "authorities" / "rules-of-civil-procedure.yaml"
    ).read_bytes()

    proposal_value = read_canonical_json(proposal / "proposal.json")
    semantic_diff = read_canonical_json(proposal / "diff.json")
    approved = source_review.approve_source_proposal(
        proposal,
        tmp_path / "approved",
        repository_root=repository,
        expected_proposal_digest=digest(
            canonical_bytes(
                {"proposal": proposal_value, "semantic_diff": semantic_diff}
            )
        ),
        reviewer_id="fixture-review@example.invalid",
        reviewer_kind="automated",
        reviewed_on=date(2026, 8, 7),
    )
    assert approved.approval_json.is_file()


def test_rules_later_review_refuses_unverified_unchanged_authority(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(
        monkeypatch,
        tmp_path,
        nested_authority_status="needs_review",
    )
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match="not fully verified"):
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            reviewed_on="2026-08-07",
        )
    assert not proposal.exists()


def test_rules_authority_candidate_is_bounded_before_staging(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    candidate = tmp_path / "rules-authority.yaml"
    candidate.write_bytes(b"x" * (8 * 1024 * 1024 + 1))
    proposal = tmp_path / "proposal"

    with pytest.raises(RuntimeError, match="candidate could not be read"):
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
            authority_candidate=candidate,
        )
    assert not proposal.exists()


def test_rules_updater_has_no_direct_write_mode(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    before = {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in source.rglob("*")
        if path.is_file()
    }

    with pytest.raises(SystemExit):
        _run_updater(
            monkeypatch,
            source,
            RULES_HTML,
            direct_output=True,
        )

    after = {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in source.rglob("*")
        if path.is_file()
    }
    assert after == before
    assert not (tmp_path / "proposal").exists()


def test_rules_check_reports_missing_unexpected_and_noncanonical_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _repository, source = _rules_repository(monkeypatch, tmp_path)
    rules_html = _complete_rules_html()
    files = sorted((source / "rule_groups").glob("*.yaml"))
    files[0].unlink()
    (source / "rule_groups" / "unexpected.yaml").write_text(
        "unexpected: true\n",
        encoding="utf-8",
    )
    (source / "rule_groups" / "unexpected.txt").write_text(
        "unexpected\n",
        encoding="utf-8",
    )
    nested = source / "rule_groups" / "nested"
    nested.mkdir()
    (nested / "unexpected.yaml").write_text(
        "unexpected: nested\n",
        encoding="utf-8",
    )
    files[1].write_bytes(files[1].read_bytes().replace(b"\n", b"\r\n"))

    assert (
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            check=True,
            explicit_metadata=False,
        )
        == 1
    )
    errors = capsys.readouterr().err
    assert f"missing {files[0].name}" in errors
    assert "unexpected nested/" in errors
    assert "unexpected unexpected.txt" in errors
    assert "unexpected unexpected.yaml" in errors
    assert f"changed {files[1].name}" in errors


def test_rules_check_uses_authority_review_metadata_and_reports_changed_tariff(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _repository, source = _rules_repository(monkeypatch, tmp_path)
    authority_path = source / "authorities" / "rules-of-civil-procedure.yaml"
    value = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    value["verified_on"] = "2026-08-05"
    for provision in value["provisions"]:
        provision["verified_on"] = "2026-08-05"
    authority_path.write_text(
        yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            check=True,
            explicit_metadata=False,
        )
        == 0
    )

    tariff = value["provisions"][0]
    tariff["text"] = "29. Fictional corrupted interpreter allowance."
    tariff["text_sha256"] = hashlib.sha256(tariff["text"].encode()).hexdigest()
    authority_path.write_text(
        yaml.safe_dump(value, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            check=True,
            explicit_metadata=False,
        )
        == 1
    )
    assert "changed Rules authority" in capsys.readouterr().err


def test_rules_check_refuses_an_expected_file_symlink(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _repository, source = _rules_repository(monkeypatch, tmp_path)
    path = sorted((source / "rule_groups").glob("*.yaml"))[2]
    outside = tmp_path / "outside.yaml"
    outside.write_bytes(path.read_bytes())
    path.unlink()
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation is unavailable")

    assert (
        _run_updater(
            monkeypatch,
            source,
            _complete_rules_html(),
            expected_rule_count=90,
            expected_provision_count=90,
            check=True,
            explicit_metadata=False,
        )
        == 1
    )
    assert f"unsafe {path.name}" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="Windows junction check")
def test_rules_check_refuses_junction_root(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    junction = source / "rule_groups"
    subprocess.run(
        ("cmd", "/c", "mklink", "/J", str(junction), str(outside)),
        check=True,
        capture_output=True,
    )
    assert junction.is_junction()

    with pytest.raises(RuntimeError, match="no safe committed Rule groups"):
        update_rules_catalog.main(("--source-root", str(source), "--check"))


def test_rules_updater_leaves_no_proposal_after_fetch_or_count_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    proposal = tmp_path / "proposal"

    with pytest.raises(RuntimeError, match="fixture Rules fetch failed"):
        _run_updater(
            monkeypatch,
            source,
            RULES_HTML,
            proposal_output=proposal,
            fetch_failure=True,
        )
    assert not proposal.exists()

    with pytest.raises(RuntimeError, match="expected 4 Rule headings; found 3"):
        _run_updater(
            monkeypatch,
            source,
            RULES_HTML,
            proposal_output=proposal,
            expected_rule_count=4,
        )
    assert not proposal.exists()


def test_rules_updater_keeps_baseline_after_compile_or_publication_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _rules_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    rules_html = _complete_rules_html()
    real_build = source_review.build_release

    def fail_build(source_path: Path, output_path: Path) -> object:
        del source_path, output_path
        raise RuntimeError("fixture Rules compilation failed")

    monkeypatch.setattr(source_review, "build_release", fail_build)
    with pytest.raises(RuntimeError, match="fixture Rules compilation failed"):
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
    assert not proposal.exists()
    assert _git(repository, "status", "--short") == ""

    monkeypatch.setattr(source_review, "build_release", real_build)

    def fail_publication(source_path: Path, output_path: Path) -> None:
        del source_path, output_path
        raise RuntimeError("fixture Rules publication failed")

    monkeypatch.setattr(source_review, "publish_directory", fail_publication)
    with pytest.raises(RuntimeError, match="fixture Rules publication failed"):
        _run_updater(
            monkeypatch,
            source,
            rules_html,
            expected_rule_count=90,
            expected_provision_count=90,
            repository_root=repository,
            proposal_output=proposal,
        )
    assert not proposal.exists()
    assert _git(repository, "status", "--short") == ""
    build_release(source, tmp_path / "baseline-release")

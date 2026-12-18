from __future__ import annotations

import shutil
from hashlib import sha256
from pathlib import Path

import yaml

from ontario_civil_procedure import (
    PalaceSearchResult,
    Registry,
    build_release,
    search_palace,
)
from ontario_civil_procedure.registry import SearchResult

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def _fixture_source(tmp_path: Path, label: str = "source") -> Path:
    source = tmp_path / label
    shutil.copytree(FIXTURE, source)
    return source


def _record_ids(result: SearchResult) -> tuple[str, ...]:
    return tuple(hit.record_id for hit in result.hits)


def _source_ids(result: PalaceSearchResult) -> tuple[str, ...]:
    return tuple(hit.provision.provision_id for hit in result.source_hits)


def _grounded_ids(result: PalaceSearchResult) -> frozenset[str]:
    return frozenset(
        provision_id
        for room in result.hits
        for reference in room.source_references
        for provision_id in reference.provision_ids
    )


def _source_results_by_limit(
    registry: Registry,
    query: str,
) -> dict[int, PalaceSearchResult]:
    return {limit: search_palace(registry, query, limit=limit) for limit in range(1, 6)}


def _assert_unchanged_prefix(
    results: dict[int, PalaceSearchResult],
    ordinary_ids: tuple[str, ...],
) -> None:
    for limit in range(1, 4):
        assert _source_ids(results[limit]) == ordinary_ids[:limit]


def _add_civil_pretrial_terms(source: Path) -> None:
    authority = {
        "authority_id": "authority.fictional-scheduling-directory",
        "provision_id_prefix": "provision.fictional-court-event",
        "authority_kind": "court_guidance",
        "title": "Fictional Scheduling Directory",
        "citation": "Fictional Scheduling Directory, 2026",
        "official_url": "https://example.invalid/court-events",
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": "https://example.invalid/court-events",
        "provisions": [
            {
                "provision_id": "provision.fictional-court-event-alpha-cvpts",
                "authority_id": "authority.fictional-scheduling-directory",
                "pinpoint": "Alpha — Civil Scheduling Events — CVPTs",
                "official_locator": "https://example.invalid/court-events#alpha",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": "https://example.invalid/court-events#alpha",
            },
            {
                "provision_id": ("provision.fictional-court-event-beta-civil-pretrial"),
                "authority_id": "authority.fictional-scheduling-directory",
                "pinpoint": "Beta — Civil Scheduling Events — Civil Pre-Trial",
                "official_locator": "https://example.invalid/court-events#beta",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": "https://example.invalid/court-events#beta",
            },
            {
                "provision_id": "provision.fictional-court-event-gamma-cvpts",
                "authority_id": "authority.fictional-scheduling-directory",
                "pinpoint": "Gamma Contact — Civil Scheduling Events — CVPTs",
                "official_locator": "https://example.invalid/court-events#gamma",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": "https://example.invalid/court-events#gamma",
            },
            {
                "provision_id": (
                    "provision.fictional-court-event-delta-civil-pretrial"
                ),
                "authority_id": "authority.fictional-scheduling-directory",
                "pinpoint": "Delta — Civil Scheduling Events — Civil Pre-Trial",
                "official_locator": "https://example.invalid/court-events#delta",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": "https://example.invalid/court-events#delta",
            },
            {
                "provision_id": (
                    "provision.fictional-court-event-epsilon-criminal-pretrial"
                ),
                "authority_id": "authority.fictional-scheduling-directory",
                "pinpoint": "Epsilon — Criminal Scheduling — Pre-Trial",
                "official_locator": "https://example.invalid/court-events#epsilon",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": "https://example.invalid/court-events#epsilon",
            },
        ],
    }
    (source / "authorities" / "fictional-scheduling-directory.yaml").write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )
    booking_authority = {
        **authority,
        "authority_id": "authority.fictional-booking-directory",
        "provision_id_prefix": "provision.fictional-booking-event",
        "title": "Fictional Booking Directory",
        "citation": "Fictional Booking Directory, 2026",
        "official_url": "https://example.invalid/booking-events",
        "official_source": "https://example.invalid/booking-events",
        "provisions": [
            {
                **authority["provisions"][0],
                "provision_id": "provision.fictional-booking-event-zeta-cvpts",
                "authority_id": "authority.fictional-booking-directory",
                "pinpoint": "Zeta — Booking Events — CVPTs",
                "official_locator": "https://example.invalid/booking-events#zeta",
                "official_source": "https://example.invalid/booking-events#zeta",
            },
            {
                **authority["provisions"][0],
                "provision_id": "provision.fictional-booking-event-theta-cvpts",
                "authority_id": "authority.fictional-booking-directory",
                "pinpoint": "Theta — Booking Events — CVPTs",
                "official_locator": "https://example.invalid/booking-events#theta",
                "official_source": "https://example.invalid/booking-events#theta",
            },
        ],
    }
    (source / "authorities" / "fictional-booking-directory.yaml").write_text(
        yaml.safe_dump(booking_authority, sort_keys=False),
        encoding="utf-8",
    )


def _add_division_fee_schedule(
    source: Path,
    *,
    title: str = "Division Fee Schedule",
    pinpoint: str = "appendix twelve",
    text: str = (
        "This provision contains unrelated administrative background about "
        "review, processing, notices, records, participants, storage, "
        "maintenance, correspondence, publication, eligibility, and general "
        "procedures. Silver charge amount."
    ),
) -> None:
    authority = {
        "authority_id": "authority.division-fee-schedule",
        "provision_id_prefix": "provision.division-fee",
        "authority_kind": "rules",
        "title": title,
        "citation": f"Fictional {title}, 2026",
        "official_url": "https://example.invalid/filing-league/fees",
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": "https://example.invalid/filing-league/fees",
        "provisions": [
            {
                "provision_id": "provision.division-fee-silver",
                "authority_id": "authority.division-fee-schedule",
                "pinpoint": pinpoint,
                "text": text,
                "text_sha256": sha256(text.encode()).hexdigest(),
                "official_locator": (
                    "https://example.invalid/filing-league/fees#silver"
                ),
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": (
                    "https://example.invalid/filing-league/fees#silver"
                ),
            }
        ],
    }
    (source / "authorities" / "division-fee-schedule.yaml").write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )


def _ground_division_fee_schedule(source: Path) -> None:
    authority_path = source / "authorities" / "division-fee-schedule.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    text = (
        "This provision contains unrelated administrative background about "
        "review, processing, notices, records, participants, storage, "
        "maintenance, correspondence, publication, eligibility, and general "
        "procedures. Bronze charge amount."
    )
    authority["provisions"].append(
        {
            "provision_id": "provision.division-fee-bronze",
            "authority_id": "authority.division-fee-schedule",
            "pinpoint": "appendix thirteen",
            "text": text,
            "text_sha256": sha256(text.encode()).hexdigest(),
            "official_locator": ("https://example.invalid/filing-league/fees#bronze"),
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": ("https://example.invalid/filing-league/fees#bronze"),
        }
    )
    authority_path.write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )
    _ground_division_fee_provision(
        source,
        "provision.division-fee-silver",
    )


def _ground_division_fee_provision(source: Path, provision_id: str) -> None:
    _ground_provisions(source, (provision_id,))


def _ground_provisions(source: Path, provision_ids: tuple[str, ...]) -> None:
    room_path = source / "palace" / "submit-score.yaml"
    room = yaml.safe_load(room_path.read_text(encoding="utf-8"))
    room["edges"].extend(
        {
            "relation": "governed_by",
            "target_kind": "provision",
            "target_id": provision_id,
        }
        for provision_id in provision_ids
    )
    room_path.write_text(
        yaml.safe_dump(room, sort_keys=False),
        encoding="utf-8",
    )


def _add_division_fee_row(
    source: Path,
    *,
    suffix: str,
    text: str,
    pinpoint: str | None = None,
) -> None:
    authority_path = source / "authorities" / "division-fee-schedule.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    authority["provisions"].append(
        {
            "provision_id": f"provision.division-fee-{suffix}",
            "authority_id": "authority.division-fee-schedule",
            "pinpoint": pinpoint or f"appendix {suffix}",
            "text": text,
            "text_sha256": sha256(text.encode()).hexdigest(),
            "official_locator": (
                f"https://example.invalid/filing-league/fees#{suffix}"
            ),
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (f"https://example.invalid/filing-league/fees#{suffix}"),
        }
    )
    authority_path.write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )


def _crowd_global_source_candidates(
    source: Path,
    *,
    terms: str = "registration schedule division fee silver eligibility amount",
    count: int = 45,
    in_text: bool = False,
) -> None:
    authority_path = source / "authorities" / "filing-league-handbook.yaml"
    authority = yaml.safe_load(authority_path.read_text(encoding="utf-8"))
    provisions = []
    for index in range(count):
        text = f"{terms} entry crowd {index:02d}" if in_text else None
        provision = {
            "provision_id": f"provision.handbook-crowd-{index:02d}",
            "authority_id": "authority.filing-league-handbook",
            "pinpoint": (
                f"appendix crowd {index:02d}"
                if in_text
                else f"{terms} entry crowd {index:02d}"
            ),
            "official_locator": (
                f"https://example.invalid/filing-league/handbook#crowd-{index:02d}"
            ),
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (
                f"https://example.invalid/filing-league/handbook#crowd-{index:02d}"
            ),
        }
        if text is not None:
            provision["text"] = text
            provision["text_sha256"] = sha256(text.encode()).hexdigest()
        provisions.append(provision)
    authority["provisions"].extend(provisions)
    authority_path.write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )


def _add_exact_locator_scenario(
    source: Path,
    *,
    key: str,
    place: str,
    issue_name: str,
    statement: str,
    authority_kind: str = "practice_direction",
    anchor_count: int = 1,
    competing_statements: tuple[str, ...] = (),
    crowd_count: int = 5,
) -> tuple[str, ...]:
    authority_id = f"authority.{key}-direction"
    provision_ids = tuple(
        f"provision.{key}-direction-{index + 1}"
        for index in range(max(anchor_count, len(competing_statements), 1))
    )
    official_url = f"https://example.invalid/{key}-direction"
    authority = {
        "authority_id": authority_id,
        "provision_id_prefix": f"provision.{key}-direction",
        "authority_kind": authority_kind,
        "title": f"{place} Region Practice Direction",
        "citation": f"Fictional {place} Region Practice Direction, 2026",
        "official_url": official_url,
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": official_url,
        "provisions": [
            {
                "provision_id": provision_id,
                "authority_id": authority_id,
                "pinpoint": f"Part B, paragraph {index + 7}",
                "official_locator": f"{official_url}#paragraph-{index + 7}",
                "as_of_date": "2026-01-01",
                "verified_on": "2026-01-01",
                "verification_status": "verified",
                "official_source": f"{official_url}#paragraph-{index + 7}",
            }
            for index, provision_id in enumerate(provision_ids)
        ],
    }
    (source / "authorities" / f"{key}-direction.yaml").write_text(
        yaml.safe_dump(authority, sort_keys=False),
        encoding="utf-8",
    )

    target_issue_id = f"issue.locator-{key}"
    target_issue = {
        "issue_id": target_issue_id,
        "name": issue_name,
        "scope": f"The fictional {place} procedure represented by this room.",
        "stages": ["locating a fictional procedure"],
        "postures": ["the fictional procedure may apply"],
        "factual_forks": [statement],
        "edges": [
            {
                "relation": "governed_by",
                "target_kind": "provision",
                "target_id": provision_id,
            }
            for provision_id in provision_ids
        ],
        "completeness_items": ["The fictional procedure."],
        "limits": ["This room contains no legal information."],
        "coverage": "reviewed",
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": official_url,
    }
    (source / "palace" / f"locator-{key}.yaml").write_text(
        yaml.safe_dump(target_issue, sort_keys=False),
        encoding="utf-8",
    )

    statements = competing_statements or (statement,)
    for index, proposition_statement in enumerate(statements):
        proposition = {
            "proposition_id": f"proposition.locator-{key}-{index:02d}",
            "statement": proposition_statement,
            "role": "governing",
            "authority_refs": [
                {
                    "authority_id": authority_id,
                    "provision_id": provision_id,
                }
                for provision_id in (
                    provision_ids
                    if not competing_statements
                    else (provision_ids[index],)
                )
            ],
            "issue_ids": [target_issue_id],
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": official_url,
        }
        (source / "propositions" / f"locator-{key}-{index:02d}.yaml").write_text(
            yaml.safe_dump(proposition, sort_keys=False),
            encoding="utf-8",
        )

    for index in range(crowd_count):
        crowd_issue_id = f"issue.aaa-{key}-crowd-{index:02d}"
        crowd_issue = {
            "issue_id": crowd_issue_id,
            "name": f"{issue_name} sample {index}",
            "scope": statement,
            "aliases": [statement],
            "stages": ["locating a fictional procedure"],
            "postures": ["the fictional procedure may apply"],
            "entry_cues": [statement],
            "factual_forks": [f"Synthetic crowd branch {index}."],
            "edges": [
                {
                    "relation": "governed_by",
                    "target_kind": "provision",
                    "target_id": "provision.handbook-3-1",
                }
            ],
            "completeness_items": ["Synthetic crowd coverage."],
            "limits": ["This room contains no legal information."],
            "coverage": "reviewed",
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (
                "https://example.invalid/filing-league/handbook#section-3-1"
            ),
        }
        (source / "palace" / f"aaa-{key}-crowd-{index:02d}.yaml").write_text(
            yaml.safe_dump(crowd_issue, sort_keys=False),
            encoding="utf-8",
        )
        crowd_proposition = {
            "proposition_id": f"proposition.aaa-{key}-crowd-{index:02d}",
            "statement": f"{statement} Synthetic sample {index}.",
            "role": "governing",
            "authority_refs": [
                {
                    "authority_id": "authority.filing-league-handbook",
                    "provision_id": "provision.handbook-3-1",
                }
            ],
            "issue_ids": [crowd_issue_id],
            "as_of_date": "2026-01-01",
            "verified_on": "2026-01-01",
            "verification_status": "verified",
            "official_source": (
                "https://example.invalid/filing-league/handbook#section-3-1"
            ),
        }
        (source / "propositions" / f"aaa-{key}-crowd-{index:02d}.yaml").write_text(
            yaml.safe_dump(crowd_proposition, sort_keys=False),
            encoding="utf-8",
        )
    return provision_ids


def _assert_division_source_selection(
    tmp_path: Path,
    *,
    label: str,
    title: str,
    text: str,
    selected_queries: tuple[str, ...] = (),
    rejected_queries: tuple[str, ...] = (),
) -> None:
    source = _fixture_source(tmp_path, f"source-{label}")
    _add_division_fee_schedule(source, title=title, text=text)
    artifacts = build_release(source, tmp_path / f"release-{label}")
    expectations = (
        *((query, True) for query in selected_queries),
        *((query, False) for query in rejected_queries),
    )

    with Registry.open(artifacts.directory) as registry:
        results = tuple(
            (
                registry.search(query, record_kinds={"provision"}, limit=10),
                search_palace(registry, query, limit=5),
                expected,
            )
            for query, expected in expectations
        )

    promoted_id = "provision.division-fee-silver"
    for ordinary, result, expected in results:
        assert ordinary.hits[5].record_id == promoted_id
        assert ordinary.hits[5].retrieval_score >= (
            ordinary.hits[4].retrieval_score * 0.65
        )
        selected = promoted_id in _source_ids(result)
        assert selected is expected

"""Verify generated families against their committed review predecessors."""

from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure._source_review import validate_source_review_records

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"


def main() -> None:
    records = validate_source_review_records(ROOT, SOURCE)
    details = ", ".join(
        f"{record.family_id}={record.record_kind}"
        f" ({record.accepted_file_count} files; {record.review_digest})"
        for record in records
    )
    print(f"Generated source review records are valid: {details}")


if __name__ == "__main__":
    main()

from __future__ import annotations

from datetime import date

import pytest

from ontario_civil_procedure._numbered_pdf_guidance import (
    structure_numbered_pdf_pages,
)
from ontario_civil_procedure._official_guidance import (
    GuidanceSourceSpec,
    build_guidance_authority,
)
from ontario_civil_procedure.model import VerificationStatus


def test_numbered_pdf_guidance_preserves_sections_and_nested_items() -> None:
    sections = structure_numbered_pdf_pages(
        (
            """
            Practice Direction
            TABLE OF CONTENTS
            Filing Documents ........ 2
            Electronic Filing ........ 3
            ANNEX A ........ 3
            """,
            """
            Practice Direction
            June 20, 2025 2
            Filing Documents
            1. Documents must be filed as directed.
            a) First requirement continues
            on this line.
            i. Nested requirement.
            2022. This year begins a continuation, not a new paragraph.
            """,
            """
            Practice Direction
            June 20, 2025 3
            Electronic Filing
            2. Use the portal for ordinary filings.
            ANNEX A
            Registry contact information.
            """,
        ),
        source_url="https://court.example/practice.pdf",
        title="Practice Direction",
        toc_page_count=1,
        expected_paragraphs=("1", "2"),
        repeated_headers=("June 20, 2025",),
    )

    assert tuple(section.path[-1] for section in sections) == (
        "Filing Documents",
        "Electronic Filing",
        "ANNEX A",
    )
    assert sections[0].fragments == (
        "1. Documents must be filed as directed.",
        "(a) First requirement continues on this line.",
        "(i) Nested requirement. 2022. This year begins a continuation, not a new paragraph.",
    )
    assert sections[0].url.endswith("#page=2")
    assert sections[2].fragments == ("Registry contact information.",)


def test_numbered_pdf_guidance_refuses_a_missing_expected_paragraph() -> None:
    with pytest.raises(ValueError, match=r"missing 2"):
        structure_numbered_pdf_pages(
            (
                "Contents\nFiling Documents ........ 2",
                "Filing Documents\n1. First paragraph.",
            ),
            source_url="https://court.example/practice.pdf",
            title="Practice Direction",
            toc_page_count=1,
            expected_paragraphs=("1", "2"),
        )


def test_numbered_pdf_guidance_reads_spaced_and_wrapped_contents_headings() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "A.  COMPLEX PROCEEDINGS                              2\n"
            "1. Item ............................................ 2",
            "A. COMPLEX\nPROCEEDINGS\n1. Item\nRequired details.",
        ),
        source_url="https://court.example/complex.pdf",
        title="Complex guidelines",
        toc_page_count=1,
        expected_paragraphs=("1",),
    )

    assert sections[0].path == ("Complex guidelines", "A. COMPLEX PROCEEDINGS")
    assert sections[0].fragments == ("1. Item Required details.",)


def test_numbered_pdf_guidance_preserves_parent_text_between_lists() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "Requirements ................................ 2",
            "Requirements.\n"
            "1. The request must address:\n"
            "       its timing and contents.\n"
            "          a. First item continues\n"
            "             on this line.\n"
            "       The request must also address:\n"
            "          a) A second item.\n"
            "2. The Court may direct otherwise.",
        ),
        source_url="https://court.example/guideline.pdf",
        title="Guideline",
        toc_page_count=1,
        expected_paragraphs=("1", "2"),
    )

    assert sections[0].fragments == (
        "1. The request must address: its timing and contents.",
        "(a) First item continues on this line.",
        "The request must also address:",
        "(a) A second item.",
        "2. The Court may direct otherwise.",
    )
    assert sections[0].list_ranges == ((1, 2), (3, 4))
    authority = build_guidance_authority(
        GuidanceSourceSpec(
            key="guideline",
            authority_id="authority.guideline",
            title="Guideline",
            citation="Guideline",
            url="https://court.example/guideline.pdf",
            minimum_records=1,
        ),
        sections,
        verified_on=date(2026, 9, 2),
        verification_status=VerificationStatus.VERIFIED,
    )
    provisions = {item.pinpoint: item for item in authority.provisions}

    assert provisions["1 — list 2 — (a)"].parent_provision_id == (
        provisions["1"].provision_id
    )


def test_numbered_pdf_guidance_separates_footer_notes_and_heading_markers() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "Settlement discussions in proceedings under IRPA ........ 2\n"
            "Certified questions ................................. 2",
            "Settlement discussions in proceedings under IRPA4\n"
            "1. Discuss settlement.\n"
            "Certified questions\n"
            "2. Address certification.\n"
            "4 Initially launched as a pilot.\n"
            "Further footnote detail.",
        ),
        source_url="https://court.example/guideline.pdf",
        title="Guideline",
        toc_page_count=1,
        expected_paragraphs=("1", "2"),
    )

    assert sections[0].path[-1] == "Settlement discussions in proceedings under IRPA"
    assert sections[0].fragments == (
        "1. Discuss settlement.",
        "[4] Initially launched as a pilot. Further footnote detail.",
    )
    assert sections[1].fragments == ("2. Address certification.",)


def test_numbered_pdf_guidance_restarts_hierarchy_for_a_later_list() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "Electronic filing ........................... 2",
            "Electronic filing\n"
            "1. Documents may be delivered:\n"
            "          i. by the portal;\n"
            "          ii. by email;\n"
            "          iii. in person; or\n"
            "          iv. as the Registry authorizes.\n"
            "       Additional formatting requirements apply:\n"
            "          a. use searchable PDF files; and\n"
            "          b. include bookmarks.",
        ),
        source_url="https://court.example/guideline.pdf",
        title="Guideline",
        toc_page_count=1,
        expected_paragraphs=("1",),
    )
    authority = build_guidance_authority(
        GuidanceSourceSpec(
            key="guideline",
            authority_id="authority.guideline",
            title="Guideline",
            citation="Guideline",
            url="https://court.example/guideline.pdf",
            minimum_records=1,
        ),
        sections,
        verified_on=date(2026, 9, 2),
        verification_status=VerificationStatus.VERIFIED,
    )
    provisions = {item.pinpoint: item for item in authority.provisions}

    assert provisions["1 — (a)"].parent_provision_id == provisions["1"].provision_id
    assert provisions["1 — (b)"].parent_provision_id == provisions["1"].provision_id


def test_numbered_pdf_guidance_keeps_a_mid_sequence_wrap_in_parent_text() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "Electronic filing ........................... 2",
            "Electronic filing\n"
            "1. Email is accepted only when (i) directed, (ii) confidential, (iii) a notice permits it, or\n"
            "       iv) the Registry authorizes it.",
        ),
        source_url="https://court.example/guideline.pdf",
        title="Guideline",
        toc_page_count=1,
        expected_paragraphs=("1",),
    )

    assert sections[0].fragments == (
        "1. Email is accepted only when (i) directed, (ii) confidential, (iii) a notice permits it, or "
        "iv) the Registry authorizes it.",
    )
    assert sections[0].list_ranges == ()


def test_numbered_pdf_guidance_does_not_split_a_compacted_inline_list() -> None:
    sections = structure_numbered_pdf_pages(
        (
            "Target dates ............................... 2",
            "Target dates\n"
            "1. The dates are:\n"
            "       a. reports in June, (b) responses in July and, (c) replies in August.",
        ),
        source_url="https://court.example/guideline.pdf",
        title="Guideline",
        toc_page_count=1,
        expected_paragraphs=("1",),
    )

    assert sections[0].fragments == (
        "1. The dates are: a. reports in June, (b) responses in July and, (c) replies in August.",
    )
    assert sections[0].list_ranges == ()

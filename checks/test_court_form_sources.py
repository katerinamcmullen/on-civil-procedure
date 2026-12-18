from __future__ import annotations

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    TextStringObject,
)

from ontario_civil_procedure._court_forms import (
    CourtFormDownload,
    CourtFormRow,
    chunk_court_form_items,
    extract_court_form,
    extract_pdf_choice_items,
    parse_court_form_catalog,
    parse_linked_court_form_page,
    parse_untabled_court_form_page,
    preferred_form_download,
)


def test_standard_catalogue_rows_and_visible_docx_text_are_preserved() -> None:
    html = """
    <table>
      <tr>
        <th>Form Number</th><th>Form Title</th><th>Version Date</th>
        <th>Effective Date</th><th>HTML/PDF Form</th><th>MS Word Form</th>
      </tr>
      <tr class="notyeteffective">
        <td>7A</td><td>Notice of Required Affidavit</td><td>May 1, 2025</td>
        <td>Oct. 6, 2025</td><td>NA</td>
        <td><a href="/forms/7a.docx">Word</a></td>
      </tr>
    </table>
    """
    rows = parse_court_form_catalog(
        html,
        source_url="https://ontariocourtforms.on.ca/en/example/",
    )

    assert len(rows) == 1
    assert rows[0].number == "7A"
    assert rows[0].future is True
    assert rows[0].effective_date is not None
    assert rows[0].effective_date.isoformat() == "2025-10-06"
    assert rows[0].effective_until is None
    download = preferred_form_download(rows[0].downloads)
    assert download.url == "https://ontariocourtforms.on.ca/forms/7a.docx"

    document = BytesIO()
    with ZipFile(document, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "word/document.xml",
            """
            <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
              <w:body>
                <w:p><w:r><w:t>NOTICE OF REQUIRED AFFIDAVIT</w:t></w:r></w:p>
                <w:p><w:r><w:instrText> FORMCHECKBOX </w:instrText></w:r>
                  <w:r><w:t> affidavit is attached</w:t></w:r></w:p>
              </w:body>
            </w:document>
            """,
        )
        archive.writestr(
            "word/footnotes.xml",
            """
            <w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
              <w:footnote w:id="1"><w:p><w:r><w:t>File proof of service.</w:t></w:r></w:p></w:footnote>
            </w:footnotes>
            """,
        )

    extracted = extract_court_form(download, document.getvalue())

    assert extracted.items == (
        "NOTICE OF REQUIRED AFFIDAVIT",
        "[ ] affidavit is attached",
        "File proof of service.",
    )
    assert len(extracted.source_sha256) == 64

    parts = chunk_court_form_items(extracted.items, max_chars=30)
    assert parts == (
        "NOTICE OF REQUIRED AFFIDAVIT",
        "[ ] affidavit is attached",
        "File proof of service.",
    )
    assert "\n".join(parts) == "\n".join(extracted.items)


def test_catalogue_effective_periods_preserve_both_dates() -> None:
    html = """
    <table>
      <tr>
        <th>Form Number</th><th>Form Title</th><th>Version Date</th>
        <th>Effective Date</th><th>HTML/PDF Form</th><th>MS Word Form</th>
      </tr>
      <tr>
        <td>21</td><td>Financial Guarantee Bond</td><td>Nov. 1, 2025</td>
        <td>Nov. 1, 2025 to Jan. 1, 2026</td><td>NA</td>
        <td><a href="/forms/21.docx">Word</a></td>
      </tr>
    </table>
    """

    row = parse_court_form_catalog(
        html,
        source_url="https://ontariocourtforms.on.ca/en/construction/",
    )[0]

    assert row.effective_date is not None
    assert row.effective_date.isoformat() == "2025-11-01"
    assert row.effective_until is not None
    assert row.effective_until.isoformat() == "2026-01-01"


def test_only_an_identified_catalogue_row_may_omit_its_direct_download() -> None:
    html = """
    <table><tr>
      <th>Form Number</th><th>Form Title</th><th>Version Date</th>
      <th>Effective Date</th><th>HTML/PDF Form</th><th>MS Word Form</th>
    </tr><tr>
      <td>17 &amp; 18A1</td><td>Combined form</td><td>May 27, 2024</td>
      <td>May 27, 2024</td><td>NA</td><td>NA</td>
    </tr></table>
    """

    with pytest.raises(ValueError, match="no official download"):
        parse_court_form_catalog(html, source_url="https://example.test/forms/")

    rows = parse_court_form_catalog(
        html,
        source_url="https://example.test/forms/",
        allowed_missing_download_numbers=("17 & 18A1",),
    )
    assert rows[0].downloads == ()


def test_reviewed_text_recovers_an_official_pdf_without_a_text_layer() -> None:
    document = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(document)

    extracted = extract_court_form(
        CourtFormDownload("PDF", "https://example.test/form.pdf"),
        document.getvalue(),
        reviewed_text="FORM 2\nApplication for Trustee Licence",
    )

    assert extracted.items == (
        "FORM 2",
        "Application for Trustee Licence",
    )


def test_visible_xfa_form_text_is_extracted_without_hidden_field_content() -> None:
    template = b"""
    <template xmlns="http://www.xfa.org/schema/xfa-template/3.3/"
              xmlns:h="http://www.w3.org/1999/xhtml">
      <field><caption><value><text>Region</text></value></caption></field>
      <field presence="hidden"><caption><value><text>dummy text</text></value></caption></field>
      <draw><value><exData contentType="text/html"><h:body>
        <h:p>COMBINED FORM 17 AND FORM 18-A1</h:p>
        <h:p>Is counsel retained?</h:p>
      </h:body></exData></value></draw>
    </template>
    """
    template_stream = DecodedStreamObject()
    template_stream.set_data(template)
    document = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(
        DictionaryObject(
            {
                NameObject("/XFA"): ArrayObject(
                    (TextStringObject("template"), writer._add_object(template_stream))
                )
            }
        )
    )
    writer.write(document)

    extracted = extract_court_form(
        CourtFormDownload("PDF", "https://example.test/form.pdf"),
        document.getvalue(),
    )

    assert extracted.items == (
        "Region",
        "COMBINED FORM 17 AND FORM 18-A1",
        "Is counsel retained?",
    )


def test_fillable_pdf_choices_outside_the_text_layer_are_preserved() -> None:
    document = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    choice = writer._add_object(
        DictionaryObject(
            {
                NameObject("/FT"): NameObject("/Ch"),
                NameObject("/T"): TextStringObject("Internal court field"),
                NameObject("/TU"): TextStringObject("Courthouse"),
                NameObject("/Opt"): ArrayObject(
                    (
                        TextStringObject("Please select"),
                        TextStringObject("Ottawa"),
                        ArrayObject(
                            (
                                TextStringObject("TOR"),
                                TextStringObject("Toronto (10 Armoury St.)"),
                            )
                        ),
                    )
                ),
            }
        )
    )
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(
        DictionaryObject({NameObject("/Fields"): ArrayObject((choice,))})
    )
    writer.write(document)

    assert extract_pdf_choice_items(document.getvalue()) == (
        "Courthouse options: Please select, Ottawa, Toronto (10 Armoury St.)",
    )


def test_linked_form_page_requires_exact_identity_note_and_download() -> None:
    row = parse_linked_court_form_page(
        """
        <main><h1>Rules &amp; Forms – Criminal</h1>
          <h3>JPT Form: Pre-Trial Conference Form</h3>
          <p>Effective May 27, 2024 (updated October 10, 2024).</p>
          <a href="/scj/files/forms/jpt.pdf">Download Form</a>
        </main>
        """,
        source_url="https://www.ontariocourts.ca/scj/criminal/",
        expected_page_title="Rules & Forms – Criminal",
        expected_section_title="JPT Form: Pre-Trial Conference Form",
        expected_effective_note=(
            "Effective May 27, 2024 (updated October 10, 2024)."
        ),
        row=CourtFormRow(
            number="17 & 18A1",
            title="Combined Form 17 and Form 18-A1",
            version_date=None,
            effective_date=None,
            effective_until=None,
            effective_note="Effective May 27, 2024",
            downloads=(
                CourtFormDownload(
                    "PDF", "https://www.ontariocourts.ca/scj/files/forms/jpt.pdf"
                ),
            ),
            future=False,
        ),
    )[0]

    assert row.number == "17 & 18A1"


def test_untabled_official_form_page_preserves_downloads_without_a_date() -> None:
    rows = parse_untabled_court_form_page(
        """
        <div id="main">
          <h1>Access to Exhibits</h1>
          <a href="/forms/exhibits.pdf" title="Request Form - Access to Exhibits">PDF</a>
          <a href="/forms/exhibits.docx" title="Request Form - Access to Exhibits">Word</a>
          <a href="https://example.invalid/help">Unrelated help</a>
        </div>
        """,
        source_url="https://ontariocourtforms.on.ca/en/access-to-exhibits/",
        expected_page_title="Access to Exhibits",
        expected_form_title="Request Form - Access to Exhibits",
    )

    assert len(rows) == 1
    assert rows[0].version_date is None
    assert rows[0].effective_date is None
    assert tuple(item.format for item in rows[0].downloads) == (
        "PDF",
        "Microsoft Word",
    )

from __future__ import annotations

from ontario_civil_procedure._insolvency_forms import (
    parse_bankruptcy_request_documents,
    parse_commercial_documents,
    parse_osb_form_catalog,
    parse_osb_standalone_form,
)


def test_osb_parser_selects_only_current_table_and_preserves_estate_scope() -> None:
    rows = parse_osb_form_catalog(
        """
        <table>
          <caption>Forms for person to which the 2009 amendments apply</caption>
          <tr><th>Form</th><th>PDF</th><th>Description</th></tr>
          <tr><td><a href="/form-31">Form 31</a></td>
              <td><a href="/form-31.pdf">31 PDF</a></td><td>Proof of Claim</td></tr>
          <tr><td><a href="/form-65-old">Form 65</a></td>
              <td><a href="/form-65-old.pdf">65 PDF</a></td>
              <td>Income statement (for estates filed before September 16, 2024)</td></tr>
          <tr><td><a href="/form-65-new">Form 65</a></td>
              <td><a href="/form-65-new.pdf">65 PDF</a></td><td>Income statement</td></tr>
          <tr><td><a href="/form-78-old">Form 78</a></td>
              <td><a href="/form-78-old.pdf">78 PDF</a></td>
              <td>Corporate affairs (for estates filed before September 16, 2024)</td></tr>
          <tr><td><a href="/form-78-new">Form 78</a></td>
              <td><a href="/form-78-new.pdf">78 PDF</a></td><td>Corporate affairs</td></tr>
          <tr><td><a href="/form-79-old">Form 79</a></td>
              <td><a href="/form-79-old.pdf">79 PDF</a></td>
              <td>Individual affairs (for estates filed before September 16, 2024)</td></tr>
          <tr><td><a href="/form-79-new">Form 79</a></td>
              <td><a href="/form-79-new.pdf">79 PDF</a></td><td>Individual affairs</td></tr>
        </table>
        <table>
          <caption>Forms for person to which the 2009 amendments do not apply</caption>
          <tr><th>Form</th><th>PDF</th><th>Description</th></tr>
          <tr><td><a href="/legacy">Form 1</a></td>
              <td><a href="/legacy.pdf">PDF</a></td><td>Legacy</td></tr>
        </table>
        """,
        source_url="https://ised-isde.canada.ca/osb/forms",
    )

    assert len(rows) == 7
    assert rows[0].number == "31"
    assert rows[0].estate_scope == "Estates filed on or after September 16, 2024"
    assert rows[1].estate_scope == "Estates filed before September 16, 2024"
    assert all(row.title != "Legacy" for row in rows)


def test_commercial_page_is_bounded_by_categories_and_counts() -> None:
    categories = {
        "Request Forms": ("One", "Two", "Three"),
        "Trial Hearing Requirements Checklist": ("Checklist",),
        "Model Orders": tuple(f"Order {index}" for index in range(1, 11)),
        "Guide Concerning Commercial List E-Service": ("Guide",),
    }
    sections = "".join(
        f"<h3>{category}</h3><ul>"
        + "".join(
            f'<li><a href="/{title.replace(" ", "-").lower()}'
            f'{".pdf" if title == "Guide" else ".docx"}">{title}</a></li>'
            for title in titles
        )
        + "</ul>"
        for category, titles in categories.items()
    )
    documents = parse_commercial_documents(
        f"<main><h1>Commercial List Forms and Model Orders</h1>{sections}</main>",
        source_url="https://www.ontariocourts.ca/scj/commercial/",
    )

    assert len(documents) == 15
    assert documents[-1].title == "Guide"
    assert documents[-1].download.format == "PDF"


def test_bankruptcy_request_parser_unwraps_office_viewer_links() -> None:
    documents = parse_bankruptcy_request_documents(
        """
        <a href="https://view.officeapps.live.com/op/view.aspx?src=https%3A%2F%2Fwww.ontariocourts.ca%2Fscj%2Ffiles%2Fforms%2Fto%2Fbankruptcy-request-EN.docx">
          Toronto Bankruptcy Request Form
        </a>
        <a href="/scj/files/forms/to/special-appointment-request-form-EN.docx">
          Special Appointment Request Form
        </a>
        """,
        source_url="https://www.ontariocourts.ca/scj/practice/",
    )

    assert tuple(item.title for item in documents) == (
        "Toronto Bankruptcy Request Form",
        "Special Appointment Request Form",
    )
    assert documents[0].download.url.endswith("bankruptcy-request-EN.docx")


def test_standalone_osb_form_prefers_word_when_both_formats_are_official() -> None:
    row = parse_osb_standalone_form(
        """
        <h1 id="wb-cont">Remittance Advice Form—RA1</h1>
        <a href="/ra1.pdf">Remittance Advice Form-RA1 (PDF)</a>
        <a href="/ra1.docx">Remittance Advice Form-RA1 (Word)</a>
        """,
        source_url="https://ised-isde.canada.ca/osb/ra1",
        expected_title="Remittance Advice Form—RA1",
        number="RA1",
        title="Remittance Advice Form-RA1",
        estate_scope="Current remittances",
        expected_downloads=2,
    )

    assert row.download.format == "Microsoft Word"
    assert row.download.url == "https://ised-isde.canada.ca/ra1.docx"

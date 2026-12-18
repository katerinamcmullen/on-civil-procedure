from __future__ import annotations

from ontario_civil_procedure._federal_court_forms import (
    parse_fca_administrative_form_catalog,
    parse_federal_court_form_catalog,
    parse_federal_courts_scheduled_forms,
)


def test_catalog_preserves_paused_rows_and_only_document_downloads() -> None:
    rows = parse_federal_court_form_catalog(
        """
        <h1>Forms</h1>
        <table>
          <tr><th>Category Order</th><th>Category</th><th>SubCategory</th>
              <th>SubCategory Order</th><th>Title</th><th>Form Number</th>
              <th>Format</th></tr>
          <tr><td>0</td><td>Study Permit Pilot — PAUSED AS OF JUNE 30, 2025</td>
              <td>0</td><td></td><td>Simplified Submissions</td><td>N/A</td>
              <td><a href="/forms/submissions.pdf">PDF (fillable)</a></td></tr>
          <tr><td>0</td><td>Federal Courts Immigration and Refugee Protection Rules</td>
              <td>0</td><td></td><td>Application for Leave</td><td>IR-1</td>
              <td><a href="/en/ir-1">Form IR-1</a>
                  <a href="/forms/ir-1.rtf">RTF</a></td></tr>
          <tr><td>3</td><td>PART 3 - Rules Applicable to All Proceedings</td>
              <td>1</td><td>Affidavits</td><td>Affidavit</td><td>80A</td>
              <td><a href="/forms/80A.rtf">RTF</a></td></tr>
          <tr><td>4</td><td>PART 4 - Actions</td><td>10</td><td>Actions Forms</td>
              <td>Statement of Claim (Section 48)</td>
              <td>Statement of Claim (Section 48)</td>
              <td><a href="/forms/Statement of Claim (Section 48).rtf">RTF</a></td></tr>
        </table>
        """,
        source_url="https://www.fct-cf.ca/en/online-access/forms",
    )

    assert len(rows) == 4
    assert rows[0].paused
    assert len(rows[1].downloads) == 1
    assert rows[1].downloads[0].format == "RTF"
    assert rows[1].downloads[0].url == "https://www.fct-cf.ca/forms/ir-1.rtf"
    assert rows[2].number == "80A"
    assert rows[3].number == "Statement of Claim (Section 48)"
    assert "%20" in rows[3].downloads[0].url


def test_rules_schedule_preserves_origins_and_repealed_forms() -> None:
    forms = parse_federal_courts_scheduled_forms(
        b"""
        <Regulation>
          <Schedule><FormGroup><ScheduleFormHeading>
            <Label>FORM 80A</Label><OriginatingRef>Rule 80</OriginatingRef>
            <TitleText>Affidavit</TitleText>
          </ScheduleFormHeading></FormGroup></Schedule>
          <Schedule><FormGroup><ScheduleFormHeading>
            <Label>FORM 337.1</Label><OriginatingRef>Rule 337.1</OriginatingRef>
            <TitleText>Notice of Appeal</TitleText>
          </ScheduleFormHeading></FormGroup></Schedule>
          <Schedule><FormGroup><ScheduleFormHeading>
            <Label>FORM 425A</Label><OriginatingRef>Rules 425 and 437</OriginatingRef>
            <TitleText>Writ of Seizure and Sale</TitleText>
          </ScheduleFormHeading></FormGroup></Schedule>
          <Schedule><FormGroup><ScheduleFormHeading><Label>FORM 71</Label>
          </ScheduleFormHeading><Provision><Text><Repealed>[Repealed]</Repealed>
          </Text></Provision></FormGroup></Schedule>
        </Regulation>
        """
    )

    by_number = {item.number: item for item in forms}
    assert by_number["80A"].title == "Affidavit"
    assert by_number["337.1"].rule_numbers == ("337.1",)
    assert by_number["425A"].rule_numbers == ("425", "437")
    assert by_number["71"].repealed
    assert by_number["71"].title is None


def test_immigration_rules_schedule_derives_inline_form_and_rule_refs() -> None:
    forms = parse_federal_courts_scheduled_forms(
        b"""
        <Regulation>
          <Schedule>
            <FormGroup><ScheduleFormHeading>
              <TitleText>Form IR-1 (Rule 5)</TitleText>
            </ScheduleFormHeading></FormGroup>
            <FormGroup><ScheduleFormHeading>
              <TitleText>Form IR-3 (Subrule 9(1))</TitleText>
            </ScheduleFormHeading></FormGroup>
            <FormGroup><ScheduleFormHeading>
              <TitleText>Form IR-5 (Subrules 8.1(1) and (2))</TitleText>
            </ScheduleFormHeading></FormGroup>
          </Schedule>
        </Regulation>
        """
    )

    assert tuple((item.number, item.rule_numbers) for item in forms) == (
        ("IR-1", ("5",)),
        ("IR-3", ("9",)),
        ("IR-5", ("8.1",)),
    )


def test_fca_catalog_finds_unnumbered_administrative_form() -> None:
    forms = parse_fca_administrative_form_catalog(
        """
        <main>
          <h1>Forms</h1>
          <table>
            <tr><th>Title</th><th>Number</th></tr>
            <tr><td>Notice of appeal</td><td><a href="/337.rtf">Form 337</a></td></tr>
          </table>
          <table>
            <tr><th>Title</th><th>Number</th></tr>
            <tr><td>Request for an audio recording</td>
                <td><a href="/forms/audio request.pdf">Form</a></td></tr>
          </table>
        </main>
        """,
        source_url="https://www.fca-caf.ca/en/pages/forms",
    )

    assert len(forms) == 1
    assert forms[0].title == "Request for an audio recording"
    assert forms[0].download.format == "PDF"
    assert forms[0].download.url == (
        "https://www.fca-caf.ca/forms/audio%20request.pdf"
    )

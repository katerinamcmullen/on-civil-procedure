from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml

from ontario_civil_procedure import _justice_laws_update as updater
from ontario_civil_procedure import compile_release
from ontario_civil_procedure._source_fetch import SourceSnapshot
from ontario_civil_procedure.model import AuthorityKind

INDEX_URL = "https://laws-lois.justice.gc.ca/eng/acts/F-1/"
XML_URL = "https://laws-lois.justice.gc.ca/eng/XML/F-1.xml"


def test_justice_laws_update_compiles_irregular_current_structure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    family = updater.JusticeLawsFamily(
        name="fixture federal legislation",
        default_source_root=tmp_path,
        manifest_path="manifests/sources.json",
        sources=(
            updater.justice_laws_source(
                "fixture",
                "Fixture Act",
                "S.C. 2002, c. 1",
                INDEX_URL,
                XML_URL,
                authority_kind=AuthorityKind.STATUTE,
            ),
        ),
    )
    snapshots = (
        _snapshot(
            INDEX_URL,
            """
            <p id="assentedDate">
              Act current to 2026-06-21 and last amended on 2026-06-20.
            </p>
            <a href="page-9.html#h-123">
              <span class="scheduleLabel">TARIFF B</span>
            </a>
            """,
        ),
        _snapshot(XML_URL, _XML),
    )
    monkeypatch.setattr(updater, "_fetch_sources", lambda family: snapshots)

    result = updater.run_justice_laws_update(
        family,
        [
            "--source-root",
            str(tmp_path),
            "--verified-on",
            "2026-08-31",
            "--write",
        ],
    )
    (tmp_path / "release.yaml").write_text(
        """\
schema_version: '1'
release_id: release.fixture-justice-laws
title: Fixture Justice Laws release
description: Synthetic records for compilation checks.
jurisdiction: Fictional
content_kind: synthetic
created_on: '2026-08-31'
""",
        encoding="utf-8",
    )

    release = compile_release(tmp_path)
    authority = release.authorities[0]
    provisions = {item.provision_id: item for item in authority.provisions}

    assert result == 0
    assert authority.citation == "S.C. 2002, c. 1"
    assert authority.currency_date is not None
    assert authority.currency_date.isoformat() == "2026-06-21"
    assert authority.last_amendment == "2026-06-20"

    definition_id = "provision.fixture.section-2.definition-filing-day"
    assert provisions[definition_id].text == (
        "filing day means\n(a) Monday, or\n(b) Tuesday,\nas applicable."
    )
    assert provisions[f"{definition_id}.paragraph-a"].parent_provision_id == (
        definition_id
    )
    assert provisions[f"{definition_id}.paragraph-a"].pinpoint == (
        "section 2, definition of “filing day”, paragraph (a)"
    )
    assert provisions["provision.fixture.section-2"].heading == "Interpretation"

    subparagraph_id = "provision.fixture.section-3.paragraph-a.subparagraph-i"
    assert provisions[subparagraph_id].text == (
        "(i) the first category\n(A) the first item,\nand also\n(B) the second item."
    )
    assert provisions[f"{subparagraph_id}.clause-b"].parent_provision_id == (
        subparagraph_id
    )

    subsection_id = "provision.fixture.section-4.subsection-2"
    assert provisions[f"{subsection_id}.paragraph-a"].parent_provision_id == (
        subsection_id
    )
    assert provisions[f"{subsection_id}.paragraph-b"].pinpoint == (
        "section 4 (2), paragraph (b)"
    )

    repeated = tuple(
        item
        for item in authority.provisions
        if item.parent_provision_id == "provision.fixture.section-5"
    )
    assert tuple(item.provision_id for item in repeated) == (
        "provision.fixture.section-5.paragraph-e",
        "provision.fixture.section-5.paragraph-e-2",
    )
    assert tuple(item.text for item in repeated) == (
        "(e) the first item;",
        "(e) the second item.",
    )

    schedule_form = provisions["provision.fixture.schedule.form-1"]
    assert schedule_form.parent_provision_id == "provision.fixture.schedule"
    assert schedule_form.pinpoint == "Schedule, Form 1"
    assert schedule_form.heading == "Initial Notice"
    assert (schedule_form.text or "").count("Details") == 1
    assert provisions["provision.fixture.form-2"].pinpoint == "Form 2"
    assert provisions["provision.fixture.form-80a"].pinpoint == "Form 80A"
    assert provisions["provision.fixture.form-80b"].pinpoint == "Form 80B"
    assert provisions["provision.fixture.form-337-1"].pinpoint == "Form 337.1"
    immigration_form = provisions["provision.fixture.schedule-6.form-ir-1"]
    assert immigration_form.pinpoint == "Schedule, Form IR-1"
    assert immigration_form.heading == "Form IR-1 (Rule 5)"
    statutory_form = provisions["provision.fixture.schedule-7"]
    assert statutory_form.pinpoint == "Schedule 7"
    assert "STATEMENT OF CLAIM" in (statutory_form.text or "")
    assert str(statutory_form.official_locator) == INDEX_URL
    tariff = provisions["provision.fixture.tariff-b"]
    tariff_section = provisions["provision.fixture.tariff-b.section-1"]
    tariff_subsection = provisions[
        "provision.fixture.tariff-b.section-1.subsection-1"
    ]
    tariff_table = provisions[
        "provision.fixture.tariff-b.section-1.subsection-1.table-1"
    ]
    tariff_item = provisions[
        "provision.fixture.tariff-b.section-1.subsection-1.table-1.item-1"
    ]
    assert tariff.pinpoint == "Tariff B"
    assert str(tariff.official_locator) == f"{INDEX_URL}page-9.html#h-123"
    assert tariff_section.parent_provision_id == tariff.provision_id
    assert tariff_section.pinpoint == "Tariff B, section 1"
    assert tariff_section.heading == "Bill of costs"
    assert tariff_subsection.parent_provision_id == tariff_section.provision_id
    assert tariff_subsection.pinpoint == "Tariff B, section 1 (1)"
    assert tariff_table.parent_provision_id == tariff_subsection.provision_id
    assert tariff_table.pinpoint == "Tariff B, section 1 (1), Table 1"
    assert tariff_table.heading == "Actions"
    assert tariff_item.parent_provision_id == tariff_table.provision_id
    assert tariff_item.pinpoint == "Tariff B, section 1 (1), Table 1, item 1"
    assert tariff_item.text == (
        "Item 1 | Assessable Service: Prepare a claim | "
        "Column 1: 1–3 | Column 2: 4–6 | Column 3: 7–9"
    )
    assert all(
        "historical transition" not in (item.text or "").casefold()
        and "prospective text" not in (item.text or "").casefold()
        for item in authority.provisions
    )


def test_justice_laws_accepts_a_revised_statute_citation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    family = updater.JusticeLawsFamily(
        name="fixture revised statute",
        default_source_root=tmp_path,
        manifest_path="manifests/sources.json",
        sources=(
            updater.justice_laws_source(
                "fixture",
                "Fixture Act",
                "R.S.C., 1985, c. 31 (4th Supp.)",
                INDEX_URL,
                XML_URL,
                authority_kind=AuthorityKind.STATUTE,
            ),
        ),
    )
    revised_xml = (
        _XML.replace(
            "<AnnualStatuteId>",
            '<AnnualStatuteId revised-statute="yes">',
            1,
        )
        .replace(
            "<AnnualStatuteNumber>1</AnnualStatuteNumber>",
            "<AnnualStatuteNumber>31 (4th Supp.)</AnnualStatuteNumber>",
            1,
        )
        .replace("<YYYY>2002</YYYY>", "<YYYY>1985</YYYY>", 1)
    )
    monkeypatch.setattr(
        updater,
        "_fetch_sources",
        lambda family: (
            _snapshot(
                INDEX_URL,
                "<p id='assentedDate'>Act current to 2026-06-21 "
                "and last amended on 2026-06-20.</p>",
            ),
            _snapshot(XML_URL, revised_xml),
        ),
    )

    result = updater.run_justice_laws_update(
        family,
        [
            "--source-root",
            str(tmp_path),
            "--verified-on",
            "2026-09-02",
            "--write",
        ],
    )

    authority = yaml.safe_load(
        (tmp_path / "authorities" / "fixture.yaml").read_text(encoding="utf-8")
    )
    assert result == 0
    assert authority["citation"] == "R.S.C., 1985, c. 31 (4th Supp.)"


def test_justice_laws_accepts_a_regulations_short_title_and_rule_prefixes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    family = updater.JusticeLawsFamily(
        name="fixture federal regulations",
        default_source_root=tmp_path,
        manifest_path="manifests/sources.json",
        sources=(
            updater.justice_laws_source(
                "fixture-regulations",
                "Fixture Regulations",
                "SOR/2000-1",
                INDEX_URL,
                XML_URL,
                authority_kind=AuthorityKind.RULES,
                root_kind="rule",
                rule_query_prefixes=("fixture federal",),
            ),
        ),
    )
    monkeypatch.setattr(
        updater,
        "_fetch_sources",
        lambda family: (
            _snapshot(
                INDEX_URL,
                "<p id='assentedDate'>Regulations are current to 2026-06-21 "
                "and last amended on 2026-06-20.</p>",
            ),
            _snapshot(XML_URL, _REGULATION_XML),
        ),
    )

    result = updater.run_justice_laws_update(
        family,
        [
            "--source-root",
            str(tmp_path),
            "--verified-on",
            "2026-09-02",
            "--write",
        ],
    )

    authority = yaml.safe_load(
        (tmp_path / "authorities" / "fixture-regulations.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert result == 0
    assert authority["title"] == "Fixture Regulations"
    assert authority["rule_query_prefixes"] == ["fixture federal"]


def test_justice_laws_update_can_publish_a_bounded_procedural_extract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    family = updater.JusticeLawsFamily(
        name="fixture procedural extract",
        default_source_root=tmp_path,
        manifest_path="manifests/sources.json",
        sources=(
            updater.justice_laws_source(
                "fixture-procedure",
                "Fixture Act",
                "S.C. 2002, c. 1",
                INDEX_URL,
                XML_URL,
                authority_kind=AuthorityKind.STATUTE,
                included_root_pinpoints=("section 2", "section 4"),
                record_title="Fixture Act — procedure provisions",
            ),
        ),
    )
    monkeypatch.setattr(
        updater,
        "_fetch_sources",
        lambda family: (
            _snapshot(
                INDEX_URL,
                "<p id='assentedDate'>Act current to 2026-06-21 "
                "and last amended on 2026-06-20.</p>",
            ),
            _snapshot(XML_URL, _XML),
        ),
    )

    result = updater.run_justice_laws_update(
        family,
        [
            "--source-root",
            str(tmp_path),
            "--verified-on",
            "2026-09-02",
            "--write",
        ],
    )

    authority = yaml.safe_load(
        (tmp_path / "authorities" / "fixture-procedure.yaml").read_text(
            encoding="utf-8"
        )
    )
    manifest = yaml.safe_load(
        (tmp_path / "manifests" / "sources.json").read_text(encoding="utf-8")
    )
    assert result == 0
    assert authority["title"] == "Fixture Act — procedure provisions"
    assert tuple(
        provision["pinpoint"]
        for provision in authority["provisions"]
        if "parent_provision_id" not in provision
    ) == ("section 2", "section 4")
    assert any(
        provision["pinpoint"]
        == "section 2, definition of “filing day”, paragraph (a)"
        for provision in authority["provisions"]
    )
    assert manifest["sources"][0]["included_root_pinpoints"] == [
        "section 2",
        "section 4",
    ]


_REGULATION_XML = """
<Regulation xmlns:lims="http://justice.gc.ca/lims"
            lims:lastAmendedDate="2026-06-20">
  <Identification>
    <InstrumentNumber>SOR/2000-1</InstrumentNumber>
    <ShortTitle>Fixture Regulations</ShortTitle>
    <LongTitle>Regulations Respecting a Fixture</LongTitle>
  </Identification>
  <Body>
    <Section><Label>1</Label><Text>These Regulations apply.</Text></Section>
  </Body>
</Regulation>
"""


def _snapshot(url: str, value: str) -> SourceSnapshot:
    encoded = value.encode()
    digest = hashlib.sha256(encoded).hexdigest()
    return SourceSnapshot(
        requested_url=url,
        redirect_urls=(),
        final_url=url,
        raw_sha256=digest,
        raw_byte_length=len(encoded),
        content_type="text/html" if url == INDEX_URL else "text/xml",
        text_sha256=digest,
        text=value,
    )


_XML = """
<Statute xmlns:lims="http://justice.gc.ca/lims"
         lims:lastAmendedDate="2026-06-20">
  <Identification>
    <ShortTitle>Fixture Act</ShortTitle>
    <Chapter>
      <ConsolidatedNumber official="no">F-1</ConsolidatedNumber>
      <AnnualStatuteId>
        <AnnualStatuteNumber>1</AnnualStatuteNumber>
        <YYYY>2002</YYYY>
      </AnnualStatuteId>
    </Chapter>
  </Identification>
  <Body>
    <Section>
      <MarginalNote>Interpretation</MarginalNote>
      <Label>2</Label>
      <Text>The definitions in this section apply.</Text>
      <Definition>
        <Text><DefinedTermEn>filing day</DefinedTermEn> means</Text>
        <Paragraph><Label>(a)</Label><Text>Monday, or</Text></Paragraph>
        <Paragraph><Label>(b)</Label><Text>Tuesday,</Text></Paragraph>
        <ContinuedDefinition><Text>as applicable.</Text></ContinuedDefinition>
      </Definition>
    </Section>
    <Section>
      <Label>3</Label>
      <Paragraph>
        <Label>(a)</Label><Text>including</Text>
        <Subparagraph>
          <Label>(i)</Label><Text>the first category</Text>
          <Clause><Label>(A)</Label><Text>the first item,</Text></Clause>
        </Subparagraph>
        <Subparagraph>
          <Label></Label><Text>and also</Text>
          <Clause><Label>(B)</Label><Text>the second item.</Text></Clause>
        </Subparagraph>
      </Paragraph>
    </Section>
    <Section>
      <Label>4</Label>
      <Subsection>
        <Label>(2)</Label>
        <Text>In this section, infrastructure means a system including:</Text>
        <Definition>
          <Paragraph><Label>(a)</Label><Text>transportation;</Text></Paragraph>
          <Paragraph><Label>(b)</Label><Text>communications.</Text></Paragraph>
        </Definition>
      </Subsection>
    </Section>
    <Section>
      <Label>5</Label>
      <Paragraph><Label>(e)</Label><Text>the first item;</Text></Paragraph>
      <Paragraph><Label>(e)</Label><Text>the second item.</Text></Paragraph>
    </Section>
  </Body>
  <Schedule>
    <ScheduleFormHeading><TitleText>SCHEDULE</TitleText></ScheduleFormHeading>
    <FormGroup>
      <ScheduleFormHeading>
        <Label>FORM 1</Label><TitleText>Initial Notice</TitleText>
      </ScheduleFormHeading>
      <Heading><Label>PART 1</Label><TitleText>Details</TitleText></Heading>
      <Provision><Label>1</Label><Text>Name:</Text></Provision>
    </FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading>
      <Label>FORM 2</Label><TitleText>Further Notice</TitleText>
    </ScheduleFormHeading>
    <FormGroup><Provision><Text>Address:</Text></Provision></FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading>
      <Label>FORM 80A</Label><TitleText>Affidavit</TitleText>
    </ScheduleFormHeading>
    <FormGroup><Provision><Text>Deponent:</Text></Provision></FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading>
      <Label>FORM 80B</Label><TitleText>Interpreter Oath</TitleText>
    </ScheduleFormHeading>
    <FormGroup><Provision><Text>Interpreter:</Text></Provision></FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading>
      <Label>FORM 337.1</Label><TitleText>Notice of Appeal</TitleText>
    </ScheduleFormHeading>
    <FormGroup><Provision><Text>Appellant:</Text></Provision></FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading><Label>SCHEDULE</Label></ScheduleFormHeading>
    <FormGroup>
      <ScheduleFormHeading><TitleText>Form IR-1 (Rule 5)</TitleText></ScheduleFormHeading>
      <Heading><TitleText>Application for Leave</TitleText></Heading>
      <Provision><Text>Applicant:</Text></Provision>
    </FormGroup>
  </Schedule>
  <Schedule>
    <ScheduleFormHeading>
      <Label>SCHEDULE</Label><OriginatingRef>(Section 48)</OriginatingRef>
    </ScheduleFormHeading>
    <FormGroup>
      <ScheduleFormHeading><TitleText>Federal Court</TitleText></ScheduleFormHeading>
      <Provision><Text>STATEMENT OF CLAIM</Text></Provision>
    </FormGroup>
  </Schedule>
  <Schedule lims:id="123">
    <ScheduleFormHeading><TitleText>TARIFF B</TitleText></ScheduleFormHeading>
    <RegulationPiece>
      <Heading><TitleText>Counsel Fees</TitleText></Heading>
      <Section>
        <MarginalNote>Bill of costs</MarginalNote>
        <Label>1</Label>
        <Subsection>
          <Label>(1)</Label><Text>Prepare and file a bill of costs.</Text>
          <TableGroup>
            <Caption>TABLE 1</Caption>
            <table>
              <title>Actions</title>
              <tgroup>
                <thead>
                  <row>
                    <entry>Item</entry><entry>Assessable Service</entry>
                    <entry>Column 1</entry><entry>Column 2</entry>
                    <entry>Column 3</entry>
                  </row>
                </thead>
                <tbody>
                  <row>
                    <entry>1</entry><entry>Prepare a claim</entry>
                    <entry>1–3</entry><entry>4–6</entry><entry>7–9</entry>
                  </row>
                </tbody>
              </tgroup>
            </table>
          </TableGroup>
        </Subsection>
      </Section>
    </RegulationPiece>
  </Schedule>
  <Schedule id="RelatedProvs">
    <ScheduleFormHeading><TitleText>RELATED PROVISIONS</TitleText></ScheduleFormHeading>
    <BillPiece><Text>Historical transition.</Text></BillPiece>
  </Schedule>
  <Schedule id="NifProvs">
    <ScheduleFormHeading>
      <TitleText>AMENDMENTS NOT IN FORCE</TitleText>
    </ScheduleFormHeading>
    <BillPiece><Text>Prospective text.</Text></BillPiece>
  </Schedule>
</Statute>
"""

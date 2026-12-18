from ontario_civil_procedure._official_html import (
    official_page_digest,
    parse_page_sections,
)


def test_page_heading_ignores_nested_table_of_contents() -> None:
    sections = parse_page_sections(
        """
        <main id="main-content">
          <h1>Appeal guide</h1>
          <h2>
            <span id="which-court">
              <div><a href="#which-court">Which court?</a></div>
              Which court?
            </span>
          </h2>
          <p>Choose the appeal court.</p>
          <h2 id="deadlines">Deadlines</h2>
          <p>Act promptly.</p>
          <h5>Extensions</h5>
          <p>Seek permission.</p>
        </main>
        """,
        url="https://www.ontariocourts.ca/appeal-guide/",
    )

    assert tuple(section.path for section in sections) == (
        ("Appeal guide", "Which court?"),
        ("Appeal guide", "Deadlines"),
        ("Appeal guide", "Deadlines", "Extensions"),
    )
    assert sections[0].url.endswith("#which-court")
    assert sections[1].url.endswith("#deadlines")
    assert sections[2].url == "https://www.ontariocourts.ca/appeal-guide/"


def test_page_ignores_navigation_before_title_and_toc_container() -> None:
    sections = parse_page_sections(
        """
        <main id="theme-main">
          <div><a href="/">Home</a> Criminal</div>
          <aside><a href="/other">Other practice direction</a></aside>
          <article>
            <h1>Criminal practice direction</h1>
            <div>Information</div>
            <p>Effective June 1.</p>
            <p>Effective June 1.</p>
            <p>[1]</p>
            <div id="toc_container">
              <a href="#filing">Filing</a>
            </div>
            <h2 id="filing">Filing</h2>
            <p>File the application electronically.</p>
            <p>Date modified: 2026-08-24</p>
          </article>
        </main>
        """,
        url="https://www.ontariocourts.ca/criminal-direction/",
    )

    assert tuple(section.path for section in sections) == (
        ("Criminal practice direction", "Overview"),
        ("Criminal practice direction", "Filing"),
    )
    assert sections[0].fragments == ("Effective June 1.",)
    assert sections[1].fragments == ("File the application electronically.",)


def test_page_normalizes_link_spaces_and_omits_malformed_link_target() -> None:
    sections = parse_page_sections(
        """
        <main id="main-content">
          <h1>Forms</h1>
          <p><a href="/forms/Bail Form.pdf">Bail form</a></p>
          <p><a href="\\ocj\\court-locations">Court locations</a></p>
        </main>
        """,
        url="https://www.ontariocourts.ca/ocj/forms/",
    )

    assert sections[0].fragments == (
        "Bail form [https://www.ontariocourts.ca/forms/Bail%20Form.pdf]",
        "Court locations",
    )


def test_page_uses_semantic_main_without_a_site_specific_id() -> None:
    sections = parse_page_sections(
        """
        <header><div>Large navigation block without a page title.</div></header>
        <main>
          <h1>Consolidated direction</h1>
          <h2 id="filing">Filing</h2>
          <p>File through the court portal.</p>
        </main>
        """,
        url="https://court.example/direction",
    )

    assert sections[0].path == ("Consolidated direction", "Filing")
    assert sections[0].fragments == ("File through the court portal.",)


def test_page_can_treat_accordion_buttons_as_source_headings() -> None:
    sections = parse_page_sections(
        """
        <main>
          <h1>E-Filing Guide</h1>
          <h4>Preparing documents</h4>
          <button id="searchable">Making a PDF searchable</button>
          <div><p>Apply optical character recognition.</p></div>
          <button id="bookmarks">Adding bookmarks</button>
          <div><p>Bookmark every table-of-contents entry.</p></div>
        </main>
        """,
        url="https://court.example/e-filing",
        button_headings=True,
    )

    assert tuple(section.path for section in sections) == (
        ("E-Filing Guide", "Preparing documents", "Making a PDF searchable"),
        ("E-Filing Guide", "Preparing documents", "Adding bookmarks"),
    )
    assert sections[0].fragments == ("Apply optical character recognition.",)
    assert sections[0].url.endswith("#searchable")


def test_page_can_preserve_implicit_legal_list_labels() -> None:
    sections = parse_page_sections(
        """
        <main>
          <h1>Practice direction</h1>
          <h2>Electronic documents</h2>
          <p>8. Electronic documents must:</p>
          <ol type="a">
            <li id="8a">be PDFs;</li>
            <li id="8b">be searchable.</li>
          </ol>
        </main>
        """,
        url="https://court.example/direction",
        list_labels=True,
    )

    assert sections[0].fragments == (
        "8. Electronic documents must:",
        "(a) be PDFs;",
        "(b) be searchable.",
    )


def test_page_digest_tracks_visual_assets_but_not_scripts() -> None:
    original = '<main>Direction<img src="workflow.png" alt="Three steps"></main>'

    assert official_page_digest(original) != official_page_digest(
        original.replace("workflow.png", "new-workflow.png")
    )
    assert official_page_digest(original) == official_page_digest(
        original.replace("</main>", "<script>changing-token</script></main>")
    )

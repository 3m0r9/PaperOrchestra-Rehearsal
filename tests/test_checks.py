import zipfile
from xml.etree import ElementTree

import pytest

from rehearsal import docx, papers, preflight, scholar
from rehearsal.work.respond import uncovered

REAL = {
    "title": "Attention Is All You Need",
    "authors": ["Vaswani", "Shazeer"],
    "year": 2017,
    "url": "https://example.org/a",
    "source": "Crossref",
    "retracted": False,
}
CITED = {
    "key": "a",
    "title": "Attention is all you need",
    "authors": ["Vaswani"],
    "year": "2017",
    "raw": "",
    "type": "article",
}


@pytest.fixture
def databases(monkeypatch):
    """Databases that hold only the records a test puts in, or that are down."""
    held = {"records": [REAL], "doi": None, "down": False}

    def search(*_):
        if held["down"]:
            raise scholar.Unreachable("down")
        return held["records"]

    for name in ("crossref_search", "openalex_search", "arxiv_search"):
        monkeypatch.setattr(scholar, name, search)
    monkeypatch.setattr(scholar, "by_doi", lambda doi: held["doi"])
    monkeypatch.setattr(scholar, "by_arxiv", lambda number: None)
    monkeypatch.setattr(scholar, "doi_exists", lambda doi: False)
    return held


def test_a_real_reference_is_confirmed(databases):
    assert scholar.look_up(CITED)["verdict"] == "found"


@pytest.mark.parametrize(
    "change, verdict, says",
    [
        ({"title": "Attention is never what you need for swifts"}, "missing", "No paper with this title"),
        ({"authors": ["Smith"]}, "different", "authors differ"),
        ({"year": "2009"}, "different", "year differs"),
        ({"doi": "10.1234/made.up"}, "different", "DOI does not exist"),
        ({"title": "A report nobody listed", "type": "techreport"}, "unchecked", "common for books"),
    ],
)
def test_wrong_references_are_explained(databases, change, verdict, says):
    answer = scholar.look_up(CITED | change)
    assert answer["verdict"] == verdict and says in " ".join(answer["notes"])


def test_a_retraction_comes_first(databases):
    databases["records"] = [REAL | {"retracted": True}]
    assert scholar.look_up(CITED)["verdict"] == "retracted"


def test_a_doi_of_another_paper_is_noticed(databases):
    databases["doi"] = REAL | {"title": "Bird migration in spring", "authors": ["Jones"]}
    assert "belongs to another paper" in " ".join(scholar.look_up(CITED | {"doi": "10.1/x"})["notes"])


def test_a_database_that_is_down_never_means_invented(databases):
    databases["down"] = True
    assert scholar.look_up(CITED)["verdict"] == "unchecked"


def titles(problems):
    return " | ".join(p["title"] for p in problems)


def test_submission_slips_in_latex(tmp_path):
    tex = r"""
\documentclass{article}\begin{document}
\begin{abstract}The error falls by 37.5 percent.\end{abstract}
\section{Method} TODO write this. See Table~\ref{tab:gone} and \cite{a,ghost}.
\begin{figure}\includegraphics{nofile}\label{fig:x}\end{figure}
\section*{Acknowledgements} We thank Ada.
% TODO a comment is fine
\end{document}"""
    entries = {"a": {"title": "One"}, "b": {"title": "One"}}
    found = titles(preflight.check_latex(tex, tmp_path, entries, blind=True))
    for part in (
        "Cited but not",
        "never cited",
        "appears twice",
        "does not exist",
        "never mentions",
        "no caption",
        "missing",
        "abstract",
    ):
        assert part in found, part
    assert "reveal" in found.lower() or "who you are" in found.lower() or "identity" in found.lower(), found


def test_clean_latex_has_no_problems(tmp_path):
    tex = r"\documentclass{article}\begin{document}\section{A} We cite \cite{a}. \label{s} See \ref{s}.\end{document}"
    assert preflight.check_latex(tex, tmp_path, {"a": {"title": "One"}}, blind=True) == []


def test_only_real_quotes_get_a_page():
    pages = ["We trained the model on 412 record-", "ings made on one balcony in the old town."]
    assert papers.find_quote(pages, "made on one balcony in the old town") == 2
    assert papers.find_quote(pages, "on 412 recordings made on one balcony") == 1
    assert papers.find_quote(pages, "made on two balconies in the new town") is None


def test_no_review_sentence_is_forgotten():
    reviews = "The discussion is thin and needs more detail. The authors should compare with a third model."
    points = [{"comment": "The discussion is thin and needs more detail."}]
    assert uncovered(reviews, points) == ["The authors should compare with a third model."]
    assert uncovered(reviews, points + [{"comment": "The authors should compare with a third model."}]) == []


def test_word_files_are_valid_and_arabic_runs_right_to_left(tmp_path):
    docx.save(tmp_path / "x.docx", [("title", "A < B & C\x07"), ("text", "هذه ورقة علمية")])
    with zipfile.ZipFile(tmp_path / "x.docx") as z:
        parts = {name: z.read(name) for name in z.namelist()}
    for content in parts.values():
        ElementTree.fromstring(content)
    text = parts["word/document.xml"].decode()
    assert "A &lt; B &amp; C<" in text and text.count("<w:bidi/>") == 1

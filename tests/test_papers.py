import zipfile

import pytest

from rehearsal import papers

OLD = "\\section{Intro}\nWe test 10 birds.\n\nIt works.\n\\section{Results}\nThe error is 0.5 \\cite{a}."
NEW = "\\section{Intro}\nWe test 10 swifts.\n\nIt works.\n\\section{Results}\nThe error is 0.4 \\cite{b}."


def test_each_change_is_listed_with_its_section_and_warnings():
    first, second = papers.changes(OLD, NEW, "", {"a": {}})
    assert (first["section"], first["warnings"]) == ("Intro", [])
    assert second["section"] == "Results"
    assert second["warnings"] == ["New number: 0.4", "Citation not in your .bib: b"]


@pytest.mark.parametrize(
    "accepted, expected",
    [
        ([], OLD),
        ([0, 1], NEW),
        ([0], OLD.replace("birds", "swifts")),
    ],
)
def test_merge_uses_only_accepted_changes(accepted, expected):
    assert papers.merge(OLD, NEW, accepted) == expected


def test_merge_with_added_and_removed_lines():
    old, new = "a\nb\nc\nd", "a\nc\nnew\nd\nend"
    ids = [c["id"] for c in papers.changes(old, new)]
    assert papers.merge(old, new, ids) == new
    assert papers.merge(old, new, []) == old


def test_check_finds_invented_and_lost_facts():
    found = papers.check(OLD, NEW, "", {"a": {}})
    assert found == {
        "new_numbers": ["0.4"],
        "lost_numbers": ["0.5"],
        "unknown_citations": ["b"],
        "lost_citations": ["a"],
    }


def test_numbers_from_the_results_are_not_flagged():
    assert papers.check(OLD, NEW, "error: 0.4", {"b": {}})["new_numbers"] == []


def test_layout_numbers_and_thousands_are_not_facts():
    before = "\\begin{document} We saw 1,200 birds."
    after = "\\begin{document} We saw 1200 birds. \\includegraphics[width=0.7\\linewidth]{fig9} \\vspace{12pt}"
    assert papers.check(before, after, "", {})["new_numbers"] == []


@pytest.mark.parametrize("name", ["../evil.tex", "/etc/evil", "a/../../evil", "C:\\evil.tex", "..\\evil.tex"])
def test_zip_entries_cannot_leave_the_folder(tmp_path, name):
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(name, "x")
    (tmp_path / "out").mkdir()
    with pytest.raises(papers.PaperError):
        papers.unzip(archive, tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


def test_flatten_joins_files_but_not_ones_outside_the_project(tmp_path):
    (tmp_path / "secret.tex").write_text("SECRET")
    project = tmp_path / "p"
    (project / "s").mkdir(parents=True)
    (project / "s" / "one.tex").write_text("ONE % note")
    (project / "main.tex").write_text("\\input{s/one}\n% \\input{s/two}\n\\input{../secret}")
    assert papers.flatten(project / "main.tex", project) == "ONE % note\n% \\input{s/two}\n\\input{../secret}"


def test_main_file_is_found_beside_other_documents(tmp_path):
    body = "\\documentclass{article}\\begin{document}x\\end{document}"
    (tmp_path / "response.tex").write_text(body + " " * 99)
    (tmp_path / "main.tex").write_text(body)
    (tmp_path / "part.tex").write_text("no document")
    assert papers.find_main(tmp_path).name == "main.tex"


def test_bibliography_reads_both_styles_and_reports_missing_files(tmp_path):
    (tmp_path / "r.bib").write_text('@article{x,\n title={A {B} C}, year=2020}\n@book{y, title="D"}\n@comment{z, no}')
    entries, missing = papers.bibliography("\\bibliography{r,gone}\\bibitem{k}", tmp_path)
    assert entries["x"] == {"type": "article", "title": "A B C", "year": "2020"}
    assert set(entries) == {"x", "y", "k"} and missing == ["gone.bib"]

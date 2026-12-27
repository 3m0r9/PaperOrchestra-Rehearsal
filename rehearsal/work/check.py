"""Checks references and submission details. No model and no key."""

from .. import docx, papers, preflight, scholar
from .common import counted
from .review import as_markdown

ORDER = {"retracted": 0, "missing": 1, "different": 2, "unchecked": 3, "found": 4}
HEADINGS = {
    "retracted": "Retracted",
    "missing": "Not found",
    "different": "Details do not match",
    "unchecked": "Could not be checked",
    "found": "Confirmed",
}


def run(folder, job, stage):
    source = folder / "input"
    blind, limit = job.get("blind", False), job.get("page_limit", 0)
    only_list = False  # a .bib file alone says nothing about the paper
    stage.part("read", "running")
    if job.get("main"):
        main = source / "project" / job["main"]
        tex = papers.flatten(main, main.parent)
        entries, missing_files = papers.bibliography(tex, main.parent)
        references = papers.references_in_bib(
            {k: v for k, v in entries.items() if k in papers.cited_keys(tex)} or entries
        )
        problems = preflight.check_latex(tex, main.parent, entries, blind)
        problems += (
            [preflight.problem("error", "Bibliography file missing", items=missing_files)] if missing_files else []
        )
    elif job["file"].lower().endswith(".bib"):
        entries = papers.parse_bib(papers.read_text(source / job["file"]))
        references, problems, only_list = papers.references_in_bib(entries), preflight.doubles(entries), True
    else:
        path = source / job["file"]
        pages = papers.pdf_pages(path)
        if len("".join(pages).strip()) < 100:
            raise papers.PaperError(
                "No text was found in this PDF. If it is a scan, run text recognition (OCR) on it first."
            )
        references = papers.references_in_pdf("\n".join(pages))
        problems = preflight.check_pdf(path, pages, limit, blind)
    stage.part("read", "done", counted(references, "reference", "references"))
    if not only_list:
        stage.part("submission", "done", counted(problems, "thing to look at", "things to look at"))

    results = []
    if references:
        stage.part("lookup", "running")
        results = scholar.check_all(
            references, lambda done, total: stage.part("lookup", "running", f"{done} of {total}")
        )
        results.sort(key=lambda r: ORDER[r["verdict"]])
        stage.part(
            "lookup",
            "done",
            counted(
                [r for r in results if r["verdict"] in ("retracted", "missing", "different")],
                "to look at",
                "to look at",
            ),
        )
    result = {
        "problems": problems,
        "only_list": only_list,
        "references": results,
        "from_pdf": bool(references) and not references[0].get("title"),
        "left_out": max(0, len(references) - scholar.LIMIT),
    }
    blocks = report(result, job)
    papers.write_text(folder / "check.md", as_markdown(blocks))
    docx.save(folder / "check.docx", blocks)
    return result


def report(result, job):
    out = [
        ("title", job["title"]),
        (
            "text",
            "Checked against Crossref, OpenAlex and arXiv, without AI. A clean result does not prove that a reference says what the paper claims.",
        ),
    ]
    if result["problems"] or not result["only_list"]:
        out.append(("h1", "Before you submit"))
    for p in result["problems"]:
        out += [
            ("h2", p["title"]),
            *([("text", p["detail"])] if p["detail"] else []),
            *(("item", i) for i in p["items"]),
        ]
    if not result["problems"] and not result["only_list"]:
        out.append(("text", "Nothing was found."))
    for verdict, heading in HEADINGS.items():
        rows = [r for r in result["references"] if r["verdict"] == verdict]
        if rows:
            out.append(("h1", f"{heading}: {len(rows)}"))
        for r in rows:
            out.append(
                (
                    "item",
                    f"[{r['key']}] {r['title'] or r['raw'][:300]}"
                    + ("" if verdict == "found" else "\n" + " ".join(r["notes"])),
                )
            )
    return out

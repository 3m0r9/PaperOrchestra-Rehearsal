"""Runs PaperOrchestra's whole pipeline: from an idea and results to a draft."""

import datetime
import os
import re
import shutil

from .. import papers, scholar
from ..paths import RESOURCES, VENDOR, read_json, write_json
from .common import MODEL
from .revise import refinement_agent


def templates():
    """Google's two templates and the ones this app adds, by folder name."""
    ours = RESOURCES / "rehearsal" / "templates"
    found = [*(VENDOR / "templates").iterdir(), *ours.iterdir()]
    return {f.name: f for f in found if (f / "template.tex").is_file()}


def prepare_search(literature, job, stage):
    """Keep the reference search working where the original would come back empty.

    The original names a Gemini model of its own, needs Google Search, and gives
    up when Semantic Scholar is busy, which it nearly always is without a key.
    """
    original = literature.s2_title_search

    def look_up(title, year=None, cutoff=None):
        if job.get("scholar_key") and (found := original(title, year, cutoff)):
            return found
        try:
            results = scholar.openalex_search(title, rows=5)
        except scholar.Unreachable:
            return None
        for paper in results:
            if scholar.similar(title, paper["title"]) > 0.85 and paper["abstract"] and not paper["retracted"]:
                return {
                    "title": paper["title"],
                    "authors": [{"name": n} for n in paper["names"]],
                    "year": paper["year"],
                    "venue": paper["venue"],
                    "abstract": paper["abstract"],
                    "citationCount": paper["cited"],
                    "publicationDate": paper["date"],
                    "journal": {"name": paper["venue"]},
                }
        return None

    literature.s2_title_search = look_up
    if job["provider"] == "gemini":
        return

    def discover(self, task, outline, cutoff_date):
        """Only Gemini can search Google, so other models search OpenAlex."""
        rows = 1 if task.get("search_type") == "targeted" else 12
        results = scholar.openalex_search(task["focus"], rows=rows, titles_only=False)
        return [{"title": p["title"], "year": p["year"], "reason": task["focus"]} for p in results if p["title"]]

    literature.HybridLiteratureAgent._discover_candidates = discover


def run(folder, job, stage):
    raw = folder / "raw_materials"
    shutil.rmtree(raw, ignore_errors=True)
    raw.mkdir()
    papers.write_text(raw / "idea.md", job["idea"])
    papers.write_text(raw / "results.md", job["results"])
    figures = folder / "input" / "figures"
    if figures.is_dir():
        shutil.copytree(figures, raw / "figures")
        write_json(raw / "figures" / "info.json", job.get("figures", []))

    steps = [
        (r"^Generated Log|^outline\.json|Phase 1:", "literature"),
        (r"Phase 3:", "introduction"),
        (r"Agent SectionWritingAgent starting", "sections"),
        (r"=== Initial Baseline Review", "refine"),
        (r"Starting dedicated formatting loop", "layout"),
    ]
    state = {"current": "outline", "failed": 0}
    stage.part("outline", "running")

    def on_line(line):
        if "EXCEPTION in perform_writeup" in line:
            state["failed"] += 1
            stage.part(state["current"], "running", "That attempt failed, trying again")
        for pattern, name in steps:
            if re.search(pattern, line) and name != state["current"]:
                stage.part(state["current"], "done")
                stage.part(name, "running")
                state["current"] = name

    template = folder / "input" / "template" if job["template"] == "own" else templates()[job["template"]]
    import methods.agents.literature_review_agent as literature
    import methods.paper_writer as writer

    prepare_search(literature, job, stage)
    writer.ContentRefinementAgent = lambda **kwargs: refinement_agent(vision=job["provider"] != "local", **kwargs)
    stage.on_line = on_line
    finished = writer.write_single_paper(
        base_dir=str(folder),
        latex_template_dir=str(template),
        idea_filename="idea.md",
        experimental_log_filename="results.md",
        writer_model_name=MODEL,
        reflection_model_name=MODEL,
        research_cutoff=datetime.date.today().strftime("%Y-%m"),
    )
    stage.on_line = None
    if not finished:
        raise RuntimeError(
            stage.last_api_error or "The draft did not build after three attempts. The log has the details."
        )
    stage.part(state["current"], "done")

    stage.part("check", "running")
    work = folder / "content_refinement_workdir"
    draft = papers.read_text(work / "final_refined_paper.tex")
    papers.write_text(folder / "draft.tex", draft)
    os.replace(folder / "final_paper.pdf", folder / "draft.pdf")
    references = read_json(folder / "literature_agent_output" / "citation_map.json", {}) or {}
    found = papers.check("", draft, job["idea"] + "\n" + job["results"], references)
    # Years and small counts are everywhere in prose and would bury the rest.
    found["new_numbers"] = [n for n in found["new_numbers"] if not re.fullmatch(r"\d|10|(19|20)\d\d", n)]
    stage.part("check", "done")
    return {"check": found, "references": len(references)}

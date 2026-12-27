"""Rewrites the weak parts of a LaTeX paper and lists every change."""

import os
import re
import shutil
from pathlib import Path

from .. import latex, papers, prompts
from ..paths import read_json, write_json
from .common import MODEL, as_list
from .review import tidy


def refinement_agent(vision=True, **kwargs):
    from methods.agents.content_refinement_agent import ContentRefinementAgent

    agent = ContentRefinementAgent(**kwargs)
    agent.system_prompt += prompts.AUTHOR_RULES
    ask = agent._get_peer_review

    def review_or_stop(pdf_path, label):
        # The stock agent would carry on with an empty review.
        answer, score = ask(pdf_path, label)
        if label == "initial" and "Error" in answer:
            raise RuntimeError(answer["Error"])
        return answer, score

    agent._get_peer_review = review_or_stop
    if not vision:  # this model cannot look at pages, so it must not judge the layout
        agent._get_formatting_review = lambda *args: {"figure_and_tables": {}, "other_issues": []}
    return agent


def follow_refinement(stage, rounds):
    """Translate the agent's printed messages into the parts on the score."""
    state = {"current": "typeset"}

    def move(name, note=""):
        if state["current"] and state["current"] != name:
            stage.part(state["current"], "done")
        state["current"] = name
        if name:
            stage.part(name, "running", note)

    def on_line(line):
        if "Initial PDF saved" in line:
            move("first-review")
        elif m := re.search(r"=== Refinement Iteration (\d+)/", line):
            move(f"round-{m.group(1)}", "Rewriting")
        elif m := re.search(r"Generating feedback for v(\d+)", line):
            stage.part(f"round-{m.group(1)}", "running", "Reviewing the rewrite")
        elif "Compiling new draft" in line:
            stage.part(state["current"], "running", "Building the PDF")
        elif "dedicated formatting loop" in line:
            for n in range(1, rounds + 1):
                stage.part(f"round-{n}", "done")
            move("layout")
        elif "Process Complete" in line:
            move("")

    return on_line


def run(folder, job, stage):
    project = folder / "input" / "project"
    main = project / job["main"]
    original = papers.flatten(main, main.parent)
    if len(original) > papers.MAX_TEX:
        raise papers.PaperError(
            f"This paper has {len(original):,} characters and the limit is {papers.MAX_TEX:,}, because the "
            "model must write all of it out again. Revise one chapter at a time."
        )
    work = folder / "work"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(main.parent, work)
    papers.write_text(work / "original_flat.tex", original)

    references, missing = papers.bibliography(original, main.parent)
    if missing:
        raise papers.PaperError(f"Your paper uses {', '.join(missing)}, but it is not in the ZIP.")
    write_json(work / "citation_map.json", references)
    evidence = job.get("results", "")
    papers.write_text(work / "experimental_log.md", evidence or "No separate log. Use only the numbers in the paper.")
    papers.write_text(
        work / "guidelines.md",
        job.get("guidelines") or "Keep the current document class, page layout and section order.",
    )

    stage.part("typeset", "running", "The first time, this downloads LaTeX packages")
    try:
        latex.build(work, "original_flat")
    except latex.LatexError as error:
        raise papers.PaperError(f"Your paper did not build, so nothing was changed.\n{error}") from None

    rounds = job.get("rounds", 2)
    stage.on_line = follow_refinement(stage, rounds)
    agent = refinement_agent(
        vision=job["provider"] != "local",
        experimental_log_path=str(work / "experimental_log.md"),
        citation_map_path=str(work / "citation_map.json"),
        guidelines_path=str(work / "guidelines.md"),
        model_name=MODEL,
        max_reflections=rounds,
        work_dir=str(work),
    )
    final = agent.run(texfile_path=str(work / "original_flat.tex"))
    stage.on_line = None
    if not Path(final).is_file():
        raise papers.PaperError("The revised paper did not build, so nothing was changed.")
    if not agent.worklogs and stage.last_api_error:
        raise RuntimeError(stage.last_api_error)

    stage.part("check", "running")
    papers.write_text(folder / "original.tex", original)
    papers.write_text(folder / "suggested.tex", agent.current_tex)
    shutil.copy(final, folder / "suggested.pdf")
    listed = papers.changes(original, agent.current_tex, evidence, references)
    stage.part("check", "done", f"{sum(bool(c['warnings']) for c in listed)} to look at")

    needs = []
    for entry in agent.worklogs.values():
        plan = entry.get("agent_plan")
        needs += as_list(plan.get("needs_author")) if isinstance(plan, dict) else []
    first = read_json(work / "peer_reviews" / "review_v0.json", {}) or {}
    return {
        "review": tidy(first),
        "changes": listed,
        "needs_author": list(dict.fromkeys(needs)),
        "check": papers.check(original, agent.current_tex, evidence, references),
    }


def assemble(folder, accepted):
    """Build the author's own version from the changes they accepted."""
    original = papers.read_text(folder / "original.tex")
    suggested = papers.read_text(folder / "suggested.tex")
    merged = papers.merge(original, suggested, accepted)
    papers.write_text(folder / "my_version.tex", merged)
    papers.write_text(folder / "work" / "my_version.tex", merged)
    built = latex.build(folder / "work", "my_version")
    os.replace(built, folder / "my_version.pdf")

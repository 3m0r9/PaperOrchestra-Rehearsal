"""Splits real peer reviews into points and drafts an answer to each."""

import re

from .. import docx, papers, prompts
from .common import ask_json, counted, paged, quoted, text_of


def run(folder, job, stage):
    stage.part("read", "running")
    pages = papers.pdf_pages(folder / "input" / job["file"])
    reviews = job["reviews"]
    stage.part("read", "done", counted(pages, "page", "pages"))

    stage.part("answer", "running")
    answers = ask_json([f"{prompts.RESPOND}\n\nThe reviews:\n{reviews}\n\nThe paper:\n{paged(pages)}"], "points")
    points = []
    for item in answers:
        if not isinstance(item, dict) or not text_of(item, "comment"):
            continue
        kind = item.get("kind") if item.get("kind") in ("request", "question", "criticism", "praise") else "criticism"
        points.append(
            {
                "id": len(points),
                "reviewer": text_of(item, "reviewer", 60) or "Reviewer",
                "comment": text_of(item, "comment"),
                "exact": papers.find_quote([reviews], text_of(item, "comment")) is not None,
                "kind": kind,
                "reply": text_of(item, "reply"),
                "change": text_of(item, "change"),
                "todo": text_of(item, "todo"),
                "where": quoted(pages, text_of(item, "where")),
            }
        )
    if not points:
        raise ValueError("Parsed response is None")
    stage.part("answer", "done", counted(points, "point", "points"))

    stage.part("cover", "running")
    missed = uncovered(reviews, points)
    stage.part(
        "cover",
        "done",
        counted(missed, "passage left over", "passages left over") if missed else "Every passage is covered",
    )
    result = {"points": points, "missed": missed}
    export(folder, job, result)
    return result


def _squash(text):
    return re.sub(r"[\W_]+", "", text).lower()


def uncovered(reviews, points):
    """Sentences of the reviews that no point quotes, so nothing is forgotten."""
    covered = " ".join(_squash(p["comment"]) for p in points)
    left = []
    for sentence in re.split(r"(?<=[.?!])\s+|\n+", reviews):
        plain = _squash(sentence)
        if (
            len(plain) > 30
            and plain not in covered
            and not any(_squash(p["comment"]) in plain for p in points if len(p["comment"]) > 25)
        ):
            left.append(sentence.strip())
    return left[:40]


def export(folder, job, result, replies=None):
    """The response letter, with the author's own edits where there are any."""
    replies = replies or {}
    blocks = [("title", "Response to the reviewers"), ("text", job["title"])]
    current = None
    for p in result["points"]:
        if p["reviewer"] != current:
            current = p["reviewer"]
            blocks.append(("h1", current))
        blocks += [("quote", p["comment"]), ("text", replies.get(str(p["id"]), p["reply"]))]
        if p["change"]:
            blocks.append(("item", "Change in the paper: " + p["change"]))
    docx.save(folder / "response.docx", blocks)
    from .review import as_markdown

    papers.write_text(folder / "response.md", as_markdown(blocks))

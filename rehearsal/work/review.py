"""Reviewers work side by side, a chair combines them, and every point is tied to the paper."""

from concurrent.futures import ThreadPoolExecutor

from .. import docx, papers, prompts, providers, scholar
from .common import MODEL, as_list, ask_json, counted, paged, quoted, text_of

MAX_INLINE_PDF = 15_000_000
SCORES = {
    "Overall": 10,
    "Soundness": 4,
    "Presentation": 4,
    "Contribution": 4,
    "Originality": 4,
    "Quality": 4,
    "Clarity": 4,
    "Significance": 4,
    "Confidence": 5,
}


def tidy(review):
    scores = {}
    for name, top in SCORES.items():
        try:
            value = int(review[name])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= value <= top:
            scores[name] = [value, top]
    return {
        "summary": " ".join(as_list(review.get("Summary"))),
        "weaknesses": as_list(review.get("Weaknesses")),
        "questions": as_list(review.get("Questions")),
        "limitations": as_list(review.get("Limitations")),
        "strengths": as_list(review.get("Strengths")),
        "scores": scores,
        "decision": str(review.get("Decision", "")),
    }


def average_scores(combined, reviews):
    """As PaperOrchestra does: the chair writes, but the scores are the mean."""
    for name in SCORES:
        values = [r[name] for r in map(lambda r: {k: v[0] for k, v in tidy(r)["scores"].items()}, reviews) if name in r]
        if values:
            combined[name] = round(sum(values) / len(values))
    return combined


def closest_work(contents):
    """Search OpenAlex for published papers on the same topic."""
    found = {}
    for query in as_list(ask_json([*contents, prompts.QUERIES], "queries"))[:3]:
        try:
            for paper in scholar.openalex_search(query, rows=8, titles_only=False):
                if paper["title"] and paper["abstract"]:
                    found.setdefault(scholar.plain(paper["title"]), paper)
        except scholar.Unreachable:
            continue
    return sorted(found.values(), key=lambda p: -p["cited"])[:12]


def run(folder, job, stage):
    """The prompts and the scoring are PaperOrchestra's. It reviews one after
    another from the text alone. Here reviewers run in parallel, also see the
    PDF, and can each be given a speciality.
    """
    from autoraters.agent_review import AGENTREVIEW_INSTRUCTIONS, get_agentreview_system_prompt, get_meta_review
    from google.genai import types
    from utils.gemini_utils import call_gemini_with_contents

    pdf = folder / "input" / job["file"]
    stage.part("read", "running")
    pages = papers.pdf_pages(pdf)
    text = "\n".join(pages)
    if len(text.strip()) < 100:
        raise papers.PaperError(
            "No text was found in this PDF. If it is a scan, run text recognition (OCR) on it first."
        )
    stage.part("read", "done", f"{counted(pages, 'page', 'pages')}, {len(text.split()):,} words")

    paper = [types.Part(text=f"The paper:\n```\n{paged(pages)}\n```")]
    if pdf.stat().st_size <= MAX_INLINE_PDF:
        paper.insert(0, types.Part.from_bytes(data=pdf.read_bytes(), mime_type="application/pdf"))

    prior = []
    if job.get("closest_work", True):
        stage.part("search", "running")
        try:
            prior = closest_work(paper)
            stage.part("search", "done", counted(prior, "paper", "papers"))
        except Exception as error:
            stage.part("search", "failed", providers.explain(error))

    system = get_agentreview_system_prompt()
    if venue := job.get("venue", "").strip():
        system += f"\n\nThe authors plan to submit this paper to: {venue}. Judge it by the standards of that venue."
    known = ""
    if prior:
        known = prompts.CLOSEST_WORK + "\n".join(
            f"- {p['title']} ({', '.join(p['authors'][:2])}, {p['year']}): {p['abstract'][:700]}" for p in prior
        )
    count = job.get("reviewers", 3)
    special = prompts.SPECIALISTS[:count] if job.get("panel", "specialists") == "specialists" else []

    def one(number):
        name = f"reviewer-{number}"
        stage.part(name, "running")
        try:
            answer = call_gemini_with_contents(
                contents=[types.Part(text=AGENTREVIEW_INSTRUCTIONS + "\n" + known), *paper],
                model_name=MODEL,
                generation_configs={
                    "temperature": 0.75,
                    "system_instruction": system + (f"\n\n{special[number - 1][1]}" if special else ""),
                },
            )["parsed_response"]
            if not isinstance(answer, dict):
                raise ValueError("Parsed response is None")
        except Exception as error:
            stage.part(name, "failed", providers.explain(error))
            return error
        stage.part(name, "done", counted(as_list(answer.get("Weaknesses")), "weakness", "weaknesses"))
        return answer | {"_name": special[number - 1][0] if special else f"Reviewer {number}"}

    # A model on this computer can only do one thing at a time.
    with ThreadPoolExecutor(1 if job["provider"] == "local" else count) as pool:
        answers = list(pool.map(one, range(1, count + 1)))
    reviews = [a for a in answers if isinstance(a, dict)]
    if not reviews:
        raise answers[0]

    combined = reviews[0]
    if len(reviews) > 1:
        stage.part("chair", "running")
        try:
            combined = (
                get_meta_review(MODEL, 0.75, [{k: v for k, v in r.items() if k != "_name"} for r in reviews])
                or reviews[0]
            )
            stage.part("chair", "done")
        except Exception as error:
            stage.part("chair", "failed", providers.explain(error))
        combined = average_scores(dict(combined), reviews)

    result = {
        "review": tidy(combined),
        "reviews": [tidy(r) | {"name": r["_name"]} for r in reviews],
        "claims": [],
        "located": {},
        "closest": [
            {k: p[k] for k in ("title", "year", "venue", "url")} | {"authors": p["authors"][:3]} for p in prior
        ],
    }
    stage.part("evidence", "running")
    try:
        with ThreadPoolExecutor(1 if job["provider"] == "local" else 2) as pool:
            places = pool.submit(locate, result["review"], pages)
            claims = pool.submit(check_claims, paper, pages)
            result["located"], result["claims"] = places.result(), claims.result()
        stage.part("evidence", "done", counted(result["claims"], "claim checked", "claims checked"))
    except Exception as error:  # the review itself is still worth having
        stage.part("evidence", "failed", providers.explain(error))

    blocks = report(result, job)
    papers.write_text(folder / "review.md", as_markdown(blocks))
    docx.save(folder / "review.docx", blocks)
    return result


def locate(review, pages):
    """Tie each point to a sentence, and keep only quotations that are really there."""
    points = review["weaknesses"] + review["questions"]
    if not points:
        return {}
    listed = "\n".join(f"{n}. {p}" for n, p in enumerate(points, 1))
    found = {}
    for item in ask_json([f"{prompts.LOCATE}\n\nThe review:\n{listed}\n\nThe paper:\n{paged(pages)}"], "points"):
        try:
            point = points[int(item.get("id")) - 1]
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
        found[point] = {
            "quote": quoted(pages, text_of(item, "quote")),
            "action": text_of(item, "action"),
            "size": "major" if item.get("size") == "major" else "minor",
        }
    return found


def check_claims(paper, pages):
    checked = []
    for item in ask_json([*paper, prompts.CLAIMS], "claims")[:12]:
        if not isinstance(item, dict) or not (claim := quoted(pages, text_of(item, "claim"))):
            continue
        evidence = quoted(pages, text_of(item, "evidence"))
        verdict = item.get("verdict") if item.get("verdict") in ("supported", "partly", "not shown") else "not shown"
        if verdict == "supported" and (not evidence or evidence["text"] == claim["text"]):
            verdict = "partly"  # the model could not point to anything real
        checked.append({"claim": claim, "evidence": evidence, "verdict": verdict, "why": text_of(item, "why")})
    order = {"not shown": 0, "partly": 1, "supported": 2}
    return sorted(checked, key=lambda c: order[c["verdict"]])


def report(result, job):
    review = result["review"]
    out = [
        ("title", job["title"]),
        (
            "text",
            "An example about an invented paper, written by hand."
            if job.get("example")
            else f"Rehearsal review, written by {job.get('model')} and not by a person. Check each point before you act on it.",
        ),
    ]
    for title, items in (("What to fix", review["weaknesses"]), ("Questions to expect", review["questions"])):
        out.append(("h1", title))
        for number, item in enumerate(items, 1):
            out.append(("text", f"{number}. {item}"))
            place = result["located"].get(item) or {}
            if quote := place.get("quote"):
                out.append(("quote", f"“{quote['text']}” (page {quote['page']})"))
            if place.get("action"):
                out.append(("item", f"What to do: {place['action']}"))
    if result["claims"]:
        out.append(("h1", "Your claims and their evidence"))
        for c in result["claims"]:
            out += [
                ("quote", f"“{c['claim']['text']}” (page {c['claim']['page']})"),
                ("item", f"{c['verdict'].capitalize()}. {c['why']}"),
            ]
    for title, items in (("What works", review["strengths"]), ("Limitations", review["limitations"])):
        if items:
            out += [("h1", title), *(("item", i) for i in items)]
    if result["closest"]:
        out.append(("h1", "Closest published work"))
        out += [
            ("item", f"{', '.join(p['authors'])} ({p['year']}). {p['title']}. {p['url']}") for p in result["closest"]
        ]
    out += [
        ("h1", "Scores"),
        (
            "text",
            "A model's opinion. The comments are worth more. "
            + ", ".join(f"{k} {a} of {b}" for k, (a, b) in review["scores"].items()),
        ),
    ]
    return out


def as_markdown(blocks):
    marks = {"title": "# ", "h1": "## ", "h2": "### ", "quote": "> ", "item": "- ", "text": ""}
    return (
        "\n\n".join(
            marks[style] + text.replace("\n", "\n" + (marks[style] if style == "quote" else ""))
            for style, text in blocks
        )
        + "\n"
    )

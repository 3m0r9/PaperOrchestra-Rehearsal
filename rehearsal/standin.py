"""A stand-in for AI providers and paper databases, so tests need no key and cost nothing.

It speaks just enough of the Gemini, OpenAI and Anthropic protocols for every
kind of job, and plants one invented number and one invented citation for the
checks to catch.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

PAPER = r"""\documentclass{article}
\usepackage{natbib}
\title{A Test Paper}
\author{A. Author}
\begin{document}
\maketitle
\begin{abstract}Model A reaches an error of 0.312.\end{abstract}
\input{sections/method}
\section{Results}
Model A gets 0.312 and Model B gets 0.345 on 1,200 events \citep{smith2020}.

Both models were trained once.
\section{Limitations}
We only test one region.
\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
"""
METHOD = "We train with a learning rate of 0.001.\n"
BIB = "@article{smith2020, title={A Study}, author={Smith, J.}, journal={J. Tests}, year={2020}}\n"
RESULTS = "Model A error 0.312\nModel B error 0.345\nEvents 1200\nTraining time 3.5 hours\n"


REVIEWS = """Reviewer 1
The discussion is thin and does not explain why Model A is better.
How long did training take?

Reviewer 2
I enjoyed this paper. The authors should compare with a third model before publication.
"""
OPENALEX = {
    "id": "https://openalex.org/W1",
    "title": "A Study of Counting",
    "doi": "https://doi.org/10.5555/count",
    "publication_year": 2020,
    "publication_date": "2020-05-01",
    "authorships": [{"author": {"display_name": "Jo Smith"}}],
    "abstract_inverted_index": {"We": [0], "count": [1], "things.": [2]},
    "cited_by_count": 3,
    "is_retracted": False,
}
CROSSREF = {
    "DOI": "10.5555/study",
    "title": ["A Study"],
    "author": [{"family": "Smith"}],
    "issued": {"date-parts": [[2020]]},
}
RETRACTED = {
    "DOI": "10.5555/bad",
    "title": ["A Result That Was Withdrawn Later"],
    "author": [{"family": "Jones"}],
    "issued": {"date-parts": [[2015]]},
    "updated-by": [{"type": "retraction", "DOI": "10.5555/notice"}],
}
OUTLINE = {
    "plotting_plan": [],
    "intro_related_work_plan": {
        "introduction_strategy": {
            "hook_hypothesis": "h",
            "problem_gap_hypothesis": "g",
            "search_directions": ["counting"],
        },
        "related_work_strategy": {"overview": "o", "subsections": []},
    },
    "section_plan": [
        {
            "section_title": "Method",
            "subsections": [
                {"subsection_title": "Model", "content_bullets": ["b"], "citation_hints": []},
            ],
        },
    ],
}
DRAFT = r"""\documentclass{article}
\usepackage{natbib}
\title{A Drafted Paper}
\begin{document}
\maketitle
\section{Introduction}
Counting matters, and Model A reaches an error of 0.312.
\section{Results}
Both models were trained once.
\section{Limitations}
We only test one region.
\end{document}
"""


def _review(score):
    return {
        "Summary": "Two models are compared.",
        "Strengths": ["Clear writing."],
        "Weaknesses": ["The discussion is thin."],
        "Questions": ["How long did training take?"],
        "Limitations": ["One region."],
        "Originality": 2,
        "Quality": 2,
        "Clarity": score,
        "Significance": 2,
        "Soundness": 2,
        "Presentation": 2,
        "Contribution": 2,
        "Overall": score + 3,
        "Confidence": 4,
        "Decision": "Reject",
    }


class StandIn:
    def __init__(self, delay=0.0, fail=None):
        self.delay, self.fail, self.score, self.calls = delay, fail, 2, []
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, status, data, raw=None):
                body = json.dumps(data).encode() if raw is None else raw
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/db/"):
                    return self.database()
                if self.path.startswith("/v1/models"):
                    return self.reply(
                        200, {"data": [{"id": n, "created": 1} for n in ("test-model", "test-embedding")]}
                    )
                names = ("gemini-3.1-pro-preview", "gemini-3.8-flash", "gemini-3-pro-image")
                models = [{"name": f"models/{n}", "supportedGenerationMethods": ["generateContent"]} for n in names]
                self.reply(200, {"models": models})

            def database(self):
                asked = unquote(self.path).lower()
                known = [
                    r
                    for r in (CROSSREF, RETRACTED)
                    if r["title"][0].lower() in asked.replace("+", " ") or r["DOI"] in asked
                ]
                if "crossref.org/works/" in asked:
                    return self.reply(200, {"message": known[0]}) if known else self.reply(404, {})
                if "crossref.org" in asked:
                    return self.reply(200, {"message": {"items": known}})
                if "openalex.org/works?" in asked:
                    return self.reply(200, {"results": [OPENALEX] if "count" in asked else []})
                if "doi.org" in asked or "openalex.org" in asked:
                    return self.reply(404, {})
                self.reply(200, None, b"<feed xmlns='http://www.w3.org/2005/Atom'></feed>")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                gemini = "contents" in body
                if gemini:
                    parts = [p for c in body["contents"] for p in c["parts"]]
                    files = sum("inlineData" in p for p in parts)
                else:
                    parts = [m["content"] for m in body["messages"] if m["role"] == "user"][0]
                    parts = [{"text": parts}] if isinstance(parts, str) else parts
                    files = sum(p.get("type") in ("image_url", "document", "image") for p in parts)
                text = "\n".join(p.get("text", "") for p in parts)
                stand_in.calls.append((self.path, files))
                if gemini and not self.path.startswith("/v1beta/"):
                    return self.reply(
                        404, {"error": {"code": 404, "message": "not found for v1", "status": "NOT_FOUND"}}
                    )
                if stand_in.fail and "Reply with the word ready" not in text:
                    code, message, status = stand_in.fail
                    return self.reply(code, {"error": {"code": code, "message": message, "status": status}})
                time.sleep(stand_in.delay)
                answer = stand_in.answer(text)
                if gemini:
                    content = {"role": "model", "parts": [{"text": answer}]}
                    used = {"promptTokenCount": len(text) // 4, "candidatesTokenCount": len(answer) // 4}
                    return self.reply(
                        200, {"candidates": [{"content": content, "finishReason": "STOP"}], "usageMetadata": used}
                    )
                if self.path.endswith("/messages"):
                    events = [
                        {"type": "message_start", "message": {"usage": {"input_tokens": 100}}},
                        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": answer}},
                        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 50}},
                    ]
                    lines = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
                    return self.reply(200, None, lines.encode())
                choice = {"message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}
                self.reply(200, {"choices": [choice], "usage": {"prompt_tokens": 100, "completion_tokens": 50}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self.server.server_port}"

    def answer(self, text):
        def latex(source):
            return f"```latex\n{source}\n```"

        def current():
            return (
                text.split("--- CURRENT LATEX SOURCE ---\n")[1].split("\nINSTRUCTION:")[0].split("\nOutput the Full")[0]
            )

        writing = "collected_papers" in text or "INPUT: outline.json" in text
        if "plotting_plan" in text and "limitation_search_queries" in text and not writing:
            return f"```json\n{json.dumps(OUTLINE)}\n```"
        if "Use Google Search" in text:
            found = {"candidates": [{"title": OPENALEX["title"], "year": 2020, "reason": "Relevant"}]}
            return f"```json\n{json.dumps(found)}\n```"
        if '"queries"' in text:
            return '```json\n{"queries": ["counting events", "counting models"]}\n```'
        if "act on a review" in text:
            points = [
                {
                    "id": 1,
                    "quote": "Model A reaches an error of 0.312 and Model B 0.345.",
                    "action": "Explain why.",
                    "size": "major",
                },
                {
                    "id": 2,
                    "quote": "These words are not in the paper at all.",
                    "action": "Say how long.",
                    "size": "minor",
                },
            ]
            return f"```json\n{json.dumps({'points': points})}\n```"
        if "main claims" in text:
            claim = "Model A reaches an error of 0.312 and Model B 0.345."
            claims = [
                {"claim": claim, "evidence": claim, "verdict": "supported", "why": "It repeats itself."},
                {"claim": "An invented claim about nothing.", "evidence": "", "verdict": "supported", "why": "x"},
            ]
            return f"```json\n{json.dumps({'claims': claims})}\n```"
        if "answer the peer reviews" in text:
            blank = {"change": "", "where": "", "todo": ""}
            points = [
                {
                    "reviewer": "Reviewer 1",
                    "comment": "The discussion is thin and does not explain why Model A is better.",
                    "kind": "criticism",
                    "reply": "We agree. [AUTHOR: explain why]",
                    "change": "Extend the discussion.",
                    "where": "Model A reaches an error of 0.312",
                    "todo": "Decide on the explanation.",
                },
                {
                    "reviewer": "Reviewer 1",
                    "comment": "How long did training take?",
                    "kind": "question",
                    "reply": "[AUTHOR: training time]",
                    **blank,
                },
                {
                    "reviewer": "Reviewer 2",
                    "comment": "I enjoyed this paper.",
                    "kind": "praise",
                    "reply": "Thank you.",
                    **blank,
                },
            ]  # leaves one request out on purpose
            return f"```json\n{json.dumps({'points': points})}\n```"
        if writing:
            return latex(DRAFT)
        if "REFLECTION ITERATION" in text:
            self.score = 3
            better = current()
            if "3.5 hours" not in better:
                better = better.replace("trained once.", "trained once, which took 3.5 hours.")
                better = better.replace("one region.", r"one region. Accuracy rose by 47.9 points \citep{ghost2025}.")
            worklog = {"actions_taken": ["Added training time"], "needs_author": ["Test a second region."]}
            return f"```json\n{json.dumps(worklog)}\n```\n{latex(better)}"
        if "LaTeX formatting expert" in text:
            return latex(current())
        if "Analyze the provided page images" in text:
            return '```json\n{"figure_and_tables": {}, "other_issues": []}\n```'
        if "Reply with the word ready" in text:
            return "ready"
        return f"THOUGHT: fine\n```json\n{json.dumps(_review(self.score))}\n```"

    def close(self):
        self.server.shutdown()


def project(folder):
    """Write the small LaTeX project the tests use, as Overleaf would zip it."""
    import zipfile

    archive = folder / "Test Paper.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("main.tex", PAPER)
        z.writestr("sections/method.tex", METHOD)
        z.writestr("refs.bib", BIB)
    return archive


def pdf(folder):
    """A one-page PDF with real text in it, made without LaTeX."""
    lines = ["Counting events with two models", "Model A reaches an error of 0.312 and Model B 0.345."] * 3
    text = "BT /F1 12 Tf 60 760 Td 18 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    path = folder / "Test Paper.pdf"
    path.write_bytes(out.encode("latin-1"))
    return path

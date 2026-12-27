"""Submission mistakes a script can find. No model, no internet."""

import re

from .papers import cited_keys, prose_numbers, strip_comment

LEFTOVER = re.compile(r"\b(TODO|FIXME|XXX|TBD|TKTK|lorem ipsum|insert (?:figure|table|citation) here)\b", re.I)
PLACEHOLDER = re.compile(r"\[(?:AUTHOR|CITATION NEEDED|REF)[^\]]*\]", re.I)


def problem(level, title, detail="", items=()):
    return {"level": level, "title": title, "detail": detail, "items": list(items)[:30]}


def _body(tex):
    return "\n".join(strip_comment(line) for line in tex.split("\n"))


def _abstract_numbers(abstract, rest):
    """Numbers promised in the abstract that never appear again."""
    ignore = {str(n) for n in range(0, 11)}
    return sorted(n for n in prose_numbers(abstract) - ignore if n not in prose_numbers(rest))


def doubles(entries):
    titles = {}
    for key, fields in entries.items():
        if title := re.sub(r"\W+", "", fields.get("title", "")).lower():
            titles.setdefault(title, []).append(key)
    twice = [" and ".join(keys) for keys in titles.values() if len(keys) > 1]
    return [problem("warning", "The same reference appears twice", items=twice)] if twice else []


def check_latex(tex, folder, entries, blind=False):
    body, found = _body(tex), []
    cited = cited_keys(tex)
    if missing := sorted(cited - set(entries)) if entries else []:
        found.append(problem("error", "Cited but not in your bibliography", "These print as question marks.", missing))
    if unused := sorted(k for k, f in entries.items() if f and k not in cited) if r"\nocite{*}" not in body else []:
        found.append(problem("note", "In your bibliography but never cited", items=unused))
    found += doubles(entries)

    labels = re.findall(r"\\label\{([^}]+)\}", body)
    used = {k.strip() for g in re.findall(r"\\(?:[a-zA-Z]*ref|cref|Cref)\*?\{([^}]+)\}", body) for k in g.split(",")}
    if broken := sorted(used - set(labels)):
        found.append(
            problem("error", "References to a label that does not exist", "These print as question marks.", broken)
        )
    if doubled := sorted({x for x in labels if labels.count(x) > 1}):
        found.append(problem("warning", "Labels used more than once", items=doubled))
    floats = re.findall(r"(?s)\\begin\{(figure|table)\*?\}(.*?)\\end\{\1\*?\}", body)
    if lonely := [m for _, inner in floats for m in re.findall(r"\\label\{([^}]+)\}", inner) if m not in used]:
        found.append(problem("warning", "Figures or tables the text never mentions", items=lonely))
    if bare := sum(r"\caption" not in inner for _, inner in floats):
        found.append(problem("warning", f"{bare} figures or tables have no caption"))

    images = [i.strip() for i in re.findall(r"\\includegraphics\*?(?:\[[^\]]*\])?\{([^}]+)\}", body)]
    folders = [""] + re.findall(r"\{([^{}]+)\}", "".join(re.findall(r"\\graphicspath\{((?:\{[^{}]*\})+)\}", body)))
    endings = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps")
    if gone := [i for i in images if not any((folder / f / (i + e)).is_file() for f in folders for e in endings)]:
        found.append(problem("error", "Figure files that are missing", items=gone))
    found += _leftovers(body)

    if m := re.search(r"(?s)\\begin\{abstract\}(.*?)\\end\{abstract\}", body):
        if numbers := _abstract_numbers(m.group(1), body[: m.start()].split(r"\begin{document}")[-1] + body[m.end() :]):
            found.append(
                problem(
                    "warning",
                    "Numbers in the abstract that appear nowhere else",
                    "Check that they match your results.",
                    numbers,
                )
            )
    if blind:
        found += _identity(body)
    return found


def _leftovers(text):
    lines = [
        " ".join(line.split())[:120] for line in text.split("\n") if LEFTOVER.search(line) or PLACEHOLDER.search(line)
    ]
    return [problem("error", "Notes you left for yourself", items=lines)] if lines else []


def _identity(text):
    """Things that give the authors away in a double-blind submission."""
    signs = []
    if re.search(r"(?im)^\s*(?:\\(?:sub)*(?:section|paragraph)\*?\{|\\begin\{)?ack(?:nowledge?ments?|s)?\b", text):
        signs.append("There is an acknowledgements section")
    signs += [
        f"Link to a personal page: {u}"
        for u in dict.fromkeys(re.findall(r"(?:github\.com|gitlab\.com|huggingface\.co)/[\w.-]+/[\w.-]+", text))
        if "anonymous" not in u
    ]
    signs += [f"E-mail address: {e}" for e in dict.fromkeys(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+\w", text))]
    for m in re.finditer(
        r"(?i)\b(?:our|we) (?:previous|prior|earlier|recent) (?:work|paper|study)|\bin our earlier\b", text
    ):
        signs.append("Reads as your own work: " + " ".join(text[max(0, m.start() - 20) : m.end() + 50].split()))
    return (
        [problem("error", "This may reveal who you are", "Double-blind venues can reject a paper for this.", signs)]
        if signs
        else []
    )


def check_pdf(path, pages, limit=0, blind=False):
    import pypdfium2 as pdfium

    from .papers import HEADING

    text, found = "\n".join(pages), []
    main = next((n for n, page in enumerate(pages, 1) if HEADING.search(page)), len(pages))
    if limit and main > limit:
        found.append(
            problem(
                "error",
                f"The main text runs to page {main} and the limit is {limit}",
                "Counted up to the page where the references start.",
            )
        )
    if marks := [
        f"Page {n}"
        for n, page in enumerate(pages, 1)
        if re.search(r"\[\?+\]|\(\?+\)|\b(?:Figure|Table|Section|Eq\.?) ?\?\?", page)
    ]:
        found.append(problem("error", "Question marks where a reference should be", items=marks))
    if empty := [f"Page {n}" for n, page in enumerate(pages, 1) if len(page.strip()) < 20]:
        found.append(problem("note", "Pages with almost no text", "Fine for full-page figures.", empty))
    found += _leftovers(text)
    if m := re.search(
        r"(?is)\babstract\b[\s.:—-]*(.{200,2500}?)\n\s*(?:1|I)?\.?\s*(?:introduction|keywords|index terms)", text
    ):
        if numbers := _abstract_numbers(m.group(1), text[m.end() :]):
            found.append(
                problem(
                    "warning",
                    "Numbers in the abstract that appear nowhere else",
                    "Check that they match your results.",
                    numbers,
                )
            )
    if blind:
        found += _identity(text)
        document = pdfium.PdfDocument(str(path))
        author = document.get_metadata_dict().get("Author", "").strip()
        document.close()
        if author and "anonym" not in author.lower():
            found.append(
                problem(
                    "error", "The PDF file names its author", "Readers can see this in the file's properties.", [author]
                )
            )
    return found

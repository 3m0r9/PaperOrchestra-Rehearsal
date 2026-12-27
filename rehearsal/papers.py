"""Reading, comparing and merging papers. Nothing here calls a model."""

import difflib
import re
import zipfile
from pathlib import Path, PurePosixPath

MAX_TEX = 160_000  # about 45,000 tokens: the model must return the whole file
MAX_UNZIPPED = 300_000_000


class PaperError(Exception):
    """Something is wrong with the user's files, in words they can act on."""


def read_text(path):
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding).replace("\r\n", "\n")
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1").replace("\r\n", "\n")


def write_text(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="\n")


# --- PDFs --------------------------------------------------------------------


def pdf_pages(path):
    """The text of every page, in order."""
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise PaperError("This PDF is password-protected. Save a copy without the password.") from None
        raise PaperError("This file could not be opened as a PDF.") from None
    try:
        return [page.get_textpage().get_text_bounded().replace("\r\n", "\n") for page in document]
    finally:
        document.close()


def pdf_text(path):
    return "\n".join(pdf_pages(path))


def _squash(text):
    """Letters and digits only, so line breaks and hyphenation do not matter."""
    return re.sub(r"[\W_]+", "", text).lower()


def find_quote(pages, quote):
    """The page number a quotation is on, or None if it is not in the paper.

    Models misquote. Only words that are really there may be shown as a quote.
    """
    wanted = _squash(quote)
    if len(wanted) < 15:
        return None
    squashed = [_squash(p) for p in pages]
    for number, page in enumerate(squashed, 1):
        if wanted in page:
            return number
    for number in range(1, len(squashed)):  # a sentence that runs over the page break
        if wanted in squashed[number - 1] + squashed[number]:
            return number
    return None


# --- Reference lists ---------------------------------------------------------

HEADING = re.compile(
    r"(?im)^\s*(?:\d+\.?\s*|[IVX]+\.\s*)?(references(?: and notes)?|bibliography|literature cited|works cited|"
    r"literatur(?:verzeichnis)?|daftar pustaka|r[ée]f[ée]rences|bibliograf[ií]a|المراجع)\s*:?\s*$"
)
AFTER = re.compile(
    r"(?m)^\s*(?:[A-Z]\.?\s+)?(?:Appendix|APPENDIX|Appendices|Supplementary Material|Supplemental)\b.{0,60}$"
)
LETTERED = re.compile(r"(?m)^A\.?\d*\.? +[A-Z][\w’'-]+(?: +[\w’'&-]+){0,8}$")  # an appendix called "A. Limitations"
DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>{}]+")
ARXIV = re.compile(r"(?i)(?:arxiv[:.\s/]*(?:abs/|preprint\s*)?(?:arxiv:)?|abs/)(\d{4}\.\d{4,5})")


def _identifiers(text):
    text = re.sub(r"(10\.\d{4,9}/\S*[./_-]) (?=\S*\d)", r"\1", text)  # split by a line break
    doi = DOI.search(text.replace("\\_", "_"))
    arxiv = ARXIV.search(text)
    doi = re.sub(r"[).,;\]]+$", "", doi.group(0)) if doi else ""
    if m := re.match(r"(?i)10\.48550/arxiv\.(\d{4}\.\d{4,5})", doi):
        return "", m.group(1)
    return doi.lower(), arxiv.group(1) if arxiv else ""


def references_in_pdf(text):
    """Split the reference list of a PDF into entries, as well as text allows."""
    starts = list(HEADING.finditer(text))
    if not starts:
        return []
    body = text[starts[-1].end() :]
    ends = [m.start() for m in (AFTER.search(body), LETTERED.search(body)) if m]
    body = body[: min(ends, default=len(body))]
    lines = [line.strip() for line in body.split("\n") if line.strip() and not re.fullmatch(r"\d{1,4}", line.strip())]
    numbered = [bool(re.match(r"(\[\d{1,3}\]|\d{1,3}\.)\s*\S", line)) for line in lines]
    if sum(numbered) >= max(3, len(lines) / 12):
        first = numbered
    elif sum(bool(re.match(r"\[[^\]]{2,30}\]", line)) for line in lines) >= 3:
        first = [bool(re.match(r"\[[^\]]{2,30}\]", line)) for line in lines]
    else:  # author-year lists: a new entry starts with a name after a full stop
        name = re.compile(r"[A-ZÀ-Þ][\w'’\-]+(?:,| [A-Z]\.| [A-ZÀ-Þ][\w'’\-]+(?:,| and| [A-Z]\.))")
        first = [
            i == 0
            or bool(name.match(line))
            and bool(re.search(r"((?<!\b[A-Z])\.|\d{4}[a-z]?\)?|https?://\S+|10\.\d{4,}/\S+)$", lines[i - 1]))
            for i, line in enumerate(lines)
        ]
    entries = []
    for line, new in zip(lines, first, strict=True):
        if new or not entries:
            entries.append(line)
        else:
            joined = entries[-1]
            entries[-1] = joined[:-1] + line if joined.endswith("-") and line[:1].islower() else f"{joined} {line}"
    out = []
    for number, raw in enumerate(entries, 1):
        label = re.match(r"\[([^\]]{1,30})\]\s*|(\d{1,3})\.\s+", raw)
        clean = raw[label.end() :] if label else raw
        if len(clean) < 25 or not re.search(r"(19|20)\d\d|\d{4}\.\d{4}|https?:", clean):
            continue
        doi, arxiv = _identifiers(clean)
        out.append(
            {
                "key": (label and (label.group(1) or label.group(2))) or str(number),
                "raw": clean,
                "doi": doi,
                "arxiv": arxiv,
                "guess": _guess_title(clean),
            }
        )
    return out


def _guess_title(raw):
    """In most styles the title is the first sentence after the authors."""
    if quoted := re.search(r"[“\"]([^”\"]{12,})[,.]?[”\"]", raw):
        return quoted.group(1)
    pieces = [p.strip() for p in re.split(r"(?<=[a-z)\d?\]])[.?]\s+|(?<=\))[,:]?\s+(?=[A-Z])", raw)]
    for piece in pieces[1:]:
        if (
            len(piece) >= 10
            and len(piece.split()) >= 2
            and not re.match(r"(?i)\(?\d{4}|in\b|arxiv|https?:|pages?\b|vol", piece)
        ):
            return piece[:250]
    return raw[:250]


# --- LaTeX projects ----------------------------------------------------------


def unzip(archive, folder):
    """Unpack an Overleaf download, refusing entries that point outside it."""
    folder = Path(folder)
    try:
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise PaperError("That ZIP is larger than 300 MB once unpacked.")
            for item in z.infolist():
                name = PurePosixPath(item.filename.replace("\\", "/"))
                if name.is_absolute() or ".." in name.parts or ":" in item.filename:
                    raise PaperError("That ZIP contains unsafe file paths, so it was not opened.")
                if name.parts and name.parts[0] == "__MACOSX":
                    continue
                target = folder.joinpath(*name.parts)
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(item))
    except zipfile.BadZipFile:
        raise PaperError("That file is not a working ZIP. Download it from Overleaf again.") from None


def find_main(folder):
    """The main file is the one with a document in it; prefer the usual names."""
    candidates = []
    for path in Path(folder).rglob("*.tex"):
        text = read_text(path)
        if r"\begin{document}" in text and r"\documentclass" in text:
            depth = len(path.relative_to(folder).parts)
            usual = path.stem.lower() in ("main", "paper", "ms", "thesis", "article")
            candidates.append((depth, not usual, -len(text), path))
    if not candidates:
        raise PaperError(r"No main .tex file was found, meaning one with \documentclass and \begin{document}.")
    return min(candidates)[3]


def strip_comment(line):
    return re.split(r"(?<!\\)%", line, maxsplit=1)[0]


def flatten(tex_path, base, depth=0):
    """Inline \\input and \\include, because the agent edits a single file."""
    if depth > 8:
        raise PaperError(r"The \input files include each other in a loop.")

    def replace(match):
        name = match.group(2).strip()
        for candidate in (base / name, base / f"{name}.tex"):
            if candidate.is_file() and candidate.resolve().is_relative_to(base.resolve()):
                return flatten(candidate, base, depth + 1)
        return match.group(0)

    out = []
    for line in read_text(tex_path).split("\n"):
        code = strip_comment(line)
        if re.search(r"\\(input|include)\s*\{", code):
            line = re.sub(r"\\(input|include)\s*\{([^}]+)\}", replace, code)
        out.append(line)
    return "\n".join(out)


def parse_bib(text):
    entries = {}
    for chunk in re.split(r"(?m)^\s*(?=@)", text):
        head = re.match(r"@(\w+)\s*[{(]\s*([^,\s]+)\s*,", chunk)
        if not head or head.group(1).lower() in ("comment", "string", "preamble"):
            continue
        fields = {"type": head.group(1).lower()}
        for field in ("title", "author", "year", "date", "journal", "booktitle", "doi", "eprint", "url", "note"):
            m = re.search(
                rf"(?is)\b{field}\s*=\s*(?:\{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}|\"([^\"]*)\"|(\w+))",
                chunk,
            )
            if m:
                value = next(g for g in m.groups() if g is not None)
                fields[field] = re.sub(r"[{}\s]+", " ", value).strip()
        entries[head.group(2)] = fields
    return entries


def bibliography(tex, folder):
    """Every reference the paper can cite, as {key: fields}, and missing files."""
    names = []
    for group in re.findall(r"\\bibliography\s*\{([^}]+)\}", tex):
        names += [n.strip() for n in group.split(",")]
    names += re.findall(r"\\addbibresource(?:\[[^\]]*\])?\{([^}]+)\}", tex)
    entries, missing = {}, []
    for name in names:
        path = folder / (name if name.endswith(".bib") else f"{name}.bib")
        if not path.is_file():
            missing.append(path.name)
            continue
        entries |= parse_bib(read_text(path))
    for key in re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        entries.setdefault(key, {})
    return entries, missing


def cited_keys(tex):
    body = "\n".join(strip_comment(line) for line in tex.split("\n"))
    keys = set()
    for group in re.findall(r"\\(?:no)?[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}", body):
        keys |= {k.strip() for k in group.split(",") if k.strip() not in ("", "*")}
    return keys


# --- The check on numbers and citations --------------------------------------

NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w])")


def numbers(text):
    return {n.replace(",", "") for n in NUMBER.findall(text)}


def prose_numbers(tex):
    """Numbers a reader sees, without layout lengths, labels or file names."""
    body = tex.split(r"\begin{document}", 1)[-1]
    body = "\n".join(strip_comment(line) for line in body.split("\n"))
    body = re.sub(
        r"\\(?:includegraphics|label|ref|eqref|autoref|cref|Cref|cite\w*|vspace|hspace|"
        r"setlength|resizebox|begin|bibitem|url|href|input)\*?(?:\[[^\]]*\])*(?:\{[^{}]*\})+",
        " ",
        body,
    )
    body = re.sub(r"\d*\.?\d+\s*(?:pt|em|ex|cm|mm|in|\\\w*width|\\\w*height)\b", " ", body)
    return numbers(body)


def _in_order(values):
    return sorted(values, key=lambda n: (float(n) if n.count(".") < 2 else 0, n))


def check(before, after, evidence, references):
    """What a careful author would look for before accepting a rewrite."""
    known = prose_numbers(before) | numbers(evidence)
    return {
        "new_numbers": _in_order(prose_numbers(after) - known),
        "lost_numbers": _in_order(prose_numbers(before) - prose_numbers(after)) if before else [],
        "unknown_citations": sorted(cited_keys(after) - set(references)),
        "lost_citations": sorted(cited_keys(before) - cited_keys(after)) if before else [],
    }


# --- Changes the author accepts one at a time --------------------------------


def _words(text):
    return re.findall(r"\s+|\w+|[^\w\s]", text)


def _marked(old, new):
    """Split both sides into (changed, text) runs for word-level highlighting."""
    a, b = _words(old), _words(new)
    left, right = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i2 > i1:
            left.append([op != "equal", "".join(a[i1:i2])])
        if j2 > j1:
            right.append([op != "equal", "".join(b[j1:j2])])
    return left, right


def _opcodes(old, new):
    a, b = old.split("\n"), new.split("\n")
    codes = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "replace" and i2 - i1 == j2 - j1:
            # Rewritten line by line, so let the author judge line by line.
            codes += [(op, i1 + n, i1 + n + 1, j1 + n, j1 + n + 1) for n in range(i2 - i1)]
        else:
            codes.append((op, i1, i2, j1, j2))
    return a, b, codes


def changes(old, new, evidence="", references=()):
    """List every changed passage, with a warning on those that need care."""
    a, b, codes = _opcodes(old, new)
    known = prose_numbers(old) | numbers(evidence)
    listed, section = [], ""
    for op, i1, i2, j1, j2 in codes:
        before, after = "\n".join(a[i1:i2]), "\n".join(b[j1:j2])
        if op != "equal" and (before.strip() or after.strip()):
            left, right = _marked(before, after)
            warnings = [f"New number: {n}" for n in _in_order(prose_numbers(after) - known)]
            warnings += [f"Citation not in your .bib: {c}" for c in sorted(cited_keys(after) - set(references))]
            headings = re.findall(r"\\(?:sub)*section\*?\{([^}]*)\}", after)
            listed.append(
                {
                    "id": len(listed),
                    "section": headings[0] if headings else section,
                    "before": left,
                    "after": right,
                    "warnings": warnings,
                }
            )
        for line in b[j1:j2]:
            if heading := re.search(r"\\(?:sub)*section\*?\{([^}]*)\}", line):
                section = heading.group(1)
    return listed


def merge(old, new, accepted):
    """Rebuild the paper with only the accepted changes."""
    a, b, codes = _opcodes(old, new)
    accepted, out, index = set(accepted), [], 0
    for op, i1, i2, j1, j2 in codes:
        if op == "equal":
            out += a[i1:i2]
            continue
        if "\n".join(a[i1:i2]).strip() or "\n".join(b[j1:j2]).strip():
            out += b[j1:j2] if index in accepted else a[i1:i2]
            index += 1
        else:
            out += a[i1:i2]
    return "\n".join(out)


def references_in_bib(entries):
    """The same shape as references_in_pdf, from .bib fields."""
    out = []
    for key, fields in entries.items():
        if not fields.get("title"):
            continue
        doi, _ = _identifiers(fields.get("doi", "") or fields.get("url", ""))
        _, arxiv = _identifiers(
            " ".join(f"arxiv:{fields.get(f, '')}" for f in ("eprint",))
            + " "
            + " ".join(fields.get(f, "") for f in ("doi", "url", "journal", "note"))
        )
        names = [n.strip() for n in re.split(r"\s+and\s+", fields.get("author", "")) if n.strip()]
        surnames = [n.split(",")[0] if "," in n else n.split()[-1] for n in names if n.lower() != "others"]
        out.append(
            {
                "key": key,
                "title": fields["title"],
                "authors": surnames,
                "year": (fields.get("year") or fields.get("date", ""))[:4],
                "doi": doi,
                "arxiv": arxiv,
                "type": fields.get("type", ""),
                "raw": " ".join(fields.get(f, "") for f in ("author", "title", "year")),
            }
        )
    return out

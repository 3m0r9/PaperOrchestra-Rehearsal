"""Looks papers up in public databases. No key, no AI.

Crossref covers most journals and records retractions, including those from
Retraction Watch. OpenAlex adds conferences and preprints. arXiv covers its own.
"""

import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from xml.etree import ElementTree

import requests

from . import HOMEPAGE, VERSION

LIMIT = 400
WITHDRAWN = {"retraction", "withdrawal", "removal", "partial_retraction"}
# These are often missing from the databases even when they are real.
RARELY_LISTED = {
    "book",
    "misc",
    "online",
    "manual",
    "techreport",
    "phdthesis",
    "mastersthesis",
    "thesis",
    "unpublished",
    "report",
    "software",
    "dataset",
}

WEB = r"(?i)https?:|www\.|\b(?:ph\.?d\.?|master'?s?) thesis|technical report|\bpress\b|\bblog\b|accessed"

_local = threading.local()


def _session():
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers["User-Agent"] = f"PaperOrchestraRehearsal/{VERSION} (+{HOMEPAGE})"
    return _local.session


class Unreachable(Exception):
    pass


def fetch(url, **params):
    """GET with patience. None means the database has no such record."""
    if standin := os.environ.get("REHEARSAL_STANDIN"):
        url = f"{standin}/db/{url.split('://')[1]}"
    for attempt in range(4):
        try:
            answer = _session().get(url, params=params, timeout=25)
        except requests.RequestException:
            time.sleep(1 + attempt)
            continue
        if answer.status_code == 200:
            return answer
        if answer.status_code in (400, 404):
            return None
        try:
            wait = float(answer.headers.get("Retry-After", 0))
        except ValueError:
            wait = 0
        time.sleep(min(max(wait, 1.5 * 2**attempt), 20))
    raise Unreachable(url)


# --- Comparing titles --------------------------------------------------------


def plain(text):
    """Lower-case letters and digits only, without accents or LaTeX."""
    text = re.sub(r"\\[`'^\"~=.uvHtcdbkr]\s*\{?(\w)\}?", r"\1", text or "")
    text = re.sub(r"<[^>]+>|\\[a-zA-Z]+", " ", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"\w+", text))


def similar(a, b):
    a, b = plain(a), plain(b)
    if not a or not b:
        return 0.0
    # A subtitle is often left out of one of the two.
    short, long = sorted((a, b), key=len)
    if len(short.split()) >= 4 and long.startswith(short + " "):
        return 0.95
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


# --- Databases ---------------------------------------------------------------


def _crossref(item):
    dates = (item.get(k, {}).get("date-parts", [[None]])[0][0] for k in ("issued", "published", "created"))
    title = (item.get("title") or [""])[0]
    notices = [u for u in item.get("updated-by") or [] if u.get("type") in WITHDRAWN]
    return {
        "source": "Crossref",
        "title": re.sub(r"\s+", " ", title),
        "doi": item.get("DOI", "").lower(),
        "authors": [a.get("family") or a.get("name", "") for a in item.get("author") or []],
        "year": next((d for d in dates if d), None),
        "abstract": "",
        "retracted": bool(notices) or bool(re.match(r"(?i)\W*(retracted|withdrawn)\b", title)),
        "url": "https://doi.org/" + item.get("DOI", ""),
    }


def _openalex(item):
    words = {}
    for word, places in (item.get("abstract_inverted_index") or {}).items():
        words.update(dict.fromkeys(places, word))
    names = [a["author"].get("display_name") or "" for a in item.get("authorships") or []]
    return {
        "source": "OpenAlex",
        "title": item.get("title") or "",
        "year": item.get("publication_year"),
        "doi": (item.get("doi") or "").removeprefix("https://doi.org/").lower(),
        "names": names,
        "authors": [n.split()[-1] for n in names if n],
        "retracted": bool(item.get("is_retracted")),
        "abstract": " ".join(words[i] for i in sorted(words)),
        "cited": item.get("cited_by_count") or 0,
        "venue": ((item.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
        "date": item.get("publication_date"),
        "url": item.get("doi") or item.get("id") or "",
    }


def by_doi(doi):
    answer = fetch("https://api.crossref.org/works/" + requests.utils.quote(doi, safe="/"))
    if answer:
        return _crossref(answer.json()["message"])
    answer = fetch("https://api.openalex.org/works/doi:" + requests.utils.quote(doi, safe="/"))
    return _openalex(answer.json()) if answer else None


def doi_exists(doi):
    answer = fetch("https://doi.org/api/handles/" + requests.utils.quote(doi, safe="/"))
    return bool(answer) and answer.json().get("responseCode") == 1


_arxiv_turn = threading.Lock()


def _arxiv(**query):
    with _arxiv_turn:  # arXiv asks for one request every three seconds
        answer = fetch("https://export.arxiv.org/api/query", **query)
        time.sleep(0 if os.environ.get("REHEARSAL_STANDIN") else 3)
    space, out = {"a": "http://www.w3.org/2005/Atom"}, []
    for entry in ElementTree.fromstring(answer.content).iterfind("a:entry", space) if answer else []:
        if entry.find("a:published", space) is None:
            continue
        out.append(
            {
                "source": "arXiv",
                "title": " ".join(entry.findtext("a:title", "", space).split()),
                "doi": "",
                "authors": [n.text.split()[-1] for n in entry.iterfind("a:author/a:name", space)],
                "year": int(entry.findtext("a:published", "0", space)[:4]),
                "retracted": False,
                "abstract": "",
                "url": re.sub(r"v\d+$", "", entry.findtext("a:id", "", space)).replace("http:", "https:"),
            }
        )
    return out


def by_arxiv(number):
    return next(iter(_arxiv(id_list=number, max_results=1)), None)


def arxiv_search(title):
    words = plain(title).split()[:12]
    return (
        _arxiv(search_query=" AND ".join(f"ti:{w}" for w in words if len(w) > 3), max_results=3)
        if len(words) > 2
        else []
    )


def crossref_search(text, rows=5):
    fields = "DOI,title,author,issued,published,created,updated-by"
    answer = fetch(
        "https://api.crossref.org/works", **{"query.bibliographic": text[:400], "rows": rows, "select": fields}
    )
    return [_crossref(i) for i in answer.json()["message"]["items"]] if answer else []


def openalex_search(text, rows=5, titles_only=True):
    words = " ".join(plain(text).split()[:30])
    if not words:
        return []
    query = {"filter": f"title.search:{words}"} if titles_only else {"search": words}
    answer = fetch("https://api.openalex.org/works", **query, **{"per-page": rows})
    return [_openalex(i) for i in answer.json()["results"]] if answer else []


# --- Checking a reference list -----------------------------------------------


def look_up(entry):
    """Compare one reference with the databases and say what was found.

    `entry` has title, authors (surnames), year, doi, arxiv, type and raw.
    """
    found, down, notes = [], [], []

    def attempt(name, search, *args):
        try:
            result = search(*args)
        except (Unreachable, ValueError, KeyError, ElementTree.ParseError):
            down.append(name)
            return []
        return result if isinstance(result, list) else [result] if result else []

    def score(record):
        """How surely this record is the paper that was cited."""
        if entry.get("title"):
            return similar(entry["title"], record["title"])
        # From a PDF only the whole line is known. Ignore spaces, because line
        # breaks split words, and ask for the author too when the title is short.
        title = plain(record["title"]).replace(" ", "")
        if len(title) >= 8 and title in plain(entry["raw"]).replace(" ", ""):
            return 1.0 if len(title) >= 25 or fits(record)[0] else 0.0
        return similar(entry.get("guess"), record["title"])

    def fits(record):
        cited = plain(" ".join(entry.get("authors") or []) or entry["raw"])
        same_author = (
            not record["authors"] or not cited or any(plain(a) in cited for a in record["authors"][:3] if plain(a))
        )
        years = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", str(entry.get("year") or entry["raw"]))]
        same_year = not years or not record["year"] or any(abs(y - record["year"]) <= 1 for y in years)
        return same_author, same_year

    renamed = []

    def elsewhere(kind, record):
        if fits(record)[0] and record["authors"]:
            renamed.append(record)
            notes.append(f"Its {kind} leads to a paper by the same authors with another title: {record['title']}")
        else:
            notes.append(f"Its {kind} belongs to another paper: {record['title']}")

    if entry.get("doi"):  # the surest way in
        records = attempt("Crossref", by_doi, entry["doi"])
        found += records
        if records and score(records[0]) < 0.6:
            elsewhere("DOI", records[0])
        elif not records and not down and not (attempt("doi.org", doi_exists, entry["doi"]) or down):
            notes.append("Its DOI does not exist.")
    if entry.get("arxiv"):
        records = attempt("arXiv", by_arxiv, entry["arxiv"])
        found += records
        if records and score(records[0]) < 0.6:
            elsewhere("arXiv number", records[0])

    def matches():
        return sorted((r for r in found if score(r) >= 0.88), key=lambda r: (-sum(fits(r)), -score(r)))

    if not matches() or not all(fits(matches()[0])):
        found += attempt(
            "Crossref",
            crossref_search,
            entry["title"] + " " + " ".join(entry.get("authors", [])[:2]) if entry.get("title") else entry["raw"],
        )
    if not matches() or not all(fits(matches()[0])):
        found += attempt("OpenAlex", openalex_search, entry.get("title") or entry.get("guess") or entry["raw"])

    if not matches() and not renamed:  # the title index has gaps that the full search does not
        found += attempt("OpenAlex", openalex_search, entry.get("title") or entry.get("guess") or "", 5, False)
    if not matches() and not renamed:
        found += attempt("arXiv", arxiv_search, entry.get("title") or entry.get("guess") or "")

    good = matches() or renamed
    if good and not entry.get("title"):
        # A line break in the PDF often cuts a DOI in two, so do not blame the author.
        notes[:] = [n for n in notes if n != "Its DOI does not exist."]
    answer = {k: entry.get(k) for k in ("key", "title", "raw")} | {"notes": notes, "match": None}
    if good:
        best = good[0]
        answer["match"] = {k: best[k] for k in ("title", "year", "url", "source")} | {"authors": best["authors"][:3]}
        same_author, same_year = fits(best)
        if any(r["retracted"] for r in good if fits(r) == fits(best)):
            verdict = "retracted"
            notes.insert(0, "This paper has been retracted or withdrawn.")
        elif not same_author:
            verdict = "different"
            notes.append(f"The authors differ. {best['source']} lists {', '.join(best['authors'][:3])}.")
        elif not same_year:
            verdict = "different"
            notes.append(f"The year differs. {best['source']} says {best['year']}.")
        else:
            verdict = "different" if notes else "found"
    elif down:
        verdict = "unchecked"
        notes.append(f"{' and '.join(dict.fromkeys(down))} did not answer, so this could not be checked.")
    elif not notes and (entry.get("type") in RARELY_LISTED or not entry.get("title") and re.search(WEB, entry["raw"])):
        verdict = "unchecked"
        notes.append("Not in the databases. That is common for books, theses, reports, software and web pages.")
    else:
        verdict = "missing"
        notes.append("No paper with this title was found in Crossref, OpenAlex or arXiv.")
        if not entry.get("title"):
            notes.append("This line was read from a PDF, so look it up yourself before you change anything.")
    return answer | {"verdict": verdict}


def check_all(entries, progress=lambda done, total: None):
    entries, done, lock = entries[:LIMIT], [0], threading.Lock()

    def one(entry):
        result = look_up(entry)
        with lock:
            done[0] += 1
            progress(done[0], len(entries))
        return result

    with ThreadPoolExecutor(5) as pool:
        return list(pool.map(one, entries))

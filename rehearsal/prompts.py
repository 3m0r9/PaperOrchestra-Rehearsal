"""Instructions this app adds. PaperOrchestra's own prompts are not repeated here."""

# The stock refinement prompt forbids stating limitations and removes author
# names. That suits a blind benchmark, not somebody's thesis or journal paper.
AUTHOR_RULES = """
### OVERRIDING RULES FROM THE AUTHOR (these win over anything above)
- Keep every limitation, caveat and threat to validity already in the paper.
  You may state a limitation that the evidence supports.
- Keep the title, author block, affiliations, acknowledgements and funding as
  they are. Do not anonymise the paper.
- Do not add any number, result, baseline, dataset or citation that is not in
  the current LaTeX source, the experimental log or the citation map.
- If a weakness needs a new experiment, leave the text alone and list it in the
  worklog under "needs_author" with one sentence on what is missing.
- Keep the author's voice. Change a sentence only when it fixes a listed
  weakness, a question or an error. Leave every other line exactly as it is,
  including its line breaks.
"""

# Added to PaperOrchestra's reviewer prompt, one per reviewer.
SPECIALISTS = [
    (
        "Methods",
        "Concentrate on methods: study design, controls, baselines, data leakage, sample size, statistics, uncertainty and whether others could reproduce the work.",
    ),
    (
        "Novelty",
        "Concentrate on originality and related work: what is new compared with the closest earlier papers, and which important work is missing.",
    ),
    (
        "Evidence",
        "Concentrate on whether the evidence supports the claims: overstated conclusions, missing comparisons, and numbers that disagree between abstract, text, tables and figures.",
    ),
    (
        "Clarity",
        "Concentrate on how the paper reads: structure, undefined terms, unclear figures and tables, and what a reader from a neighbouring field would not follow.",
    ),
    (
        "Reproducibility",
        "Concentrate on what somebody would need to repeat the work: data, code, settings, compute and missing steps.",
    ),
]

CLOSEST_WORK = """
These published papers were found by a database search on the paper's topic. Compare the paper with them where they
are relevant, and name them. The list may miss important work, so do not treat it as complete. Never invent a paper.
"""

QUERIES = """Read this paper and write three short searches that would find the published work closest to it.
Each has three to seven keywords, no quotation marks, no author names and nothing confidential such as unpublished
results. Answer only with JSON:
```json
{"queries": ["...", "...", "..."]}
```"""

LOCATE = """You are helping an author act on a review of their paper. Below are the paper, page by page, and the
numbered points of the review. For each point give:
- "quote": the exact words in the paper that the point is about, copied character for character, one sentence or less.
  Leave it empty if the point is about something missing or about the whole paper. Never write words that are not there.
- "action": one concrete thing the author can do, in one or two sentences. Do not ask for results to be made up.
- "size": "major" if it could decide acceptance, otherwise "minor".

Answer only with JSON:
```json
{"points": [{"id": 1, "quote": "...", "action": "...", "size": "major"}]}
```"""

CLAIMS = """List the paper's main claims, at most twelve, most important first: results, comparisons, "first", "best",
"significantly" and general conclusions. For each, look for the evidence inside this paper only. Give:
- "claim": the exact words of the claim, copied character for character, one sentence or less.
- "evidence": the exact words, or the table or figure caption, that support it best, copied character for character.
  Leave it empty if there is none.
- "verdict": "supported" if the evidence shows it, "partly" if it shows less than the claim says, "not shown" if there
  is no evidence in the paper.
- "why": one sentence.
Be strict. A claim is not evidence for itself. Answer only with JSON:
```json
{"claims": [{"claim": "...", "evidence": "...", "verdict": "partly", "why": "..."}]}
```"""

RESPOND = """You help authors answer the peer reviews of their paper. Below are the paper and the reviews they received.
Split the reviews into single points, in their original order, and draft an answer to each one.

For each point give:
- "reviewer": the reviewer's name or number as written, or "Reviewer".
- "comment": the exact words of the point, copied character for character from the review.
- "kind": "request", "question", "criticism" or "praise".
- "reply": a draft in the authors' voice ("we"). Thank reviewers only where it is natural, not every time. Answer the
  point directly. If the reviewer is right, say so. If the paper already covers it, quote where. If the reviewer
  misread something, explain it politely and offer a clearer wording.
- "change": what to change in the paper, or an empty string.
- "where": the exact words in the paper this is about, or an empty string.
- "todo": what only the authors can do, such as a new experiment or a decision, or an empty string.

Strict rules:
- Never claim that an experiment, analysis or change has been done. The authors have not done it yet.
- Never invent numbers, results or citations. Where one is needed, write [AUTHOR: what is needed].
- Cover every point, including small ones. Do not merge points from different reviewers.

Answer only with JSON:
```json
{"points": [{"reviewer": "...", "comment": "...", "kind": "...", "reply": "...", "change": "...", "where": "...", "todo": "..."}]}
```"""

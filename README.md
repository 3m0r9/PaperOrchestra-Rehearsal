<div align="center">

<img src="packaging/icon.png" width="104" alt="">

# PaperOrchestra Rehearsal

**Hear what Reviewer 2 will say while you can still fix it.**

A free desktop app that reviews your paper, checks every reference, improves your text one change at a time<br>and helps you answer your reviewers. Built on Google Research's [PaperOrchestra](https://github.com/google-research/paper-orchestra).

[**Download for Windows or Mac**](https://github.com/3m0r9/PaperOrchestra-Rehearsal/releases) &nbsp;&nbsp; [What it does](#what-it-does) &nbsp;&nbsp; [How far to trust it](#how-far-to-trust-it) &nbsp;&nbsp; [Privacy](#where-your-paper-goes)

[![Build](https://github.com/3m0r9/PaperOrchestra-Rehearsal/actions/workflows/build.yml/badge.svg)](https://github.com/3m0r9/PaperOrchestra-Rehearsal/actions/workflows/build.yml)

</div>

![A paper is dropped into the app. Three reviewers read it at the same time, each shown as a line in a musical score. Then a list of points to fix appears, each with the sentence and page it is about.](docs/demo.gif)

<div align="center"><sub>A recording of the app with an invented paper and prepared answers. A real review takes longer.</sub></div>

## Start with your references

No account, no key, no AI. Drop in a PDF, a LaTeX ZIP or a `.bib` file, and the app looks up every reference in Crossref, OpenAlex and arXiv.

![Seven references were checked. One is retracted, one does not exist, one has the wrong year and four are confirmed.](docs/check.png)

This list had three planted mistakes: a retracted paper, a wrong year and a paper that does not exist. The app found all three.

## What it does

| | You give it | You get |
| --- | --- | --- |
| **Check** | PDF, LaTeX or `.bib` | References that do not exist, were retracted or have wrong details. Broken `\ref`s, missing figures, leftover TODOs, abstract numbers that appear nowhere else, and names left in a double-blind paper |
| **Review** | PDF | Up to five reviewers, each looking for something else: methods, novelty, evidence, clarity, reproducibility. A checklist where points link to the exact sentence and page. A table of your claims and whether the paper supports them. The closest published work |
| **Revise** | LaTeX and your real results | Suggested rewrites side by side with your text. You accept or refuse each one, and the app builds a PDF from only what you accepted |
| **Respond** | Your paper and the reviews you received | A draft reply to every point, a list of what only you can do, and a warning about any sentence that has no answer yet |
| **Write** | An idea, your results and figures | A first draft in an IEEE, ACM, Elsevier, Springer, ICLR, CVPR or plain template, or your own |

Reviews, checks and replies open in Word. Everything is saved in your Documents folder, and your own files are never changed.

## Download

Get the newest version from the [releases page](https://github.com/3m0r9/PaperOrchestra-Rehearsal/releases). You do not need Python or LaTeX.

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `PaperOrchestra-Rehearsal-Setup.exe` |
| Mac with Apple silicon (M1 or later) | `PaperOrchestra-Rehearsal-mac-apple-silicon.dmg` |
| Mac with Intel | `PaperOrchestra-Rehearsal-mac-intel.dmg` |

The app is not code-signed yet, so your computer warns you the first time.

- **Windows:** choose **More info**, then **Run anyway**.
- **Mac:** open the app once and close the warning. Then go to **System Settings, Privacy & Security** and choose **Open Anyway**.

### Choose a model

Check needs none. For the other tools, connect one in Settings:

- **Google Gemini**, which PaperOrchestra was built for and the only one here that can search Google
- **OpenAI**, **Anthropic Claude** or **OpenRouter**
- **A model on your own computer**, through Ollama or LM Studio

You pay the provider directly. The app shows the tokens used and an estimated price while it works. If something stops halfway, press **Continue**: finished steps are not paid for twice.

## How far to trust it

Language models invent things, so the app checks them with ordinary code wherever it can.

- **Quotes.** A quotation is shown only if those words really are in your paper. If the model misquotes, you see the point without a quote.
- **Numbers.** Every number in a rewrite that is in neither your paper nor your results is flagged. So is every number that disappeared.
- **Citations.** Every citation that is not in your references is flagged.
- **Replies.** The prompts forbid claiming work you have not done. Gaps are marked `[AUTHOR: …]` for you to fill in.

**How good is the reference check?** We ran it on the PDFs of three arXiv papers ([1706.03762](https://arxiv.org/abs/1706.03762), [2412.11948](https://arxiv.org/abs/2412.11948), [2604.05018](https://arxiv.org/abs/2604.05018)) in December 2026:

| 103 references | |
| --- | --- |
| Confirmed | 97 |
| Title or year differs from the databases | 2 |
| Could not be checked | 3 |
| Wrongly reported as not found | 1 |

This is a small test on machine learning papers. Fields with many books, or with journals that are not in English, will have more references it cannot check.

**What it cannot do**

- It cannot tell you whether your paper will be accepted. Scores are a model's opinion and change from run to run.
- "Confirmed" means the paper exists. It does not mean the paper says what you cite it for.
- A clean check does not make a claim true. You still have to read everything.
- We have not measured how well the reviews match those of human reviewers.

## Is this really PaperOrchestra?

Yes. The app does not copy or imitate it. `scripts/fetch_vendor.py` downloads PaperOrchestra from Google's repository at a [fixed commit](https://github.com/google-research/paper-orchestra/tree/93a0d18f4d099aacf786c329e274f2c50777243f), and the files stay exactly as Google published them.

| Part | Where it comes from |
| --- | --- |
| Reviewer and chair prompts, scoring | PaperOrchestra |
| Outline, literature, writing, refinement and layout agents | PaperOrchestra |
| Reading and building PDFs | Replaced, so that you need no LaTeX |
| Specialist reviewers, closest work, quotes, claims | Added. Choose **Google's original panel** to review without the specialists |
| Rules for rewriting: keep the author's facts, invent nothing | Added to the refinement agent |
| Check, Respond, accepting single changes, other models | New in this app |

PaperOrchestra was designed to write papers from ideas and experiment logs. In [Google's human evaluation](https://arxiv.org/abs/2604.05018) it beat the other automated systems by 50 to 68 percentage points on literature review quality and 14 to 38 on overall quality. Those results are about its writing with Google's setup. They do not measure this app.

## Which tool fits you?

Several good projects grew out of PaperOrchestra. We studied them and learned from them.

| | Best if you |
| --- | --- |
| **PaperOrchestra Rehearsal** | have a paper, want criticism and checks, and do not want to install Python or LaTeX |
| [PaperOrchestra](https://github.com/google-research/paper-orchestra) | want the original research code, including its plotting agent |
| [PaperOrchestra skills](https://github.com/Ar9av/PaperOrchestra) | already work with a coding agent such as Claude Code or Cursor |
| [PaperOrchestra Studio](https://github.com/FelixJiashengFu/paper-orchestra-studio) | want a full writing workbench with many templates, mainly in Chinese |
| [Paper Orchestrator](https://github.com/sleimanelhajj/paper-orchestrator) | use Windows and want to work through a Claude or ChatGPT subscription |

## Where your paper goes

- **Check** sends reference titles to Crossref, OpenAlex and arXiv. Your text stays on your computer.
- **The other tools** send your paper from your computer straight to the provider you chose. There is no server of ours in between, and no tracking.
- **With a local model** your paper does not leave your computer.
- **Closest published work** and **Write** send a few search words about your topic to public paper databases. You can turn the first one off.
- **Your key** is kept in Windows Credential Manager or the macOS Keychain.
- LaTeX packages are downloaded from the Tectonic project the first time a paper needs them.

Read your provider's terms before you send unpublished work, above all on a free tier. [Google's terms](https://ai.google.dev/gemini-api/terms) say how that depends on where you live, and ask apps offered in the EEA, Switzerland and the UK to use paid services.

## Use it honestly

Use it for papers you are writing yourself. A paper you were asked to review for a journal or conference is confidential, so do not upload it. Many journals and universities have rules about AI help. Check yours, and say how you used it.

## Known limits

- Revise handles about 160,000 characters of LaTeX. Do a thesis chapter by chapter.
- Papers that use biblatex with biber need `backend=bibtex`, or LaTeX installed on your computer.
- Write does not draw figures. Add your own.
- Scanned PDFs need text recognition first.
- Small local models review much less well than large ones.

## Run it from source

You need Python 3.11 or later and Git.

```
git clone https://github.com/3m0r9/PaperOrchestra-Rehearsal.git
cd PaperOrchestra-Rehearsal
pip install -r requirements.txt
python scripts/fetch_vendor.py
python -m rehearsal
```

On Linux the app opens in your browser unless a web view for Python is installed.

The tests need no key and cost nothing. They run every tool from start to finish against a stand-in for the AI:

```
pip install -r requirements-build.txt
pytest
```

<details>
<summary>How the code fits together</summary>

| File | What it does |
| --- | --- |
| `rehearsal/work/` | One file for each tool: check, review, revise, respond, write |
| `rehearsal/bridge.py` | Loads PaperOrchestra and swaps the two modules a desktop app has to replace |
| `rehearsal/providers.py` | Speaks to Gemini, OpenAI, Anthropic, OpenRouter and local models |
| `rehearsal/scholar.py` | Looks up references |
| `rehearsal/preflight.py` | Finds submission mistakes |
| `rehearsal/papers.py` | Reads, compares and merges papers, with no model involved |
| `rehearsal/jobs.py` | Runs each job in its own process and keeps the library |
| `rehearsal/server.py` | Serves the window. It listens on this computer only and needs a secret |
| `rehearsal/ui/` | The interface, in plain HTML, CSS and JavaScript |

GitHub builds the Windows and Mac apps after every change and tests each from the inside. To make a release, change `VERSION` in `rehearsal/__init__.py` and `docs/release-notes.md`, wait until Build has passed, and run the **Release** workflow. It prepares a draft for you to publish, or updates the draft that is already there.

</details>

## Help improve it

The most useful thing you can send is a mistake: a real reference reported as missing, or a false one reported as fine. [Open an issue](https://github.com/3m0r9/PaperOrchestra-Rehearsal/issues) with the reference and what the app said. Please do not post unpublished papers there.

## Cite

If PaperOrchestra helped your research, cite the people who made it:

```bibtex
@article{song2026paperorchestra,
  title   = {PaperOrchestra: A Multi-Agent Framework for Automated AI Research Paper Writing},
  author  = {Song, Yiwen and Song, Yale and Pfister, Tomas and Yoon, Jinsung},
  journal = {arXiv preprint arXiv:2604.05018},
  year    = {2026}
}
```

To mention this app, use **Cite this repository** on the right of this page.

## Licence and credits

[Apache License 2.0](LICENSE). PaperOrchestra is by Google Research, [Tectonic](https://tectonic-typesetting.github.io) builds the PDFs, and the interface uses Google Sans and Material Symbols. [NOTICE](NOTICE) has the full list.

**This is an unofficial app. Google did not make it and does not endorse it.**

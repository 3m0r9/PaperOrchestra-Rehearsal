"""Loads PaperOrchestra with the few parts a desktop app must replace.

PaperOrchestra itself is unmodified. Two of its helper modules are swapped:
  utils.pdf_utils     needs PyMuPDF (AGPL), OpenCV and an installed LaTeX
  utils.openai_utils  needs OpenCV; providers.py speaks to OpenAI instead
"""

import os
import sys
import types

from . import latex, papers
from .paths import VENDOR


def _load_paper(pdf_path, num_pages=None, min_size=100):
    text = papers.pdf_text(pdf_path)
    if len(text) < min_size:
        raise papers.PaperError(
            "No text was found in this PDF. If it is a scan, run text recognition (OCR) on it first."
        )
    return text


def _compile_latex(cwd, pdf_file, texfile_name="template", timeout=900):
    """PaperOrchestra checks for the PDF afterwards, so failures only print."""
    try:
        built = latex.build(cwd, texfile_name, timeout)
    except latex.LatexError as error:
        print(f" >> LaTeX problem: {error}")
        return
    if built.resolve() != type(built)(pdf_file).resolve():
        os.replace(built, pdf_file)


def _pdf_to_grid_images(pdf_path, output_dir, scale=2.0):
    """Four pages to an image, which is how the layout reviewer sees a paper."""
    import pypdfium2 as pdfium
    from PIL import Image

    os.makedirs(output_dir, exist_ok=True)
    document = pdfium.PdfDocument(str(pdf_path))
    paths = []
    try:
        for start in range(0, len(document), 4):
            pages = [
                document[i].render(scale=scale).to_pil().convert("RGB")
                for i in range(start, min(start + 4, len(document)))
            ]
            w, h = max(p.width for p in pages), max(p.height for p in pages)
            grid = Image.new("RGB", (w * 2, h * 2), "white")
            for n, page in enumerate(pages):
                grid.paste(page, ((n % 2) * w, (n // 2) * h))
            path = os.path.join(output_dir, f"grid_{start // 4 + 1}.png")
            grid.save(path)
            paths.append(path)
    finally:
        document.close()
    return paths


def _no_openai(*args, **kwargs):
    raise ValueError("Use providers.py to reach OpenAI.")


def load(client):
    """Make PaperOrchestra importable and hand it our client."""
    if "utils.pdf_utils" in sys.modules:
        return
    if not (VENDOR / "methods").is_dir():
        raise RuntimeError("PaperOrchestra is missing. Run: python scripts/fetch_vendor.py")

    pdf = types.ModuleType("utils.pdf_utils")
    pdf.load_paper = _load_paper
    pdf.compile_latex = _compile_latex
    pdf.pdf_to_grid_images = _pdf_to_grid_images

    openai = types.ModuleType("utils.openai_utils")
    for name in (
        "call_openai_models_with_text_prompt",
        "call_openai_models_with_content",
        "parse_openai_json_results",
        "get_openai_image_part_from_path",
    ):
        setattr(openai, name, _no_openai)

    sys.path.insert(0, str(VENDOR))
    sys.modules["utils.pdf_utils"] = pdf
    sys.modules["utils.openai_utils"] = openai

    # Every call PaperOrchestra makes goes through this one object.
    from utils import gemini_utils

    gemini_utils._genai_client = client

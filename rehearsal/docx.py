"""Writes a plain Word document: headings, paragraphs, quotes and lists."""

import zipfile
from xml.sax.saxutils import escape

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
STYLES = {
    "title": ("Title", 'w:val="44"', "", 0),
    "h1": ("heading 1", 'w:val="30"', "<w:b/>", 0),
    "h2": ("heading 2", 'w:val="25"', "<w:b/>", 0),
    "text": ("Normal", 'w:val="22"', "", 0),
    "quote": ("Quote", 'w:val="22"', "<w:i/>", 500),
    "item": ("List Paragraph", 'w:val="22"', "", 360),
}


def _styles():
    out = ""
    for key, (name, size, weight, indent) in STYLES.items():
        keep = "<w:keepNext/>" if key in ("title", "h1", "h2") else ""
        out += (
            f'<w:style w:type="paragraph" w:styleId="{key}"{" w:default=" + chr(34) + "1" + chr(34) if key == "text" else ""}>'
            f'<w:name w:val="{name}"/><w:pPr>{keep}<w:spacing w:before="{240 if keep else 0}" w:after="120" w:line="276" w:lineRule="auto"/>'
            f'<w:ind w:left="{indent}"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Arial"/>{weight}'
            f"<w:sz {size}/><w:szCs {size}/></w:rPr></w:style>"
        )
    return f'<w:styles xmlns:w="{W}">{out}</w:styles>'


def _rtl(text):
    letters = [c for c in text if c.isalpha()]
    return sum("\u0590" <= c <= "\u08ff" for c in letters) > len(letters) / 2


def save(path, blocks):
    """`blocks` is a list of (style, text) pairs, using the styles above."""
    body = ""
    for style, text in blocks:
        text = "".join(c for c in str(text) if c >= " " or c in "\n\t")
        right = _rtl(text)
        lines = "<w:br/>".join(f'<w:t xml:space="preserve">{escape(line)}</w:t>' for line in text.split("\n"))
        body += (
            f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{"<w:bidi/>" if right else ""}</w:pPr>'
            f"<w:r>{'<w:rPr><w:rtl/></w:rPr>' if right else ''}{lines}</w:r></w:p>"
        )
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    kinds = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    links = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    page = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="700" w:footer="700" w:gutter="0"/></w:sectPr>'
    files = {
        "[Content_Types].xml": f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{kinds}.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{kinds}.styles+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" Type="{links}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" Type="{links}/styles" Target="styles.xml"/></Relationships>',
        "word/styles.xml": _styles(),
        "word/document.xml": f'<w:document xmlns:w="{W}"><w:body>{body}{page}</w:body></w:document>',
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, head + content)

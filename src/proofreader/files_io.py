"""Reading and writing documents.

.txt  — plain text (UTF-8, with a Latin-1 fallback).
.docx — read and written with the standard library only (a .docx is a zip
        of XML), so no extra dependency is bundled for Word support.
.pdf  — text extracted with pypdf (BSD-3-Clause). Scanned/image PDFs have
        no embedded text and will report that clearly.

Original files are never modified; exports are always new files.
"""

from __future__ import annotations

import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from .engine import Issue, Stats

SUPPORTED_SUFFIXES = {".txt", ".docx", ".pdf"}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(Exception):
    """Raised when a document cannot be read or contains no text."""


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def read_document(path: str | Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return _read_txt(path)
    if suffix == ".docx":
        return _read_docx(path)
    if suffix == ".pdf":
        return _read_pdf(path)
    raise DocumentError(
        f"Unsupported file type \u201c{suffix or path.name}\u201d. "
        "Proofreader opens .txt, .docx and .pdf files.")


def _read_txt(path: Path) -> str:
    raw = path.read_bytes()
    text = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    # Normalise Windows/Mac line endings so offsets and exports are stable.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise DocumentError(f"Could not read {path.name} as a Word "
                            f"document ({exc}).") from exc
    root = ET.fromstring(xml)
    paragraphs: list[str] = []
    for para in root.iter(f"{_W}p"):
        parts: list[str] = []
        for node in para.iter():
            if node.tag == f"{_W}t":
                parts.append(node.text or "")
            elif node.tag == f"{_W}tab":
                parts.append("\t")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    text = "\n\n".join(paragraphs).strip("\n")
    if not text.strip():
        raise DocumentError(f"{path.name} contains no text to proofread.")
    return text


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - bundled in the app
        raise DocumentError("PDF support (pypdf) is not installed.") from exc
    try:
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise DocumentError(f"Could not read {path.name} as a PDF "
                            f"({exc}).") from exc
    text = "\n\n".join(p for p in pages if p)
    if not text.strip():
        raise DocumentError(
            f"No text could be extracted from {path.name}. It may be a "
            "scanned/image PDF, which needs OCR before proofreading.")
    return text


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def write_txt(path: str | Path, text: str) -> Path:
    path = Path(path)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def write_docx(path: str | Path, text: str) -> Path:
    """Write a clean, minimal .docx (one paragraph per blank-line block)."""
    path = Path(path)
    paragraphs = []
    for block in text.split("\n\n"):
        lines = block.split("\n")
        runs = "<w:r><w:br/></w:r>".join(
            f'<w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r>'
            for line in lines)
        paragraphs.append(f"<w:p>{runs}</w:p>")
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>'
        + "".join(paragraphs)
        + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES)
        archive.writestr("_rels/.rels", _RELS)
        archive.writestr("word/document.xml", document)
    return path


def build_report(source_name: str, stats: Stats, issues: list[Issue],
                 accepted: int = 0, dismissed: int = 0) -> str:
    """Markdown proofreading report."""
    counts = Counter(i.category for i in issues)
    lines = [
        "# Proofreading report",
        "",
        f"- Document: {source_name}",
        f"- Words: {stats.words}",
        f"- Sentences: {stats.sentences}",
        f"- Average sentence length: {stats.average_sentence_length:.1f} words",
        f"- Long sentences (over 30 words): {stats.long_sentences}",
        f"- Flesch reading ease: {stats.flesch_reading_ease:.1f} "
        "(higher is easier to read)",
        f"- Issues remaining: {len(issues)}",
        f"- Fixes accepted: {accepted}",
        f"- Issues dismissed: {dismissed}",
        "",
        "## Issues by category",
        "",
    ]
    if counts:
        lines += [f"- {cat}: {n}" for cat, n in sorted(counts.items())]
    else:
        lines.append("- None. No issues found.")
    lines += ["", "## Remaining issues", ""]
    if issues:
        for issue in issues:
            line = f"- **{issue.category}** — {issue.message}"
            if issue.excerpt:
                line += f"  \n  > {issue.excerpt}"
            lines.append(line)
    else:
        lines.append("No remaining issues.")
    lines += ["", "Checked offline with Proofreader; the text never "
                  "left this computer.", ""]
    return "\n".join(lines)

"""File extraction/export, personal dictionary, stats and report tests."""

import zipfile

import pytest

from proofreader import PersonalDictionary, check_text, compute_stats
from proofreader.files_io import (
    DocumentError,
    build_report,
    read_document,
    write_docx,
    write_txt,
)


# -- txt ----------------------------------------------------------------------

def test_txt_round_trip(tmp_path):
    path = tmp_path / "note.txt"
    write_txt(path, "Café costs €3.50.\n\nSecond paragraph.")
    assert read_document(path) == "Café costs €3.50.\n\nSecond paragraph."


def test_txt_windows_line_endings_normalised(tmp_path):
    path = tmp_path / "windows.txt"
    path.write_bytes(b"First line.\r\n\r\nSecond paragraph.\r\n")
    assert read_document(path) == "First line.\n\nSecond paragraph.\n"


def test_txt_latin1_fallback(tmp_path):
    path = tmp_path / "old.txt"
    path.write_bytes("Café fermé".encode("cp1252"))
    assert "Café" in read_document(path)


# -- docx (stdlib reader/writer) ------------------------------------------------

def test_docx_round_trip(tmp_path):
    path = tmp_path / "doc.docx"
    text = "First paragraph with & <special> chars.\n\nSecond paragraph."
    write_docx(path, text)
    assert zipfile.is_zipfile(path)
    assert read_document(path) == text


def test_docx_export_opens_as_valid_package(tmp_path):
    path = tmp_path / "doc.docx"
    write_docx(path, "Hello world.")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
    assert "[Content_Types].xml" in names
    assert "word/document.xml" in names


def test_bad_docx_raises_document_error(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip at all")
    with pytest.raises(DocumentError):
        read_document(path)


# -- pdf ------------------------------------------------------------------------

def _make_pdf(path, text: str) -> None:
    """Minimal one-page PDF with embedded text, generated in-test."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF").encode()
    path.write_bytes(bytes(out))


def test_pdf_text_extraction(tmp_path):
    path = tmp_path / "sample.pdf"
    _make_pdf(path, "Proofreading works offline")
    assert "Proofreading works offline" in read_document(path)


def test_unsupported_extension(tmp_path):
    path = tmp_path / "sheet.xlsx"
    path.write_bytes(b"x")
    with pytest.raises(DocumentError):
        read_document(path)


# -- personal dictionary ----------------------------------------------------------

def test_personal_dictionary_persists(tmp_path):
    path = tmp_path / "dict.json"
    dictionary = PersonalDictionary(path)
    assert dictionary.add("Zorblax") is True
    assert dictionary.add("zorblax") is False  # already present
    assert "ZORBLAX" in dictionary
    reloaded = PersonalDictionary(path)
    assert "zorblax" in reloaded
    assert len(reloaded) == 1


def test_personal_dictionary_survives_corrupt_file(tmp_path):
    path = tmp_path / "dict.json"
    path.write_text("{not json", encoding="utf-8")
    assert len(PersonalDictionary(path)) == 0


# -- stats ------------------------------------------------------------------------

def test_stats_counts_and_readability():
    text = "The cat sat. The dog ran fast today."
    stats = compute_stats(text)
    assert stats.words == 8
    assert stats.sentences == 2
    assert stats.average_sentence_length == 4.0
    assert stats.long_sentences == 0
    assert stats.flesch_reading_ease > 80  # very easy text


def test_stats_empty_text():
    stats = compute_stats("")
    assert stats.words == 0
    assert stats.flesch_reading_ease == 0.0


# -- report -------------------------------------------------------------------------

def test_report_contents(spelling):
    text = "We organize the the scheme."
    issues = check_text(text, spelling)
    report = build_report("draft.docx", compute_stats(text), issues,
                          accepted=2, dismissed=1)
    assert "draft.docx" in report
    assert "Fixes accepted: 2" in report
    assert "Issues dismissed: 1" in report
    assert "Repeated word" in report
    assert "never" in report and "left this computer" in report


def test_ai_checker_is_disabled_stub():
    from proofreader.ai import DisabledAIChecker
    checker = DisabledAIChecker()
    assert checker.is_available() is False
    assert checker.check("anything") == []
    assert "coming later" in checker.name

"""Tests for multi-encoding CSV/TSV loading, delimiter detection, and structural anomalies."""

from __future__ import annotations

from pathlib import Path

from labqc.io_loader import detect_delimiter, load_csv_bytes, load_csv_file


def test_plain_utf8_reports_utf8_not_utf8_sig() -> None:
    raw = "sample_id,value\nS1,10.5\n".encode("utf-8")
    table = load_csv_bytes(raw, "plain.csv")
    assert table.encoding == "utf-8"


def test_embedded_nul_bytes_flagged_critical_and_stripped() -> None:
    raw = b"sample_id,value\nS1\x00,10.5\n"
    table = load_csv_bytes(raw, "nul.csv")
    assert any(f.code == "NUL_BYTES_DETECTED" and f.severity == "CRITICAL" for f in table.findings)
    assert table.rows[0][0] == "S1"


def test_binary_xlsx_ole_signature_rejected_cleanly() -> None:
    for magic in (b"PK\x03\x04dummy_xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1dummy_xls"):
        table = load_csv_bytes(magic, "workbook.xlsx")
        assert table.encoding == "binary"
        assert any(f.code == "BINARY_WORKBOOK_NOT_CSV" and f.severity == "CRITICAL" for f in table.findings)


def test_load_utf8_bom_csv() -> None:
    raw = "\ufeffsample_id,value\nS1,10.5\nS2,12.0\n".encode("utf-8")
    table = load_csv_bytes(raw, "bom.csv")
    assert table.encoding == "utf-8-sig"
    assert table.headers == ["sample_id", "value"]
    assert len(table.rows) == 2
    assert not any(f.severity == "CRITICAL" for f in table.findings)


def test_load_cp932_shift_jis_japanese_excel() -> None:
    raw = "サンプルID,濃度,備考\n検体1,12.5,正常\n検体2,15.2,対照群\n".encode("cp932")
    table = load_csv_bytes(raw, "jp_excel.csv")
    assert table.encoding == "cp932"
    assert table.headers == ["サンプルID", "濃度", "備考"]
    assert table.rows[0][0] == "検体1"
    assert any(f.code == "ENCODING_CP932" for f in table.findings)


def test_load_latin1_non_utf8_bytes() -> None:
    raw = "sample_id,conc\nS1,12.5 µg/mL\n".encode("latin-1")
    table = load_csv_bytes(raw, "latin.csv")
    assert table.encoding == "latin-1"
    assert any(f.code == "ENCODING_LATIN1" for f in table.findings)


def test_load_utf16_bom_csv() -> None:
    raw = "sample_id\tvalue\nS1\t42\n".encode("utf-16")
    table = load_csv_bytes(raw, "utf16.tsv")
    assert table.encoding == "utf-16"
    assert table.delimiter == "\t"
    assert table.rows == [["S1", "42"]]


def test_corrupted_replacement_glyphs_flagged_critical() -> None:
    raw = "sample_id,gene\nS1,TP53\ufffd\n".encode("utf-8")
    table = load_csv_bytes(raw, "mojibake.csv")
    assert any(f.code == "ENCODING_MOJIBAKE" and f.severity == "CRITICAL" for f in table.findings)


def test_delimiter_autodetection_tsv_and_semicolon() -> None:
    assert detect_delimiter("a\tb\tc\n1\t2\t3\n", "data.txt") == "\t"
    assert detect_delimiter("a;b;c\n1;2;3\n", "eu.csv") == ";"
    assert detect_delimiter("a,b,c\n1,2,3\n", "us.csv") == ","


def test_empty_and_header_only_files() -> None:
    empty = load_csv_bytes(b"", "empty.csv")
    assert any(f.code == "EMPTY_FILE" and f.severity == "CRITICAL" for f in empty.findings)

    hdr_only = load_csv_bytes(b"sample_id,value\n\n", "hdr.csv")
    assert any(f.code == "HEADER_ONLY" and f.severity == "WARNING" for f in hdr_only.findings)


def test_duplicate_and_blank_headers_detected() -> None:
    raw = b"sample_id,value,,value\nS1,10,x,20\n"
    table = load_csv_bytes(raw, "dup_hdr.csv")
    assert any(f.code == "DUPLICATE_HEADERS" and f.severity == "CRITICAL" for f in table.findings)
    assert any(f.code == "BLANK_HEADERS" and f.severity == "WARNING" for f in table.findings)
    assert table.headers == ["sample_id", "value", "column_3", "value__dup2"]


def test_jagged_rows_padded_and_flagged() -> None:
    raw = b"a,b,c\n1,2\n4,5,6,7\n8,9,10\n"
    table = load_csv_bytes(raw, "jagged.csv")
    assert any(f.code == "JAGGED_ROWS" and f.severity == "CRITICAL" for f in table.findings)
    assert table.rows[0] == ["1", "2", ""]
    assert table.rows[1] == ["4", "5", "6"]


def test_malformed_csv_unclosed_quote_handled_safely() -> None:
    raw = b'sample_id,notes\nS1,"unclosed\n'
    table = load_csv_bytes(raw, "badquote.csv")
    assert table.input_name == "badquote.csv"
    assert table.sha256


def test_load_csv_file_from_disk(tmp_path: Path) -> None:
    p = tmp_path / "disk.tsv"
    p.write_text("id\tval\nA\t1\nB\t2\n", encoding="utf-8")
    table = load_csv_file(p)
    assert table.delimiter == "\t"
    assert len(table.rows) == 2

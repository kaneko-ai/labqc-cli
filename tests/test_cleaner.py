"""Tests for safe non-destructive CSV cleaning."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from labqc.auditor import audit_file


def test_cleaner_refuses_in_place_overwrite(tmp_path: Path) -> None:
    p = tmp_path / "data.csv"
    p.write_text("sample_id,val\nS1,10\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        audit_file(p, clean_out=p)


def test_cleaner_normalizes_cp932_units_missing_and_preserves_gene_dates(tmp_path: Path) -> None:
    src = tmp_path / "raw_jp.csv"
    out = tmp_path / "clean.csv"
    content = (
        "sample_id,gene_symbol,concentration,notes\n"
        " S1 , TP53 , 10 ng/mL , ok \n"
        "S2,1-Mar,0.025 ug/mL,NA\n"
        "S3,2-Sep,15 ng/mL,nd\n"
    )
    src.write_bytes(content.encode("cp932"))

    report = audit_file(src, clean_out=out)
    assert report.clean_result is not None
    assert report.clean_result.units_converted == 1
    assert report.clean_result.missing_normalized == 2
    assert report.clean_result.cells_trimmed >= 4

    rows = list(csv.reader(out.open("r", encoding="utf-8")))
    assert rows[0][-1] == "labqc_flags"
    # S2 gene_symbol must remain untouched ("1-Mar") and flagged!
    assert rows[2][1] == "1-Mar"
    assert rows[2][2] == "25 ng/mL"
    assert rows[2][3] == ""
    assert "gene_date:gene_symbol=1-Mar" in rows[2][-1]
    assert "unit_conv:concentration:ug/mL->ng/mL" in rows[2][-1]


def test_cleaner_handles_empty_flag_rows_cleanly(tmp_path: Path) -> None:
    src = tmp_path / "pure.csv"
    out = tmp_path / "pure_clean.csv"
    src.write_text("sample_id,value\nS1,10.0\nS2,12.0\n", encoding="utf-8")
    report = audit_file(src, clean_out=out)
    assert report.clean_result is not None
    assert report.clean_result.flagged_rows == 0
    rows = list(csv.reader(out.open("r", encoding="utf-8")))
    assert rows[1] == ["S1", "10.0", ""]


def test_cleaner_neutralizes_formula_injection_when_requested(tmp_path: Path) -> None:
    src = tmp_path / "formula.csv"
    out = tmp_path / "clean.csv"
    src.write_text("sample_id,log2fc,comment\nS1,-2.5,=1+1\nS2,1.0,+cmd\nS3,0.5,@SUM(A1)\n", encoding="utf-8")

    report = audit_file(src, clean_out=out, neutralize_formulas=True)
    assert report.clean_result is not None
    assert report.clean_result.formulas_neutralized == 3

    rows = list(csv.reader(out.open("r", encoding="utf-8")))
    # Legitimate negative float -2.5 must NOT be altered!
    assert rows[1][1] == "-2.5"
    assert rows[1][2] == "'=1+1"
    assert rows[2][2] == "'+cmd"
    assert rows[3][2] == "'@SUM(A1)"

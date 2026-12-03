"""Tests for safe non-destructive CSV cleaning."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import List

import pytest

from labqc.auditor import audit_file
from labqc.cleaner import clean_table
from labqc.io_loader import LoadedTable


def _make_table(headers: List[str], rows: List[List[str]]) -> LoadedTable:
    """単体テスト用の LoadedTable を簡易生成するヘルパー。"""
    return LoadedTable(
        input_name="sample.csv",
        sha256="0" * 64,
        encoding="utf-8",
        delimiter=",",
        raw_headers=headers,
        headers=headers,
        rows=rows,
    )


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
    # 12 セル中、前後空白がある 4 セルのみがトリム対象であることを厳密一致で確認する
    assert report.clean_result.cells_trimmed == 4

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
    assert report.clean_result.cells_trimmed == 0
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


def test_cleaner_default_does_not_neutralize_formulas(tmp_path: Path) -> None:
    """neutralize_formulas の既定値 (False) では数式セルを無害化しないことを検証する。"""
    table = _make_table(
        ["sample_id", "formula_a", "formula_b"],
        [["S1", "=1+1", "@SUM(A1)"]],
    )
    out = tmp_path / "default_out.csv"

    # audit_file() ではなく clean_table() を引数省略で直接呼び出し既定値を検証する
    res = clean_table(table, output_path=out, unit_targets={}, gene_hits=[])
    assert res.formulas_neutralized == 0

    rows = list(csv.reader(out.open("r", encoding="utf-8")))
    assert rows[1][1] == "=1+1"
    assert rows[1][2] == "@SUM(A1)"


def test_cleaner_allows_none_or_distinct_input_path(tmp_path: Path) -> None:
    """input_path が None または output_path と異なる別ファイルの場合は正常終了することを検証する。"""
    table = _make_table(["sample_id", "val"], [["S1", "10"]])

    # (a) input_path=None（明示・省略）で属性参照エラーにならないこと
    out_none = tmp_path / "out_none.csv"
    res_none = clean_table(table, output_path=out_none, unit_targets={}, gene_hits=[], input_path=None)
    assert res_none.output_path == str(out_none)

    # (b) input_path と output_path が別パスであれば上書き拒否にならないこと
    src = tmp_path / "source.csv"
    src.write_text("sample_id,val\nS1,10\n", encoding="utf-8")
    out_distinct = tmp_path / "distinct_out.csv"
    res_distinct = clean_table(
        table,
        output_path=out_distinct,
        unit_targets={},
        gene_hits=[],
        input_path=src,
    )
    assert res_distinct.output_path == str(out_distinct)

    # (c) 同一パス指定時は確実に ValueError で拒否すること
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        clean_table(table, output_path=src, unit_targets={}, gene_hits=[], input_path=src)


def test_cleaner_skips_incompatible_unit_family_and_unknown_target(tmp_path: Path) -> None:
    """単位ファミリー不一致および未定義ターゲット単位では誤変換や例外を起こさず元値を保持する。"""
    # ケース1: 濃度ターゲットに対して時間単位 (time != conc) が混在している場合
    table_mixed = _make_table(
        ["sample_id", "concentration"],
        [["S1", "5 min"], ["S2", "0.01 ug/mL"]],
    )
    out_mixed = tmp_path / "mixed_family.csv"
    res_mixed = clean_table(
        table_mixed,
        output_path=out_mixed,
        unit_targets={"concentration": ("conc", "ng/mL")},
        gene_hits=[],
    )
    assert res_mixed.units_converted == 1
    rows_mixed = list(csv.reader(out_mixed.open("r", encoding="utf-8")))
    assert rows_mixed[1][1] == "5 min"
    assert rows_mixed[2][1] == "10 ng/mL"

    # ケース2: 変換先単位が UNIT_SPECS に存在しない (dst_spec is None) 場合
    table_unknown_dst = _make_table(["sample_id", "concentration"], [["S1", "10 ng/mL"]])
    out_unknown_dst = tmp_path / "unknown_dst.csv"
    res_unknown_dst = clean_table(
        table_unknown_dst,
        output_path=out_unknown_dst,
        unit_targets={"concentration": ("conc", "unknown_unit")},
        gene_hits=[],
    )
    assert res_unknown_dst.units_converted == 0
    rows_unknown = list(csv.reader(out_unknown_dst.open("r", encoding="utf-8")))
    assert rows_unknown[1][1] == "10 ng/mL"


def test_cleaner_skips_overflow_and_unparseable_unit_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数値オーバーフローまたは解析不能値では単位変換をスキップして元文字列を保持する。"""
    # ケース1: 実入力によるオーバーフロー (1e200 ug/mL)
    table = _make_table(["sample_id", "concentration"], [["S1", "1e200 ug/mL"]])
    out_real = tmp_path / "real_overflow.csv"
    res_real = clean_table(
        table,
        output_path=out_real,
        unit_targets={"concentration": ("conc", "ng/mL")},
        gene_hits=[],
    )
    assert res_real.units_converted == 0
    assert list(csv.reader(out_real.open("r", encoding="utf-8")))[1][1] == "1e200 ug/mL"

    # ケース2: num is not None かつ overflow=True の境界条件
    table_norm = _make_table(["sample_id", "concentration"], [["S1", "0.025 ug/mL"]])
    monkeypatch.setattr("labqc.cleaner.parse_finite_float", lambda _s: (1.0, True))
    out_overflow_flag = tmp_path / "flag_overflow.csv"
    res_overflow_flag = clean_table(
        table_norm,
        output_path=out_overflow_flag,
        unit_targets={"concentration": ("conc", "ng/mL")},
        gene_hits=[],
    )
    assert res_overflow_flag.units_converted == 0
    assert list(csv.reader(out_overflow_flag.open("r", encoding="utf-8")))[1][1] == "0.025 ug/mL"

    # ケース3: num is None かつ overflow=False の対称境界条件
    monkeypatch.setattr("labqc.cleaner.parse_finite_float", lambda _s: (None, False))
    out_none_num = tmp_path / "none_num.csv"
    res_none_num = clean_table(
        table_norm,
        output_path=out_none_num,
        unit_targets={"concentration": ("conc", "ng/mL")},
        gene_hits=[],
    )
    assert res_none_num.units_converted == 0
    assert list(csv.reader(out_none_num.open("r", encoding="utf-8")))[1][1] == "0.025 ug/mL"

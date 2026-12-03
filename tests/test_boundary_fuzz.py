"""Boundary, fuzz, encoding, huge-exponent, and distribution-package checks for labqc-cli v0.2."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

import pytest

from labqc.auditor import audit_csv_text
from labqc.io_loader import load_csv_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "raw_bytes,expected_code",
    [
        (b"", "EMPTY_FILE"),
        (b"   \n\r\n  ", "EMPTY_FILE"),
        (b"\xef\xbb\xbf   \n", "EMPTY_FILE"),
        (b"sample_id,value\n", "HEADER_ONLY"),
        (b"\xef\xbb\xbfsample_id,value\n", "HEADER_ONLY"),
        (b"\xff\xfea\x00,\x00b\x00\n\x001\x00,\x002\x00\n\x00", None),
        (b"sample_id,val\nS1,\xef\xbf\xbd\n", "ENCODING_MOJIBAKE"),
        (b"sample_id,val\x00\nS1,1.0\n", "NUL_BYTES_DETECTED"),
    ],
)
def test_boundary_empty_bom_utf16_mojibake_and_nul_bytes(raw_bytes: bytes, expected_code: str | None) -> None:
    table = load_csv_bytes(raw_bytes, "edge.csv")
    codes = {f.code for f in table.findings}
    if expected_code is not None:
        assert expected_code in codes
    assert table.sha256


@pytest.mark.parametrize(
    "val_token,expect_non_finite",
    [
        ("1e309", True),
        ("-1e309", True),
        ("1e151", True),
        ("-9.99e200", True),
        ("NaN", True),
        ("+Inf", True),
        ("-Infinity", True),
        ("1e149", False),
        ("1e-308", False),
        ("-2.5e-12", False),
    ],
)
def test_huge_exponents_and_extreme_floats_never_crash(val_token: str, expect_non_finite: bool) -> None:
    csv_txt = "\n".join(
        [
            "sample_id,reading",
            "S1,1.0",
            "S2,2.0",
            "S3,3.0",
            "S4,4.0",
            f"S5,{val_token}",
        ]
    )
    report = audit_csv_text(csv_txt, "huge_exp.csv")
    assert report.score >= 0
    has_nf = any(f.code == "NON_FINITE_VALUES" for f in report.findings)
    assert has_nf is expect_non_finite


@pytest.mark.parametrize(
    "corrupted,expected_symbol",
    [
        ("1-Mar", "MARCH1"),
        ("Mar-01", "MARCH1"),
        ("01-Mar-26", "MARCH1"),
        ("March-1", "MARCH1"),
        ("1-March", "MARCH1"),
        ("1-Sept", "SEPT1"),
        ("Sept-2", "SEPT2"),
        ("September-2", "SEPT2"),
        ("2026-03-01", "MARCH1"),
        ("03/01/2026", "MARCH1"),
        ("3月1日", "MARCH1"),
        ("2026年9月2日", "SEPT2"),
        ("12月1日", "DEC1"),
        ("10月4日", "OCT4"),
    ],
)
def test_gene_date_corruption_variants_including_full_month_and_japanese_dates(
    corrupted: str, expected_symbol: str
) -> None:
    csv_txt = f"gene_symbol,log2fc\nTP53,1.1\nEGFR,0.9\n{corrupted},-0.4\n"
    report = audit_csv_text(csv_txt, "gene_variants.csv")
    assert len(report.gene_date_hits) == 1
    assert expected_symbol in report.gene_date_hits[0].suggested_symbols


def test_deterministic_fuzz_adversarial_tables_never_raise_unhandled_exceptions() -> None:
    """Seeded fuzz across jagged delimiters, quotes, control chars, NaNs, dates, and formulas."""
    rng = random.Random(20261203)
    tokens = [
        "1-Mar",
        "Sept-2",
        "3月1日",
        "2.31E+13",
        "1e309",
        "NaN",
        "#DIV/0!",
        "0.05 ug/mL",
        "10 ng/mL",
        "=CMD|'calc'!A0",
        'quote"cell',
        "a,b,c",
        "\t",
        "",
        "TP53",
        "42.5",
        "-1e-12",
    ]
    for case_idx in range(25):
        ncols = rng.randint(1, 5)
        headers = [rng.choice(["sample_id", "gene_symbol", "ct", "conc", ""]) for _ in range(ncols)]
        lines = [",".join(headers)]
        nrows = rng.randint(0, 12)
        for _ in range(nrows):
            row_len = rng.randint(0, ncols + 2)
            row = [rng.choice(tokens) for _ in range(row_len)]
            lines.append(",".join(row))
        raw_bytes = "\n".join(lines).encode("utf-8", errors="replace")
        if case_idx % 5 == 0:
            raw_bytes = b"\xef\xbb\xbf" + raw_bytes + b"\xff\xfe"
        table = load_csv_bytes(raw_bytes, f"fuzz_{case_idx}.csv")
        from labqc.auditor import audit_loaded_table

        rep = audit_loaded_table(table)
        assert 0 <= rep.score <= 100
        assert rep.grade in ("A", "B", "C", "D", "F")


def test_skill_md_and_readme_mcp_json_configs_are_valid() -> None:
    """Verify SKILL.md YAML frontmatter, valid Claude/Cursor JSON configs in READMEs, and AutoTool link."""
    skill_path = REPO_ROOT / "skills" / "labqc" / "SKILL.md"
    assert skill_path.is_file()
    skill_text = skill_path.read_text(encoding="utf-8")
    assert skill_text.startswith("---\nname: labqc\n")
    assert "audit_lab_table" in skill_text
    assert "audit_qpcr_plate" in skill_text
    assert "generate_qc_html_report" in skill_text
    assert "AutoTool Lab Complete Lab Suite" in skill_text

    readme_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    json_blocks = re.findall(r"```json\n(.*?)\n```", readme_text, re.DOTALL)
    assert len(json_blocks) >= 2
    for blk in json_blocks:
        parsed = json.loads(blk)
        assert "labqc" in parsed["mcpServers"]
    assert "AutoTool Lab Complete Lab Suite" in readme_text


@pytest.mark.parametrize("exponent_val", ["1e100", "1e149", "-1e149"])
def test_huge_finite_exponents_with_at_least_8_rows_emit_valid_rfc8259_json(exponent_val: str) -> None:
    """8行以上の巨大指数表記でも Jarque-Bera 計算が OverflowError/NaN にならず厳密 JSON になること。"""
    rows = "\n".join(f"S{i},{exponent_val}" if i == 1 else f"S{i},{10.0 + i}" for i in range(1, 10))
    csv_txt = f"sample_id,reading\n{rows}\n"
    report = audit_csv_text(csv_txt, "huge_n8.csv")
    encoded = json.dumps(report.to_dict(), allow_nan=False)
    assert len(encoded) > 100


def test_whitespace_duplicate_headers_and_empty_binary_zero_score() -> None:
    rep_ws = audit_csv_text(" val ,val \n1,2\n3,4\n", "ws_dup.csv")
    assert any(f.code == "DUPLICATE_HEADERS" for f in rep_ws.findings)

    for raw in (b"", b"PK\x03\x04fake_xlsx"):
        from labqc.auditor import audit_loaded_table

        rep = audit_loaded_table(load_csv_bytes(raw, "bad.xlsx"))
        assert rep.score == 0
        assert rep.grade == "F"


def test_clean_qpcr_replicates_pass_strict_and_false_positives_guarded(tmp_path: Path) -> None:
    # 1. Clean qPCR plate with replicates + "No Template" control passes strict exit 0
    qpcr_p = tmp_path / "clean_qpcr.csv"
    qpcr_p.write_text(
        "sample_id,target,role,ct\n"
        "Sample_A,GAPDH,Sample,18.20\n"
        "Sample_A,GAPDH,Sample,18.25\n"
        "Sample_B,GAPDH,Sample,19.10\n"
        "Sample_B,GAPDH,Sample,19.14\n"
        "CTRL_1,GAPDH,No Template,Undetermined\n",
        encoding="utf-8",
    )
    from labqc.cli import main

    assert main(["audit", str(qpcr_p), "--mode", "qpcr", "--format", "json", "--quiet", "--strict"]) == 0

    # 1b. Auto mode with 'gene' column and 40% Undetermined NTC/negative wells must pass strict exit 0
    qpcr_auto = tmp_path / "clean_qpcr_auto_gene.csv"
    qpcr_auto.write_text(
        "sample_id,gene,role,ct\n"
        "Sample_A,ACTB,Sample,18.20\n"
        "Sample_A,ACTB,Sample,18.24\n"
        "Sample_B,ACTB,Sample,Undetermined\n"
        "NTC_1,ACTB,NTC,Undetermined\n"
        "NTC_2,ACTB,NTC,Undetermined\n",
        encoding="utf-8",
    )
    assert main(["audit", str(qpcr_auto), "--mode", "auto", "--format", "json", "--quiet", "--strict"]) == 0

    # 2. Numeric columns named gene_count / target_ct and substring 'od' in body_weight do not false-trigger
    bio_txt = (
        "sample_id,dose,body_weight,gene_count,gene_symbol\n"
        "S1,0,22.1,36000,TP53\n"
        "S2,10,21.5,41000,BRCA1\n"
        "S3,25,20.8,44000,3/1\n"
    )
    rep = audit_csv_text(bio_txt, "guards.csv")
    assert rep.curve_result is None
    assert {h.column for h in rep.gene_date_hits} == {"gene_symbol"}
    assert "MARCH1" in rep.gene_date_hits[0].suggested_symbols

    # 3. Japanese header '遺伝子' catches 2-row date bug, and extreme-scale curve stays finite JSON
    jp_rep = audit_csv_text("sample_id,遺伝子\nS1,3月1日\nS2,TP53\n", "jp_gene.csv")
    assert len(jp_rep.gene_date_hits) == 1
    assert "MARCH1" in jp_rep.gene_date_hits[0].suggested_symbols

    extreme_curve = audit_csv_text(
        "conc,signal\n1e-250,1e140\n2e-250,2e140\n3e-250,3e140\n",
        "extreme_curve.csv",
        mode="curve",
    )
    assert json.dumps(extreme_curve.to_dict(), allow_nan=False)

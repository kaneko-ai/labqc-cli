"""Tests for bioinformatics/wet-lab checks: Excel gene dates, units, qPCR, curves, formula security."""

from __future__ import annotations

import pytest

from labqc.auditor import audit_csv_text


@pytest.mark.parametrize(
    "corrupted,expected_symbol",
    [
        ("1-Mar", "MARCH1"),
        ("02-Mar", "MARCH2"),
        ("Mar-5", "MARCH5"),
        ("2-Sep", "SEPT2"),
        ("Sep-14", "SEPT14"),
        ("1-Dec", "DEC1"),
        ("4-Oct", "OCT4"),
        ("1-Feb", "FEB1"),
    ],
)
def test_excel_gene_date_month_variants_parametrized(corrupted: str, expected_symbol: str) -> None:
    csv_txt = f"gene_symbol,expr\nTP53,1.0\nEGFR,2.0\n{corrupted},3.0\n"
    report = audit_csv_text(csv_txt, "gene_param.csv")
    assert len(report.gene_date_hits) == 1
    assert expected_symbol in report.gene_date_hits[0].suggested_symbols


def test_excel_gene_name_date_corruption_detected_with_suggestions() -> None:
    csv_txt = "\n".join(
        [
            "gene_symbol,log2fc",
            "TP53,1.2",
            "1-Mar,0.8",
            "2-Sep,-1.1",
            "1-Dec,0.4",
            "4-Oct,2.3",
            "Mar-3,0.9",
            "2.31E+13,0.5",
        ]
    )
    report = audit_csv_text(csv_txt, "genes.csv")
    assert len(report.gene_date_hits) == 6
    by_obs = {h.observed: h for h in report.gene_date_hits}
    assert "MARCH1" in by_obs["1-Mar"].suggested_symbols
    assert "SEPT2" in by_obs["2-Sep"].suggested_symbols
    assert "DEC1" in by_obs["1-Dec"].suggested_symbols
    assert "OCT4" in by_obs["4-Oct"].suggested_symbols
    assert "MARCH3" in by_obs["Mar-3"].suggested_symbols
    assert by_obs["2.31E+13"].corruption_type == "scientific_notation_id"
    assert any(f.code == "EXCEL_GENE_DATE_CORRUPTION" and f.severity == "CRITICAL" for f in report.findings)


def test_iso_and_slash_dates_in_gene_column_caught() -> None:
    csv_txt = "gene,expr\nBRCA1,10\nEGFR,12\n2026-03-01,14\n9/2/2026,11\n"
    report = audit_csv_text(csv_txt, "iso_gene.csv")
    assert len(report.gene_date_hits) == 2
    assert any("MARCH1" in h.suggested_symbols for h in report.gene_date_hits)
    assert any("SEPT2" in h.suggested_symbols for h in report.gene_date_hits)


def test_excel_serial_date_in_gene_column_caught() -> None:
    csv_txt = "gene_symbol,expr\nTP53,1\nEGFR,2\nMYC,3\n44986,4\n"
    report = audit_csv_text(csv_txt, "serial_gene.csv")
    assert any(h.corruption_type == "excel_serial_date" for h in report.gene_date_hits)


def test_false_positive_guard_on_legitimate_date_columns() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,collection_date,visit_time,measurement",
            "S1,1-Mar,2026-03-01,10.2",
            "S2,2-Sep,2026-09-02,11.5",
            "S3,1-Dec,2026-12-01,9.8",
        ]
    )
    report = audit_csv_text(csv_txt, "dates_ok.csv")
    assert report.gene_date_hits == []
    assert not any(f.code == "EXCEL_GENE_DATE_CORRUPTION" for f in report.findings)


def test_numeric_column_string_and_excel_error_contamination() -> None:
    csv_txt = "\n".join(
        [
            "id,conc",
            "1,10.2",
            "2,11.5",
            "3,12.1",
            "4,10.9",
            "5,<LOD",
            "6,#DIV/0!",
            "7,#N/A",
        ]
    )
    report = audit_csv_text(csv_txt, "num_err.csv")
    codes = {f.code for f in report.findings}
    assert "EXCEL_ERROR_TOKENS" in codes
    assert "NUMERIC_STRING_CONTAMINATION" in codes


def test_mixed_units_across_families_detected() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,concentration,volume",
            "S1,10 ng/mL,100 uL",
            "S2,25 ng/mL,0.2 mL",
            "S3,0.05 ug/mL,150 µL",
        ]
    )
    report = audit_csv_text(csv_txt, "units.csv")
    unit_findings = [f for f in report.findings if f.code == "MIXED_UNITS"]
    assert len(unit_findings) == 2


def test_incompatible_unit_families_flagged() -> None:
    csv_txt = "sample_id,val\nS1,10 ng/mL\nS2,5 min\n"
    report = audit_csv_text(csv_txt, "bad_units.csv")
    assert any(f.code == "INCOMPATIBLE_UNIT_FAMILIES" for f in report.findings)


def test_1000x_scale_jump_heuristic_detected() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,dose",
            "S1,10.1",
            "S2,10.5",
            "S3,9.8",
            "S4,11.2",
            "S5,10.0",
            "S6,10.4",
            "S7,9.9",
            "S8,10.3",
            "S9,10500",
        ]
    )
    report = audit_csv_text(csv_txt, "scale_jump.csv")
    assert any(f.code == "SUSPECTED_1000X_SCALE_JUMP" for f in report.findings)


def test_qpcr_miqe_ntc_high_sd_and_invalid_ct() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,target,role,ct",
            "A,GAPDH,Sample,18.2",
            "A,GAPDH,Sample,18.3",
            "A,IL6,Sample,24.0",
            "A,IL6,Sample,25.2",
            "NTC_1,IL6,NTC,31.5",
            "B,IL6,Sample,44.0",
            "C,IL6,Sample,Undetermined",
        ]
    )
    report = audit_csv_text(csv_txt, "qpcr.csv", mode="qpcr")
    assert report.qpcr_summary is not None
    assert report.qpcr_summary.undetermined_count == 1
    assert report.qpcr_summary.invalid_ct_count == 1
    assert len(report.qpcr_summary.ntc_amplified_rows) == 1
    assert len(report.qpcr_summary.high_sd_groups) == 1
    codes = {f.code for f in report.findings}
    assert {"QPCR_INVALID_CT", "QPCR_NTC_CONTAMINATION", "QPCR_HIGH_REPLICATE_SD"} <= codes


def test_qpcr_clean_plate_passes_without_alerts() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,target,role,ct",
            "A,GAPDH,Sample,18.20",
            "A,GAPDH,Sample,18.28",
            "B,GAPDH,Sample,19.10",
            "B,GAPDH,Sample,19.15",
            "NTC_1,GAPDH,NTC,Undetermined",
        ]
    )
    report = audit_csv_text(csv_txt, "qpcr_clean.csv", mode="qpcr")
    assert not any(f.category == "qpcr" for f in report.findings)


def test_standard_curve_low_r2_non_monotonic_negative_and_extrapolation() -> None:
    csv_txt = "\n".join(
        [
            "well,role,std_conc,od450",
            "A1,Standard,0,0.05",
            "A2,Standard,10,0.25",
            "A3,Standard,50,0.95",
            "A4,Standard,100,0.75",
            "B1,Unknown,,1.40",
            "B2,Unknown,,-0.02",
        ]
    )
    report = audit_csv_text(csv_txt, "curve.csv", mode="curve")
    assert report.curve_result is not None
    assert not report.curve_result.monotonic
    assert report.curve_result.extrapolated_count == 2
    assert report.curve_result.negative_signal_count == 1
    codes = {f.code for f in report.findings}
    assert {"CURVE_LOW_R2", "CURVE_NON_MONOTONIC", "CURVE_NEGATIVE_SIGNAL", "CURVE_EXTRAPOLATION"} <= codes


def test_standard_curve_perfect_linear_passes() -> None:
    csv_txt = "\n".join(
        [
            "well,role,std_conc,od450",
            "A1,Standard,0,0.10",
            "A2,Standard,10,0.30",
            "A3,Standard,20,0.50",
            "A4,Standard,40,0.90",
            "B1,Unknown,,0.45",
        ]
    )
    report = audit_csv_text(csv_txt, "curve_ok.csv", mode="curve")
    assert report.curve_result is not None
    assert report.curve_result.r_squared == 1.0
    assert report.curve_result.monotonic is True
    assert not any(f.category == "curve" for f in report.findings)


def test_csv_formula_injection_detected_while_negative_numbers_ignored() -> None:
    csv_txt = "\n".join(
        [
            "sample_id,log2fc,notes",
            "S1,-1.45,ok",
            "S2,+2.10,=cmd|'/C calc'!A0",
            "S3,0.33,@SUM(1+1)",
        ]
    )
    report = audit_csv_text(csv_txt, "formula.csv")
    f_hits = [f for f in report.findings if f.code == "CSV_FORMULA_INJECTION"]
    assert len(f_hits) == 1
    assert f_hits[0].count == 2

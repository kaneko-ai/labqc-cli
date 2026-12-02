"""Tests for statistical checks: missingness, duplicates, outliers, normality, NaN/Inf, batch shift."""

from __future__ import annotations

import pytest

from labqc.auditor import audit_csv_text
from labqc.stats_checks import compute_skew_kurtosis_jb, linear_percentile, parse_finite_float


@pytest.mark.parametrize(
    "token,expected",
    [
        ("42", (42.0, False)),
        ("-3.14", (-3.14, False)),
        ("1e-5", (1e-5, False)),
        ("NaN", (None, True)),
        ("Inf", (None, True)),
        ("-infinity", (None, True)),
        ("1e200", (None, True)),
        ("1,234.5", (1234.5, False)),
        ("NA", (None, False)),
        ("Undetermined", (None, False)),
        ("abc", (None, False)),
    ],
)
def test_parse_finite_float_variants(token: str, expected: tuple) -> None:
    assert parse_finite_float(token) == expected


def test_parse_finite_float_handles_nan_inf_and_overflow() -> None:
    assert parse_finite_float("NaN") == (None, True)
    assert parse_finite_float("Inf") == (None, True)
    assert parse_finite_float("-infinity") == (None, True)
    assert parse_finite_float("1e200") == (None, True)
    assert parse_finite_float("1,234.5") == (1234.5, False)
    assert parse_finite_float("NA") == (None, False)


def test_non_finite_values_flagged_without_crashing() -> None:
    csv_txt = "id,x\n1,10\n2,NaN\n3,Inf\n4,1e250\n5,12\n"
    report = audit_csv_text(csv_txt, "nonfinite.csv")
    assert any(f.code == "NON_FINITE_VALUES" and f.count == 3 for f in report.findings)


def test_duplicate_and_fuzzy_duplicate_ids() -> None:
    csv_txt = "sample_id,val\nS1,1\nS1,2\nS2,3\n s2 ,4\n"
    report = audit_csv_text(csv_txt, "dups.csv")
    codes = {f.code for f in report.findings}
    assert "DUPLICATE_IDS" in codes
    assert "FUZZY_DUPLICATE_IDS" in codes


def test_iqr_and_mad_outliers_detected() -> None:
    rows = ["id,val"] + [f"S{i},{10.0 + (i % 3) * 0.2}" for i in range(1, 15)] + ["S99,250.0"]
    report = audit_csv_text("\n".join(rows), "outliers.csv")
    prof = next(c for c in report.columns if c.name == "val")
    assert prof.iqr_outlier_count >= 1
    assert prof.mad_outlier_count >= 1
    assert any(f.code == "NUMERIC_OUTLIERS" for f in report.findings)


def test_mad_zero_edge_case_does_not_divide_by_zero() -> None:
    rows = ["id,val"] + [f"S{i},10.0" for i in range(1, 10)] + ["S10,99.0"]
    report = audit_csv_text("\n".join(rows), "mad0.csv")
    prof = next(c for c in report.columns if c.name == "val")
    assert prof.mad_zero is True
    assert prof.mad_outlier_count == 0
    assert prof.iqr_outlier_count == 1


def test_skewness_and_jarque_bera_non_normality_detected() -> None:
    vals = [1.0, 1.1, 1.2, 1.2, 1.3, 1.4, 1.5, 2.0, 3.0, 25.0, 48.0, 95.0]
    g1, g2, jb, p = compute_skew_kurtosis_jb(vals)
    assert g1 is not None and g1 > 1.5
    assert jb is not None and jb > 6.0
    assert p is not None and p < 0.05

    csv_txt = "id,val\n" + "\n".join(f"S{i},{v}" for i, v in enumerate(vals, 1))
    report = audit_csv_text(csv_txt, "skew.csv")
    assert any(f.code == "NON_NORMAL_SKEW" for f in report.findings)


def test_missing_rate_thresholds_moderate_high_and_all() -> None:
    rows = ["id,mod_miss,high_miss,all_miss"]
    for i in range(20):
        mm = "NA" if i < 2 else str(i)  # 10%
        hm = "" if i < 8 else str(i)    # 40%
        rows.append(f"S{i},{mm},{hm},")
    report = audit_csv_text("\n".join(rows), "missing.csv")
    codes_by_col = {f.column: f.code for f in report.findings}
    assert codes_by_col["mod_miss"] == "MODERATE_MISSING_RATE"
    assert codes_by_col["high_miss"] == "HIGH_MISSING_RATE"
    assert codes_by_col["all_miss"] == "ALL_MISSING_COLUMN"


def test_batch_shift_anova_and_kruskal_wallis_detected() -> None:
    rows = ["id,batch,signal"]
    for i in range(6):
        rows.append(f"A{i},Batch_1,{10.0 + i * 0.2}")
    for i in range(6):
        rows.append(f"B{i},Batch_2,{50.0 + i * 0.2}")
    report = audit_csv_text("\n".join(rows), "batch_shift.csv")
    assert len(report.batch_effects) == 1
    b = report.batch_effects[0]
    assert b.flagged is True
    assert b.eta_squared is not None and b.eta_squared > 0.90
    assert b.kruskal_p is not None and b.kruskal_p < 0.05
    assert any(f.code == "BATCH_SHIFT_DETECTED" for f in report.findings)


def test_batch_shift_detected_via_kruskal_despite_extreme_outlier() -> None:
    rows = ["id,batch,val"]
    for i in range(8):
        rows.append(f"A{i},P1,{95.0 + i * 0.2}")
    for i in range(7):
        rows.append(f"B{i},P2,{78.0 + i * 0.2}")
    rows.append("B7,P2,450.0")
    report = audit_csv_text("\n".join(rows), "batch_outlier.csv")
    assert any(f.code == "BATCH_SHIFT_DETECTED" for f in report.findings)


def test_batch_no_shift_not_flagged() -> None:
    rows = ["id,batch,signal"]
    for i in range(6):
        rows.append(f"A{i},Batch_1,{10.0 + i}")
        rows.append(f"B{i},Batch_2,{10.0 + i}")
    report = audit_csv_text("\n".join(rows), "batch_ok.csv")
    assert len(report.batch_effects) == 1
    assert report.batch_effects[0].flagged is False
    assert not any(f.code == "BATCH_SHIFT_DETECTED" for f in report.findings)


def test_linear_percentile_accuracy() -> None:
    assert linear_percentile([10, 20, 30, 40], 0.5) == 25.0
    assert linear_percentile([42], 0.25) == 42.0

"""Statistical QC checks: missingness, duplicates, IQR/MAD outliers, Jarque-Bera, and batch shift."""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from .models import BatchEffectResult, BatchGroupStats, ColumnProfile, Finding

MISSING_TOKENS = frozenset(
    {
        "",
        "na",
        "n/a",
        "nan",
        "null",
        "none",
        "-",
        "--",
        ".",
        "nd",
        "n.d.",
        "undetermined",
        "#n/a",
        "#value!",
        "#div/0!",
        "#ref!",
        "#name?",
        "#num!",
        "#null!",
        "inf",
        "-inf",
        "+inf",
        "infinity",
        "-infinity",
    }
)

NON_FINITE_TOKENS = frozenset({"nan", "inf", "-inf", "+inf", "infinity", "-infinity"})

MAX_SAFE_MAGNITUDE = 1e150

ID_HEADER_HINTS = (
    "sample_id",
    "sample",
    "id",
    "subject_id",
    "patient_id",
    "well",
    "well_id",
    "specimen_id",
    "tube_id",
)

BATCH_HEADER_HINTS = (
    "batch",
    "plate",
    "run",
    "lane",
    "operator",
    "lot",
    "cohort_batch",
    "experiment_batch",
)


def is_missing_token(val: str) -> bool:
    """Return True if a trimmed cell represents a missing or null placeholder."""
    return val.strip().lower() in MISSING_TOKENS


def is_non_finite_token(val: str) -> bool:
    """Return True if cell explicitly holds NaN or Inf text."""
    return val.strip().lower() in NON_FINITE_TOKENS


def parse_finite_float(val: str) -> Tuple[Optional[float], bool]:
    """Parse a string into a finite float bounded by MAX_SAFE_MAGNITUDE.

    Returns `(number_or_none, overflow_or_non_finite_flag)`.
    """
    s = val.strip()
    if not s:
        return None, False
    low = s.lower()
    if low in NON_FINITE_TOKENS:
        return None, True
    if low in MISSING_TOKENS:
        return None, False

    # 3桁区切りカンマ（例: 1,234.56）のみ安全に許容して数値化する
    normalized = s
    if "," in s:
        parts = s.split(".")
        int_part = parts[0].lstrip("+-")
        segs = int_part.split(",")
        if all(len(seg) == 3 for seg in segs[1:]) and 1 <= len(segs[0]) <= 3:
            normalized = s.replace(",", "")

    try:
        x = float(normalized)
    except ValueError:
        return None, False

    if not math.isfinite(x) or abs(x) > MAX_SAFE_MAGNITUDE:
        return None, True
    return x, False


def linear_percentile(sorted_vals: Sequence[float], q: float) -> float:
    """Compute quantile q in [0, 1] via linear interpolation on sorted values."""
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("Cannot compute percentile of empty sequence")
    if n == 1:
        return float(sorted_vals[0])
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def compute_skew_kurtosis_jb(values: Sequence[float]) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float]]:
    """Compute sample skewness (g1), excess kurtosis (g2), Jarque-Bera stat, and chi2(2) p-value."""
    n = len(values)
    if n < 8:
        return None, None, None, None
    mean = sum(values) / n
    diffs = [x - mean for x in values]
    max_abs_diff = max(abs(d) for d in diffs)
    if max_abs_diff <= 0.0:
        return 0.0, 0.0, 0.0, 1.0

    # 巨大指数表記（例: 1e100〜1e149）での d**4 オーバーフローと NaN 化を防ぐため最大偏差でスケーリングする
    scaled = [d / max_abs_diff for d in diffs]
    m2 = sum(z * z for z in scaled) / n
    if m2 <= 1e-30:
        return 0.0, 0.0, 0.0, 1.0
    m3 = sum(z * z * z for z in scaled) / n
    m4 = sum(z * z * z * z for z in scaled) / n
    sd_pop = math.sqrt(m2)
    skew_pop = m3 / (sd_pop ** 3)
    kurt_excess_pop = (m4 / (m2 * m2)) - 3.0

    # Adjusted Fisher-Pearson skewness for reporting; JB uses population moments
    g1_adj = skew_pop * math.sqrt(n * (n - 1)) / (n - 2)
    jb = (n / 6.0) * (skew_pop * skew_pop + 0.25 * (kurt_excess_pop * kurt_excess_pop))
    # Exact survival function of chi-square(df=2) is exp(-jb / 2)
    p_val = math.exp(-min(jb, 1000.0) / 2.0)
    return g1_adj, kurt_excess_pop, jb, p_val


def _chi2_sf_wilson_hilferty(x: float, df: int) -> float:
    """Compute upper-tail p-value P(Chi2(df) >= x): exact for df=1,2; Wilson-Hilferty for df>=3."""
    if df <= 0 or x <= 0.0:
        return 1.0
    if df == 1:
        return max(0.0, min(1.0, math.erfc(math.sqrt(x / 2.0))))
    if df == 2:
        return math.exp(-min(x, 1000.0) / 2.0)
    k = float(df)
    term = (x / k) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * k))
    denom = math.sqrt(2.0 / (9.0 * k))
    z = term / denom
    # Standard normal upper tail using erfc
    return max(0.0, min(1.0, 0.5 * math.erfc(z / math.sqrt(2.0))))


def detect_id_column(headers: Sequence[str], rows: Sequence[Sequence[str]], explicit_id_col: Optional[str] = None) -> Optional[str]:
    """Identify the primary sample/record identifier column."""
    if explicit_id_col:
        return explicit_id_col if explicit_id_col in headers else None
    low_map = {h.strip().lower(): h for h in headers}
    for hint in ID_HEADER_HINTS:
        if hint in low_map:
            return low_map[hint]
    for h in headers:
        hl = h.strip().lower()
        if hl.endswith("_id") or hl == "sample" or "sample_name" in hl:
            return h
    return None


def detect_batch_column(headers: Sequence[str], explicit_batch_col: Optional[str] = None) -> Optional[str]:
    """Identify a batch/plate/run column if present."""
    if explicit_batch_col:
        return explicit_batch_col if explicit_batch_col in headers else None
    low_map = {h.strip().lower(): h for h in headers}
    for hint in BATCH_HEADER_HINTS:
        if hint in low_map:
            return low_map[hint]
    for h in headers:
        hl = h.strip().lower()
        if any(tok in hl for tok in ("batch", "plate", "run_id", "lane")):
            return h
    return None


def check_duplicate_ids(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    id_col: Optional[str],
) -> List[Finding]:
    """Detect exact and whitespace/case-normalized duplicate identifiers."""
    if not id_col or id_col not in headers or not rows:
        return []
    col_idx = headers.index(id_col)
    findings: List[Finding] = []
    exact_rows: Dict[str, List[int]] = defaultdict(list)
    norm_rows: Dict[str, List[Tuple[int, str]]] = defaultdict(list)

    for row_num, row in enumerate(rows, start=2):
        raw_val = row[col_idx] if col_idx < len(row) else ""
        if is_missing_token(raw_val):
            continue
        exact_rows[raw_val].append(row_num)
        norm_rows[raw_val.strip().lower()].append((row_num, raw_val))

    exact_dups = {k: v for k, v in exact_rows.items() if len(v) > 1}
    if exact_dups:
        examples = [f"{k} (rows {v[:4]})" for k, v in list(exact_dups.items())[:5]]
        affected_rows = sorted(r for locs in exact_dups.values() for r in locs)
        findings.append(
            Finding(
                severity="CRITICAL",
                category="integrity",
                code="DUPLICATE_IDS",
                column=id_col,
                title=f"Duplicate identifiers in '{id_col}'",
                detail=f"Found {len(exact_dups)} duplicated ID(s) across {len(affected_rows)} rows.",
                remediation="Verify whether repeated IDs are technical replicates or accidental paste duplicates.",
                count=len(exact_dups),
                examples=examples,
                rows=affected_rows[:20],
            )
        )

    # Check near-duplicates that only differ by case or whitespace
    fuzzy_dups = {
        k: v
        for k, v in norm_rows.items()
        if len(v) > 1 and len({raw for _, raw in v}) > 1
    }
    if fuzzy_dups:
        examples = [
            f"{sorted({raw for _, raw in v})} (rows {[r for r, _ in v[:4]]})"
            for v in list(fuzzy_dups.values())[:5]
        ]
        findings.append(
            Finding(
                severity="WARNING",
                category="integrity",
                code="FUZZY_DUPLICATE_IDS",
                column=id_col,
                title=f"Whitespace/case mismatch duplicates in '{id_col}'",
                detail=(
                    f"Found {len(fuzzy_dups)} identifier group(s) that match only after trimming spaces "
                    "and lowercasing."
                ),
                remediation="Trim whitespace and standardize ID capitalization before joining metadata.",
                count=len(fuzzy_dups),
                examples=examples,
            )
        )

    return findings


def _is_ct_header(col_name: str) -> bool:
    hl = col_name.strip().lower()
    return hl in ("ct", "cq", "ct_value", "cq_value", "ct_mean") or hl.endswith(("_ct", "_cq")) or hl.startswith("ct_")


def profile_columns_and_stats(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    gene_columns: Sequence[str],
    id_col: Optional[str],
) -> Tuple[List[ColumnProfile], List[Finding]]:
    """Compute column profiles, missingness, outliers (IQR & MAD), and normality findings."""
    profiles: List[ColumnProfile] = []
    findings: List[Finding] = []
    total_rows = len(rows)
    gene_set = set(gene_columns)

    for col_idx, col_name in enumerate(headers):
        raw_vals = [row[col_idx] if col_idx < len(row) else "" for row in rows]
        is_ct_col = _is_ct_header(col_name)
        missing_count = 0
        non_empty_vals: List[str] = []
        numeric_vals: List[float] = []
        numeric_row_nums: List[int] = []
        non_numeric_count = 0
        non_finite_count = 0
        non_finite_examples: List[str] = []

        for row_num, val in enumerate(raw_vals, start=2):
            if is_non_finite_token(val):
                non_finite_count += 1
                missing_count += 1
                if len(non_finite_examples) < 5:
                    non_finite_examples.append(f"row {row_num}: {val.strip()}")
                continue
            # qPCR の 'Undetermined' / 'No Ct' は正常な測定結果（非増幅）でありデータ欠損ではない
            if is_ct_col and val.strip().lower() in ("undetermined", "no ct"):
                continue
            if is_missing_token(val):
                missing_count += 1
                continue
            trimmed = val.strip()
            non_empty_vals.append(trimmed)
            num, overflow = parse_finite_float(trimmed)
            if overflow:
                non_finite_count += 1
                if len(non_finite_examples) < 5:
                    non_finite_examples.append(f"row {row_num}: {trimmed}")
            elif num is not None:
                numeric_vals.append(num)
                numeric_row_nums.append(row_num)
            else:
                non_numeric_count += 1

        missing_rate = (missing_count / total_rows) if total_rows > 0 else 0.0
        unique_count = len(set(non_empty_vals))

        # Infer column type
        hl = col_name.strip().lower()
        if total_rows == 0 or not non_empty_vals:
            inferred_type = "empty"
        elif col_name in gene_set:
            inferred_type = "gene_symbol"
        elif col_name == id_col:
            inferred_type = "identifier"
        elif any(tok in hl for tok in ("date", "time", "timestamp", "dob")) and len(numeric_vals) < len(non_empty_vals) * 0.5:
            inferred_type = "date"
        elif len(numeric_vals) >= max(1, int(0.6 * len(non_empty_vals))):
            inferred_type = "numeric"
        else:
            inferred_type = "categorical"

        prof = ColumnProfile(
            name=col_name,
            inferred_type=inferred_type,
            total_rows=total_rows,
            missing_count=missing_count,
            missing_rate=round(missing_rate, 4),
            unique_count=unique_count,
            numeric_count=len(numeric_vals),
            non_numeric_count=non_numeric_count,
            non_finite_count=non_finite_count,
            sample_values=non_empty_vals[:5],
        )

        # Missingness findings
        if total_rows > 0:
            if missing_count == total_rows:
                findings.append(
                    Finding(
                        severity="WARNING",
                        category="missingness",
                        code="ALL_MISSING_COLUMN",
                        column=col_name,
                        title=f"Column '{col_name}' is 100% missing",
                        detail=f"All {total_rows} rows in '{col_name}' are empty or missing placeholders.",
                        remediation="Remove empty trailing/placeholder columns or verify export mapping.",
                        count=total_rows,
                    )
                )
            elif missing_rate >= 0.30:
                findings.append(
                    Finding(
                        severity="CRITICAL",
                        category="missingness",
                        code="HIGH_MISSING_RATE",
                        column=col_name,
                        title=f"High missing rate ({missing_rate:.1%}) in '{col_name}'",
                        detail=f"{missing_count} of {total_rows} rows are missing in '{col_name}'.",
                        remediation="Inspect missingness mechanism (MCAR/MAR/MNAR) before imputation or dropping.",
                        count=missing_count,
                    )
                )
            elif missing_rate >= 0.05:
                findings.append(
                    Finding(
                        severity="WARNING",
                        category="missingness",
                        code="MODERATE_MISSING_RATE",
                        column=col_name,
                        title=f"Moderate missingness ({missing_rate:.1%}) in '{col_name}'",
                        detail=f"{missing_count} of {total_rows} rows are missing in '{col_name}'.",
                        remediation="Document exclusion or imputation strategy in your Methods section.",
                        count=missing_count,
                    )
                )

        if non_finite_count > 0:
            findings.append(
                Finding(
                    severity="CRITICAL",
                    category="numeric",
                    code="NON_FINITE_VALUES",
                    column=col_name,
                    title=f"Non-finite / overflow values (NaN/Inf) in '{col_name}'",
                    detail=f"Detected {non_finite_count} NaN, Inf, or >1e150 overflow value(s).",
                    remediation="Trace division-by-zero or log(0) steps that produced NaN/Inf before modeling.",
                    count=non_finite_count,
                    examples=non_finite_examples,
                )
            )

        # Numeric statistics, outliers, and normality
        if inferred_type == "numeric" and numeric_vals:
            sorted_v = sorted(numeric_vals)
            n = len(sorted_v)
            mean_v = sum(sorted_v) / n
            sd_v = statistics.stdev(sorted_v) if n >= 2 else 0.0
            med_v = statistics.median(sorted_v)
            q1 = linear_percentile(sorted_v, 0.25)
            q3 = linear_percentile(sorted_v, 0.75)
            iqr_v = q3 - q1
            cv_v = (sd_v / abs(mean_v) * 100.0) if (n >= 2 and abs(mean_v) > 1e-12) else None

            prof.mean = mean_v
            prof.sd = sd_v
            prof.median = med_v
            prof.q1 = q1
            prof.q3 = q3
            prof.iqr = iqr_v
            prof.min_val = sorted_v[0]
            prof.max_val = sorted_v[-1]
            prof.cv_pct = cv_v
            prof.values = list(numeric_vals)

            if n >= 4:
                lo_fence = q1 - 1.5 * iqr_v
                hi_fence = q3 + 1.5 * iqr_v
                prof.iqr_lower_fence = lo_fence
                prof.iqr_upper_fence = hi_fence

                iqr_hits = [
                    (rnum, val)
                    for rnum, val in zip(numeric_row_nums, numeric_vals)
                    if val < lo_fence or val > hi_fence
                ]
                prof.iqr_outlier_count = len(iqr_hits)

                abs_devs = [abs(x - med_v) for x in sorted_v]
                mad = statistics.median(abs_devs)
                if mad <= 1e-15:
                    prof.mad_zero = True
                else:
                    mad_hits = [
                        (rnum, val)
                        for rnum, val in zip(numeric_row_nums, numeric_vals)
                        if abs(0.6745 * (val - med_v) / mad) > 3.5
                    ]
                    prof.mad_outlier_count = len(mad_hits)

                if prof.iqr_outlier_count > 0 or prof.mad_outlier_count > 0:
                    # Report combined outlier insight; emphasize values flagged by both methods
                    iqr_rows = {r for r, _ in iqr_hits}
                    examples = [f"row {r}: {v:g}" for r, v in iqr_hits[:5]]
                    findings.append(
                        Finding(
                            severity="WARNING" if prof.mad_outlier_count > 0 else "INFO",
                            category="outliers",
                            code="NUMERIC_OUTLIERS",
                            column=col_name,
                            title=f"Potential outliers in '{col_name}'",
                            detail=(
                                f"IQR rule (1.5×IQR) flagged {prof.iqr_outlier_count} point(s); "
                                f"Modified Z-score (|M|>3.5) flagged {prof.mad_outlier_count} point(s)."
                                + (" MAD=0 (zero-spread core)." if prof.mad_zero else "")
                            ),
                            remediation="Inspect biological plausibility before winsorizing or excluding outliers.",
                            count=max(prof.iqr_outlier_count, prof.mad_outlier_count),
                            examples=examples,
                            rows=sorted(iqr_rows)[:20],
                        )
                    )

            if n >= 8:
                skew_v, kurt_v, jb_stat, jb_p = compute_skew_kurtosis_jb(sorted_v)
                prof.skewness = skew_v
                prof.excess_kurtosis = kurt_v
                prof.jarque_bera_stat = jb_stat
                prof.jarque_bera_p = jb_p

                if skew_v is not None and jb_p is not None and (abs(skew_v) > 1.0 or jb_p < 0.05):
                    findings.append(
                        Finding(
                            severity="INFO",
                            category="distribution",
                            code="NON_NORMAL_SKEW",
                            column=col_name,
                            title=f"Skewed / non-normal distribution in '{col_name}'",
                            detail=(
                                f"Skewness={skew_v:.2f}, Jarque-Bera={jb_stat:.2f} (p={jb_p:.4g}). "
                                "Parametric mean/SD or t-tests may mislead."
                            ),
                            remediation="Consider median [IQR], log-transformation, or Mann-Whitney/Kruskal-Wallis tests.",
                            count=1,
                        )
                    )

        profiles.append(prof)

    return profiles, findings


def check_batch_effects(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    profiles: Sequence[ColumnProfile],
    batch_col: Optional[str],
) -> Tuple[List[BatchEffectResult], List[Finding]]:
    """Evaluate one-way ANOVA eta^2 and Kruskal-Wallis H across batches for numeric columns."""
    if not batch_col or batch_col not in headers or not rows:
        return [], []
    b_idx = headers.index(batch_col)
    results: List[BatchEffectResult] = []
    findings: List[Finding] = []

    for prof in profiles:
        if prof.inferred_type != "numeric" or prof.numeric_count < 6:
            continue
        m_idx = headers.index(prof.name)
        by_batch: Dict[str, List[float]] = defaultdict(list)
        missing_by_batch: Counter[str] = Counter()

        for row in rows:
            b_val = row[b_idx].strip() if b_idx < len(row) else ""
            if is_missing_token(b_val):
                continue
            cell = row[m_idx] if m_idx < len(row) else ""
            num, overflow = parse_finite_float(cell)
            if num is not None and not overflow:
                by_batch[b_val].append(num)
            elif is_missing_token(cell):
                missing_by_batch[b_val] += 1

        valid_batches = {k: v for k, v in by_batch.items() if len(v) >= 2}
        if len(valid_batches) < 2:
            continue

        all_vals = [x for vals in valid_batches.values() for x in vals]
        total_n = len(all_vals)
        k_groups = len(valid_batches)
        if total_n <= k_groups:
            continue

        grand_mean = sum(all_vals) / total_n
        max_dev = max(abs(x - grand_mean) for x in all_vals)
        if max_dev <= 1e-18:
            anova_f = 0.0
            eta_sq = 0.0
        else:
            # スケール不変性を利用して巨大指数での二乗オーバーフローを防止する
            scaled_groups = {
                bname: [(x - grand_mean) / max_dev for x in vals]
                for bname, vals in valid_batches.items()
            }
            ss_total = sum(z * z for zvals in scaled_groups.values() for z in zvals)
            ss_between = sum(
                len(zvals) * ((sum(zvals) / len(zvals)) ** 2)
                for zvals in scaled_groups.values()
            )
            ss_within = max(0.0, ss_total - ss_between)
            if ss_total <= 1e-18:
                anova_f = 0.0
                eta_sq = 0.0
            else:
                eta_sq = ss_between / ss_total
                df_between = k_groups - 1
                df_within = total_n - k_groups
                ms_between = ss_between / df_between
                ms_within = ss_within / df_within if df_within > 0 else 0.0
                anova_f = (ms_between / ms_within) if ms_within > 1e-18 else (999.0 if ss_between > 0 else 0.0)

        # Kruskal-Wallis H with tie correction
        tagged = sorted(
            ((val, bname) for bname, vals in valid_batches.items() for val in vals),
            key=lambda item: item[0],
        )
        rank_sums: Dict[str, float] = defaultdict(float)
        tie_correction_sum = 0.0
        i = 0
        while i < total_n:
            j = i
            while j + 1 < total_n and tagged[j + 1][0] == tagged[i][0]:
                j += 1
            tie_count = j - i + 1
            avg_rank = ((i + 1) + (j + 1)) / 2.0
            for idx in range(i, j + 1):
                rank_sums[tagged[idx][1]] += avg_rank
            if tie_count > 1:
                tie_correction_sum += tie_count ** 3 - tie_count
            i = j + 1

        h_raw = (12.0 / (total_n * (total_n + 1.0))) * sum(
            (rank_sums[bname] ** 2) / len(vals) for bname, vals in valid_batches.items()
        ) - 3.0 * (total_n + 1.0)
        denom_tie = 1.0 - (tie_correction_sum / (total_n ** 3 - total_n)) if total_n > 1 else 1.0
        kruskal_h = max(0.0, h_raw / denom_tie) if denom_tie > 1e-12 else 0.0
        kruskal_p = _chi2_sf_wilson_hilferty(kruskal_h, k_groups - 1)

        # Parametric ANOVA catches mean shifts; non-parametric Kruskal-Wallis catches shifts masked by outliers.
        med_vals = [statistics.median(vals) for vals in valid_batches.values()]
        med_span = max(med_vals) - min(med_vals)
        med_center = statistics.median(med_vals)
        practical_shift = med_span > 1e-12 and (
            (abs(med_center) > 1e-9 and (med_span / abs(med_center)) >= 0.05) or med_span >= 0.5
        )
        flagged = bool(
            (eta_sq >= 0.14 and anova_f >= 3.0)
            or (kruskal_p < 0.05 and practical_shift)
        )

        group_stats = [
            BatchGroupStats(
                batch=bname,
                n=len(vals),
                missing_count=missing_by_batch.get(bname, 0),
                mean=sum(vals) / len(vals),
                median=statistics.median(vals),
                sd=statistics.stdev(vals) if len(vals) >= 2 else 0.0,
            )
            for bname, vals in sorted(valid_batches.items())
        ]

        res = BatchEffectResult(
            batch_column=batch_col,
            metric_column=prof.name,
            num_batches=k_groups,
            anova_f=round(anova_f, 3),
            eta_squared=round(eta_sq, 4),
            kruskal_h=round(kruskal_h, 3),
            kruskal_p=round(kruskal_p, 5),
            flagged=flagged,
            groups=group_stats,
        )
        results.append(res)

        if flagged:
            summary_str = "; ".join(f"{g.batch}: med={g.median:.3g} (n={g.n})" for g in group_stats[:5])
            findings.append(
                Finding(
                    severity="WARNING",
                    category="batch_effect",
                    code="BATCH_SHIFT_DETECTED",
                    column=prof.name,
                    title=f"Batch shift detected in '{prof.name}' across '{batch_col}'",
                    detail=(
                        f"ANOVA F={anova_f:.2f}, eta^2={eta_sq:.2f}, Kruskal-Wallis H={kruskal_h:.2f} "
                        f"(p={kruskal_p:.4g}). Groups: {summary_str}."
                    ),
                    remediation="Include batch as a covariate, normalize within plate/run, or check instrument drift.",
                    count=k_groups,
                )
            )

    return results, findings

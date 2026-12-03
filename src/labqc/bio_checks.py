"""Wet-lab & bioinformatics domain checks: Excel gene dates, units, qPCR, curves, formula security."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from .models import ColumnProfile, CurveResult, Finding, GeneDateHit, QpcrSummary
from .stats_checks import is_missing_token, linear_percentile, parse_finite_float

MONTH_ABBR: Dict[str, str] = {
    "jan": "JAN",
    "january": "JAN",
    "feb": "FEB",
    "february": "FEB",
    "mar": "MAR",
    "march": "MAR",
    "apr": "APR",
    "april": "APR",
    "may": "MAY",
    "jun": "JUN",
    "june": "JUN",
    "jul": "JUL",
    "july": "JUL",
    "aug": "AUG",
    "august": "AUG",
    "sep": "SEP",
    "sept": "SEP",
    "september": "SEP",
    "oct": "OCT",
    "october": "OCT",
    "nov": "NOV",
    "november": "NOV",
    "dec": "DEC",
    "december": "DEC",
}

MONTH_NUM_TO_ABBR: Dict[int, str] = {
    1: "JAN",
    2: "FEB",
    3: "MAR",
    4: "APR",
    5: "MAY",
    6: "JUN",
    7: "JUL",
    8: "AUG",
    9: "SEP",
    10: "OCT",
    11: "NOV",
    12: "DEC",
}

GENE_HEADER_INCLUDE = (
    "gene",
    "symbol",
    "hgnc",
    "mgi",
    "locus",
    "target",
    "feature",
    "marker",
    "transcript",
    "probe",
    "遺伝子",
)

DATE_HEADER_EXCLUDE = (
    "date",
    "time",
    "timestamp",
    "dob",
    "birth",
    "created",
    "updated",
    "collected",
    "collection",
    "day",
    "month",
    "year",
    "visit",
)

DAY_MONTH_RE = re.compile(r"^(\d{1,2})[-/\s]([A-Za-z]{3,9})(?:[-/\s](\d{2,4}))?$")
MONTH_DAY_RE = re.compile(r"^([A-Za-z]{3,9})[-/\s](\d{1,2})(?:[-/\s](\d{2,4}))?$")
ISO_DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s].*)?$")
SLASH_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$")
JP_DATE_RE = re.compile(r"^(?:\d{4}年)?(\d{1,2})月(\d{1,2})日$")
SCI_ID_RE = re.compile(r"^\d+(?:\.\d+)?[eE][+-]?\d+$")
EXCEL_ERR_RE = re.compile(r"^#(?:DIV/0!|N/A|VALUE!|REF!|NAME\?|NUM!|NULL!|SPILL!|CALC!)$", re.IGNORECASE)
GENE_LIKE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\-_.]{1,18}$")

# Unit parsing: `<number> <unit>` (supports u or µ for micro)
UNIT_CELL_RE = re.compile(
    r"^\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"(pg/mL|ng/mL|ug/mL|µg/mL|μg/mL|mg/mL|g/L|mg/L|ug/L|µg/L|μg/L|"
    r"pM|nM|uM|µM|μM|mM|M|"
    r"pg|ng|ug|µg|μg|mg|g|"
    r"nL|uL|µL|μL|mL|L|"
    r"ms|s|min|hr|h|d)\s*$",
    re.IGNORECASE,
)

# Canonical unit definitions: `(family, canonical_key, multiplier_to_base_in_family)`
UNIT_SPECS: Dict[str, Tuple[str, str, float]] = {
    "pg/ml": ("conc", "pg/mL", 1e-6),
    "ng/ml": ("conc", "ng/mL", 1e-3),
    "ug/ml": ("conc", "ug/mL", 1.0),
    "µg/ml": ("conc", "ug/mL", 1.0),
    "μg/ml": ("conc", "ug/mL", 1.0),
    "mg/ml": ("conc", "mg/mL", 1e3),
    "g/l": ("conc", "g/L", 1e3),
    "mg/l": ("conc", "mg/L", 1.0),
    "ug/l": ("conc", "ug/L", 1e-3),
    "µg/l": ("conc", "ug/L", 1e-3),
    "μg/l": ("conc", "ug/L", 1e-3),
    "pm": ("molar", "pM", 1e-6),
    "nm": ("molar", "nM", 1e-3),
    "um": ("molar", "uM", 1.0),
    "µm": ("molar", "uM", 1.0),
    "μm": ("molar", "uM", 1.0),
    "mm": ("molar", "mM", 1e3),
    "m": ("molar", "M", 1e6),
    "pg": ("mass", "pg", 1e-6),
    "ng": ("mass", "ng", 1e-3),
    "ug": ("mass", "ug", 1.0),
    "µg": ("mass", "ug", 1.0),
    "μg": ("mass", "ug", 1.0),
    "mg": ("mass", "mg", 1e3),
    "g": ("mass", "g", 1e6),
    "nl": ("volume", "nL", 1e-3),
    "ul": ("volume", "uL", 1.0),
    "µl": ("volume", "uL", 1.0),
    "μl": ("volume", "uL", 1.0),
    "ml": ("volume", "mL", 1e3),
    "l": ("volume", "L", 1e6),
    "ms": ("time", "ms", 1e-3),
    "s": ("time", "s", 1.0),
    "min": ("time", "min", 60.0),
    "h": ("time", "h", 3600.0),
    "hr": ("time", "h", 3600.0),
    "d": ("time", "d", 86400.0),
}

NTC_TOKENS = ("ntc", "no_template", "no-template", "no template", "blank", "water", "h2o", "neg_ctrl")

# qPCR ターゲット列名（bio_checks と auditor で単一定義を共有する）
QPCR_TARGET_HEADERS = ("target", "target_name", "assay", "primer", "probe", "gene", "gene_symbol")
QPCR_STRICT_TARGET_HEADERS = ("target", "target_name", "assay", "primer", "probe")


def _suggest_gene_symbols(month_abbr: str, day_num: int) -> List[str]:
    """Suggest likely original HGNC/MGI gene symbols corrupted by Excel date auto-conversion."""
    m = month_abbr.upper()
    if m == "MAR":
        return [f"MARCH{day_num}", f"MARCHF{day_num}", f"MARC{day_num}"]
    if m == "SEP":
        return [f"SEPT{day_num}", f"SEPTIN{day_num}"]
    if m == "DEC" and day_num == 1:
        return ["DEC1", "DELEC1"]
    if m == "OCT" and day_num == 4:
        return ["OCT4", "POU5F1"]
    if m == "FEB":
        return [f"FEB{day_num}"]
    return [f"{m}{day_num}"]


def _match_gene_date_corruption(cell: str, allow_serial: bool) -> Optional[Tuple[str, List[str]]]:
    """Check whether a single string looks like an Excel-corrupted gene symbol or accession ID."""
    s = cell.strip()
    if not s:
        return None

    m1 = DAY_MONTH_RE.match(s)
    if m1:
        day_num = int(m1.group(1))
        mon = MONTH_ABBR.get(m1.group(2).lower())
        if mon and 1 <= day_num <= 31:
            return "excel_day_month", _suggest_gene_symbols(mon, day_num)

    m2 = MONTH_DAY_RE.match(s)
    if m2:
        mon = MONTH_ABBR.get(m2.group(1).lower())
        day_num = int(m2.group(2))
        if mon and 1 <= day_num <= 31:
            return "excel_month_day", _suggest_gene_symbols(mon, day_num)

    m_iso = ISO_DATE_RE.match(s)
    if m_iso:
        month_num = int(m_iso.group(2))
        day_num = int(m_iso.group(3))
        mon = MONTH_NUM_TO_ABBR.get(month_num)
        if mon and 1 <= day_num <= 31:
            return "excel_iso_date", _suggest_gene_symbols(mon, day_num)

    m_slash = SLASH_DATE_RE.match(s)
    if m_slash:
        a, b = int(m_slash.group(1)), int(m_slash.group(2))
        mon = MONTH_NUM_TO_ABBR.get(a) or MONTH_NUM_TO_ABBR.get(b)
        day_num = b if a in MONTH_NUM_TO_ABBR else a
        if mon and 1 <= day_num <= 31:
            return "excel_slash_date", _suggest_gene_symbols(mon, day_num)

    m_jp = JP_DATE_RE.match(s)
    if m_jp:
        month_num = int(m_jp.group(1))
        day_num = int(m_jp.group(2))
        mon = MONTH_NUM_TO_ABBR.get(month_num)
        if mon and 1 <= day_num <= 31:
            return "excel_jp_date", _suggest_gene_symbols(mon, day_num)

    if SCI_ID_RE.match(s):
        return "scientific_notation_id", []

    if allow_serial and s.isdigit():
        serial = int(s)
        if 35000 <= serial <= 55000:
            return "excel_serial_date", []

    return None


NUMERIC_HEADER_TOKENS = (
    "ct",
    "cq",
    "tpm",
    "fpkm",
    "rpkm",
    "count",
    "counts",
    "intensity",
    "expr",
    "expression",
    "ratio",
    "fold",
    "score",
    "conc",
    "dose",
    "log2",
    "pval",
    "fdr",
)


def detect_gene_columns(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    exclude_cols: Sequence[str] = (),
) -> List[str]:
    """Identify columns likely containing gene symbols while excluding ID, batch, date, and numeric columns."""
    candidates: List[str] = []
    excluded_set = set(exclude_cols)
    for col_idx, col_name in enumerate(headers):
        if col_name in excluded_set:
            continue
        hl = col_name.strip().lower()
        if any(ex in hl for ex in DATE_HEADER_EXCLUDE):
            continue
        if hl in (
            "id",
            "sample_id",
            "sample",
            "well",
            "batch",
            "plate",
            "run",
            "treatment",
            "notes",
            "role",
            "sample_type",
            "group",
            "condition",
            "type",
            "status",
            "category",
        ):
            continue

        non_empty = [
            row[col_idx].strip()
            for row in rows
            if col_idx < len(row) and not is_missing_token(row[col_idx])
        ]
        if not non_empty:
            continue

        # ヘッダ名や内容が明らかに数値測定値（gene_count / target_ct / transcript_tpm 等）の場合は除外する
        header_parts = [p for p in re.split(r"[_\-\s./]+", hl) if p]
        if any(tok in header_parts for tok in NUMERIC_HEADER_TOKENS):
            continue

        numeric_like = sum(1 for v in non_empty if parse_finite_float(v)[0] is not None)
        alpha_gene_like = sum(1 for v in non_empty if GENE_LIKE_RE.match(v) and not v.isdigit())
        date_hits = sum(1 for v in non_empty if _match_gene_date_corruption(v, allow_serial=False) is not None)

        if (numeric_like / len(non_empty)) >= 0.70 and alpha_gene_like == 0 and date_hits == 0:
            continue

        if any(inc in hl for inc in GENE_HEADER_INCLUDE):
            candidates.append(col_name)
            continue

        # Content heuristic: mostly gene-like alphabetic symbols (exclude pure numeric columns)
        if (alpha_gene_like + date_hits) / len(non_empty) >= 0.70 and alpha_gene_like >= max(
            2, int(0.40 * len(non_empty))
        ):
            candidates.append(col_name)

    return candidates


def check_gene_name_date_corruption(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    gene_columns: Sequence[str],
) -> Tuple[List[GeneDateHit], List[Finding]]:
    """Detect Excel date-converted gene names (MARCH1/SEPT2/DEC1) and scientific-notation IDs."""
    hits: List[GeneDateHit] = []
    findings: List[Finding] = []

    for col_name in gene_columns:
        col_idx = headers.index(col_name)
        non_empty = [
            row[col_idx].strip()
            for row in rows
            if col_idx < len(row) and not is_missing_token(row[col_idx])
        ]
        alpha_genes = sum(1 for v in non_empty if GENE_LIKE_RE.match(v) and not v.isdigit())
        allow_serial = bool(non_empty and (alpha_genes / len(non_empty)) >= 0.50)

        col_hits: List[GeneDateHit] = []
        for row_num, row in enumerate(rows, start=2):
            val = row[col_idx].strip() if col_idx < len(row) else ""
            if is_missing_token(val):
                continue
            matched = _match_gene_date_corruption(val, allow_serial=allow_serial)
            if matched is not None:
                ctype, suggestions = matched
                hit = GeneDateHit(
                    column=col_name,
                    row_number=row_num,
                    observed=val,
                    corruption_type=ctype,
                    suggested_symbols=suggestions,
                )
                col_hits.append(hit)
                hits.append(hit)

        if col_hits:
            examples = [
                f"row {h.row_number}: '{h.observed}'"
                + (f" -> {' / '.join(h.suggested_symbols)}" if h.suggested_symbols else " (sci/serial)")
                for h in col_hits[:6]
            ]
            findings.append(
                Finding(
                    severity="CRITICAL",
                    category="bio_corruption",
                    code="EXCEL_GENE_DATE_CORRUPTION",
                    column=col_name,
                    title=f"Excel gene-name / ID corruption detected in '{col_name}'",
                    detail=(
                        f"Detected {len(col_hits)} cell(s) matching Excel auto-date conversion "
                        "(e.g., MARCH1 -> 1-Mar, SEPT2 -> 2-Sep) or scientific-notation ID mangling."
                    ),
                    remediation=(
                        "Import raw text/TSV with column type forced to Text, or verify against HGNC/MGI "
                        "official symbol lists before merging."
                    ),
                    count=len(col_hits),
                    examples=examples,
                    rows=[h.row_number for h in col_hits[:20]],
                )
            )

    return hits, findings


def check_numeric_contamination_and_scale(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    profiles: Sequence[ColumnProfile],
) -> Tuple[List[Finding], Dict[str, Tuple[str, str]]]:
    """Check numeric string/Excel-error contamination, mixed units, and 1000x scale jumps.

    Returns `(findings, unit_normalization_targets)` where targets maps `col -> (family, majority_unit)`.
    """
    findings: List[Finding] = []
    unit_targets: Dict[str, Tuple[str, str]] = {}

    for prof in profiles:
        col_idx = headers.index(prof.name)
        raw_cells = [row[col_idx].strip() if col_idx < len(row) else "" for row in rows]

        # 1. Mixed unit parsing across all non-missing cells in the column
        unit_counts: Counter[Tuple[str, str]] = Counter()
        unit_examples: Dict[str, str] = {}
        bare_numeric_count = 0
        excel_errors: List[Tuple[int, str]] = []
        stray_strings: List[Tuple[int, str]] = []

        for row_num, val in enumerate(raw_cells, start=2):
            if not val:
                continue
            if EXCEL_ERR_RE.match(val):
                excel_errors.append((row_num, val))
                continue
            if is_missing_token(val):
                continue

            u_match = UNIT_CELL_RE.match(val)
            if u_match:
                raw_unit = u_match.group(2).lower()
                spec = UNIT_SPECS.get(raw_unit)
                if spec:
                    fam, canon, _ = spec
                    unit_counts[(fam, canon)] += 1
                    unit_examples.setdefault(canon, f"row {row_num}: {val}")
                continue

            num, _ = parse_finite_float(val)
            if num is not None:
                bare_numeric_count += 1
            else:
                stray_strings.append((row_num, val))

        if excel_errors:
            findings.append(
                Finding(
                    severity="CRITICAL",
                    category="numeric",
                    code="EXCEL_ERROR_TOKENS",
                    column=prof.name,
                    title=f"Spreadsheet formula error tokens in '{prof.name}'",
                    detail=f"Found {len(excel_errors)} Excel error token(s) such as #DIV/0! or #VALUE!.",
                    remediation="Fix upstream spreadsheet formulas before exporting numeric tables.",
                    count=len(excel_errors),
                    examples=[f"row {r}: {v}" for r, v in excel_errors[:5]],
                    rows=[r for r, _ in excel_errors[:20]],
                )
            )

        if unit_counts:
            families = {fam for fam, _ in unit_counts}
            distinct_units = sorted(canon for _, canon in unit_counts)
            if len(families) == 1 and (len(distinct_units) > 1 or bare_numeric_count > 0):
                fam = next(iter(families))
                majority_unit = max(unit_counts.items(), key=lambda kv: kv[1])[0][1]
                unit_targets[prof.name] = (fam, majority_unit)
                ex_list = [unit_examples[u] for u in distinct_units[:5]]
                findings.append(
                    Finding(
                        severity="CRITICAL",
                        category="units",
                        code="MIXED_UNITS",
                        column=prof.name,
                        title=f"Inconsistent units in '{prof.name}' ({', '.join(distinct_units)})",
                        detail=(
                            f"Column mixes units in the '{fam}' family ({dict((u, c) for (_, u), c in unit_counts.items())})"
                            + (f" alongside {bare_numeric_count} unitless number(s)." if bare_numeric_count else ".")
                        ),
                        remediation=f"Normalize all '{fam}' measurements to a single unit (e.g., '{majority_unit}').",
                        count=sum(unit_counts.values()),
                        examples=ex_list,
                    )
                )
            elif len(families) > 1:
                findings.append(
                    Finding(
                        severity="CRITICAL",
                        category="units",
                        code="INCOMPATIBLE_UNIT_FAMILIES",
                        column=prof.name,
                        title=f"Incompatible unit families mixed in '{prof.name}'",
                        detail=f"Found multiple unit dimensions ({sorted(families)}) in the same column.",
                        remediation="Separate incompatible physical quantities into distinct columns.",
                        count=sum(unit_counts.values()),
                    )
                )

        # 2. Stray text contamination in numeric columns
        if prof.inferred_type == "numeric" and stray_strings:
            findings.append(
                Finding(
                    severity="CRITICAL",
                    category="numeric",
                    code="NUMERIC_STRING_CONTAMINATION",
                    column=prof.name,
                    title=f"Text/string values mixed into numeric column '{prof.name}'",
                    detail=(
                        f"{len(stray_strings)} cell(s) could not be parsed as finite numbers inside an "
                        "otherwise numeric column."
                    ),
                    remediation="Separate text annotations (e.g., '<LOD', notes) into a dedicated flag column.",
                    count=len(stray_strings),
                    examples=[f"row {r}: {v}" for r, v in stray_strings[:5]],
                    rows=[r for r, _ in stray_strings[:20]],
                )
            )

        # 3. 1000x scale-jump heuristic for pure positive numeric columns (e.g., ug vs mg entry slip)
        if prof.inferred_type == "numeric" and len(prof.values) >= 8:
            pos_vals = [v for v in prof.values if v > 0.0]
            if len(pos_vals) >= 8 and prof.median and prof.median > 0.0 and prof.iqr is not None:
                med = prof.median
                # Only flag when core distribution is reasonably tight and a small fraction jumps ~1000x
                if (prof.iqr / med) <= 2.0:
                    jumps = [
                        v
                        for v in pos_vals
                        if (500.0 <= (v / med) <= 2000.0) or (0.0005 <= (v / med) <= 0.002)
                    ]
                    if 1 <= len(jumps) <= max(2, int(0.20 * len(pos_vals))):
                        findings.append(
                            Finding(
                                severity="WARNING",
                                category="units",
                                code="SUSPECTED_1000X_SCALE_JUMP",
                                column=prof.name,
                                title=f"Suspected 1,000x unit scale jump in '{prof.name}'",
                                detail=(
                                    f"{len(jumps)} value(s) sit ~1,000x away from median ({med:g}), "
                                    "typical of mg vs ug or mL vs uL entry slips."
                                ),
                                remediation="Double-check instrument unit prefixes for the flagged rows.",
                                count=len(jumps),
                                examples=[f"{v:g}" for v in jumps[:5]],
                            )
                        )

    return findings, unit_targets


def is_formula_injection_cell(val: str) -> bool:
    """非数値セルがスプレッドシート数式インジェクション文字 (=,+,-,@) で始まるか判定する。"""
    if not val:
        return False
    stripped_lead = val.lstrip("\t\r ")
    if not stripped_lead or stripped_lead[0] not in ("=", "+", "-", "@"):
        return False
    num, _ = parse_finite_float(val)
    if num is not None:
        return False
    return val.strip() not in ("-", "--")


def check_csv_formula_injection(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> List[Finding]:
    """Detect spreadsheet formula-injection prefixes (=, +, -, @) in non-numeric text cells."""
    hits: List[Tuple[str, int, str]] = []
    for row_num, row in enumerate(rows, start=2):
        for col_idx, col_name in enumerate(headers):
            val = row[col_idx] if col_idx < len(row) else ""
            if is_formula_injection_cell(val):
                hits.append((col_name, row_num, val[:40]))

    if not hits:
        return []
    return [
        Finding(
            severity="WARNING",
            category="security",
            code="CSV_FORMULA_INJECTION",
            column="__table__",
            title="Potential spreadsheet formula-injection cells detected",
            detail=(
                f"Detected {len(hits)} non-numeric cell(s) starting with '=', '+', '-', or '@', "
                "which spreadsheets may evaluate as active formulas."
            ),
            remediation="Run `labqc audit --clean-out clean.csv --neutralize-formulas` before sharing CSVs.",
            count=len(hits),
            examples=[f"{col} row {r}: {v}" for col, r, v in hits[:5]],
            rows=[r for _, r, _ in hits[:20]],
        )
    ]


def check_qpcr_miqe(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    id_col: Optional[str],
    force_mode: bool = False,
) -> Tuple[Optional[QpcrSummary], List[Finding]]:
    """Run MIQE-aligned QC checks on qPCR Ct/Cq tables."""
    low_map = {h.strip().lower(): h for h in headers}
    ct_col: Optional[str] = None
    for cand in ("ct", "cq", "ct_value", "cq_value", "ct_mean"):
        if cand in low_map:
            ct_col = low_map[cand]
            break
    if not ct_col:
        for h in headers:
            hl = h.strip().lower()
            if hl.endswith("_ct") or hl.endswith("_cq") or hl.startswith("ct_"):
                ct_col = h
                break

    if not ct_col:
        if force_mode:
            return None, [
                Finding(
                    severity="WARNING",
                    category="qpcr",
                    code="QPCR_NO_CT_COLUMN",
                    column="__table__",
                    title="qPCR mode requested, but no Ct/Cq column was found",
                    detail="Expected a column named Ct, Cq, ct_value, or similar.",
                    remediation="Rename your threshold cycle column to 'Ct' or 'Cq'.",
                )
            ]
        return None, []

    ct_idx = headers.index(ct_col)
    sample_idx = headers.index(id_col) if (id_col and id_col in headers) else None
    target_col = next(
        (h for h in headers if h.strip().lower() in QPCR_TARGET_HEADERS),
        None,
    )
    target_idx = headers.index(target_col) if target_col else None
    role_col = next((h for h in headers if h.strip().lower() in ("role", "sample_type", "type", "group", "treatment", "condition")), None)
    role_idx = headers.index(role_col) if role_col else None

    valid_cts: List[float] = []
    undetermined_count = 0
    invalid_rows: List[Tuple[int, str]] = []
    ntc_well_count = 0
    ntc_amplified: List[Dict[str, object]] = []
    rep_groups: Dict[Tuple[str, str], List[Tuple[int, float]]] = defaultdict(list)
    target_ct_entries: Dict[str, List[Tuple[int, str, float]]] = defaultdict(list)

    for row_num, row in enumerate(rows, start=2):
        raw_ct = row[ct_idx].strip() if ct_idx < len(row) else ""
        sample_name = row[sample_idx].strip() if (sample_idx is not None and sample_idx < len(row)) else f"row_{row_num}"
        target_name = row[target_idx].strip() if (target_idx is not None and target_idx < len(row)) else "__single__"
        role_name = row[role_idx].strip() if (role_idx is not None and role_idx < len(row)) else ""

        is_ntc = any(
            tok in field.lower()
            for field in (sample_name, target_name, role_name)
            for tok in NTC_TOKENS
        )
        if is_ntc:
            ntc_well_count += 1

        if raw_ct.lower() in ("undetermined", "no ct", "na", ""):
            undetermined_count += 1
            continue

        num, overflow = parse_finite_float(raw_ct)
        if num is None or overflow:
            invalid_rows.append((row_num, raw_ct))
            continue

        if num <= 0.0 or num < 5.0 or num > 40.0:
            invalid_rows.append((row_num, f"{num:g}"))
            continue

        valid_cts.append(num)
        if is_ntc and num < 35.0:
            ntc_amplified.append({"row": row_num, "sample": sample_name, "target": target_name, "ct": num})
        elif not is_ntc:
            target_ct_entries[target_name].append((row_num, sample_name, num))
            if sample_idx is not None:
                rep_groups[(sample_name, target_name)].append((row_num, num))

    # ターゲット別の非NTC Ct 分布に対して IQR 外れ値を検出（中央値から2サイクル以上乖離のみ）
    ct_outliers: List[Dict[str, object]] = []
    for tname, entries in sorted(target_ct_entries.items()):
        if len(entries) < 4:
            continue
        sorted_vals = sorted(ct for _, _, ct in entries)
        q1 = linear_percentile(sorted_vals, 0.25)
        q3 = linear_percentile(sorted_vals, 0.75)
        med = statistics.median(sorted_vals)
        iqr = q3 - q1
        lo_fence = q1 - 1.5 * iqr
        hi_fence = q3 + 1.5 * iqr
        for rnum, sname, ct_val in entries:
            if (ct_val < lo_fence or ct_val > hi_fence) and abs(ct_val - med) >= 2.0:
                ct_outliers.append(
                    {
                        "row": rnum,
                        "sample": sname,
                        "target": tname,
                        "ct": ct_val,
                        "target_median": round(med, 3),
                    }
                )

    high_sd_groups: List[Dict[str, object]] = []
    checked_groups = 0
    for (sname, tname), entries in sorted(rep_groups.items()):
        if len(entries) < 2:
            continue
        checked_groups += 1
        vals = [ct for _, ct in entries]
        sd_val = statistics.stdev(vals)
        if sd_val > 0.5:
            high_sd_groups.append(
                {
                    "sample": sname,
                    "target": tname,
                    "n": len(vals),
                    "sd": round(sd_val, 3),
                    "cts": vals,
                    "rows": [r for r, _ in entries],
                }
            )

    summary = QpcrSummary(
        ct_column=ct_col,
        total_wells=len(rows),
        valid_ct_count=len(valid_cts),
        undetermined_count=undetermined_count,
        invalid_ct_count=len(invalid_rows),
        replicate_groups_checked=checked_groups,
        high_sd_groups=high_sd_groups,
        ntc_amplified_rows=ntc_amplified,
        ntc_well_count=ntc_well_count,
        ct_outlier_rows=ct_outliers,
    )

    findings: List[Finding] = []
    if len(rows) >= 2 and ntc_well_count == 0:
        findings.append(
            Finding(
                severity="WARNING",
                category="qpcr",
                code="QPCR_MISSING_NTC",
                column=ct_col,
                title="No-template control (NTC / Blank / Water) well missing from plate",
                detail=(
                    f"Inspected {len(rows)} qPCR wells without finding any NTC/Blank/Water negative control row."
                ),
                remediation="Include at least one NTC/Blank/Water well per target assay per MIQE guidelines.",
                count=1,
            )
        )

    if ct_outliers:
        findings.append(
            Finding(
                severity="WARNING",
                category="qpcr",
                code="QPCR_CT_OUTLIER",
                column=ct_col,
                title=f"Ct/Cq outlier well(s) detected in '{ct_col}'",
                detail=(
                    f"{len(ct_outliers)} well(s) fell outside 1.5xIQR bounds and shifted >=2.0 cycles "
                    "from the target median."
                ),
                remediation="Check optical amplification curves and sample dilution accuracy for flagged wells.",
                count=len(ct_outliers),
                examples=[f"row {o['row']} ({o['sample']}): Ct={o['ct']} (med={o['target_median']})" for o in ct_outliers[:5]],
                rows=[int(o["row"]) for o in ct_outliers[:20]],
            )
        )
    if invalid_rows:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="qpcr",
                code="QPCR_INVALID_CT",
                column=ct_col,
                title=f"Out-of-range or non-numeric Ct/Cq values in '{ct_col}'",
                detail=f"{len(invalid_rows)} well(s) fell outside plausible Ct bounds (5–40) or failed parsing.",
                remediation="Verify baseline/threshold settings on the qPCR instrument export.",
                count=len(invalid_rows),
                examples=[f"row {r}: {v}" for r, v in invalid_rows[:5]],
                rows=[r for r, _ in invalid_rows[:20]],
            )
        )

    if ntc_amplified:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="qpcr",
                code="QPCR_NTC_CONTAMINATION",
                column=ct_col,
                title="No-template control (NTC) amplification detected (Ct < 35)",
                detail=f"{len(ntc_amplified)} NTC/Blank well(s) amplified below Ct 35, indicating potential contamination or primer-dimer.",
                remediation="Inspect melt curves and repeat master mix setup with fresh nuclease-free water.",
                count=len(ntc_amplified),
                examples=[f"{d['sample']} ({d['target']}): Ct={d['ct']}" for d in ntc_amplified[:5]],
            )
        )

    if high_sd_groups:
        findings.append(
            Finding(
                severity="WARNING",
                category="qpcr",
                code="QPCR_HIGH_REPLICATE_SD",
                column=ct_col,
                title="Technical replicate Ct SD > 0.5 cycles (MIQE threshold)",
                detail=f"{len(high_sd_groups)} replicate group(s) exceeded SD 0.50 across {checked_groups} checked groups.",
                remediation="Inspect pipetting consistency or optical plate seal for the flagged replicate wells.",
                count=len(high_sd_groups),
                examples=[
                    f"{g['sample']} / {g['target']}: SD={g['sd']} (Ct={g['cts']})"
                    for g in high_sd_groups[:5]
                ],
            )
        )

    return summary, findings


CURVE_CONC_RE = re.compile(r"(?:^|[_\s\-.])(?:conc|concentration|std[_\s-]*conc|dose)(?:$|[_\s\-.])", re.IGNORECASE)
CURVE_SIG_RE = re.compile(
    r"(?:^|[_\s\-.])(?:signal|absorbance|od\d*|rfu|rlu|response|intensity|fluorescence|luminescence)(?:$|[_\s\-.])",
    re.IGNORECASE,
)


def check_standard_curve(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    force_mode: bool = False,
) -> Tuple[Optional[CurveResult], List[Finding]]:
    """Audit calibration / standard curve linearity (R^2), monotonicity, and extrapolation."""
    conc_col = next((h for h in headers if CURVE_CONC_RE.search(h.strip())), None)
    sig_col = next((h for h in headers if h != conc_col and CURVE_SIG_RE.search(h.strip())), None)
    if not conc_col or not sig_col or conc_col == sig_col:
        if force_mode:
            return None, [
                Finding(
                    severity="WARNING",
                    category="curve",
                    code="CURVE_MISSING_COLUMNS",
                    column="__table__",
                    title="Standard curve mode requested, but concentration/signal columns were not detected",
                    detail="Expected columns containing 'conc' and 'signal'/'od'/'rfu'/'absorbance'.",
                    remediation="Check header names before running `--mode curve`.",
                )
            ]
        return None, []

    c_idx = headers.index(conc_col)
    s_idx = headers.index(sig_col)
    role_col = next((h for h in headers if h.strip().lower() in ("role", "type", "sample_type", "kind")), None)
    role_idx = headers.index(role_col) if role_col else None

    std_xy: List[Tuple[float, float]] = []
    unk_xy: List[Tuple[int, float]] = []
    neg_signals = 0

    for row_num, row in enumerate(rows, start=2):
        c_raw = row[c_idx].strip() if c_idx < len(row) else ""
        s_raw = row[s_idx].strip() if s_idx < len(row) else ""
        r_raw = row[role_idx].strip().lower() if (role_idx is not None and role_idx < len(row)) else ""

        s_num, s_ov = parse_finite_float(s_raw)
        if s_num is None or s_ov:
            continue
        if s_num < 0:
            neg_signals += 1

        c_num, c_ov = parse_finite_float(c_raw)
        is_std = ("std" in r_raw or "standard" in r_raw or "cal" in r_raw) if r_raw else (c_num is not None)
        if is_std and c_num is not None and not c_ov:
            std_xy.append((c_num, s_num))
        elif not is_std:
            unk_xy.append((row_num, s_num))

    if len(std_xy) < 3:
        return None, []

    xs = [p[0] for p in std_xy]
    ys = [p[1] for p in std_xy]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    dx_vals = [x - mean_x for x in xs]
    dy_vals = [y - mean_y for y in ys]
    scale_x = max(abs(d) for d in dx_vals) or 1.0
    scale_y = max(abs(d) for d in dy_vals) or 1.0
    sx_scaled = [d / scale_x for d in dx_vals]
    sy_scaled = [d / scale_y for d in dy_vals]

    sxx_s = sum(vx * vx for vx in sx_scaled)
    syy_s = sum(vy * vy for vy in sy_scaled)
    sxy_s = sum(vx * vy for vx, vy in zip(sx_scaled, sy_scaled))

    slope: Optional[float] = None
    intercept: Optional[float] = None
    r_squared: Optional[float] = None

    if sxx_s > 1e-18:
        slope_scaled = sxy_s / sxx_s
        ratio_yx = scale_y / scale_x if scale_x > 1e-300 else math.inf
        cand_slope = slope_scaled * ratio_yx if math.isfinite(ratio_yx) else math.inf
        if math.isfinite(cand_slope):
            cand_intercept = mean_y - cand_slope * mean_x
            slope = cand_slope
            intercept = cand_intercept if math.isfinite(cand_intercept) else None
        if syy_s > 1e-18:
            ss_res_s = sum((vy - slope_scaled * vx) ** 2 for vx, vy in zip(sx_scaled, sy_scaled))
            r_squared = max(0.0, min(1.0, 1.0 - (ss_res_s / syy_s)))
        else:
            r_squared = 0.0

    # Check monotonicity of mean signal across sorted standard concentrations
    grouped_means: Dict[float, List[float]] = defaultdict(list)
    for x, y in std_xy:
        grouped_means[x].append(y)
    ordered_means = [sum(grouped_means[k]) / len(grouped_means[k]) for k in sorted(grouped_means)]
    inc = all(ordered_means[i] <= ordered_means[i + 1] for i in range(len(ordered_means) - 1))
    dec = all(ordered_means[i] >= ordered_means[i + 1] for i in range(len(ordered_means) - 1))
    monotonic = inc or dec

    min_sig, max_sig = min(ys), max(ys)
    extrapolated = [(rnum, y) for rnum, y in unk_xy if y < min_sig or y > max_sig]

    curve = CurveResult(
        conc_column=conc_col,
        signal_column=sig_col,
        standard_points=len(std_xy),
        slope=round(slope, 6) if slope is not None else None,
        intercept=round(intercept, 6) if intercept is not None else None,
        r_squared=round(r_squared, 5) if r_squared is not None else None,
        monotonic=monotonic,
        negative_signal_count=neg_signals,
        unknown_count=len(unk_xy),
        extrapolated_count=len(extrapolated),
        std_points_xy=[[round(x, 6), round(y, 6)] for x, y in std_xy[:200]],
        unknown_points_xy=[[float(r), round(y, 6)] for r, y in extrapolated[:50]],
    )

    findings: List[Finding] = []
    if r_squared is not None and r_squared < 0.98:
        findings.append(
            Finding(
                severity="CRITICAL" if r_squared < 0.95 else "WARNING",
                category="curve",
                code="CURVE_LOW_R2",
                column=sig_col,
                title=f"Low calibration curve linearity (R^2 = {r_squared:.4f})",
                detail=f"OLS fit of '{sig_col}' vs '{conc_col}' across {len(std_xy)} standard points has R^2={r_squared:.4f} (< 0.98).",
                remediation="Check serial dilution accuracy, hook effect at top standard, or nonlinear 4PL fit suitability.",
                count=1,
            )
        )

    if not monotonic:
        findings.append(
            Finding(
                severity="WARNING",
                category="curve",
                code="CURVE_NON_MONOTONIC",
                column=sig_col,
                title="Non-monotonic standard curve response",
                detail="Mean signal reversed direction across ascending standard concentrations.",
                remediation="Inspect standard plate layout for swapped wells or high-dose hook effect.",
                count=1,
            )
        )

    if neg_signals > 0:
        findings.append(
            Finding(
                severity="WARNING",
                category="curve",
                code="CURVE_NEGATIVE_SIGNAL",
                column=sig_col,
                title=f"Negative signal values in '{sig_col}'",
                detail=f"{neg_signals} row(s) had negative signal values (often from blank over-subtraction).",
                remediation="Verify blank control wells and lower limit of blank (LOB).",
                count=neg_signals,
            )
        )

    if extrapolated:
        findings.append(
            Finding(
                severity="WARNING",
                category="curve",
                code="CURVE_EXTRAPOLATION",
                column=sig_col,
                title="Unknown samples fall outside standard curve range",
                detail=(
                    f"{len(extrapolated)} unknown sample(s) lie outside the calibrated standard signal range "
                    f"[{min_sig:g}, {max_sig:g}]."
                ),
                remediation="Dilute and re-assay high unknowns rather than extrapolating past the top standard.",
                count=len(extrapolated),
                examples=[f"row {r}: {y:g}" for r, y in extrapolated[:5]],
                rows=[r for r, _ in extrapolated[:20]],
            )
        )

    return curve, findings

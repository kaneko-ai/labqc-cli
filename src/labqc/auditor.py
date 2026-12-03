"""Core audit orchestrator combining structural, statistical, and wet-lab checks."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .bio_checks import (
    QPCR_STRICT_TARGET_HEADERS,
    QPCR_TARGET_HEADERS,
    check_csv_formula_injection,
    check_gene_name_date_corruption,
    check_numeric_contamination_and_scale,
    check_qpcr_miqe,
    check_standard_curve,
    detect_gene_columns,
)
from .cleaner import clean_table
from .io_loader import LoadedTable, load_csv_bytes, load_csv_file
from .models import AuditReport, CleanResult, Finding
from .stats_checks import (
    check_batch_effects,
    check_duplicate_ids,
    detect_batch_column,
    detect_id_column,
    profile_columns_and_stats,
)

SEVERITY_ORDER: Dict[str, int] = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}


STRUCTURAL_FATAL_CODES = frozenset({"EMPTY_FILE", "BINARY_WORKBOOK_NOT_CSV", "CSV_PARSE_ERROR"})


def compute_quality_score(
    findings: List[Finding],
    row_count: int = 1,
    col_count: int = 1,
) -> Tuple[int, str, int, int, int]:
    """Compute transparent 0-100 dataset quality score and letter grade."""
    crit = sum(1 for f in findings if f.severity == "CRITICAL")
    warn = sum(1 for f in findings if f.severity == "WARNING")
    info = sum(1 for f in findings if f.severity == "INFO")

    if col_count == 0 or any(f.code in STRUCTURAL_FATAL_CODES for f in findings):
        return 0, "F", crit, warn, info

    penalty = min(60, crit * 15) + min(30, warn * 5) + min(10, info * 1)
    score = max(0, 100 - penalty)

    if score >= 90:
        grade = "A"
    elif score >= 80:
        grade = "B"
    elif score >= 70:
        grade = "C"
    elif score >= 55:
        grade = "D"
    else:
        grade = "F"
    return score, grade, crit, warn, info


def audit_loaded_table(
    table: LoadedTable,
    mode: str = "auto",
    id_col: Optional[str] = None,
    batch_col: Optional[str] = None,
    clean_out: Optional[Path] = None,
    neutralize_formulas: bool = False,
    input_path: Optional[Path] = None,
) -> AuditReport:
    """Run all QC checks on a LoadedTable and optionally emit a cleaned CSV."""
    from . import __version__

    findings: List[Finding] = list(table.findings)
    resolved_id = detect_id_column(table.headers, table.rows, explicit_id_col=id_col)
    resolved_batch = detect_batch_column(table.headers, explicit_batch_col=batch_col)
    exclude_for_gene = [c for c in (resolved_id, resolved_batch) if c]
    gene_cols = detect_gene_columns(table.headers, table.rows, exclude_cols=exclude_for_gene)

    findings.extend(check_duplicate_ids(table.headers, table.rows, resolved_id))
    profiles, stat_findings = profile_columns_and_stats(
        table.headers, table.rows, gene_columns=gene_cols, id_col=resolved_id
    )
    findings.extend(stat_findings)

    gene_hits, gene_findings = check_gene_name_date_corruption(table.headers, table.rows, gene_cols)
    findings.extend(gene_findings)

    unit_scale_findings, unit_targets = check_numeric_contamination_and_scale(
        table.headers, table.rows, profiles
    )
    findings.extend(unit_scale_findings)
    findings.extend(check_csv_formula_injection(table.headers, table.rows))

    batch_effects, batch_findings = check_batch_effects(
        table.headers, table.rows, profiles, resolved_batch
    )
    findings.extend(batch_findings)

    qpcr_summary = None
    if mode in ("auto", "qpcr"):
        qpcr_summary, qpcr_findings = check_qpcr_miqe(
            table.headers, table.rows, resolved_id, force_mode=(mode == "qpcr")
        )
        findings.extend(qpcr_findings)

    # qPCR プレート（技術的反復ウェルが正常構造）の場合は DUPLICATE_IDS 誤爆を抑止する
    low_headers = {h.strip().lower() for h in table.headers}
    has_strict_qpcr_target = bool(low_headers & set(QPCR_STRICT_TARGET_HEADERS))
    has_any_qpcr_target = bool(low_headers & set(QPCR_TARGET_HEADERS))
    has_role_or_well = bool(low_headers & {"role", "sample_type", "well", "well_id"})
    is_qpcr_replicate_table = mode == "qpcr" or (
        qpcr_summary is not None and (has_strict_qpcr_target or (has_any_qpcr_target and has_role_or_well))
    )
    if is_qpcr_replicate_table:
        findings = [f for f in findings if f.code != "DUPLICATE_IDS"]

    curve_result = None
    if mode in ("auto", "curve"):
        curve_result, curve_findings = check_standard_curve(
            table.headers, table.rows, force_mode=(mode == "curve")
        )
        findings.extend(curve_findings)

    detected_mode = mode
    if mode == "auto":
        modes_active = []
        if qpcr_summary is not None:
            modes_active.append("qpcr")
        if curve_result is not None:
            modes_active.append("curve")
        if gene_cols:
            modes_active.append("gene")
        detected_mode = "+".join(modes_active) if modes_active else "general"

    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.category, f.column))
    score, grade, crit, warn, info = compute_quality_score(
        findings,
        row_count=len(table.rows),
        col_count=len(table.headers),
    )

    clean_res: Optional[CleanResult] = None
    if clean_out is not None and table.headers:
        clean_res = clean_table(
            table=table,
            output_path=clean_out,
            unit_targets=unit_targets,
            gene_hits=gene_hits,
            neutralize_formulas=neutralize_formulas,
            input_path=input_path,
        )

    return AuditReport(
        tool_version=__version__,
        timestamp_iso=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        input_name=table.input_name,
        sha256=table.sha256,
        encoding=table.encoding,
        delimiter="\\t" if table.delimiter == "\t" else table.delimiter,
        detected_mode=detected_mode,
        row_count=len(table.rows),
        col_count=len(table.headers),
        score=score,
        grade=grade,
        critical_count=crit,
        warning_count=warn,
        info_count=info,
        headers=list(table.headers),
        findings=findings,
        columns=profiles,
        batch_effects=batch_effects,
        gene_date_hits=gene_hits,
        qpcr_summary=qpcr_summary,
        curve_result=curve_result,
        clean_result=clean_res,
    )


def audit_csv_text(
    text: str,
    input_name: str = "memory.csv",
    delimiter: Optional[str] = None,
    mode: str = "auto",
    id_col: Optional[str] = None,
    batch_col: Optional[str] = None,
    clean_out: Optional[Path] = None,
    neutralize_formulas: bool = False,
) -> AuditReport:
    """Audit raw CSV/TSV text in memory."""
    table = load_csv_bytes(text.encode("utf-8"), input_name=input_name, delimiter=delimiter)
    return audit_loaded_table(
        table,
        mode=mode,
        id_col=id_col,
        batch_col=batch_col,
        clean_out=clean_out,
        neutralize_formulas=neutralize_formulas,
    )


def audit_file(
    path: Path,
    delimiter: Optional[str] = None,
    mode: str = "auto",
    id_col: Optional[str] = None,
    batch_col: Optional[str] = None,
    clean_out: Optional[Path] = None,
    neutralize_formulas: bool = False,
) -> AuditReport:
    """Load and audit a CSV/TSV file on disk."""
    table = load_csv_file(path, delimiter=delimiter)
    return audit_loaded_table(
        table,
        mode=mode,
        id_col=id_col,
        batch_col=batch_col,
        clean_out=clean_out,
        neutralize_formulas=neutralize_formulas,
        input_path=path,
    )

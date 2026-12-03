"""Data structures for labqc audit findings, statistics, and clean outputs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Finding:
    """Single quality-control, statistical, biological, or security finding."""

    severity: str  # "CRITICAL" | "WARNING" | "INFO"
    category: str
    code: str
    column: str
    title: str
    detail: str
    remediation: str
    count: int = 1
    examples: List[str] = field(default_factory=list)
    rows: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize finding to plain dictionary."""
        return asdict(self)


@dataclass
class ColumnProfile:
    """Summary profile and statistical metrics for a single table column."""

    name: str
    inferred_type: str  # "numeric" | "categorical" | "gene_symbol" | "identifier" | "date" | "empty"
    total_rows: int
    missing_count: int
    missing_rate: float
    unique_count: int
    numeric_count: int = 0
    non_numeric_count: int = 0
    non_finite_count: int = 0
    mean: Optional[float] = None
    sd: Optional[float] = None
    median: Optional[float] = None
    q1: Optional[float] = None
    q3: Optional[float] = None
    iqr: Optional[float] = None
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    cv_pct: Optional[float] = None
    skewness: Optional[float] = None
    excess_kurtosis: Optional[float] = None
    jarque_bera_stat: Optional[float] = None
    jarque_bera_p: Optional[float] = None
    iqr_outlier_count: int = 0
    mad_outlier_count: int = 0
    mad_zero: bool = False
    iqr_lower_fence: Optional[float] = None
    iqr_upper_fence: Optional[float] = None
    values: List[float] = field(default_factory=list, repr=False)
    sample_values: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize column profile without bulky raw float arrays."""
        data = asdict(self)
        data.pop("values", None)
        return data


@dataclass
class BatchGroupStats:
    """Summary stats for one batch level on one numeric metric."""

    batch: str
    n: int
    missing_count: int
    mean: Optional[float]
    median: Optional[float]
    sd: Optional[float]


@dataclass
class BatchEffectResult:
    """Batch-effect comparison for one numeric column across a batch column."""

    batch_column: str
    metric_column: str
    num_batches: int
    anova_f: Optional[float]
    eta_squared: Optional[float]
    kruskal_h: Optional[float]
    kruskal_p: Optional[float]
    flagged: bool
    groups: List[BatchGroupStats] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize batch comparison result."""
        return {
            "batch_column": self.batch_column,
            "metric_column": self.metric_column,
            "num_batches": self.num_batches,
            "anova_f": self.anova_f,
            "eta_squared": self.eta_squared,
            "kruskal_h": self.kruskal_h,
            "kruskal_p": self.kruskal_p,
            "flagged": self.flagged,
            "groups": [asdict(g) for g in self.groups],
        }


@dataclass
class GeneDateHit:
    """Detected Excel-corrupted gene symbol or accession ID."""

    column: str
    row_number: int  # 1-based data row number (header = row 1, first data row = row 2)
    observed: str
    corruption_type: str
    suggested_symbols: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize gene-date hit."""
        return asdict(self)


@dataclass
class QpcrSummary:
    """MIQE-oriented summary metrics when qPCR Ct/Cq columns are present."""

    ct_column: str
    total_wells: int
    valid_ct_count: int
    undetermined_count: int
    invalid_ct_count: int
    replicate_groups_checked: int
    high_sd_groups: List[Dict[str, Any]] = field(default_factory=list)
    ntc_amplified_rows: List[Dict[str, Any]] = field(default_factory=list)
    ntc_well_count: int = 0
    ct_outlier_rows: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize qPCR summary."""
        return asdict(self)


@dataclass
class CurveResult:
    """Calibration / standard-curve OLS fit and range diagnostics."""

    conc_column: str
    signal_column: str
    standard_points: int
    slope: Optional[float]
    intercept: Optional[float]
    r_squared: Optional[float]
    monotonic: bool
    negative_signal_count: int
    unknown_count: int
    extrapolated_count: int
    std_points_xy: List[List[float]] = field(default_factory=list)
    unknown_points_xy: List[List[float]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize standard curve diagnostics."""
        return asdict(self)


@dataclass
class CleanResult:
    """Summary of non-destructive CSV cleaning transformations."""

    output_path: str
    rows_written: int
    cells_trimmed: int
    missing_normalized: int
    units_converted: int
    formulas_neutralized: int
    flagged_rows: int
    actions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize cleaning summary."""
        return asdict(self)


@dataclass
class AuditReport:
    """Complete dataset QC audit report."""

    tool_version: str
    timestamp_iso: str
    input_name: str
    sha256: str
    encoding: str
    delimiter: str
    detected_mode: str
    row_count: int
    col_count: int
    score: int
    grade: str
    critical_count: int
    warning_count: int
    info_count: int
    headers: List[str]
    findings: List[Finding] = field(default_factory=list)
    columns: List[ColumnProfile] = field(default_factory=list)
    batch_effects: List[BatchEffectResult] = field(default_factory=list)
    gene_date_hits: List[GeneDateHit] = field(default_factory=list)
    qpcr_summary: Optional[QpcrSummary] = None
    curve_result: Optional[CurveResult] = None
    clean_result: Optional[CleanResult] = None
    ruo_notice: str = (
        "Research Use Only (RUO): Not intended for clinical diagnosis, treatment decisions, "
        "or regulatory (FDA/IVD/GLP) submissions."
    )

    def to_dict(self) -> Dict[str, Any]:
        """Convert complete report into a JSON-serializable dictionary."""
        return {
            "tool_version": self.tool_version,
            "timestamp_iso": self.timestamp_iso,
            "input_name": self.input_name,
            "sha256": self.sha256,
            "encoding": self.encoding,
            "delimiter": self.delimiter,
            "detected_mode": self.detected_mode,
            "row_count": self.row_count,
            "col_count": self.col_count,
            "score": self.score,
            "grade": self.grade,
            "critical_count": self.critical_count,
            "warning_count": self.warning_count,
            "info_count": self.info_count,
            "headers": self.headers,
            "findings": [f.to_dict() for f in self.findings],
            "columns": [c.to_dict() for c in self.columns],
            "batch_effects": [b.to_dict() for b in self.batch_effects],
            "gene_date_hits": [g.to_dict() for g in self.gene_date_hits],
            "qpcr_summary": self.qpcr_summary.to_dict() if self.qpcr_summary else None,
            "curve_result": self.curve_result.to_dict() if self.curve_result else None,
            "clean_result": self.clean_result.to_dict() if self.clean_result else None,
            "ruo_notice": self.ruo_notice,
        }

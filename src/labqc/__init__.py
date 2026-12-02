"""labqc-cli: Zero-dependency offline QC auditor for wet-lab CSV/TSV datasets."""

from __future__ import annotations

__version__ = "0.1.0"

from .auditor import audit_csv_text, audit_file
from .cleaner import clean_table
from .models import AuditReport, CleanResult, Finding

__all__ = [
    "__version__",
    "AuditReport",
    "CleanResult",
    "Finding",
    "audit_csv_text",
    "audit_file",
    "clean_table",
]

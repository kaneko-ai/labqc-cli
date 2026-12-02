"""Multi-encoding CSV/TSV loader with delimiter detection and structural checks."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import Finding

# Encodings ordered from strictest UTF-8 BOM/plain to Japanese Excel CP932 and Latin-1 fallback.
ENCODING_CANDIDATES: Tuple[str, ...] = ("utf-8-sig", "utf-8", "cp932", "latin-1")

# Cap single CSV field size at 10 MiB to guard against malformed quote-swallowing payloads.
MAX_FIELD_BYTES = 10 * 1024 * 1024


@dataclass
class LoadedTable:
    """Normalized parsed CSV/TSV table along with structural load findings."""

    input_name: str
    sha256: str
    encoding: str
    delimiter: str
    raw_headers: List[str]
    headers: List[str]
    rows: List[List[str]]
    findings: List[Finding] = field(default_factory=list)


def decode_bytes(raw: bytes) -> Tuple[str, str, bool]:
    """Decode raw bytes using common wet-lab CSV encodings.

    Returns `(text, encoding_name, replacement_used)`.
    """
    if not raw:
        return "", "utf-8", False

    # Reject UTF-16/UTF-32 BOMs? Better: decode UTF-16 directly if BOM is present!
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = raw.decode("utf-16")
            return text, "utf-16", False
        except UnicodeDecodeError:
            pass

    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            text = raw.decode("utf-8-sig")
            return text, "utf-8-sig", False
        except UnicodeDecodeError:
            pass

    if b"\x00" in raw:
        # Strip embedded NUL bytes only after UTF-16 BOM check above
        raw = raw.replace(b"\x00", b"")

    for enc in ("utf-8", "cp932", "latin-1"):
        try:
            text = raw.decode(enc)
            if enc == "cp932":
                # Latin-1 micro sign (µ = 0xB5) is valid half-width katakana 'ｵ' in CP932.
                # If text has half-width katakana adjacent to unit/latin letters and zero real JP CJK/kana,
                # prefer Latin-1 so '12.5 µg/mL' is not misread as '12.5 ｵg/mL'.
                has_fullwidth_jp = any(
                    ("\u3040" <= ch <= "\u30ff") or ("\u4e00" <= ch <= "\u9fff")
                    for ch in text
                )
                has_halfwidth_kana = any("\uff61" <= ch <= "\uff9f" for ch in text)
                if has_halfwidth_kana and not has_fullwidth_jp:
                    continue
            if enc == "latin-1":
                return text, enc, False
            return text, enc, False
        except UnicodeDecodeError:
            continue

    return raw.decode("utf-8", errors="replace"), "utf-8-replace", True


def detect_delimiter(sample_text: str, filename: str = "") -> str:
    """Detect column delimiter (comma, tab, or semicolon) deterministically."""
    lines = [ln for ln in sample_text.splitlines()[:20] if ln.strip()]
    if not lines:
        return "\t" if filename.lower().endswith(".tsv") else ","

    candidates = [",", "\t", ";"]
    if filename.lower().endswith(".tsv"):
        candidates = ["\t", ",", ";"]

    best_delim = candidates[0]
    best_score = -1.0

    for delim in candidates:
        counts: List[int] = []
        for ln in lines:
            try:
                parsed = next(csv.reader([ln], delimiter=delim))
                counts.append(len(parsed))
            except csv.Error:
                counts.append(1)
        if not counts or max(counts) <= 1:
            continue
        first = counts[0]
        consistency = sum(1 for c in counts if c == first) / len(counts)
        score = consistency * 100.0 + min(first, 50) * 0.5
        if score > best_score:
            best_score = score
            best_delim = delim

    return best_delim


def _disambiguate_headers(raw_headers: List[str]) -> Tuple[List[str], Dict[str, List[int]]]:
    """Ensure unique internal column names while tracking duplicate header occurrences."""
    seen: Dict[str, int] = {}
    dup_positions: Dict[str, List[int]] = {}
    cleaned: List[str] = []

    for idx, h in enumerate(raw_headers):
        base = h.strip() or f"column_{idx + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        if count == 1:
            cleaned.append(base)
        else:
            dup_positions.setdefault(base, [raw_headers.index(base) + 1]).append(idx + 1)
            cleaned.append(f"{base}__dup{count}")

    return cleaned, dup_positions


def load_csv_bytes(
    raw: bytes,
    input_name: str = "input.csv",
    delimiter: Optional[str] = None,
) -> LoadedTable:
    """Parse raw bytes into a LoadedTable with structural diagnostics."""
    sha256 = hashlib.sha256(raw).hexdigest()
    findings: List[Finding] = []

    if raw.startswith(b"PK\x03\x04") or raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="BINARY_WORKBOOK_NOT_CSV",
                column="__table__",
                title="Binary Excel workbook (.xlsx/.xls) passed instead of plain-text CSV/TSV",
                detail=f"'{input_name}' begins with a binary ZIP/OLE2 signature rather than text.",
                remediation="Export the worksheet as UTF-8 CSV or TSV from Excel before auditing.",
            )
        )
        return LoadedTable(
            input_name=input_name,
            sha256=sha256,
            encoding="binary",
            delimiter=delimiter or ",",
            raw_headers=[],
            headers=[],
            rows=[],
            findings=findings,
        )

    has_nul = b"\x00" in raw and not raw.startswith((b"\xff\xfe", b"\xfe\xff"))
    text, encoding, replacement_used = decode_bytes(raw)
    if has_nul:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="security",
                code="NUL_BYTES_DETECTED",
                column="__table__",
                title="Embedded NUL (0x00) bytes detected in input",
                detail="Binary NUL bytes were stripped prior to CSV parsing to prevent parser truncation.",
                remediation="Verify the file is a plain-text CSV/TSV export rather than a binary .xlsx/.xls file.",
            )
        )
    if replacement_used or "\ufffd" in text:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="encoding",
                code="ENCODING_MOJIBAKE",
                column="__table__",
                title="Corrupted characters / replacement glyphs detected",
                detail=(
                    f"Input '{input_name}' contained byte sequences that could not be cleanly decoded "
                    f"(decoded with {encoding})."
                ),
                remediation="Re-export the file as UTF-8 CSV from Excel/R/Python before downstream analysis.",
            )
        )
    elif encoding == "cp932":
        findings.append(
            Finding(
                severity="INFO",
                category="encoding",
                code="ENCODING_CP932",
                column="__table__",
                title="Shift_JIS / CP932 encoding detected",
                detail="File was decoded as Japanese Excel CP932 rather than UTF-8.",
                remediation="Use the cleaned UTF-8 CSV output for cross-platform R/Python portability.",
            )
        )
    elif encoding == "latin-1":
        high_bytes = sum(1 for ch in text if ord(ch) > 127)
        if high_bytes > 0:
            findings.append(
                Finding(
                    severity="WARNING",
                    category="encoding",
                    code="ENCODING_LATIN1",
                    column="__table__",
                    title="Non-UTF-8 Latin-1 encoding fallback used",
                    detail=(
                        f"Input contained {high_bytes} non-ASCII byte(s) incompatible with UTF-8/CP932; "
                        "decoded as Latin-1."
                    ),
                    remediation="Verify special symbols (e.g., µg/mL, °C) and save as UTF-8.",
                )
            )

    if not text.strip():
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="EMPTY_FILE",
                column="__table__",
                title="Input file is empty",
                detail="No header row or data rows were found in the input file.",
                remediation="Verify that the export completed and points to the intended dataset.",
            )
        )
        return LoadedTable(
            input_name=input_name,
            sha256=sha256,
            encoding=encoding,
            delimiter=delimiter or ",",
            raw_headers=[],
            headers=[],
            rows=[],
            findings=findings,
        )

    chosen_delim = delimiter if delimiter is not None else detect_delimiter(text, input_name)
    if chosen_delim == "\\t":
        chosen_delim = "\t"

    prev_limit = csv.field_size_limit()
    try:
        csv.field_size_limit(max(prev_limit, MAX_FIELD_BYTES))
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=chosen_delim)
        all_rows = list(reader)
    except csv.Error as exc:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="CSV_PARSE_ERROR",
                column="__table__",
                title="Malformed CSV quoting or delimiter structure",
                detail=f"CSV parser reported: {exc}",
                remediation="Check for unclosed double quotes or stray newline breaks inside text cells.",
            )
        )
        return LoadedTable(
            input_name=input_name,
            sha256=sha256,
            encoding=encoding,
            delimiter=chosen_delim,
            raw_headers=[],
            headers=[],
            rows=[],
            findings=findings,
        )
    finally:
        csv.field_size_limit(prev_limit)

    # Filter completely empty trailing blank lines
    while all_rows and all(cell == "" for cell in all_rows[-1]):
        all_rows.pop()

    if not all_rows:
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="EMPTY_FILE",
                column="__table__",
                title="Input file has no rows",
                detail="No header or data rows remain after stripping blank lines.",
                remediation="Provide a table with at least a header row and one data row.",
            )
        )
        return LoadedTable(
            input_name=input_name,
            sha256=sha256,
            encoding=encoding,
            delimiter=chosen_delim,
            raw_headers=[],
            headers=[],
            rows=[],
            findings=findings,
        )

    raw_headers = all_rows[0]
    headers, dup_positions = _disambiguate_headers(raw_headers)
    expected_cols = len(headers)

    if dup_positions:
        dup_desc = ", ".join(f"'{k}' (cols {v})" for k, v in dup_positions.items())
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="DUPLICATE_HEADERS",
                column="__table__",
                title="Duplicate column headers detected",
                detail=f"Repeated header names make downstream indexing ambiguous: {dup_desc}.",
                remediation="Rename duplicate columns uniquely before merging or plotting.",
                count=len(dup_positions),
                examples=list(dup_positions.keys())[:5],
            )
        )

    blank_headers = [idx + 1 for idx, h in enumerate(raw_headers) if not h.strip()]
    if blank_headers:
        findings.append(
            Finding(
                severity="WARNING",
                category="structure",
                code="BLANK_HEADERS",
                column="__table__",
                title="Unnamed / blank column header(s)",
                detail=f"Column position(s) {blank_headers} had empty headers and were labeled column_N.",
                remediation="Assign explicit variable names to all exported columns.",
                count=len(blank_headers),
            )
        )

    data_rows: List[List[str]] = []
    short_rows: List[int] = []
    wide_rows: List[int] = []

    for row_idx, row in enumerate(all_rows[1:], start=2):
        if len(row) == 0 or all(cell == "" for cell in row):
            continue
        if len(row) < expected_cols:
            short_rows.append(row_idx)
            padded = row + [""] * (expected_cols - len(row))
            data_rows.append(padded)
        elif len(row) > expected_cols:
            wide_rows.append(row_idx)
            # Keep first expected_cols cells aligned, preserve overflow summary separately
            data_rows.append(row[:expected_cols])
        else:
            data_rows.append(row)

    if short_rows or wide_rows:
        affected = sorted(short_rows + wide_rows)
        findings.append(
            Finding(
                severity="CRITICAL",
                category="structure",
                code="JAGGED_ROWS",
                column="__table__",
                title="Inconsistent column counts across rows (jagged table)",
                detail=(
                    f"Expected {expected_cols} columns, but {len(short_rows)} row(s) had fewer cells "
                    f"and {len(wide_rows)} row(s) had extra cells (possible unquoted commas)."
                ),
                remediation="Inspect rows around the listed line numbers for unquoted delimiters or shifted exports.",
                count=len(affected),
                rows=affected[:20],
            )
        )

    if not data_rows:
        findings.append(
            Finding(
                severity="WARNING",
                category="structure",
                code="HEADER_ONLY",
                column="__table__",
                title="Header-only file (0 data rows)",
                detail="Column headers were parsed, but no non-empty data rows exist.",
                remediation="Confirm data export filters were not overly restrictive.",
            )
        )

    return LoadedTable(
        input_name=input_name,
        sha256=sha256,
        encoding=encoding,
        delimiter=chosen_delim,
        raw_headers=raw_headers,
        headers=headers,
        rows=data_rows,
        findings=findings,
    )


def load_csv_file(path: Path, delimiter: Optional[str] = None) -> LoadedTable:
    """Load a CSV/TSV file from disk."""
    raw = path.read_bytes()
    return load_csv_bytes(raw, input_name=path.name, delimiter=delimiter)

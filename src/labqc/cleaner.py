"""Non-destructive CSV cleaner producing UTF-8 normalized tables with explicit audit flags."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .bio_checks import UNIT_CELL_RE, UNIT_SPECS
from .io_loader import LoadedTable
from .models import CleanResult, GeneDateHit
from .stats_checks import is_missing_token, parse_finite_float


def clean_table(
    table: LoadedTable,
    output_path: Path,
    unit_targets: Dict[str, Tuple[str, str]],
    gene_hits: Sequence[GeneDateHit],
    neutralize_formulas: bool = False,
    input_path: Optional[Path] = None,
) -> CleanResult:
    """Write a safely cleaned UTF-8 CSV without silently mutating ambiguous gene-date values."""
    if input_path is not None and input_path.resolve() == output_path.resolve():
        raise ValueError("Refusing to overwrite input file in place; provide a distinct --clean-out path.")

    # Map 1-based data row number -> set of flags for the appended labqc_flags column
    row_flags: Dict[int, List[str]] = defaultdict(list)
    for hit in gene_hits:
        sug = f" ({'/'.join(hit.suggested_symbols)})" if hit.suggested_symbols else ""
        row_flags[hit.row_number].append(f"gene_date:{hit.column}={hit.observed}{sug}")

    cells_trimmed = 0
    missing_normalized = 0
    units_converted = 0
    formulas_neutralized = 0

    cleaned_headers = [h.strip() for h in table.headers] + ["labqc_flags"]
    cleaned_rows: List[List[str]] = []

    for row_num, raw_row in enumerate(table.rows, start=2):
        out_row: List[str] = []
        for col_idx, col_name in enumerate(table.headers):
            raw_cell = raw_row[col_idx] if col_idx < len(raw_row) else ""
            trimmed = raw_cell.strip()
            if trimmed != raw_cell:
                cells_trimmed += 1

            # 1. Missing token normalization (preserve exact numeric values)
            if trimmed != "" and is_missing_token(trimmed):
                out_row.append("")
                missing_normalized += 1
                row_flags[row_num].append(f"missing_norm:{col_name}={trimmed}")
                continue

            # 2. Unambiguous mixed-unit normalization within a single unit family
            if col_name in unit_targets:
                fam_target, unit_target = unit_targets[col_name]
                u_match = UNIT_CELL_RE.match(trimmed)
                if u_match:
                    val_str = u_match.group(1).replace(",", "")
                    raw_unit = u_match.group(2).lower()
                    src_spec = UNIT_SPECS.get(raw_unit)
                    dst_spec = UNIT_SPECS.get(unit_target.lower())
                    if src_spec and dst_spec and src_spec[0] == fam_target:
                        num, overflow = parse_finite_float(val_str)
                        if num is not None and not overflow:
                            converted = num * (src_spec[2] / dst_spec[2])
                            formatted = f"{converted:.10g}"
                            out_row.append(f"{formatted} {unit_target}")
                            if src_spec[1] != dst_spec[1]:
                                units_converted += 1
                                row_flags[row_num].append(
                                    f"unit_conv:{col_name}:{src_spec[1]}->{unit_target}"
                                )
                            continue

            # 3. Optional spreadsheet formula-injection neutralization
            if neutralize_formulas and trimmed:
                lead = trimmed.lstrip("\t\r ")
                if lead and lead[0] in ("=", "+", "-", "@"):
                    num, _ = parse_finite_float(trimmed)
                    if num is None and trimmed not in ("-", "--"):
                        trimmed = "'" + trimmed
                        formulas_neutralized += 1
                        row_flags[row_num].append(f"formula_neutralized:{col_name}")

            out_row.append(trimmed)

        flags_str = "; ".join(row_flags.get(row_num, []))
        out_row.append(flags_str)
        cleaned_rows.append(out_row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(cleaned_headers)
    writer.writerows(cleaned_rows)
    output_path.write_text(buf.getvalue(), encoding="utf-8")

    actions: List[str] = [f"Normalized output encoding to UTF-8 ({len(cleaned_rows)} rows)."]
    if cells_trimmed:
        actions.append(f"Trimmed leading/trailing whitespace in {cells_trimmed} cell(s).")
    if missing_normalized:
        actions.append(f"Normalized {missing_normalized} missing placeholder token(s) to empty string.")
    if units_converted:
        actions.append(f"Converted {units_converted} mixed-unit cell(s) to column majority units.")
    if formulas_neutralized:
        actions.append(f"Neutralized {formulas_neutralized} potential CSV formula-injection cell(s).")
    if gene_hits:
        actions.append(
            f"Preserved {len(gene_hits)} suspected Excel-corrupted gene symbol(s) untouched and marked them in 'labqc_flags'."
        )

    return CleanResult(
        output_path=str(output_path),
        rows_written=len(cleaned_rows),
        cells_trimmed=cells_trimmed,
        missing_normalized=missing_normalized,
        units_converted=units_converted,
        formulas_neutralized=formulas_neutralized,
        flagged_rows=sum(1 for r in cleaned_rows if r[-1]),
        actions=actions,
    )

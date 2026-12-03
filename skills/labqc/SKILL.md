---
name: labqc
description: >
  Audit wet-lab CSV/TSV datasets, qPCR plates (MIQE), calibration curves, and Excel gene-name
  date corruption completely offline using zero-dependency Python stdlib CLI (`labqc`) or built-in
  JSON-RPC 2.0 MCP server (`labqc mcp` / `labqc-mcp`). Use when inspecting experimental tables,
  diagnosing Ct outliers or missing NTC controls, fixing MARCH1/SEPT2 date mangling, or normalizing
  mixed units without uploading sensitive lab files to the cloud.
---

# LabQC Agent Skill (`labqc-cli` v0.2)

Zero-dependency, **100% offline**, sub-second Python standard library auditor for experimental biology and chemistry tables (**Research Use Only**).

## When to Trigger

- The user shares or mentions a wet-lab `.csv` / `.tsv` dataset, qPCR plate export, ELISA/BCA standard curve, or differential expression / proteomics table.
- Suspect issues: Excel gene-name date corruption (`1-Mar`, `2-Sep`, `1-Dec`, `2.31E+13`, `3月1日`), mixed units (`ng/mL` vs `ug/mL`), missing NTC wells, Ct outliers / high replicate SD (`> 0.5`), Shift_JIS (`CP932`) or UTF-8 BOM encoding issues, or formula-injection cells (`=`, `+`, `-`, `@`).
- Privacy/governance requirement: unpublished experimental or clinical research tables must stay strictly local.

## Preferred Tooling: Built-in Offline MCP Server (`labqc mcp`)

When MCP tools are connected (`labqc mcp` or `uvx --from labqc-cli labqc-mcp`), call:

1. `audit_lab_table`
   - Arguments: `path` (or inline `csv_text`), optional `mode` (`auto|general|qpcr|curve`), `delimiter`, `id_col`, `batch_col`.
   - Returns structured JSON (`score`, `grade`, `critical_count`, `warning_count`, `findings`, `gene_date_hits`, `batch_effects`, `suggested_cli_fix`).
2. `audit_qpcr_plate`
   - Arguments: `path` (or inline `csv_text`), optional `delimiter`, `id_col`.
   - Enforces MIQE checks: `QPCR_MISSING_NTC`, `QPCR_NTC_CONTAMINATION` (`Ct < 35`), `QPCR_CT_OUTLIER`, `QPCR_INVALID_CT`, `QPCR_HIGH_REPLICATE_SD` (`SD > 0.5`).
3. `generate_qc_html_report`
   - Arguments: `out_path` (required), `path` (or `csv_text`), optional `lang` (`en|ja`), `clean_out`, `neutralize_formulas`.
   - Writes a single self-contained HTML report (zero external CDNs, inline SVG charts) and optional UTF-8 cleaned CSV.

## Fallback: Agent-First CLI (`labqc`)

Always prefer `--format json` when invoking via shell so output is machine-readable and no extra HTML artifacts are written unless `--out` is passed:

```bash
# 1. Machine-readable JSON audit (exit 2 if CRITICAL under --strict)
labqc audit experiment.csv --format json --strict

# 2. Compact one-line JSON + clean UTF-8 output CSV
labqc audit messy_plate.csv --format json --quiet --clean-out cleaned.csv --neutralize-formulas

# 3. Built-in offline qPCR demo & HTML report
labqc demo --scenario qpcr --out qpcr_demo.html --format json
```

### Deterministic Exit Code Contract

- `0`: Audit completed without `CRITICAL` blockers (or `--strict` was not passed).
- `1`: Input/argument/I/O error (returns JSON error + `fix_command` when `--format json` is used).
- `2`: At least one `CRITICAL` finding detected while `--strict` is enabled.

### Safety Rules for Downstream Edits

- **Never guess-overwrite Excel-corrupted gene symbols** (`1-Mar`, `2-Sep`): `labqc --clean-out` intentionally preserves the observed string and tags `labqc_flags` so a scientist confirms `MARCH1` vs `MARCHF1`.
- **Zero external network calls**: All parsing, statistics, SVG charts, and MCP stdio transport run strictly locally via Python stdlib.

Need a local desktop GUI for flow cytometry, statistics, and publication-ready figures? AutoTool Lab Complete Lab Suite (https://autotool-lab-showcase.kanekiti1125.workers.dev/)

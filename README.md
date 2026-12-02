# labqc-cli

[日本語版 README はこちら (README_JA.md)](README_JA.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-0F2942.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-1D4E89.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/Runtime%20Dependencies-Zero%20(stdlib%20only)-15803D.svg)](pyproject.toml)
[![Offline First](https://img.shields.io/badge/Network-100%25%20Offline-334155.svg)](#why-labqc-cli)

**Zero-dependency, offline-first CLI auditor for wet-lab CSV/TSV datasets, qPCR plates, calibration curves, and Excel gene-name date corruption.**

`labqc` inspects experimental tables locally in milliseconds—using **Python standard library only**—and generates a self-contained, Swiss/Nature-styled single-file HTML report (with inline SVG charts and zero external CDNs), a JSON summary, and an optional safely cleaned UTF-8 CSV.

![labqc-cli preview](assets/labqc-preview.svg)

---

## Why `labqc-cli`?

Every wet-lab spreadsheet fails in predictable ways right before manuscript submission or pipeline handoff:

- **Excel gene-name date corruption:** `MARCH1` silently becomes `1-Mar`, `SEPT2` becomes `2-Sep`, `DEC1` becomes `1-Dec`, and `2310009E13` becomes `2.31E+13`.
- **Mixed measurement units:** Someone records `0.025 ug/mL` in a `ng/mL` column, or enters a `1,000x` prefix slip.
- **Hidden qPCR & calibration issues:** No-template control (NTC) amplification (`Ct < 35`), technical replicate `SD > 0.5` (MIQE threshold), non-monotonic standard curves, or extrapolated unknowns.
- **Silent encoding & delimiter traps:** Japanese Excel `Shift_JIS / CP932` files, UTF-8 BOMs, jagged unquoted commas, or duplicate `Sample_ID` rows.
- **Data governance blocks:** You cannot upload unpublished experimental or clinical cohorts to cloud SaaS validators.

`labqc` runs **100% offline** with **zero third-party `pip` dependencies** and catches all of these in one command.

---

## Quick Start (1-Line Install & Instant Demo)

```bash
pip install labqc-cli
```

Or run directly with [`uv`](https://docs.astral.sh/uv/):

```bash
uvx --from labqc-cli labqc demo --out demo_report.html --clean-out demo_cleaned.csv
```

Try the built-in synthetic wet-lab demo without preparing any files:

```bash
labqc demo --out demo_report.html --clean-out demo_cleaned.csv
```

Audit your own experimental file:

```bash
labqc audit experiment_results.csv --out qc_report.html --clean-out experiment_clean.csv
```

---

## Before & After: What `labqc` Catches Automatically

| Raw Spreadsheet Trap | What `labqc` Detects & Reports | Action Taken in `--clean-out` CSV |
|---|---|---|
| `1-Mar`, `2-Sep`, `1-Dec`, `4-Oct`, `2.31E+13` in `gene_symbol` | **CRITICAL** `EXCEL_GENE_DATE_CORRUPTION` with suggested symbols (`MARCH1/MARCHF1`, `SEPT2/SEPTIN2`, `DEC1`, `OCT4`) | **Never silently guessed/overwritten** — preserved intact and tagged in `labqc_flags` for scientist review |
| `12.5 ng/mL` mixed with `0.025 ug/mL` | **CRITICAL** `MIXED_UNITS` across concentration / molarity / mass / volume / time | Safely converts `0.025 ug/mL` -> `25 ng/mL` and logs conversion |
| `#DIV/0!`, `NA`, `nd`, `Undetermined`, `Inf`, `NaN` | Flags non-finite values (`NON_FINITE_VALUES`) & Excel errors (`EXCEL_ERROR_TOKENS`) | Normalizes missing placeholders to empty cells (`""`) cleanly |
| `Plate_1` vs `Plate_2` shift | **WARNING** `BATCH_SHIFT_DETECTED` (one-way ANOVA $F$, $\eta^2$, Kruskal–Wallis $H$) | Flags batch shift in terminal, JSON, and SVG batch comparison chart |
| Technical replicate `SD > 0.5` or `NTC Ct = 31.4` | **CRITICAL / WARNING** MIQE qPCR alerts (`QPCR_NTC_CONTAMINATION`, `QPCR_HIGH_REPLICATE_SD`) | Highlighted in dedicated qPCR panel in HTML report |
| `=cmd\|'/C calc'!A0` formula strings | **WARNING** `CSV_FORMULA_INJECTION` | Neutralized with leading `'` when `--neutralize-formulas` is enabled |
| Japanese Excel `CP932` / UTF-8 BOM | Auto-detected encoding (`cp932`, `utf-8-sig`, `utf-8`, `latin-1`) | Re-encoded safely to portable UTF-8 CSV |

---

## CLI Usage & Options

```text
labqc audit INPUT [--out REPORT.html] [--clean-out CLEAN.csv] [--json-out AUDIT.json]
                  [--mode auto|general|qpcr|curve] [--id-col COL] [--batch-col COL]
                  [--delimiter DELIM] [--lang en|ja] [--neutralize-formulas] [--strict]

labqc demo  [--scenario all|qpcr|curve] [--out demo_report.html]
            [--clean-out CLEAN.csv] [--json-out AUDIT.json] [--lang en|ja] [--strict]
```

### Use `--strict` in GitHub Actions / Lab Pipelines

Return exit code `2` whenever any `CRITICAL` finding is detected:

```bash
labqc audit data/assay_plate.tsv --out artifacts/qc.html --strict
```

### Python API

```python
from pathlib import Path
from labqc import audit_file

report = audit_file(Path("experiment_results.csv"))
print(report.score, report.grade, report.critical_count)
```

---

## Features Inside Every Single-File HTML Report

- **Quality Scorecard (0–100, Grade A–F):** Transparent deduction across structural, statistical, and biological checks.
- **Prioritized Action Checklist:** Sorted `CRITICAL` -> `WARNING` -> `INFO` with row numbers, examples, and exact remediation guidance.
- **Pure Inline SVG Visualizations:** Missingness bar chart, per-column numeric histograms (with median & 1.5x IQR outlier fences), batch median comparison SVG, and calibration curve scatter + OLS fit SVG.
- **Statistical Column Summary:** Mean, SD, median, IQR, skewness, Jarque–Bera normality p-value, and dual outlier counts (Tukey IQR + Modified Z-score via MAD).
- **Zero External Requests:** Zero JavaScript frameworks, zero Google Fonts, zero external CDNs. Opens cleanly in air-gapped labs and prints cleanly to PDF.
- **Bilingual UI:** Supports `--lang en` (default) and `--lang ja`.

---

## Development & Running Tests

```bash
git clone https://github.com/autotool-lab/labqc-cli.git
cd labqc-cli
python -m pytest -v
```

With `uv`:

```bash
uv run --with pytest pytest -v
```

---

## Research Use Only (RUO) & License

- **License:** [MIT License](LICENSE)
- **Research Use Only (RUO):** `labqc-cli` is provided strictly for research data quality auditing and statistical education. It is **not** intended for clinical diagnosis, treatment decisions, patient management, or regulatory (FDA / IVD / GLP / 21 CFR Part 11) validation.

Need a local desktop GUI for flow cytometry, statistics, and publication-ready figures? AutoTool Lab (https://autotool-lab-showcase.kanekiti1125.workers.dev/)

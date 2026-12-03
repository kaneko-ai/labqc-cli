# Changelog

All notable changes to `labqc-cli` will be documented in this file.

## [0.2.1] - 2026-12-03

### Added
- **MCP Registry manifest (`server.json`):** Bundled `server.json` conforming to `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json` in the repository root and sdist package for `io.github.kaneko-ai/labqc-mcp`.

### Fixed
- **Repository & Documentation URLs:** Updated `Homepage`, `Repository`, `Issues`, and clone instructions across `pyproject.toml`, `README.md`, and `CONTRIBUTING.md` to point to the live GitHub repository (`https://github.com/kaneko-ai/labqc-cli`), removing broken 404 placeholder URLs.
- **Version Parity:** Synchronized package, CLI schema summary, MCP server metadata, and `server.json` to `0.2.1`.

## [0.2.0] - 2026-12-03

### Added
- **Agent-First CLI (`--format json`, `--quiet`, deterministic exit codes `0/1/2`):**
  - Copy-paste examples (`3` per command) and JSON output schema summaries in `--help` for top-level and all subcommands (`audit`, `demo`, `mcp`, `version`).
  - Actionable errors explaining what failed plus exact copy-paste `Fix command` recovery instructions (structured JSON error output under `--format json`).
  - Clean JSON-only mode (`--format json`) skips creating unsolicited HTML files unless `--out` is explicitly specified.
- **Built-in Offline MCP Server (`labqc mcp` / `labqc-mcp`):**
  - Zero-dependency JSON-RPC 2.0 over stdio supporting both newline-delimited JSON and `Content-Length` framing.
  - Exposes `audit_lab_table`, `audit_qpcr_plate`, and `generate_qc_html_report` with zero external network calls.
- **Enhanced wet-lab checks:** Missing NTC detection (`QPCR_MISSING_NTC`), Ct outlier detection (`QPCR_CT_OUTLIER`), and extended full-month / Japanese Excel gene-date variants (`March-1`, `Sept-2`, `3月1日`).
- **Agent Skill distribution package:** Added `skills/labqc/SKILL.md` and copy-paste Claude Desktop / Cursor MCP configs in `README.md` and `README_JA.md`.

### Changed
- Deduplicated empty-table construction (`io_loader.py`), formula-injection detection (`bio_checks.py`/`cleaner.py`), numeric comma parsing (`stats_checks.py`), and shared CLI output handling (`cli.py`).

## [0.1.0] - 2026-12-02

### Added
- Zero-dependency Python 3.9+ standard-library CLI (`labqc audit`, `labqc demo`, `labqc version`).
- Multi-encoding CSV/TSV loader supporting `utf-8-sig`, `utf-8`, `cp932` (Shift_JIS), `utf-16`, and `latin-1`, plus jagged-row and duplicate-header detection.
- Excel gene-name date-corruption detector (`1-Mar`, `2-Sep`, `1-Dec`, `4-Oct`, ISO/slash dates, Excel serials, scientific-notation IDs) with HGNC/MGI symbol suggestions and false-positive guards for legitimate date columns.
- Numeric contamination checks (`#DIV/0!`, `#N/A`, `NaN`/`Inf`/`>1e150`), mixed-unit normalization across concentration/molarity/mass/volume/time families, and 1,000x scale-jump heuristics.
- Statistical screening: missingness profiles, exact/fuzzy duplicate IDs, Tukey IQR + MAD Modified Z-score outliers, skewness/kurtosis/Jarque–Bera normality, and one-way ANOVA $\eta^2$ + Kruskal–Wallis $H$ batch shift detection.
- Domain modes for qPCR MIQE checks (Ct range, replicate `SD > 0.5`, NTC amplification) and calibration standard curves (OLS $R^2$, monotonicity, negative signals, unknown extrapolation).
- Non-destructive `--clean-out` CSV writer preserving ambiguous gene-date values alongside an explicit `labqc_flags` column and optional `--neutralize-formulas`.
- Self-contained Swiss/Nature-styled single-file HTML report with pure inline SVG charts, zero external CDNs, strict XSS escaping, and EN/JA localization (`--lang en|ja`).

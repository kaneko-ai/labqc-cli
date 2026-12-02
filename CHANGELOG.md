# Changelog

All notable changes to `labqc-cli` will be documented in this file.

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

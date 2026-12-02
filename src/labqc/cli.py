"""Command-line interface for labqc-cli."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .auditor import audit_csv_text, audit_file
from .demo_data import DEMO_SCENARIOS
from .models import AuditReport
from .report_html import render_html_report


def _print_terminal_summary(report: AuditReport, html_out: Path, json_out: Optional[Path]) -> None:
    """Print a concise, human-friendly QC summary to stdout."""
    print(f"labqc v{report.tool_version} | {report.input_name}")
    print(
        f"Score: {report.score}/100 (Grade {report.grade}) | "
        f"Rows: {report.row_count} | Cols: {report.col_count} | "
        f"Encoding: {report.encoding} | Mode: {report.detected_mode}"
    )
    print(
        f"Findings: CRITICAL={report.critical_count}, "
        f"WARNING={report.warning_count}, INFO={report.info_count}"
    )
    for f in report.findings[:8]:
        print(f"  [{f.severity}] ({f.column}) {f.title}")
    if len(report.findings) > 8:
        print(f"  ... and {len(report.findings) - 8} more finding(s) in report.")
    print(f"HTML Report: {html_out}")
    if report.clean_result is not None:
        print(f"Cleaned CSV: {report.clean_result.output_path}")
    if json_out is not None:
        print(f"JSON Report: {json_out}")
    print("Note: Research Use Only (RUO).")


def _write_outputs(
    report: AuditReport,
    out_html: Path,
    json_out: Optional[Path],
    lang: str,
) -> None:
    """Write HTML report and optional JSON summary safely."""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(render_html_report(report, lang=lang), encoding="utf-8")
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    """Construct top-level CLI parser."""
    parser = argparse.ArgumentParser(
        prog="labqc",
        description=(
            "Offline zero-dependency QC auditor for wet-lab CSV/TSV, qPCR, calibration curves, "
            "and Excel gene-name date corruption (Research Use Only)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"labqc-cli {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # `labqc audit`
    p_audit = sub.add_parser("audit", help="Audit a CSV or TSV dataset and generate an HTML QC report.")
    p_audit.add_argument("input", type=Path, help="Path to input CSV/TSV file.")
    p_audit.add_argument("--out", "-o", type=Path, default=Path("labqc_report.html"), help="Output HTML report path.")
    p_audit.add_argument("--clean-out", type=Path, default=None, help="Optional output path for safely cleaned UTF-8 CSV.")
    p_audit.add_argument("--json-out", type=Path, default=None, help="Optional output path for JSON audit report.")
    p_audit.add_argument("--mode", choices=("auto", "general", "qpcr", "curve"), default="auto", help="Audit mode (default: auto).")
    p_audit.add_argument("--delimiter", default=None, help="Explicit delimiter (e.g., ',' or '\\t').")
    p_audit.add_argument("--id-col", default=None, help="Explicit sample/record ID column name.")
    p_audit.add_argument("--batch-col", default=None, help="Explicit batch/plate/run column name.")
    p_audit.add_argument("--lang", choices=("en", "ja"), default="en", help="Report UI language (default: en).")
    p_audit.add_argument(
        "--neutralize-formulas",
        action="store_true",
        help="Prefix suspicious spreadsheet formula cells (=,+,-,@) with an apostrophe in --clean-out.",
    )
    p_audit.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 2 if any CRITICAL finding is detected (for CI pipelines).",
    )

    # `labqc demo`
    p_demo = sub.add_parser("demo", help="Run an instant offline demo using synthetic wet-lab data.")
    p_demo.add_argument(
        "--scenario",
        choices=("all", "qpcr", "curve"),
        default="all",
        help="Built-in synthetic demo scenario (default: all).",
    )
    p_demo.add_argument("--out", "-o", type=Path, default=Path("demo_report.html"), help="Output HTML report path.")
    p_demo.add_argument("--clean-out", type=Path, default=None, help="Optional output path for cleaned demo CSV.")
    p_demo.add_argument("--json-out", type=Path, default=None, help="Optional output path for JSON demo report.")
    p_demo.add_argument("--lang", choices=("en", "ja"), default="en", help="Report UI language (default: en).")
    p_demo.add_argument("--neutralize-formulas", action="store_true", help="Neutralize formula-injection cells in --clean-out.")
    p_demo.add_argument("--strict", action="store_true", help="Exit with code 2 if CRITICAL findings exist.")

    # `labqc version`
    sub.add_parser("version", help="Print installed labqc-cli version.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(f"labqc-cli {__version__}")
        return 0

    if args.command == "demo":
        csv_text = DEMO_SCENARIOS[args.scenario]
        report = audit_csv_text(
            csv_text,
            input_name=f"demo_{args.scenario}.csv",
            mode=args.scenario if args.scenario in ("qpcr", "curve") else "auto",
            clean_out=args.clean_out,
            neutralize_formulas=args.neutralize_formulas,
        )
        _write_outputs(report, args.out, args.json_out, lang=args.lang)
        _print_terminal_summary(report, args.out, args.json_out)
        if args.strict and report.critical_count > 0:
            return 2
        return 0

    if args.command == "audit":
        if not args.input.exists():
            print(f"Error: input file not found: {args.input}", file=sys.stderr)
            return 1
        try:
            report = audit_file(
                args.input,
                delimiter=args.delimiter,
                mode=args.mode,
                id_col=args.id_col,
                batch_col=args.batch_col,
                clean_out=args.clean_out,
                neutralize_formulas=args.neutralize_formulas,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        _write_outputs(report, args.out, args.json_out, lang=args.lang)
        _print_terminal_summary(report, args.out, args.json_out)
        if args.strict and report.critical_count > 0:
            return 2
        return 0

    return 1

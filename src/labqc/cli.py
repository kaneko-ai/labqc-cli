"""Agent-first command-line interface and MCP launcher for labqc-cli."""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, List, NoReturn, Optional

from . import __version__
from .auditor import audit_csv_text, audit_file
from .demo_data import DEMO_SCENARIOS
from .mcp_server import run_stdio_server
from .models import AuditReport
from .report_html import render_html_report

JSON_SCHEMA_SUMMARY = (
    "Output JSON Schema (--format json):\n"
    "  {\n"
    '    "ok": bool,\n'
    '    "exit_code": 0 | 1 | 2,\n'
    '    "tool_version": "0.2.1",\n'
    '    "score": int (0-100), "grade": "A"|"B"|"C"|"D"|"F",\n'
    '    "critical_count": int, "warning_count": int, "info_count": int,\n'
    '    "detected_mode": str, "encoding": str, "row_count": int, "col_count": int,\n'
    '    "findings": [{"severity": str, "category": str, "code": str, "column": str, "title": str, "detail": str, "remediation": str, "count": int, "examples": [str], "rows": [int]}],\n'
    '    "gene_date_hits": [{"column": str, "row_number": int, "observed": str, "corruption_type": str, "suggested_symbols": [str]}],\n'
    '    "batch_effects": [object], "columns": [object],\n'
    '    "qpcr_summary": {"ntc_well_count": int, "ntc_amplified_rows": list, "ct_outlier_rows": list} | null,\n'
    '    "artifacts": {"html": str|null, "clean_csv": str|null, "json": str|null}\n'
    "  }\n"
    "Exit Codes:\n"
    "  0 = Audit completed cleanly (or without CRITICAL when --strict is unset)\n"
    "  1 = Invalid arguments, missing/unreadable input, directory/overwrite collision, or I/O error\n"
    "  2 = CRITICAL finding(s) detected while --strict is enabled"
)


class AgentArgumentParser(argparse.ArgumentParser):
    """引数エラー時にも必ず原因と修正コマンド例を提示し、決定的な終了コード 1 を返すパーサー。"""

    def __init__(self, *args: Any, argv_ref: Optional[List[str]] = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._argv_ref: List[str] = argv_ref if argv_ref is not None else []

    def parse_args(
        self,
        args: Optional[List[str]] = None,
        namespace: Optional[argparse.Namespace] = None,
    ) -> argparse.Namespace:  # type: ignore[override]
        captured = list(args) if args is not None else list(sys.argv[1:])
        self._argv_ref[:] = captured
        return super().parse_args(args, namespace)

    def error(self, message: str) -> NoReturn:
        raw_argv = self._argv_ref
        fmt = "text"
        for idx, tok in enumerate(raw_argv):
            if tok.startswith("--format="):
                fmt = tok.split("=", 1)[1].strip()
            elif tok == "--format" and idx + 1 < len(raw_argv):
                fmt = raw_argv[idx + 1].strip()
        wants_json = fmt == "json"
        quiet = "--quiet" in raw_argv or "-q" in raw_argv
        subcmd = raw_argv[0] if raw_argv else ""

        if subcmd == "version":
            fix_cmd = "labqc version --format json"
        elif subcmd == "mcp":
            fix_cmd = "labqc mcp --help"
        elif subcmd == "demo":
            fix_cmd = "labqc demo --scenario all --format json"
        elif subcmd == "audit" or "audit" in raw_argv:
            fix_cmd = "labqc audit path/to/data.csv --format json --out report.html"
        else:
            fix_cmd = "labqc --help  # or: labqc demo --format json"

        if wants_json:
            payload = {
                "ok": False,
                "exit_code": 1,
                "error": message,
                "fix_command": fix_cmd,
            }
            if quiet:
                print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
            else:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Error: {message}", file=sys.stderr)
            print(f"Fix command: {fix_cmd}", file=sys.stderr)
            print("Run `labqc --help` for copy-paste examples and JSON schema.", file=sys.stderr)
        raise SystemExit(1)


def _emit_error(message: str, fix_command: str, fmt: str = "text", quiet: bool = False) -> int:
    if fmt == "json":
        payload = {
            "ok": False,
            "exit_code": 1,
            "error": message,
            "fix_command": fix_command,
        }
        if quiet:
            print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Error: {message}", file=sys.stderr)
        print(f"Fix command: {fix_command}", file=sys.stderr)
    return 1


def _print_terminal_summary(report: AuditReport, html_out: Optional[Path], json_out: Optional[Path]) -> None:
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
    if html_out is not None:
        print(f"HTML Report: {html_out}")
    if report.clean_result is not None:
        print(f"Cleaned CSV: {report.clean_result.output_path}")
    if json_out is not None:
        print(f"JSON Report: {json_out}")
    print("Note: Research Use Only (RUO).")


def _build_json_payload(
    report: AuditReport,
    html_out: Optional[Path],
    json_out: Optional[Path],
    exit_code: int,
) -> Dict[str, Any]:
    payload = report.to_dict()
    payload["ok"] = True
    payload["exit_code"] = exit_code
    payload["artifacts"] = {
        "html": str(html_out) if html_out is not None else None,
        "clean_csv": report.clean_result.output_path if report.clean_result else None,
        "json": str(json_out) if json_out is not None else None,
    }
    return payload


def _resolve_html_target(raw_out: Optional[Path], default_name: str, fmt: str) -> Optional[Path]:
    """text モードでは既定 HTML 名を出力し、json モードでは --out 明示時のみ HTML を書く。"""
    if raw_out is not None:
        return raw_out
    if fmt == "json":
        return None
    return Path(default_name)


def _validate_output_targets(
    html_out: Optional[Path],
    json_out: Optional[Path],
    clean_out: Optional[Path],
    cmd_prefix: str,
    fmt: str,
    quiet: bool,
    input_path: Optional[Path] = None,
) -> Optional[int]:
    """出力先のディレクトリ衝突・入力ファイル上書き衝突を事前検査する（問題があれば exit 1 を返す）。"""
    src_resolved = input_path.resolve() if input_path is not None else None
    targets = [
        ("--out", html_out, "report.html"),
        ("--json-out", json_out, "audit.json"),
        ("--clean-out", clean_out, "cleaned.csv"),
    ]
    seen_resolved: Dict[Path, str] = {}
    for flag, target, fallback_name in targets:
        if target is None:
            continue
        if target.exists() and target.is_dir():
            return _emit_error(
                f"{flag} path is an existing directory: '{target}'.",
                f"{cmd_prefix} {flag} {shlex.quote(str(target / fallback_name))} --format {fmt}",
                fmt=fmt,
                quiet=quiet,
            )
        resolved = target.resolve()
        if src_resolved is not None and resolved == src_resolved:
            safe_alt = f"{target.stem}_{flag.lstrip('-').replace('-', '_')}{target.suffix or '.out'}"
            return _emit_error(
                f"Refusing to overwrite input file via {flag}: '{target}'.",
                f"{cmd_prefix} {flag} {shlex.quote(safe_alt)} --format {fmt}",
                fmt=fmt,
                quiet=quiet,
            )
        if resolved in seen_resolved:
            other_flag = seen_resolved[resolved]
            safe_alt = f"{target.stem}_{flag.lstrip('-').replace('-', '_')}{target.suffix or '.out'}"
            return _emit_error(
                f"Output path collision between {other_flag} and {flag}: '{target}'.",
                f"{cmd_prefix} {flag} {shlex.quote(safe_alt)} --format {fmt}",
                fmt=fmt,
                quiet=quiet,
            )
        seen_resolved[resolved] = flag
    return None


def _finalize_and_emit(
    report: AuditReport,
    html_out: Optional[Path],
    json_out: Optional[Path],
    lang: str,
    fmt: str,
    quiet: bool,
    strict: bool,
    error_fix_command: str,
) -> int:
    exit_code = 2 if (strict and report.critical_count > 0) else 0

    try:
        if html_out is not None:
            html_out.parent.mkdir(parents=True, exist_ok=True)
            html_out.write_text(render_html_report(report, lang=lang), encoding="utf-8")
        if json_out is not None:
            json_out.parent.mkdir(parents=True, exist_ok=True)
            json_out.write_text(
                json.dumps(_build_json_payload(report, html_out, json_out, exit_code), indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )
    except OSError as exc:
        return _emit_error(
            f"Failed to write output artifact ({exc}).",
            error_fix_command,
            fmt=fmt,
            quiet=quiet,
        )

    if fmt == "json":
        payload = _build_json_payload(report, html_out, json_out, exit_code)
        if quiet:
            print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif not quiet:
        _print_terminal_summary(report, html_out, json_out)

    return exit_code


def _add_common_output_args(subparser: argparse.ArgumentParser, default_html: str) -> None:
    """audit / demo サブコマンド間で共通の入出力・フォーマット引数を登録する。"""
    subparser.add_argument(
        "--out",
        "-o",
        type=Path,
        default=None,
        help=f"Output HTML report path (default in text mode: {default_html}; skipped in json mode unless specified).",
    )
    subparser.add_argument("--clean-out", type=Path, default=None, help="Optional output path for safely cleaned UTF-8 CSV.")
    subparser.add_argument("--json-out", type=Path, default=None, help="Optional output path for JSON audit report.")
    subparser.add_argument("--lang", choices=("en", "ja"), default="en", help="Report UI language (default: en).")
    subparser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Stdout format: 'text' summary (default) or machine-readable 'json'.",
    )
    subparser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress terminal text summary (or emit compact single-line JSON with --format json).",
    )
    subparser.add_argument(
        "--neutralize-formulas",
        action="store_true",
        help="Prefix suspicious spreadsheet formula cells (=,+,-,@) with an apostrophe in --clean-out.",
    )
    subparser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 2 if any CRITICAL finding is detected (for CI & agent gates).",
    )


def build_parser() -> AgentArgumentParser:
    """Construct top-level agent-first CLI parser."""
    shared_argv: List[str] = []
    parser = AgentArgumentParser(
        prog="labqc",
        argv_ref=shared_argv,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Offline zero-dependency QC auditor and MCP server for wet-lab CSV/TSV, qPCR plates,\n"
            "calibration curves, and Excel gene-name date corruption (Research Use Only)."
        ),
        epilog=(
            "Examples:\n"
            "  1) Run agent-friendly JSON audit without creating extra HTML files:\n"
            "     labqc audit experiment_results.csv --format json --strict\n"
            "  2) Generate HTML report + safely cleaned UTF-8 CSV:\n"
            "     labqc audit experiment_results.csv --out qc.html --clean-out clean.csv\n"
            "  3) Launch the zero-dependency offline stdio MCP server:\n"
            "     labqc mcp\n\n"
            + JSON_SCHEMA_SUMMARY
        ),
    )
    parser.add_argument("--version", action="version", version=f"labqc-cli {__version__}")

    sub = parser.add_subparsers(
        dest="command",
        required=True,
        parser_class=lambda **kw: AgentArgumentParser(argv_ref=shared_argv, **kw),
    )

    # `labqc audit`
    p_audit = sub.add_parser(
        "audit",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Audit a CSV or TSV dataset and emit JSON or an offline HTML QC report.",
        description="Audit a local CSV/TSV dataset offline for structural, statistical, qPCR, curve, and gene-date issues.",
        epilog=(
            "Examples:\n"
            "  labqc audit data.csv --format json --quiet\n"
            "  labqc audit plate_qpcr.tsv --mode qpcr --out qpcr_qc.html --strict\n"
            "  labqc audit messy_excel.csv --out report.html --clean-out clean.csv --neutralize-formulas\n\n"
            + JSON_SCHEMA_SUMMARY
        ),
    )
    p_audit.add_argument("input", type=Path, help="Path to input CSV/TSV file.")
    p_audit.add_argument("--mode", choices=("auto", "general", "qpcr", "curve"), default="auto", help="Audit mode (default: auto).")
    p_audit.add_argument("--delimiter", default=None, help="Explicit delimiter (e.g., ',' or '\\t').")
    p_audit.add_argument("--id-col", default=None, help="Explicit sample/record ID column name.")
    p_audit.add_argument("--batch-col", default=None, help="Explicit batch/plate/run column name.")
    _add_common_output_args(p_audit, default_html="labqc_report.html")

    # `labqc demo`
    p_demo = sub.add_parser(
        "demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Run an instant offline demo using synthetic wet-lab data.",
        description="Execute a deterministic offline QC audit on built-in synthetic wet-lab datasets.",
        epilog=(
            "Examples:\n"
            "  labqc demo --scenario all --format json\n"
            "  labqc demo --scenario qpcr --out qpcr_demo.html --strict\n"
            "  labqc demo --scenario curve --lang ja --out curve_demo.html --clean-out demo_clean.csv\n\n"
            + JSON_SCHEMA_SUMMARY
        ),
    )
    p_demo.add_argument(
        "--scenario",
        choices=("all", "qpcr", "curve"),
        default="all",
        help="Built-in synthetic demo scenario (default: all).",
    )
    _add_common_output_args(p_demo, default_html="demo_report.html")

    # `labqc mcp`
    sub.add_parser(
        "mcp",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Start the zero-dependency JSON-RPC 2.0 stdio MCP server.",
        description="Run the offline JSON-RPC 2.0 MCP server over stdin/stdout (zero network calls).",
        epilog=(
            "Examples:\n"
            "  labqc mcp\n"
            "  labqc-mcp\n"
            "  printf '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}\\n' | labqc mcp\n\n"
            "Output JSON Schema (tools/list & tools/call):\n"
            "  - audit_lab_table({path?, csv_text?, mode?, delimiter?, id_col?, batch_col?}) -> AuditSummaryJSON\n"
            "  - audit_qpcr_plate({path?, csv_text?, delimiter?, id_col?}) -> AuditSummaryJSON\n"
            "  - generate_qc_html_report({out_path, path?, csv_text?, mode?, lang?, clean_out?, neutralize_formulas?, delimiter?, id_col?, batch_col?}) -> ArtifactSummaryJSON\n\n"
            "Exit Codes:\n"
            "  0 = Clean EOF shutdown\n"
            "  1 = Invalid CLI invocation"
        ),
    )

    # `labqc version`
    p_ver = sub.add_parser(
        "version",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Print installed labqc-cli version (text or JSON).",
        description="Print the installed labqc-cli version and offline runtime status.",
        epilog=(
            "Examples:\n"
            "  labqc version\n"
            "  labqc version --format json\n"
            "  labqc version --format json --quiet\n\n"
            'Output JSON Schema (--format json):\n  {"ok": true, "exit_code": 0, "name": "labqc-cli", "version": "0.2.1", "dependencies": [], "offline": true}\n'
            "Exit Codes:\n  0 = Success\n  1 = Invalid argument"
        ),
    )
    p_ver.add_argument("--format", choices=("text", "json"), default="text", help="Output format (text or json).")
    p_ver.add_argument("--quiet", "-q", action="store_true", help="Compact output.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        if args.format == "json":
            payload = {
                "ok": True,
                "exit_code": 0,
                "name": "labqc-cli",
                "version": __version__,
                "dependencies": [],
                "offline": True,
            }
            if args.quiet:
                print(json.dumps(payload, separators=(",", ":")))
            else:
                print(json.dumps(payload, indent=2))
        elif not args.quiet:
            print(f"labqc-cli {__version__}")
        return 0

    if args.command == "mcp":
        return run_stdio_server()

    if args.command == "demo":
        csv_text = DEMO_SCENARIOS[args.scenario]
        html_out = _resolve_html_target(args.out, "demo_report.html", args.format)
        cmd_prefix = f"labqc demo --scenario {args.scenario}"
        err_rc = _validate_output_targets(
            html_out,
            args.json_out,
            args.clean_out,
            cmd_prefix=cmd_prefix,
            fmt=args.format,
            quiet=args.quiet,
        )
        if err_rc is not None:
            return err_rc
        try:
            report = audit_csv_text(
                csv_text,
                input_name=f"demo_{args.scenario}.csv",
                mode=args.scenario if args.scenario in ("qpcr", "curve") else "auto",
                clean_out=args.clean_out,
                neutralize_formulas=args.neutralize_formulas,
            )
        except (ValueError, OSError) as exc:
            return _emit_error(
                f"Failed to run demo or write cleaned CSV ({exc}).",
                f"{cmd_prefix} --out /tmp/demo_report.html --format {args.format}",
                fmt=args.format,
                quiet=args.quiet,
            )
        return _finalize_and_emit(
            report,
            html_out=html_out,
            json_out=args.json_out,
            lang=args.lang,
            fmt=args.format,
            quiet=args.quiet,
            strict=args.strict,
            error_fix_command=f"{cmd_prefix} --out /tmp/demo_report.html --format {args.format}",
        )

    if args.command == "audit":
        quoted_in = shlex.quote(str(args.input))
        if not args.input.exists():
            return _emit_error(
                f"Input file not found: '{args.input}'.",
                f"labqc demo --scenario all --format {args.format}  # or verify path: ls -la {shlex.quote(str(args.input.parent))}",
                fmt=args.format,
                quiet=args.quiet,
            )
        if args.input.is_dir():
            return _emit_error(
                f"Input path is a directory, not a CSV/TSV file: '{args.input}'.",
                f"labqc audit {shlex.quote(str(args.input / 'experiment.csv'))} --format {args.format}",
                fmt=args.format,
                quiet=args.quiet,
            )

        delim = args.delimiter
        if delim is not None:
            normalized_delim = "\t" if delim == "\\t" else delim
            if len(normalized_delim) != 1:
                return _emit_error(
                    f"Invalid --delimiter '{delim}': must be a single character such as ',' or '\\t'.",
                    f"labqc audit {quoted_in} --delimiter ',' --format {args.format}",
                    fmt=args.format,
                    quiet=args.quiet,
                )
            delim = normalized_delim

        html_out = _resolve_html_target(args.out, "labqc_report.html", args.format)
        cmd_prefix = f"labqc audit {quoted_in}"
        err_rc = _validate_output_targets(
            html_out,
            args.json_out,
            args.clean_out,
            cmd_prefix=cmd_prefix,
            fmt=args.format,
            quiet=args.quiet,
            input_path=args.input,
        )
        if err_rc is not None:
            return err_rc

        try:
            report = audit_file(
                args.input,
                delimiter=delim,
                mode=args.mode,
                id_col=args.id_col,
                batch_col=args.batch_col,
                clean_out=args.clean_out,
                neutralize_formulas=args.neutralize_formulas,
            )
        except (ValueError, TypeError) as exc:
            return _emit_error(
                str(exc),
                f"{cmd_prefix} --clean-out {shlex.quote(args.input.stem + '_cleaned.csv')} --format {args.format}",
                fmt=args.format,
                quiet=args.quiet,
            )
        except OSError as exc:
            return _emit_error(
                f"Failed to read input or write cleaned CSV ({exc}).",
                f"{cmd_prefix} --clean-out {shlex.quote('/tmp/' + args.input.stem + '_cleaned.csv')} --format {args.format}",
                fmt=args.format,
                quiet=args.quiet,
            )

        return _finalize_and_emit(
            report,
            html_out=html_out,
            json_out=args.json_out,
            lang=args.lang,
            fmt=args.format,
            quiet=args.quiet,
            strict=args.strict,
            error_fix_command=f"{cmd_prefix} --out {shlex.quote('/tmp/' + args.input.stem + '_report.html')} --format {args.format}",
        )

    return 1

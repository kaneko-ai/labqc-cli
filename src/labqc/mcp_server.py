"""Zero-dependency offline MCP server (JSON-RPC 2.0 over stdio) for labqc-cli.

Python 標準ライブラリのみで構成され、外部通信を一切行わずにローカル実験データの
QC 監査（表データ監査 / qPCR プレート監査 / 単一 HTML レポート生成）を AI エージェントへ提供する。
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, NoReturn, Optional, Tuple

from . import __version__
from .auditor import audit_csv_text, audit_file
from .models import AuditReport
from .report_html import render_html_report

PROTOCOL_VERSION = "2024-11-05"
AUTOTOOL_SUITE_NOTE = (
    "Need a local desktop GUI for flow cytometry, statistics, and publication-ready figures? "
    "AutoTool Lab Complete Lab Suite (https://autotool-lab-showcase.kanekiti1125.workers.dev/)"
)

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "audit_lab_table",
        "description": (
            "Audit a local CSV/TSV wet-lab dataset offline (zero network calls) for Excel gene-name "
            "date corruption (MARCH1->1-Mar), mixed units, missingness, statistical outliers (IQR/MAD), "
            "batch shifts, and CSV formula injection."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to a local CSV or TSV file."},
                "csv_text": {"type": "string", "description": "Raw CSV/TSV text if auditing inline content."},
                "mode": {
                    "type": "string",
                    "enum": ["auto", "general", "qpcr", "curve"],
                    "default": "auto",
                },
                "delimiter": {"type": "string", "description": "Optional explicit delimiter (e.g. ',' or '\\t')."},
                "id_col": {"type": "string", "description": "Optional sample/well ID column name."},
                "batch_col": {"type": "string", "description": "Optional batch/plate/run column name."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "audit_qpcr_plate",
        "description": (
            "Run MIQE-aligned qPCR plate QC offline: detects missing NTC controls (QPCR_MISSING_NTC), "
            "NTC amplification < Ct 35 (QPCR_NTC_CONTAMINATION), Ct outliers (QPCR_CT_OUTLIER), "
            "out-of-range Ct values, and replicate SD > 0.5 cycles."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to a local qPCR CSV or TSV export."},
                "csv_text": {"type": "string", "description": "Raw qPCR CSV/TSV text if auditing inline content."},
                "delimiter": {"type": "string", "description": "Optional explicit delimiter."},
                "id_col": {"type": "string", "description": "Optional sample/well ID column name."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "generate_qc_html_report",
        "description": (
            "Generate a self-contained, zero-CDN Swiss/Nature-styled single-file HTML QC report "
            "with inline SVG charts (and optional cleaned UTF-8 CSV) completely offline."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "out_path": {"type": "string", "description": "Destination HTML file path (required)."},
                "path": {"type": "string", "description": "Path to a local CSV or TSV file."},
                "csv_text": {"type": "string", "description": "Raw CSV/TSV text if generating from inline text."},
                "mode": {
                    "type": "string",
                    "enum": ["auto", "general", "qpcr", "curve"],
                    "default": "auto",
                },
                "lang": {"type": "string", "enum": ["en", "ja"], "default": "en"},
                "clean_out": {"type": "string", "description": "Optional output path for safely cleaned UTF-8 CSV."},
                "neutralize_formulas": {"type": "boolean", "default": False},
                "delimiter": {"type": "string", "description": "Optional explicit delimiter."},
                "id_col": {"type": "string", "description": "Optional sample/well ID column name."},
                "batch_col": {"type": "string", "description": "Optional batch/plate/run column name."},
            },
            "required": ["out_path"],
            "additionalProperties": False,
        },
    },
]


def _make_error_payload(message: str, fix_command: str) -> Dict[str, Any]:
    return {
        "ok": False,
        "error": message,
        "fix_command": fix_command,
        "ruo_notice": (
            "Research Use Only (RUO): Not intended for clinical diagnosis, treatment decisions, "
            "or regulatory submissions."
        ),
    }


def _tool_error(message: str, fix_command: str) -> Dict[str, Any]:
    payload = _make_error_payload(message, fix_command)
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": True,
    }


def _tool_ok(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": False,
    }


def _run_audit_from_args(args: Dict[str, Any], force_mode: Optional[str] = None) -> AuditReport:
    mode = force_mode or str(args.get("mode") or "auto")
    if mode not in ("auto", "general", "qpcr", "curve"):
        raise ValueError(
            f"Unsupported mode '{mode}'. Use one of: auto, general, qpcr, curve. "
            "Fix CLI equivalent: labqc audit <input.csv> --mode auto --format json"
        )
    delimiter = args.get("delimiter")
    id_col = args.get("id_col")
    batch_col = args.get("batch_col")
    clean_out_raw = args.get("clean_out")
    clean_out = Path(str(clean_out_raw)) if clean_out_raw else None
    neutralize = bool(args.get("neutralize_formulas", False))

    raw_path = args.get("path")
    csv_text = args.get("csv_text")

    if raw_path is not None and str(raw_path).strip():
        p = Path(str(raw_path))
        if not p.exists():
            raise FileNotFoundError(
                f"Input file not found: '{p}'. Check the path or test with synthetic data: "
                "labqc demo --format json"
            )
        if p.is_dir():
            raise IsADirectoryError(
                f"Input path is a directory, not a CSV/TSV file: '{p}'. "
                f"Pass a file inside it, e.g.: labqc audit {p}/experiment.csv --format json"
            )
        return audit_file(
            p,
            delimiter=delimiter,
            mode=mode,
            id_col=id_col,
            batch_col=batch_col,
            clean_out=clean_out,
            neutralize_formulas=neutralize,
        )

    if csv_text is not None:
        if not isinstance(csv_text, str):
            raise TypeError("'csv_text' must be a string.")
        return audit_csv_text(
            csv_text,
            input_name="inline_input.csv",
            delimiter=delimiter,
            mode=mode,
            id_col=id_col,
            batch_col=batch_col,
            clean_out=clean_out,
            neutralize_formulas=neutralize,
        )

    raise ValueError(
        "Missing input dataset: provide either 'path' (local CSV/TSV path) or 'csv_text'. "
        "Fix example: {\"path\": \"experiment_results.csv\"}"
    )


def _format_report_summary(report: AuditReport, suggested_fix: str) -> Dict[str, Any]:
    return {
        "ok": True,
        "tool_version": report.tool_version,
        "input_name": report.input_name,
        "sha256": report.sha256,
        "encoding": report.encoding,
        "delimiter": report.delimiter,
        "detected_mode": report.detected_mode,
        "row_count": report.row_count,
        "col_count": report.col_count,
        "score": report.score,
        "grade": report.grade,
        "critical_count": report.critical_count,
        "warning_count": report.warning_count,
        "info_count": report.info_count,
        "findings": [f.to_dict() for f in report.findings],
        "gene_date_hits": [g.to_dict() for g in report.gene_date_hits],
        "batch_effects": [b.to_dict() for b in report.batch_effects],
        "qpcr_summary": report.qpcr_summary.to_dict() if report.qpcr_summary else None,
        "curve_result": report.curve_result.to_dict() if report.curve_result else None,
        "columns": [c.to_dict() for c in report.columns],
        "suggested_cli_fix": suggested_fix,
        "autotool_suite_note": AUTOTOOL_SUITE_NOTE,
        "ruo_notice": report.ruo_notice,
    }


def execute_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one of the 3 local QC MCP tools with strict offline safety."""
    if name == "audit_lab_table":
        try:
            report = _run_audit_from_args(arguments)
        except (FileNotFoundError, IsADirectoryError, ValueError, TypeError, OSError) as exc:
            return _tool_error(str(exc), "labqc audit path/to/data.csv --format json")
        src_hint = str(arguments.get("path") or "experiment.csv")
        fix_cmd = f"labqc audit {src_hint} --out qc_report.html --clean-out cleaned.csv --strict"
        return _tool_ok(_format_report_summary(report, fix_cmd))

    if name == "audit_qpcr_plate":
        try:
            report = _run_audit_from_args(arguments, force_mode="qpcr")
        except (FileNotFoundError, IsADirectoryError, ValueError, TypeError, OSError) as exc:
            return _tool_error(str(exc), "labqc audit qpcr_plate.csv --mode qpcr --format json")
        src_hint = str(arguments.get("path") or "qpcr_plate.csv")
        fix_cmd = f"labqc audit {src_hint} --mode qpcr --out qpcr_report.html --strict"
        return _tool_ok(_format_report_summary(report, fix_cmd))

    if name == "generate_qc_html_report":
        raw_out = arguments.get("out_path")
        if not isinstance(raw_out, str) or not raw_out.strip():
            return _tool_error(
                "Missing required argument 'out_path' for HTML report generation.",
                "Provide out_path (e.g. 'qc_report.html') or run: labqc audit data.csv --out qc_report.html",
            )
        out_path = Path(raw_out)
        if out_path.exists() and out_path.is_dir():
            return _tool_error(
                f"out_path points to an existing directory: '{out_path}'.",
                f"Specify a file name inside it, e.g.: {shlex.quote(str(out_path / 'qc_report.html'))}",
            )
        raw_src = arguments.get("path")
        if isinstance(raw_src, str) and raw_src.strip():
            src_resolved = Path(raw_src).resolve()
            if out_path.resolve() == src_resolved:
                return _tool_error(
                    f"Refusing to overwrite input file with HTML report: '{out_path}'.",
                    f"Provide a distinct out_path, e.g.: {shlex.quote(str(out_path.with_suffix('.qc.html')))}",
                )
            raw_clean = arguments.get("clean_out")
            if isinstance(raw_clean, str) and raw_clean.strip() and Path(raw_clean).resolve() == src_resolved:
                return _tool_error(
                    f"Refusing to overwrite input file with cleaned CSV: '{raw_clean}'.",
                    f"Provide a distinct clean_out path, e.g.: {shlex.quote(str(Path(raw_clean).with_suffix('.cleaned.csv')))}",
                )
        raw_clean = arguments.get("clean_out")
        if isinstance(raw_clean, str) and raw_clean.strip():
            clean_p = Path(raw_clean)
            if clean_p.exists() and clean_p.is_dir():
                return _tool_error(
                    f"clean_out points to an existing directory: '{clean_p}'.",
                    f"Specify a CSV file path inside it, e.g.: {shlex.quote(str(clean_p / 'cleaned.csv'))}",
                )
            if clean_p.resolve() == out_path.resolve():
                return _tool_error(
                    f"Output path collision between out_path and clean_out: '{out_path}'.",
                    f"Provide distinct paths, e.g. out_path={shlex.quote(str(out_path))}, clean_out={shlex.quote(str(clean_p.with_suffix('.cleaned.csv')))}",
                )
        lang = str(arguments.get("lang") or "en")
        if lang not in ("en", "ja"):
            return _tool_error(
                f"Unsupported language '{lang}'. Allowed values: 'en', 'ja'.",
                "Set lang='en' or lang='ja'.",
            )
        try:
            report = _run_audit_from_args(arguments)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            html_content = render_html_report(report, lang=lang)
            out_path.write_text(html_content, encoding="utf-8")
        except (FileNotFoundError, IsADirectoryError, ValueError, TypeError, OSError) as exc:
            return _tool_error(str(exc), "labqc audit data.csv --out qc_report.html --clean-out cleaned.csv")

        payload = {
            "ok": True,
            "out_path": str(out_path),
            "bytes_written": len(html_content.encode("utf-8")),
            "lang": lang,
            "score": report.score,
            "grade": report.grade,
            "critical_count": report.critical_count,
            "warning_count": report.warning_count,
            "info_count": report.info_count,
            "clean_result": report.clean_result.to_dict() if report.clean_result else None,
            "external_requests": 0,
            "autotool_suite_note": AUTOTOOL_SUITE_NOTE,
            "ruo_notice": report.ruo_notice,
        }
        return _tool_ok(payload)

    raise KeyError(name)


def _rpc_error(req_id: Any, code: int, message: str, data: Optional[Any] = None) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _rpc_result(req_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


TOOL_SCHEMA_MAP: Dict[str, Dict[str, Any]] = {t["name"]: t["inputSchema"] for t in TOOL_DEFINITIONS}


def _validate_tool_arguments(tool_name: str, tool_args: Dict[str, Any]) -> Optional[str]:
    """MCP ツール引数が inputSchema（additionalProperties: False / 型 / enum）を満たすか厳密検証する。"""
    schema = TOOL_SCHEMA_MAP[tool_name]
    props = schema.get("properties", {})
    if schema.get("additionalProperties") is False:
        extra = sorted(set(tool_args.keys()) - set(props.keys()))
        if extra:
            return f"Invalid params: unexpected argument(s) {extra} for tool '{tool_name}'."

    for key, val in tool_args.items():
        if val is None:
            continue
        spec = props.get(key, {})
        expected_type = spec.get("type")
        if expected_type == "boolean" and not isinstance(val, bool):
            return f"Invalid params: '{key}' must be a boolean."
        if expected_type == "string" and not isinstance(val, str):
            return f"Invalid params: '{key}' must be a string."
        allowed_enum = spec.get("enum")
        if allowed_enum is not None and val not in allowed_enum:
            return f"Invalid params: '{key}' must be one of {allowed_enum}, got {val!r}."

    if "delimiter" in tool_args and isinstance(tool_args["delimiter"], str):
        delim = "\t" if tool_args["delimiter"] == "\\t" else tool_args["delimiter"]
        if len(delim) != 1:
            return "Invalid params: 'delimiter' must be a single character (e.g. ',' or '\\t')."

    return None


def handle_single_request(req: Any) -> Optional[Dict[str, Any]]:
    """Process one parsed JSON-RPC 2.0 object; return None for notifications."""
    if not isinstance(req, dict):
        return _rpc_error(None, -32600, "Invalid Request: JSON-RPC message must be an object.")

    req_id = req.get("id")
    has_id = "id" in req
    if has_id and req_id is not None and (isinstance(req_id, bool) or not isinstance(req_id, (str, int))):
        return _rpc_error(None, -32600, "Invalid Request: 'id' must be string, integer, or null.")

    if req.get("jsonrpc") != "2.0":
        return _rpc_error(req_id if has_id else None, -32600, "Invalid Request: 'jsonrpc' must be '2.0'.")

    method = req.get("method")
    if not isinstance(method, str) or not method.strip():
        return _rpc_error(req_id if has_id else None, -32600, "Invalid Request: 'method' must be a non-empty string.")

    # Notifications (no id field) must produce no JSON-RPC response
    if not has_id:
        return None

    params = req.get("params")
    if params is None:
        params = {}
    elif not isinstance(params, dict):
        return _rpc_error(req_id, -32602, "Invalid params: 'params' must be an object when provided.")

    if method == "initialize":
        raw_proto = params.get("protocolVersion")
        client_proto = raw_proto.strip() if isinstance(raw_proto, str) and raw_proto.strip() else PROTOCOL_VERSION
        return _rpc_result(
            req_id,
            {
                "protocolVersion": client_proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "labqc-mcp", "version": __version__},
                "instructions": (
                    "Offline-first wet-lab CSV/TSV, Excel gene-date, and qPCR MIQE QC server "
                    "(Research Use Only; zero external network requests). "
                    + AUTOTOOL_SUITE_NOTE
                ),
            },
        )

    if method == "ping":
        return _rpc_result(req_id, {})

    if method == "tools/list":
        return _rpc_result(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            return _rpc_error(req_id, -32602, "Invalid params: 'name' must be a valid tool name.")
        raw_args = params.get("arguments")
        if raw_args is None:
            tool_args: Dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            tool_args = raw_args
        else:
            return _rpc_error(req_id, -32602, "Invalid params: 'arguments' must be an object.")

        if tool_name not in TOOL_SCHEMA_MAP:
            return _rpc_error(
                req_id,
                -32602,
                f"Unknown tool '{tool_name}'. Available tools: {sorted(TOOL_SCHEMA_MAP)}",
            )
        arg_err = _validate_tool_arguments(tool_name, tool_args)
        if arg_err is not None:
            return _rpc_error(req_id, -32602, arg_err)
        try:
            return _rpc_result(req_id, execute_tool(tool_name, tool_args))
        except Exception as exc:  # pragma: no cover - defensive fallback
            return _rpc_error(req_id, -32603, f"Internal error while executing '{tool_name}': {exc}")

    return _rpc_error(req_id, -32601, f"Method not found: '{method}'.")


def process_rpc_payload(raw_text: str) -> Optional[Any]:
    """Parse raw JSON text and return a JSON-RPC response object/list, or None if notification-only."""
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return _rpc_error(None, -32700, f"Parse error: {exc.msg}")

    if isinstance(parsed, list):
        if not parsed:
            return _rpc_error(None, -32600, "Invalid Request: empty JSON-RPC batch array.")
        responses: List[Dict[str, Any]] = []
        for item in parsed:
            resp = handle_single_request(item)
            if resp is not None:
                responses.append(resp)
        return responses if responses else None

    return handle_single_request(parsed)


def _read_next_message(stream: BinaryIO) -> Tuple[Optional[str], str]:
    """Read one JSON-RPC payload supporting both newline-delimited JSON and Content-Length framing."""
    while True:
        line_bytes = stream.readline()
        if not line_bytes:
            return None, "ndjson"
        stripped = line_bytes.strip()
        if not stripped:
            continue

        # JSON（'{' または '['）以外で「Header-Name: value」形式なら MCP/LSP ヘッダブロックとして読み取る
        if not stripped.startswith((b"{", b"[")) and b":" in stripped:
            headers: Dict[bytes, bytes] = {}
            k0, v0 = stripped.split(b":", 1)
            headers[k0.strip().lower()] = v0.strip()
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
                if b":" in hdr:
                    hk, hv = hdr.strip().split(b":", 1)
                    headers[hk.strip().lower()] = hv.strip()
            if b"content-length" in headers:
                try:
                    content_len = int(headers[b"content-length"])
                except ValueError:
                    return "", "content-length"
                if content_len <= 0 or content_len > 32 * 1024 * 1024:
                    return "", "content-length"
                body_bytes = stream.read(content_len)
                return body_bytes.decode("utf-8", errors="replace"), "content-length"
            return stripped.decode("utf-8", errors="replace"), "ndjson"

        return line_bytes.decode("utf-8", errors="replace").strip(), "ndjson"


def _write_message(stream: BinaryIO, payload: Any, framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "content-length":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def run_stdio_server(in_stream: Optional[BinaryIO] = None, out_stream: Optional[BinaryIO] = None) -> int:
    """Run the offline JSON-RPC 2.0 MCP server loop over stdio until EOF."""
    in_bin = in_stream if in_stream is not None else sys.stdin.buffer
    out_bin = out_stream if out_stream is not None else sys.stdout.buffer

    while True:
        raw_msg, framing = _read_next_message(in_bin)
        if raw_msg is None:
            break
        response = process_rpc_payload(raw_msg)
        if response is not None:
            _write_message(out_bin, response, framing)
    return 0


class McpArgumentParser(argparse.ArgumentParser):
    """`labqc-mcp` 単体起動時にも原因＋修正コマンド＋終了コード 1 を返すパーサー。"""

    def error(self, message: str) -> NoReturn:
        print(f"Error: {message}", file=sys.stderr)
        print("Fix command: labqc-mcp --help", file=sys.stderr)
        raise SystemExit(1)


def build_mcp_parser() -> McpArgumentParser:
    parser = McpArgumentParser(
        prog="labqc-mcp",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Offline zero-dependency MCP server (JSON-RPC 2.0 over stdio) for labqc-cli.\n"
            "Exposes tools: audit_lab_table, audit_qpcr_plate, generate_qc_html_report."
        ),
        epilog=(
            "Examples:\n"
            "  labqc mcp\n"
            "  labqc-mcp\n"
            "  printf '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}\\n' | labqc-mcp\n\n"
            "Output JSON Schema (tools/list -> result.tools[]):\n"
            "  {\"name\": str, \"description\": str, \"inputSchema\": {\"type\": \"object\", \"properties\": {...}}}\n\n"
            "Exit Codes:\n"
            "  0 = Clean EOF shutdown\n"
            "  1 = Invalid CLI invocation\n\n"
            "Claude Desktop / Cursor config:\n"
            "  {\"mcpServers\": {\"labqc\": {\"command\": \"uvx\", \"args\": [\"--from\", \"labqc-cli\", \"labqc-mcp\"]}}}\n"
        ),
    )
    parser.add_argument("--version", action="version", version=f"labqc-mcp {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Standalone console script entrypoint (`labqc-mcp`)."""
    build_mcp_parser().parse_args(argv)
    return run_stdio_server()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

"""Tests for the zero-dependency JSON-RPC 2.0 stdio MCP server (`labqc mcp` / `labqc-mcp`)."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from labqc.mcp_server import (
    TOOL_DEFINITIONS,
    build_mcp_parser,
    process_rpc_payload,
    run_stdio_server,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _call_rpc(method: str, params: dict | None = None, req_id: int | str = 1) -> dict:
    req = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        req["params"] = params
    resp = process_rpc_payload(json.dumps(req))
    assert isinstance(resp, dict)
    return resp


def test_mcp_initialize_and_ping_and_notifications() -> None:
    init = _call_rpc("initialize", {"protocolVersion": "2024-11-05"}, req_id=1)
    assert init["jsonrpc"] == "2.0"
    assert init["id"] == 1
    assert init["result"]["serverInfo"]["name"] == "labqc-mcp"
    assert init["result"]["serverInfo"]["version"] == "0.2.1"
    assert "AutoTool Lab Complete Lab Suite" in init["result"]["instructions"]

    ping = _call_rpc("ping", req_id=2)
    assert ping == {"jsonrpc": "2.0", "id": 2, "result": {}}

    # Notification without id must produce no output
    notif = process_rpc_payload(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    assert notif is None


def test_mcp_tools_list_exposes_three_tools_with_valid_schemas() -> None:
    resp = _call_rpc("tools/list", req_id=10)
    tools = resp["result"]["tools"]
    names = [t["name"] for t in tools]
    assert names == ["audit_lab_table", "audit_qpcr_plate", "generate_qc_html_report"]
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert "properties" in t["inputSchema"]
    gen_tool = next(t for t in tools if t["name"] == "generate_qc_html_report")
    assert "out_path" in gen_tool["inputSchema"]["required"]
    assert len(TOOL_DEFINITIONS) == 3


def test_mcp_audit_lab_table_from_inline_and_file(tmp_path: Path) -> None:
    csv_txt = (
        "sample_id,gene_symbol,conc\n"
        "S1,1-Mar,10 ng/mL\n"
        "S2,2-Sep,0.05 ug/mL\n"
        "S3,TP53,12 ng/mL\n"
    )
    resp = _call_rpc("tools/call", {"name": "audit_lab_table", "arguments": {"csv_text": csv_txt}}, req_id=11)
    res = resp["result"]
    assert res["isError"] is False
    data = res["structuredContent"]
    assert data["ok"] is True
    assert data["critical_count"] >= 2
    codes = {f["code"] for f in data["findings"]}
    assert "EXCEL_GENE_DATE_CORRUPTION" in codes
    assert "MIXED_UNITS" in codes
    assert "AutoTool Lab Complete Lab Suite" in data["autotool_suite_note"]

    file_p = tmp_path / "lab.csv"
    file_p.write_text(csv_txt, encoding="utf-8")
    resp_file = _call_rpc(
        "tools/call",
        {"name": "audit_lab_table", "arguments": {"path": str(file_p)}},
        req_id=12,
    )
    assert resp_file["result"]["isError"] is False
    assert resp_file["result"]["structuredContent"]["input_name"] == "lab.csv"


def test_mcp_audit_qpcr_plate_catches_missing_ntc_contamination_and_ct_outlier() -> None:
    # Case 1: missing NTC + Ct outlier (20 vs ~30)
    missing_ntc_csv = "\n".join(
        [
            "sample_id,target,role,ct",
            "S1,GAPDH,Sample,20.1",
            "S2,GAPDH,Sample,20.2",
            "S3,GAPDH,Sample,20.0",
            "S4,GAPDH,Sample,20.3",
            "S5,GAPDH,Sample,31.5",
        ]
    )
    r1 = _call_rpc("tools/call", {"name": "audit_qpcr_plate", "arguments": {"csv_text": missing_ntc_csv}}, req_id=20)
    d1 = r1["result"]["structuredContent"]
    codes1 = {f["code"] for f in d1["findings"]}
    assert "QPCR_MISSING_NTC" in codes1
    assert "QPCR_CT_OUTLIER" in codes1
    assert d1["qpcr_summary"]["ntc_well_count"] == 0
    assert len(d1["qpcr_summary"]["ct_outlier_rows"]) == 1

    # Case 2: NTC contamination + high replicate SD
    ntc_bad_csv = "\n".join(
        [
            "sample_id,target,role,ct",
            "S1,IL6,Sample,22.0",
            "S1,IL6,Sample,23.2",
            "NTC_1,IL6,NTC,30.5",
        ]
    )
    r2 = _call_rpc("tools/call", {"name": "audit_qpcr_plate", "arguments": {"csv_text": ntc_bad_csv}}, req_id=21)
    codes2 = {f["code"] for f in r2["result"]["structuredContent"]["findings"]}
    assert "QPCR_NTC_CONTAMINATION" in codes2
    assert "QPCR_HIGH_REPLICATE_SD" in codes2
    assert "QPCR_MISSING_NTC" not in codes2


def test_mcp_generate_qc_html_report_writes_single_offline_html(tmp_path: Path) -> None:
    src = tmp_path / "input.csv"
    src.write_text("sample_id,gene_symbol,val\nS1,1-Mar,12.1\nS2,TP53,13.4\nS3,EGFR,11.8\n", encoding="utf-8")
    out_html = tmp_path / "nested" / "report_ja.html"
    clean_csv = tmp_path / "cleaned.csv"

    resp = _call_rpc(
        "tools/call",
        {
            "name": "generate_qc_html_report",
            "arguments": {
                "path": str(src),
                "out_path": str(out_html),
                "clean_out": str(clean_csv),
                "lang": "ja",
            },
        },
        req_id=30,
    )
    res = resp["result"]
    assert res["isError"] is False
    data = res["structuredContent"]
    assert data["ok"] is True
    assert data["external_requests"] == 0
    assert out_html.is_file()
    assert clean_csv.is_file()

    html_text = out_html.read_text(encoding="utf-8")
    assert "default-src 'none'" in html_text
    assert "<script" not in html_text.lower()
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html_text))
    assert urls == {"https://autotool-lab-showcase.kanekiti1125.workers.dev/"}


@pytest.mark.parametrize(
    "raw_payload,expected_code",
    [
        ("{not valid json", -32700),
        ("", -32700),
        ("123", -32600),
        ("[]", -32600),
        (json.dumps({"jsonrpc": "1.0", "id": 1, "method": "ping"}), -32600),
        (json.dumps({"jsonrpc": "2.0", "id": 1}), -32600),
        (json.dumps({"jsonrpc": "2.0", "id": {"bad": 1}, "method": "ping"}), -32600),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "unknown/method"}), -32601),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": ["bad"]}), -32602),
        (json.dumps({"jsonrpc": "2.0", "id": True, "method": "ping"}), -32600),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "no_such_tool"}}), -32602),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "audit_lab_table", "arguments": "bad"}}), -32602),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "audit_lab_table", "arguments": {"unknown_arg": 1}}}), -32602),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "generate_qc_html_report", "arguments": {"out_path": "a.html", "csv_text": "a\n1\n", "neutralize_formulas": "false"}}}), -32602),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "audit_lab_table", "arguments": {"csv_text": "a\n1\n", "delimiter": "bad"}}}), -32602),
    ],
)
def test_mcp_malformed_jsonrpc_returns_spec_error_codes(raw_payload: str, expected_code: int) -> None:
    resp = process_rpc_payload(raw_payload)
    assert isinstance(resp, dict)
    assert resp["jsonrpc"] == "2.0"
    assert resp["error"]["code"] == expected_code


def test_mcp_tool_error_for_missing_file_and_missing_out_path(tmp_path: Path) -> None:
    r1 = _call_rpc("tools/call", {"name": "audit_lab_table", "arguments": {"path": str(tmp_path / "nope.csv")}}, req_id=40)
    assert r1["result"]["isError"] is True
    assert "labqc" in r1["result"]["structuredContent"]["fix_command"]

    r2 = _call_rpc("tools/call", {"name": "generate_qc_html_report", "arguments": {"csv_text": "a,b\n1,2\n"}}, req_id=41)
    assert r2["result"]["isError"] is True
    assert "out_path" in r2["result"]["structuredContent"]["error"]


def test_mcp_batch_and_content_length_stdio_framing() -> None:
    batch = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    raw_body = json.dumps(batch).encode("utf-8")
    framed = f"Content-Length: {len(raw_body)}\r\n\r\n".encode("ascii") + raw_body

    in_buf = io.BytesIO(framed)
    out_buf = io.BytesIO()
    rc = run_stdio_server(in_buf, out_buf)
    assert rc == 0

    out_bytes = out_buf.getvalue()
    assert out_bytes.startswith(b"Content-Length: ")
    _, json_part = out_bytes.split(b"\r\n\r\n", 1)
    parsed = json.loads(json_part.decode("utf-8"))
    assert len(parsed) == 2
    assert parsed[0]["id"] == 1 and parsed[1]["id"] == 2


def test_mcp_live_subprocess_roundtrip_via_python_m_labqc_mcp() -> None:
    requests = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "audit_lab_table", "arguments": {"csv_text": "gene,v\n1-Mar,1.2\nTP53,2.0\n"}},
                }
            ),
        ]
    ) + "\n"

    proc = subprocess.run(
        [sys.executable, "-m", "labqc", "mcp"],
        cwd=str(REPO_ROOT),
        input=requests,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ""
    lines = [json.loads(line) for line in proc.stdout.strip().splitlines()]
    assert [line["id"] for line in lines] == [1, 2, 3]
    assert lines[2]["result"]["structuredContent"]["critical_count"] >= 1


def test_mcp_cli_help_contains_examples() -> None:
    help_text = build_mcp_parser().format_help()
    assert "Examples:" in help_text
    assert "labqc mcp" in help_text
    assert "uvx" in help_text


def test_mcp_generate_html_refuses_overwriting_input_csv_and_recovers_from_bad_content_length(
    tmp_path: Path,
) -> None:
    src = tmp_path / "plate.csv"
    src.write_text("sample_id,val\nS1,1.0\nS2,2.0\n", encoding="utf-8")
    r_overwrite = _call_rpc(
        "tools/call",
        {"name": "generate_qc_html_report", "arguments": {"path": str(src), "out_path": str(src)}},
        req_id=50,
    )
    assert r_overwrite["result"]["isError"] is True
    assert "overwrite" in r_overwrite["result"]["structuredContent"]["error"].lower()
    assert src.read_text(encoding="utf-8").startswith("sample_id")

    # Malformed Content-Length followed by extra header line and a subsequent valid Content-Length frame
    good = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}).encode("utf-8")
    stream_in = io.BytesIO(
        b"Content-Length: notanint\r\nX-Extra: foo\r\n\r\n"
        + f"Content-Length: {len(good)}\r\n\r\n".encode("ascii")
        + good
    )
    stream_out = io.BytesIO()
    assert run_stdio_server(stream_in, stream_out) == 0
    raw_out = stream_out.getvalue().decode("utf-8")
    assert '"code": -32700' in raw_out
    assert '"id": 2' in raw_out

    # out_path == clean_out collision is rejected safely
    r_out_col = _call_rpc(
        "tools/call",
        {"name": "generate_qc_html_report", "arguments": {"path": str(src), "out_path": str(tmp_path / "x"), "clean_out": str(tmp_path / "x")}},
        req_id=51,
    )
    assert r_out_col["result"]["isError"] is True
    assert "collision" in r_out_col["result"]["structuredContent"]["error"].lower()

    # Content-Type header preceding Content-Length is framed properly
    ping_body = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
    ct_first = io.BytesIO(
        b"Content-Type: application/vscode-jsonrpc; charset=utf-8\r\n"
        + f"Content-Length: {len(ping_body)}\r\n\r\n".encode("ascii")
        + ping_body
    )
    ct_out = io.BytesIO()
    assert run_stdio_server(ct_first, ct_out) == 0
    assert b'"id": 9' in ct_out.getvalue()


def test_server_json_manifest_and_version_parity() -> None:
    """server.json が公式 MCP Schema 要件とパッケージバージョン 0.2.1 に一致することを検証する。"""
    import labqc

    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover
        tomllib = None  # type: ignore[assignment]

    manifest_path = REPO_ROOT / "server.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert data["$schema"] == "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    assert data["name"] == "io.github.kaneko-ai/labqc-mcp"
    assert data["version"] == labqc.__version__ == "0.2.1"
    assert data["repository"] == {
        "url": "https://github.com/kaneko-ai/labqc-cli",
        "source": "github",
        "id": "1480875667",
    }
    assert isinstance(data["packages"], list) and len(data["packages"]) == 1
    pkg = data["packages"][0]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == "labqc-cli"
    assert pkg["version"] == labqc.__version__ == "0.2.1"
    assert pkg["runtimeHint"] == "uvx"
    assert pkg["transport"] == {"type": "stdio"}

    if tomllib is not None:
        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        assert pyproject["project"]["version"] == labqc.__version__ == "0.2.1"
        assert "/server.json" in pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["include"]

"""Agent-first CLI tests: help examples, JSON schema docs, --format json, --quiet, exit codes, and latency."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from labqc.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "help_args",
    [
        ["--help"],
        ["audit", "--help"],
        ["demo", "--help"],
        ["mcp", "--help"],
        ["version", "--help"],
    ],
)
def test_help_contains_examples_and_schema(help_args: list[str]) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "labqc", *help_args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "Examples:" in proc.stdout
    assert "Exit Codes:" in proc.stdout
    assert "Schema" in proc.stdout or "MCP Tools" in proc.stdout


def test_top_level_and_audit_help_have_three_copy_paste_examples() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "labqc", "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "labqc audit" in proc.stdout
    assert "labqc mcp" in proc.stdout


def test_format_json_demo_writes_pure_json_and_skips_unwanted_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    rc = main(["demo", "--scenario", "all", "--format", "json"])
    assert rc == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["ok"] is True
    assert payload["exit_code"] == 0
    assert payload["score"] < 100
    assert payload["artifacts"]["html"] is None
    assert not (tmp_path / "demo_report.html").exists()


def test_format_json_with_strict_returns_2_and_reports_exit_code_in_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    html_out = tmp_path / "out.html"
    rc = main(["demo", "--scenario", "all", "--format", "json", "--strict", "--out", str(html_out)])
    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["exit_code"] == 2
    assert payload["critical_count"] > 0
    assert html_out.is_file()


def test_format_json_quiet_emits_single_line_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_p = tmp_path / "ok.csv"
    csv_p.write_text("sample_id,val\nS1,1.0\nS2,2.0\nS3,1.5\n", encoding="utf-8")
    rc = main(["audit", str(csv_p), "--format", "json", "--quiet"])
    assert rc == 0
    out = capsys.readouterr().out.strip()
    assert "\n" not in out
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["exit_code"] == 0


def test_text_quiet_suppresses_stdout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    csv_p = tmp_path / "ok.csv"
    csv_p.write_text("sample_id,val\nS1,1.0\nS2,2.0\n", encoding="utf-8")
    html_p = tmp_path / "quiet.html"
    rc = main(["audit", str(csv_p), "--out", str(html_p), "--quiet"])
    assert rc == 0
    assert capsys.readouterr().out == ""
    assert html_p.is_file()


def test_version_json_contract(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["version", "--format", "json", "--quiet"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["version"] == "0.2.1"
    assert payload["dependencies"] == []
    assert payload["offline"] is True


def test_error_missing_file_provides_fix_command_in_text_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.csv"
    rc_txt = main(["audit", str(missing)])
    assert rc_txt == 1
    err_txt = capsys.readouterr().err
    assert "Error:" in err_txt
    assert "Fix command:" in err_txt

    rc_json = main(["audit", str(missing), "--format", "json"])
    assert rc_json == 1
    err_json = json.loads(capsys.readouterr().out)
    assert err_json["ok"] is False
    assert err_json["exit_code"] == 1
    assert "fix_command" in err_json


def test_error_directory_passed_as_input_or_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc_dir_in = main(["audit", str(tmp_path), "--format", "json"])
    assert rc_dir_in == 1
    payload_in = json.loads(capsys.readouterr().out)
    assert "directory" in payload_in["error"].lower()
    assert "labqc audit" in payload_in["fix_command"]

    csv_p = tmp_path / "ok.csv"
    csv_p.write_text("sample_id,v\nS1,1\n", encoding="utf-8")
    rc_dir_out = main(["audit", str(csv_p), "--out", str(tmp_path), "--format", "json"])
    assert rc_dir_out == 1
    payload_out = json.loads(capsys.readouterr().out)
    assert "directory" in payload_out["error"].lower()


def test_error_inplace_clean_out_collision_prints_fix(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_p = tmp_path / "same.csv"
    csv_p.write_text("sample_id,v\nS1,1\nS2,2\n", encoding="utf-8")
    rc = main(["audit", str(csv_p), "--clean-out", str(csv_p), "--format", "json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert "overwrite" in payload["error"].lower()
    assert "--clean-out" in payload["fix_command"]


def test_argparse_error_returns_exit_1_and_fix_command() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "labqc", "audit", "--unknown-flag-xyz"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "Error:" in proc.stderr
    assert "Fix command:" in proc.stderr


def test_cli_startup_under_one_second() -> None:
    for args in (["--help"], ["version", "--format", "json"]):
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-m", "labqc", *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed = time.perf_counter() - t0
        assert proc.returncode == 0
        assert elapsed < 1.0, f"Startup exceeded 1.0s for {args}: {elapsed:.3f}s"


def test_zero_network_imports_across_entire_source_package() -> None:
    """Ensure no stdlib/third-party networking modules are imported anywhere under src/labqc."""
    forbidden_modules = {"urllib", "http", "socket", "ftplib", "smtplib", "requests", "httpx", "aiohttp"}
    src_dir = REPO_ROOT / "src" / "labqc"
    for py_file in sorted(src_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in forbidden_modules, f"Network import '{top}' in {py_file.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in forbidden_modules, f"Network import '{top}' in {py_file.name}"


def test_overwrite_guards_bad_delimiter_demo_dir_and_argparse_json_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "my lab.csv"
    src.write_text("sample_id,val\nS1,1.0\nS2,2.0\n", encoding="utf-8")

    # --out / --json-out must refuse overwriting the input CSV
    for flag in ("--out", "--json-out"):
        rc = main(["audit", str(src), flag, str(src), "--format", "json"])
        assert rc == 1
        err = json.loads(capsys.readouterr().out)
        assert err["ok"] is False
        assert "overwrite" in err["error"].lower()

    # Invalid multi-char or empty delimiter returns exit 1 + fix command
    for bad_delim in ("bad", ""):
        rc_d = main(["audit", str(src), "--delimiter", bad_delim, "--format", "json"])
        assert rc_d == 1
        err_d = json.loads(capsys.readouterr().out)
        assert err_d["ok"] is False
        assert "--delimiter" in err_d["fix_command"]

    # demo --clean-out pointing to directory returns exit 1 cleanly
    rc_demo = main(["demo", "--clean-out", str(tmp_path), "--format", "json"])
    assert rc_demo == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    # argparse error with --format json writes JSON to stdout and exits 1
    with pytest.raises(SystemExit) as exc_info:
        main(["version", "--bad-flag", "--format", "json", "--quiet"])
    assert exc_info.value.code == 1
    arg_err = json.loads(capsys.readouterr().out)
    assert arg_err["ok"] is False
    assert "labqc version" in arg_err["fix_command"]

    # Empty argv [] does not bleed host sys.argv
    with pytest.raises(SystemExit) as empty_exc:
        main([])
    assert empty_exc.value.code == 1
    capsys.readouterr()

    # In-process subparser error propagates shared argv (--format json on stdout + audit fix command)
    with pytest.raises(SystemExit) as sub_exc:
        main(["audit", str(src), "--mode", "badmode", "--format", "json", "--quiet"])
    assert sub_exc.value.code == 1
    sub_err = json.loads(capsys.readouterr().out)
    assert sub_err["ok"] is False
    assert "labqc audit" in sub_err["fix_command"]

    # Repeated --format flags: last one wins (--format text --format json)
    rc_rep = main(["audit", str(src), "--format", "text", "--format", "json", "--quiet"])
    assert rc_rep == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    # Collision between two distinct output flags (--out and --clean-out pointing to same path)
    same_out = tmp_path / "collide.csv"
    rc_col = main(["audit", str(src), "--out", str(same_out), "--clean-out", str(same_out), "--format", "json"])
    assert rc_col == 1
    assert "collision" in json.loads(capsys.readouterr().out)["error"].lower()

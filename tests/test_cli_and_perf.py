"""End-to-end CLI tests and large-CSV performance benchmarks."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from labqc.cli import main


def test_cli_demo_all_generates_html_csv_and_json(tmp_path: Path) -> None:
    html_p = tmp_path / "demo.html"
    clean_p = tmp_path / "demo_clean.csv"
    json_p = tmp_path / "demo.json"

    rc = main(
        [
            "demo",
            "--scenario",
            "all",
            "--out",
            str(html_p),
            "--clean-out",
            str(clean_p),
            "--json-out",
            str(json_p),
        ]
    )
    assert rc == 0
    assert html_p.exists() and html_p.stat().st_size > 4000
    assert clean_p.exists()
    payload = json.loads(json_p.read_text(encoding="utf-8"))
    assert payload["row_count"] == 18
    assert payload["encoding"] == "utf-8"
    assert payload["critical_count"] >= 5
    col_types = {c["name"]: c["inferred_type"] for c in payload["columns"]}
    assert col_types["sample_id"] == "identifier"
    assert col_types["gene_symbol"] == "gene_symbol"
    codes = {f["code"] for f in payload["findings"]}
    assert "QPCR_NTC_CONTAMINATION" in codes
    assert "Research Use Only (RUO)" in payload["ruo_notice"]


def test_cli_demo_strict_exits_2_on_critical(tmp_path: Path) -> None:
    rc = main(["demo", "--scenario", "all", "--out", str(tmp_path / "strict.html"), "--strict"])
    assert rc == 2


def test_cli_audit_clean_dataset_strict_returns_0(tmp_path: Path) -> None:
    src = tmp_path / "clean_in.csv"
    src.write_text("sample_id,value\nS1,10.1\nS2,10.4\nS3,10.2\nS4,10.5\n", encoding="utf-8")
    rc = main(["audit", str(src), "--out", str(tmp_path / "ok.html"), "--strict"])
    assert rc == 0


def test_cli_missing_input_returns_1(tmp_path: Path) -> None:
    rc = main(["audit", str(tmp_path / "does_not_exist.csv"), "--out", str(tmp_path / "x.html")])
    assert rc == 1


def test_cli_demo_qpcr_and_curve_scenarios(tmp_path: Path) -> None:
    for scen in ("qpcr", "curve"):
        html_p = tmp_path / f"{scen}.html"
        json_p = tmp_path / f"{scen}.json"
        rc = main(["demo", "--scenario", scen, "--out", str(html_p), "--json-out", str(json_p)])
        assert rc == 0
        assert html_p.exists()
        payload = json.loads(json_p.read_text(encoding="utf-8"))
        assert scen in payload["detected_mode"]


def test_cli_audit_explicit_id_batch_and_ja_lang(tmp_path: Path) -> None:
    src = tmp_path / "custom.tsv"
    src.write_text(
        "record_key\tplate_run\tval\n"
        "R1\tP1\t10.0\nR2\tP1\t10.5\nR3\tP2\t30.0\nR4\tP2\t31.0\n",
        encoding="utf-8",
    )
    html_p = tmp_path / "custom.html"
    rc = main(
        [
            "audit",
            str(src),
            "--out",
            str(html_p),
            "--id-col",
            "record_key",
            "--batch-col",
            "plate_run",
            "--lang",
            "ja",
        ]
    )
    assert rc == 0
    assert "LabQC データ品質監査レポート" in html_p.read_text(encoding="utf-8")


def test_cli_version_and_python_m_labqc() -> None:
    assert main(["version"]) == 0
    proc = subprocess.run(
        [sys.executable, "-m", "labqc", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "labqc-cli" in proc.stdout


def test_large_25k_row_csv_audits_quickly(tmp_path: Path) -> None:
    src = tmp_path / "large_25k.csv"
    lines = ["sample_id,gene_symbol,batch,expr_a,expr_b"]
    genes = ["TP53", "BRCA1", "EGFR", "MYC", "GAPDH"]
    for i in range(25000):
        b = "Plate_1" if i % 2 == 0 else "Plate_2"
        g = "1-Mar" if i == 1234 else genes[i % len(genes)]
        lines.append(f"S{i:05d},{g},{b},{10.0 + (i % 50) * 0.1:.2f},{20.0 + (i % 30) * 0.2:.2f}")
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")

    html_p = tmp_path / "large.html"
    t0 = time.perf_counter()
    rc = main(["audit", str(src), "--out", str(html_p)])
    elapsed = time.perf_counter() - t0

    assert rc == 0
    assert elapsed < 5.0, f"25k-row audit took too long: {elapsed:.2f}s"
    assert html_p.exists()

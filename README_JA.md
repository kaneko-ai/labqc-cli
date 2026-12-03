# labqc-cli（日本語版 README）

[English README is here (README.md)](README.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-0F2942.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-1D4E89.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/Runtime%20Dependencies-Zero%20(stdlib%20only)-15803D.svg)](pyproject.toml)
[![MCP Server](https://img.shields.io/badge/MCP-Stdio%20JSON--RPC%202.0-0F2942.svg)](#mcp-サーバーとして利用claude-desktop--cursor)

**実験 CSV / TSV・qPCR・検量線データの品質を自動監査する、完全オフライン・依存ライブラリゼロ・MIT ライセンスの Agent-First CLI 兼 内蔵 MCP サーバーです。**

Python 標準ライブラリのみで動作し（起動 1 秒未満・外部通信ゼロ）、**人間向けの単一 HTML レポート**に加えて、**AI エージェント向けの `--format json` CLI** と **JSON-RPC 2.0 over stdio MCP サーバー（`labqc mcp` / `labqc-mcp`）**、および **`skills/labqc/SKILL.md`** を備えています。

![labqc-cli preview](assets/labqc-preview.svg)

---

## バイオ・実験データ特有の事故をまとめて自動検知

- **Excel の遺伝子名日付化バグ：** `MARCH1` が `1-Mar` / `March-1` / `3月1日`、`SEPT2` が `2-Sep` / `Sept-2`、`DEC1` が `1-Dec`、ID `2310009E13` が `2.31E+13` に自動変換される事故を検知します。
- **単位の混在と桁間違い：** `ng/mL` の列に `0.025 ug/mL` が混ざったり、1,000 倍単位の入力ミスが紛れ込んだりする事故を検知します。
- **qPCR / 検量線の見落とし：** NTC 漏れ（`QPCR_MISSING_NTC`）、NTC 増幅（`Ct < 35`）、Ct 外れ値（`QPCR_CT_OUTLIER`）、レプリケート `SD > 0.5`、検量線の単調性崩れや外挿サンプルを検知します。
- **文字コード・構造の乱れ：** 日本語 Excel の Shift_JIS（CP932）、UTF-8 / UTF-16 BOM、引用符なしの不揃いな列数、重複 `sample_id` を検知します。

---

## クイックスタート（1行インストール ＆ 即時デモ）

```bash
pip install labqc-cli
```

内蔵の合成実験データで今すぐ試す場合：

```bash
# 人間向けレポート（HTML + 安全クリーニングCSV）
labqc demo --lang ja --out demo_report.html --clean-out demo_cleaned.csv

# AIエージェント向け構造化JSON出力（不要なHTMLファイルを生成しません）
labqc audit experiment_results.csv --format json --strict
```

### 決定的な終了コード契約

- `0`: 正常終了（または `--strict` 未指定）
- `1`: 入力ファイル未存在・ディレクトリ指定・引数エラー（エラー時は原因＋修正コマンド例を提示）
- `2`: `--strict` 指定時に `CRITICAL` 問題を 1 件以上検出

---

## MCP サーバーとして利用（Claude Desktop / Cursor）

`labqc mcp`（または `labqc-mcp`）により、外部通信ゼロで以下の 3 ツールを AI エージェントへ提供します：
- `audit_lab_table`（Excel 遺伝子名日付化・単位混在・欠損・外れ値・バッチ偏り検査）
- `audit_qpcr_plate`（NTC 漏れ・NTC 増幅・Ct 外れ値・MIQE SD>0.5 検査）
- `generate_qc_html_report`（単一 HTML レポート＋任意 UTF-8 CSV 出力）

Claude Desktop（`claude_desktop_config.json`）設定例：

```json
{
  "mcpServers": {
    "labqc": {
      "command": "uvx",
      "args": ["--from", "labqc-cli", "labqc-mcp"]
    }
  }
}
```

Cursor（`.cursor/mcp.json`）設定例：

```json
{
  "mcpServers": {
    "labqc": {
      "command": "labqc",
      "args": ["mcp"]
    }
  }
}
```

`SKILL.md` パッケージは [skills/labqc/SKILL.md](skills/labqc/SKILL.md) に同梱されています。

---

## テスト・ビルド

```bash
uv run --with pytest pytest -v
uv build
```

---

## 研究用途専用（RUO）およびライセンス

- **ライセンス:** [MIT License](LICENSE)
- **研究用途専用（RUO）:** 本ツールは研究データの品質確認および統計教育用途専用です。臨床診断、治療判断、患者管理、または規制申請（FDA / IVD / GLP 等）の用途には使用できません。

GUIでフローサイトメトリー・統計・論文図まで完全自動化するデスクトップ版：AutoTool Lab Complete Lab Suite（https://autotool-lab-showcase.kanekiti1125.workers.dev/）

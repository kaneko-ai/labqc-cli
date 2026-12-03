# `labqc-cli` v0.2.0 リリース検証レポート

- **作成日 (JST)**: 2026-12-03
- **対象パッケージ**: `labqc-cli` `v0.2.0`
- **ランタイム依存関係**: 0 件（Python 3.9+ 標準ライブラリのみ・外部通信ゼロ）
- **ブランド方針**: AutoTool Lab（`AutoTool Lab Complete Lab Suite`）で統一

---

## 1. 「足す前に削る」リファクタリング整理サマリー

新機能（Agent-First CLI / MCP サーバー）を追加する前に、既存モジュールの重複と冗長分岐を整理しました。

- **`src/labqc/io_loader.py`**: 未使用の `ENCODING_CANDIDATES` 定数および `decode_bytes` 内の重複 `latin-1` 分岐を削除し、4 箇所に重複していた空テーブル返却処理を `_empty_table()` ヘルパーへ統合しました。また、空白違いの重複ヘッダで `ValueError` が起きないよう 1-based 列位置マップへ修正しました。
- **`src/labqc/stats_checks.py`**: `parse_finite_float` 内のデッド代入を除去してカンマ処理を一本化しました。さらに巨大指数表記（`1e100`〜`1e150`）でオーバーフローや `NaN` を起こさないよう `compute_skew_kurtosis_jb`・`check_batch_effects` を最大偏差スケーリング化し、qPCR の `Undetermined` / `No Ct` がデータ欠損として誤警告されないよう改善しました。
- **`src/labqc/bio_checks.py` ・ `src/labqc/cleaner.py`**: 数式インジェクション判定を `is_formula_injection_cell()` に統合して共有化しました。また `check_standard_curve` の `"od"` 部分一致誤爆や `detect_gene_columns` の数値列誤分類を解消し、日本語ヘッダ `遺伝子` やフル月名・日本語日付（`March-1`, `3月1日`, `3/1`）をカバーしました。
- **`src/labqc/cli.py`**: `audit` と `demo` に重複していた出力・終了コード処理を `_add_common_output_args()` と `_finalize_and_emit()` へ統合しました。

---

## 2. v0.2.0 実装内容

### 2.1 Polars Agent-First CLI 化
- `--help`（トップレベルおよび `audit`, `demo`, `mcp`, `version` サブコマンド）へ **即コピペできる実例 3 本**・**JSON 出力スキーマ概要**・**決定的な終了コード契約（`0`: 正常 / `1`: 入力・引数・衝突エラー / `2`: `--strict` 下で CRITICAL 検出）** を実装しました。
- `AgentArgumentParser` により、引数不備・ファイル不存在・ディレクトリ指定・非1文字 `--delimiter`・入出力上書き衝突・出力同士の衝突すべてに対して **原因とそのまま叩ける修正コマンド（`Fix command:`）** を提示します。
- `--format json`（`--out` 未指定時は不要な HTML ファイルを出力しない設計）と `--quiet`（コンパクト 1 行 JSON またはテキスト非表示）を整備しました。

### 2.2 世界初・完全ローカル実験 QC 用 MCP サーバー（`labqc mcp` / `labqc-mcp`）
- Python 標準ライブラリのみで JSON-RPC 2.0 over stdio（NDJSON および `Content-Length` ヘッダフレーミング、`Content-Type` 先行ヘッダ、バッチ処理、厳格な `-32700` / `-32600` / `-32601` / `-32602` / `-32603` エラー応答）を実装しました。
- **公開ツール 3 種**（厳格 `inputSchema` / `additionalProperties: False` / 上書き衝突ガード付き）:
  1. `audit_lab_table`: Excel 遺伝子名日付化・単位混在・欠損・IQR/MAD 外れ値・バッチ偏り・数式インジェクション検査
  2. `audit_qpcr_plate`: NTC 漏れ（`QPCR_MISSING_NTC`）・NTC コンタミ（`Ct < 35`）・Ct 外れ値（`QPCR_CT_OUTLIER`）・範囲外 Ct・MIQE レプリケート SD (`> 0.5`) 検査
  3. `generate_qc_html_report`: 外部 CDN ゼロ・インライン SVG 付き単一 HTML レポート出力（任意 UTF-8 クリーニング CSV 併出力）
- HTML レポート末尾・MCP `instructions`・README に `AutoTool Lab Complete Lab Suite` への自然な 1 行導線を維持しました。

### 2.3 `SKILL.md` 流通パッケージ ＆ README 整備
- `skills/labqc/SKILL.md`（Claude Code / Cursor / Antigravity / `skills-hub.ai` 準拠フロントマター付き）を作成し、`pyproject.toml` の sdist 対象へ組み込みました。
- `README.md` および `README_JA.md` へ Claude Desktop（`claude_desktop_config.json`）と Cursor（`.cursor/mcp.json`）向けの即コピペ JSON 設定を追加しました。

---

## 3. 検証・ビルド実測結果

| 検証項目 | 実測結果 |
|---|---|
| `uv run --with pytest pytest -v` | **156 passed in 0.87s**（0 failed / 0 skipped、目標 120 件以上を達成） |
| `uv build` | **PASS**（`dist/labqc_cli-0.2.0-py3-none-any.whl` 56,605 bytes / `dist/labqc_cli-0.2.0.tar.gz` 70,925 bytes） |
| 起動速度（`PYTHONPATH=src python3 -m labqc ...`） | `--help`: **0.0747s** / `version --format json`: **0.0392s**（1 秒未満を大幅クリア） |
| 外部通信・依存チェック | `pyproject.toml` `dependencies = []` / AST 検査で `urllib`, `http`, `socket`, `requests` 等の import **0 件** |
| ブランド分離チェック (`test_brand_isolation.py`) | 禁止ワード・個人ローカルパス **0 件** |

---

## 4. 独立検証役による完全ブラインド審査履歴（全 3 ラウンド）

前回の採点や指摘内容を一切渡さず、毎回新規の独立エージェントにより審査を実施しました。

| ラウンド | 審査スコープ | 主な指摘と対処内容 |
|---|---|---|
| **Round 1** | コア・CLI・MCP・配布一式を全面監査 | `1e100`/`1e149` (`n>=8`) の Jarque-Bera オーバーフロー/NaN（CRITICAL）、qPCR レプリケート `DUPLICATE_IDS` 誤爆、`od` 部分一致誤爆、数値 `gene_count` 誤分類、空白含み重複ヘッダ `ValueError`、上書き保護漏れ、空ファイルのスコア `85/B` などを検出し、すべて修正＆回帰テストを追加。 |
| **Round 2** | 修正後コード全体をゼロベース再監査 | CRITICAL 0 件へ到達。`--mode auto` での `gene` 列 qPCR 判定不整合（MAJOR）、サブパーサー in-process `argv` フォールバック、qPCR `Undetermined` 欠損扱い、出力フラグ間パス衝突、`Content-Type` 先行ヘッダ、Python 3.9/3.10 `tomllib` 互換（MINOR 5 件）を検出し、全件修正＆回帰テストを追加。 |
| **Round 3** | 最終リリースゲート審査 | **READY FOR RELEASE（98 / 100、CRITICAL 0・MAJOR 0）**。CLI/MCP の 35/35 満点を確認。残った微小な MINOR（極大/極小比での標準曲線傾き `inf` ガード、日本語ヘッダ `遺伝子` 対応、`README.md` 記述補足）も直後に反映し、全 156 件テスト・`uv build` を再通過させて完了。 |

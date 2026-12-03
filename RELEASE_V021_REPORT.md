# `labqc-cli` v0.2.1 リリース準備・検証レポート

- **作成日 (JST)**: 2026-12-03
- **対象パッケージ**: `labqc-cli` `v0.2.1`
- **公開リポジトリ**: `https://github.com/kaneko-ai/labqc-cli`
- **MCP Server 識別子**: `io.github.kaneko-ai/labqc-mcp`
- **ランタイム依存関係**: 0 件（Python 3.9+ 標準ライブラリのみ・オフライン動作）
- **GitHub Push コミット（本体）**: `faa7f48`（`faa7f486854c259bfa96128785e53c58a4d7604d` / `main`）

---

## 1. 変更ファイル一覧と修正理由（Before / After）

| 対象ファイル | 変更前（Before） | 変更後（After） | 修正理由 |
|---|---|---|---|
| `pyproject.toml` | `version = "0.2.0"`、57〜59行目が旧 404 プレースホルダ URL、`sdist.include` に `/server.json` なし | `version = "0.2.1"`、`Homepage` / `Repository` / `Issues` を実在する `https://github.com/kaneko-ai/labqc-cli` 系 URL へ統一、`sdist.include` に `"/server.json"` を追加 | PyPI メタデータ上のリンク切れ（HTTP 404）解消と、ソース配布物への `server.json` 同梱・バージョン統一のため |
| `src/labqc/__init__.py` | `__version__ = "0.2.0"` | `__version__ = "0.2.1"` | パッケージ実行時バージョン定数を v0.2.1 へ同期 |
| `src/labqc/cli.py` | `--help` スキーマ例内の `"tool_version"` / `version --format json` が `"0.2.0"` | `"tool_version": "0.2.1"` および `"version": "0.2.1"` | CLI ヘルプのスキーマ表示と実際の出力バージョンを一致させるため |
| `README.md` | 164行目の `git clone` が旧 404 プレースホルダ URL | `git clone https://github.com/kaneko-ai/labqc-cli.git` | 初見ユーザーがそのままクローンできるように修正 |
| `CONTRIBUTING.md` | 15行目の `git clone` が旧 404 プレースホルダ URL | `git clone https://github.com/kaneko-ai/labqc-cli.git` | 開発者向けセットアップ手順のリンク切れ解消 |
| `assets/labqc-preview.svg` | 11行目プレビュー表記 `labqc v0.2.0 \| demo_all.csv` | `labqc v0.2.1 \| demo_all.csv` | README 掲載 SVG プレビューのバージョン整合 |
| `CHANGELOG.md` | `[0.2.0]` まで記載 | 先頭に `## [0.2.1] - 2026-12-03` を追加（`server.json` 同梱・URL 修正・v0.2.1 整合） | リリース変更履歴の明文化 |
| `server.json` *(新規)* | リポジトリ内に未配置（`ops/mcp_submissions/autotool_lab_mcp/server.json` の v0.2.0 版のみ） | ルート直下へ配置し、トップレベル `version` と `packages[0].version` を `"0.2.1"` へ更新 | 公式 MCP Registry / Glama 登録用のメタデータマニフェスト同梱のため |
| `uv.lock` | `labqc-cli` エントリ `version = "0.2.0"` | `uv lock` により `version = "0.2.1"` へ更新 | ロックファイルのバージョン同期 |
| `tests/test_cli_agent_first.py` | `version --format json` の期待値が `"0.2.0"` | `"0.2.1"` へ更新 | CLI バージョン契約テストの追従 |
| `tests/test_mcp_server.py` | `initialize` 応答の期待値が `"0.2.0"`、`server.json` 検証なし | `"0.2.1"` へ更新し、`test_server_json_manifest_and_version_parity()` を追加 | MCP サーバーおよび `server.json` スキーマ・バージョン一致の自動検証を追加 |
| `tests/test_brand_isolation.py` | 公式 `labqc-cli` / `labqc-mcp` URL とパターンが競合、旧 404 URL 再混入チェックなし | 公式 `labqc-cli` / `labqc-mcp` のみ許可し他パターンはブロックする正規表現へ厳密化＋`test_zero_broken_404_repository_urls()` 追加 | ブランド分離と 404 URL ゼロ件を回帰テストで継続保証するため |

※ 本コミット（`faa7f48`）では、作業ツリーに残っていた v0.2.0 機能一式（Agent-First CLI、組み込み MCP サーバー `src/labqc/mcp_server.py`、`skills/labqc/SKILL.md`、境界ファズテスト、v0.2.0 リリースレポート等）もあわせて `main` へ統合・Push しました。コピー元（`ops/mcp_submissions/autotool_lab_mcp/server.json`）など対象外ファイルは一切変更していません。

---

## 2. 全コマンドの実測結果

| 検証項目 | 実行コマンド | 実測結果 |
|---|---|---|
| ロックファイル更新 | `~/.local/bin/uv lock` | **PASS**（`Resolved 14 packages in 491ms` / `Updated labqc-cli v0.2.0 -> v0.2.1`） |
| 全自動テスト（ブランド分離・404 URL 検査・MCP・CLI 含む） | `~/.local/bin/uv run --with pytest pytest -v` | **162 passed in 0.95s**（0 failed / 0 skipped、160件以上基準を達成） |
| 公式 MCP Schema 検証 | `jsonschema.validate` 対 `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json` | **MCP_SCHEMA_VALIDATE: PASS**（構造・必須キーエラー 0 件） |
| リポジトリ内 404 URL 走査 | `grep -rn`（旧 404 プレースホルダ文字列検索） | **0 件**（`test_zero_broken_404_repository_urls` でも PASS） |
| 公開リポジトリ疎通確認 | `curl -sI -o /dev/null -w "%{http_code}\n" https://github.com/kaneko-ai/labqc-cli` | **HTTP 200** |
| ブランド分離・ゼロ依存チェック | `tests/test_brand_isolation.py` | **PASS**（禁止語 0 件、`pyproject.toml` `dependencies = []`、`MIT` ライセンス確認） |
| クリーンビルド | `rm -rf dist/ && ~/.local/bin/uv build` | **PASS**（下記 2 ファイルを生成） |
| └ Wheel 成果物 | `dist/labqc_cli-0.2.1-py3-none-any.whl` | **60,487 bytes**（17 ファイル、`METADATA` 内 `Version: 0.2.1`・全 `Project-URL` 更新済み） |
| └ Sdist 成果物 | `dist/labqc_cli-0.2.1.tar.gz` | **80,082 bytes**（`labqc_cli-0.2.1/server.json` および `skills/labqc/SKILL.md` 同梱を確認） |
| 独立検証サブエージェント監査 | `Independent v0.2.1 Release Verifier` による第三者検証 | **READY_FOR_PUSH**（全 5 項目 PASS、`pytest` **162 passed in 0.91s** 再確認） |
| GitHub Push | `git push origin main` | **PASS**（`d5f1b6a..faa7f48 main -> main`） |

---

## 3. 残課題

- **PyPI への v0.2.1 公開（手動実行待ち）**: ルールに従い `uv publish` は未実行です。下の 1 行コマンドを実行すると `dist/` の v0.2.1 パッケージが PyPI へ公開されます。
- **Glama / 公式 MCP Registry への登録**: PyPI 公開後に実施します（下の導線を参照）。

---

## 4. PyPI v0.2.1 公開の 1 行コマンド（そのままコピペ用）

ターミナルに以下の 1 行をそのまま貼り付けて実行してください（`dist/` にはビルド済みの `0.2.1` wheel と sdist だけが入っています）。

```bash
cd ~/auto-income/oss-trojan-cli && ~/.local/bin/uv publish
```

※ 環境変数やプロファイルで `uv` に PATH が通っている場合は、こちらでも同じです：

```bash
cd ~/auto-income/oss-trojan-cli && uv publish
```

---

## 5. 次に進める Glama 登録への導線

PyPI への `v0.2.1` 公開が完了し、`pip install labqc-cli==0.2.1` / `uvx labqc-cli` が PyPI から取得できるようになったあと、以下の順で登録を進めてください。

1. **Glama サーバーディレクトリへ送信**
   - 登録ページ: `https://glama.ai/mcp/servers`（`Submit Server` / `Add Server`）
   - 送信する GitHub リポジトリ URL: `https://github.com/kaneko-ai/labqc-cli`
   - リポジトリ直下に `server.json`（`io.github.kaneko-ai/labqc-mcp`・`version: "0.2.1"`・`runtimeHint: "uvx"`）が Push 済みのため、リポジトリメタデータと起動手順が自動認識されやすくなっています。
2. **公式 MCP Registry 公開（任意・同時進行可）**
   - `server.json` が公式スキーマ（`2025-12-11`）に準拠済みのため、`mcp-publisher` CLI を使う場合もそのまま `server.json` を検証・公開に利用できます。
3. **公開後の疎通スモークテスト（1コマンド確認）**
   - PyPI 反映数分後に手元で確認する場合：
     ```bash
     uvx --from labqc-cli==0.2.1 labqc version --format json
     ```

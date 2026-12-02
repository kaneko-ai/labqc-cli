# labqc-cli（日本語版 README）

[English README is here (README.md)](README.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-0F2942.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-1D4E89.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/Runtime%20Dependencies-Zero%20(stdlib%20only)-15803D.svg)](pyproject.toml)

**実験 CSV / TSV・qPCR・検量線データの品質を一瞬で自動監査する、完全オフライン・依存ライブラリゼロ・MIT ライセンスの Python CLI ツールです。**

Python 標準ライブラリのみで動作し、外部 CDN を一切含まない単一 HTML レポート（SVG グラフ付き）・JSON サマリー・安全クリーニング済み UTF-8 CSV をローカル環境だけで出力します。

![labqc-cli preview](assets/labqc-preview.svg)

---

## バイオ・実験データ特有の事故をまとめて自動検知

研究現場で表データを受け取ると、解析の前段階で次のような事故が頻繁に起きます。

- **Excel の遺伝子名日付化バグ：** `MARCH1` が `1-Mar`、`SEPT2` が `2-Sep`、`DEC1` が `1-Dec`、ID `2310009E13` が `2.31E+13` に自動変換されてしまう。
- **単位の混在と桁間違い：** `ng/mL` の列に `0.025 ug/mL` が混ざったり、1,000 倍単位の入力ミスが紛れ込んだりする。
- **qPCR / 検量線の見落とし：** NTC（陰性対照）の増幅（`Ct < 35`）、テクニカルレプリケートの `SD > 0.5`、検量線の単調性崩れや外挿サンプル。
- **文字コード・構造の乱れ：** 日本語 Excel の Shift_JIS（CP932）、UTF-8 BOM、引用符なしの不揃いな列数、重複 `sample_id`。
- **クラウド送信の制限：** 未発表データや患者コホートを外部の Web チェックサービスへアップロードできない。

`labqc` は手元の端末内だけで完結するため、機密データを外に出さずに数ミリ秒〜数秒で監査を完了できます。

---

## クイックスタート（1行インストール ＆ 即時デモ）

```bash
pip install labqc-cli
```

内蔵の合成実験データで今すぐ試す場合は、次の 1 行を実行します。

```bash
labqc demo --lang ja --out demo_report.html --clean-out demo_cleaned.csv
```

手元の CSV / TSV を監査する場合：

```bash
labqc audit experiment_results.csv --lang ja --out qc_report.html --clean-out experiment_clean.csv
```

---

## 主な検知項目とクリーニング挙動

| 検出対象 | 自動監査の内容 | `--clean-out` での安全な処理 |
|---|---|---|
| Excel 遺伝子名日付化 (`1-Mar`, `2-Sep`, `2.31E+13`) | **CRITICAL** として検知し、元の遺伝子シンボル候補（`MARCH1/MARCHF1` 等）を提示 | **勝手に書き換えず元値を保持**し、`labqc_flags` 列へ警告を記録 |
| 単位の混在 (`ng/mL` と `ug/mL` 等) | **CRITICAL** として検知（濃度・モル濃度・質量・体積・時間に対応） | 多数派の単位（例：`ng/mL`）へ数値換算して統一 |
| 欠損プレースホルダ・Excel エラー (`NA`, `#DIV/0!`, `NaN`, `Inf`) | 非有限値や数式エラーを個別警告 | 欠損トークンを空文字 `""` に正規化 |
| バッチ偏り (`Plate_1` vs `Plate_2`) | 一元配置分散分析（$F$, $\eta^2$）＋ Kruskal–Wallis 検定で偏りを警告 | HTML 内にバッチ比較 SVG チャートを出力 |
| 外れ値・正規性（IQR / Modified Z-score / Jarque–Bera） | 外れ値数・歪度・正規性 p 値を算出（`MAD = 0` 時も安全処理） | ヒストグラム SVG に中央値・IQR 境界線を描画 |
| スプレッドシート数式インジェクション (`=`, `+`, `-`, `@`) | 危険な先頭記号を警告 | `--neutralize-formulas` 指定時に先頭 `'` で無害化 |
| 文字コード（UTF-8 BOM / Shift_JIS CP932 / Latin-1） | 自動判別し、文字化けがあれば `CRITICAL` 警告 | 移植性の高い UTF-8 CSV として出力 |

---

## CI パイプラインでの利用（`--strict`）

`CRITICAL` な問題が 1 件でも検出された場合に終了コード `2` を返すため、研究用データリポジトリの自動チェックにも組み込めます。

```bash
labqc audit data/assay_plate.tsv --out artifacts/qc.html --strict
```

---

## テストの実行

```bash
uv run --with pytest pytest -v
```

---

## 研究用途専用（RUO）およびライセンス

- **ライセンス:** [MIT License](LICENSE)
- **研究用途専用（RUO）:** 本ツールは研究データの品質確認および統計教育用途専用です。臨床診断、治療判断、患者管理、または規制申請（FDA / IVD / GLP 等）の用途には使用できません。

GUIでフローサイトメトリー・統計・論文図まで完全自動化するデスクトップ版：AutoTool Lab（https://autotool-lab-showcase.kanekiti1125.workers.dev/）

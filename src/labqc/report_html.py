"""Swiss/Nature-styled single-file HTML report renderer with pure inline SVG charts (zero CDNs)."""

from __future__ import annotations

import html
import math
from typing import Dict, List, Sequence

from .models import AuditReport, BatchEffectResult, ColumnProfile, CurveResult

UI_STRINGS: Dict[str, Dict[str, str]] = {
    "en": {
        "title": "LabQC Dataset Audit Report",
        "subtitle": "Offline Reproducibility & Wet-Lab Data Integrity Check",
        "score_label": "Quality Score",
        "rows": "Rows",
        "cols": "Columns",
        "encoding": "Encoding",
        "mode": "Audit Mode",
        "critical": "Critical",
        "warning": "Warning",
        "info": "Info",
        "checklist_title": "Prioritized Remediation Checklist",
        "no_findings": "No issues detected. Dataset passed all structural, statistical, and wet-lab checks.",
        "gene_alert_title": "Excel Gene-Name & Accession Corruption Alerts",
        "gene_col": "Column",
        "gene_row": "Row",
        "gene_obs": "Observed Value",
        "gene_type": "Pattern",
        "gene_sug": "Likely Original HGNC/MGI Symbol(s)",
        "missing_chart_title": "Missingness Profile by Column",
        "hist_title": "Numeric Column Distributions (Median & IQR Fences)",
        "batch_title": "Batch Effect Screening",
        "curve_title": "Calibration / Standard Curve Diagnostics",
        "qpcr_title": "qPCR MIQE Diagnostics",
        "col_table_title": "Column Statistical Summary",
        "clean_title": "Safe CSV Cleaning Log",
        "footer_ruo": "Research Use Only (RUO): Not intended for clinical diagnosis, treatment decisions, or FDA/IVD/GLP submissions.",
        "footer_credit": "Need a local desktop GUI for flow cytometry, statistics, and publication-ready figures? AutoTool Lab Complete Lab Suite",
    },
    "ja": {
        "title": "LabQC データ品質監査レポート",
        "subtitle": "完全オフライン再現性・実験データ整合性チェック",
        "score_label": "品質スコア",
        "rows": "行数",
        "cols": "列数",
        "encoding": "文字コード",
        "mode": "監査モード",
        "critical": "重大 (Critical)",
        "warning": "警告 (Warning)",
        "info": "参考 (Info)",
        "checklist_title": "優先度別・修正チェックリスト",
        "no_findings": "問題は検出されませんでした。構造・統計・バイオ固有チェックをすべて通過しています。",
        "gene_alert_title": "Excel 遺伝子名・ID 日付化バグ検知一覧",
        "gene_col": "列名",
        "gene_row": "行番号",
        "gene_obs": "検出値",
        "gene_type": "変換パターン",
        "gene_sug": "推定される元の遺伝子シンボル候補",
        "missing_chart_title": "列別の欠損率チャート",
        "hist_title": "数値列の分布ヒストグラム（中央値・IQR 外れ値境界）",
        "batch_title": "バッチ偏り（Batch Effect）検査",
        "curve_title": "検量線（Standard Curve）線形性・外挿診断",
        "qpcr_title": "qPCR MIQE 品質診断",
        "col_table_title": "列別 統計サマリー",
        "clean_title": "安全クリーニング実行ログ",
        "footer_ruo": "研究用途専用（RUO）：臨床診断、治療判断、または規制申請用途には使用できません。",
        "footer_credit": "GUIでフローサイトメトリー・統計・論文図まで完全自動化するデスクトップ版：AutoTool Lab Complete Lab Suite",
    },
}


def _esc(val: object) -> str:
    """Strictly HTML-escape any value for safe HTML and SVG interpolation."""
    return html.escape(str(val), quote=True)


def _fmt_num(val: object, digits: int = 3) -> str:
    """Format optional float cleanly without crashing."""
    if val is None:
        return "—"
    if isinstance(val, float):
        if abs(val) >= 10000 or (0 < abs(val) < 0.001):
            return f"{val:.3e}"
        return f"{val:.{digits}g}"
    return str(val)


def _render_missingness_svg(columns: Sequence[ColumnProfile]) -> str:
    """Render a clean Swiss-style horizontal SVG bar chart of column missing rates."""
    if not columns:
        return ""
    shown = list(columns[:24])
    row_h = 26
    pad_top = 18
    pad_bottom = 18
    left_w = 175
    bar_max_w = 340
    total_w = left_w + bar_max_w + 90
    total_h = pad_top + pad_bottom + len(shown) * row_h

    bars: List[str] = []
    for idx, col in enumerate(shown):
        y = pad_top + idx * row_h
        pct = max(0.0, min(1.0, col.missing_rate))
        w = max(2.0, pct * bar_max_w) if pct > 0 else 0.0
        color = "#C0392B" if pct >= 0.30 else ("#D97706" if pct >= 0.05 else "#2B6CB0")
        label = col.name if len(col.name) <= 22 else col.name[:20] + ".."
        bars.append(
            f'<text x="{left_w - 10}" y="{y + 15}" text-anchor="end" font-size="11" fill="#1E293B" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{_esc(label)}</text>'
            f'<rect x="{left_w}" y="{y + 4}" width="{bar_max_w}" height="14" rx="2" fill="#F1F5F9" />'
            f'<rect x="{left_w}" y="{y + 4}" width="{w:.1f}" height="14" rx="2" fill="{color}" />'
            f'<text x="{left_w + bar_max_w + 8}" y="{y + 15}" font-size="11" fill="#334155" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{pct * 100:.1f}% ({col.missing_count})</text>'
        )

    return (
        f'<svg viewBox="0 0 {total_w} {total_h}" width="100%" style="max-width:{total_w}px;height:auto;display:block;" '
        'role="img" aria-label="Column missingness bar chart">'
        + "".join(bars)
        + "</svg>"
    )


def _render_histogram_svg(col: ColumnProfile) -> str:
    """Render an inline SVG histogram with median marker and IQR outlier fences."""
    vals = col.values
    if len(vals) < 2:
        return ""

    min_v = min(vals)
    max_v = max(vals)
    w, h = 320, 150
    pl, pr, pt, pb = 34, 14, 18, 28
    plot_w = w - pl - pr
    plot_h = h - pt - pb

    if abs(max_v - min_v) <= 1e-18:
        # Constant column
        return (
            f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px;height:auto;" role="img" aria-label="Histogram for {_esc(col.name)}">'
            f'<rect x="{pl + plot_w * 0.42:.1f}" y="{pt + 10}" width="{plot_w * 0.16:.1f}" height="{plot_h - 10}" fill="#0F2942" rx="2"/>'
            f'<line x1="{pl}" y1="{pt + plot_h}" x2="{w - pr}" y2="{pt + plot_h}" stroke="#CBD5E1" stroke-width="1"/>'
            f'<text x="{w / 2:.1f}" y="{h - 8}" text-anchor="middle" font-size="10" fill="#475569">Constant: {_esc(_fmt_num(min_v))}</text>'
            "</svg>"
        )

    bins = min(14, max(6, int(math.sqrt(len(vals)))))
    span = max_v - min_v
    counts = [0] * bins
    for v in vals:
        idx = int(((v - min_v) / span) * bins)
        if idx >= bins:
            idx = bins - 1
        counts[idx] += 1
    max_c = max(counts) or 1
    bar_w = plot_w / bins

    parts: List[str] = [
        f'<line x1="{pl}" y1="{pt + plot_h}" x2="{w - pr}" y2="{pt + plot_h}" stroke="#94A3B8" stroke-width="1"/>',
        f'<line x1="{pl}" y1="{pt}" x2="{pl}" y2="{pt + plot_h}" stroke="#CBD5E1" stroke-width="1"/>',
    ]

    for i, c in enumerate(counts):
        bh = (c / max_c) * (plot_h - 6)
        bx = pl + i * bar_w + 1
        by = pt + plot_h - bh
        parts.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(1.5, bar_w - 2):.1f}" height="{bh:.1f}" fill="#1D4E89" opacity="0.88" rx="1"/>'
        )

    def x_pos(val: float) -> float:
        return pl + ((val - min_v) / span) * plot_w

    # Median solid crimson line, IQR fences dashed amber
    if col.median is not None:
        mx = x_pos(col.median)
        parts.append(
            f'<line x1="{mx:.1f}" y1="{pt}" x2="{mx:.1f}" y2="{pt + plot_h}" stroke="#B91C1C" stroke-width="1.5"/>'
        )
    for fence in (col.iqr_lower_fence, col.iqr_upper_fence):
        if fence is not None and min_v <= fence <= max_v:
            fx = x_pos(fence)
            parts.append(
                f'<line x1="{fx:.1f}" y1="{pt}" x2="{fx:.1f}" y2="{pt + plot_h}" stroke="#D97706" stroke-width="1.2" stroke-dasharray="3,2"/>'
            )

    parts.append(f'<text x="{pl}" y="{h - 8}" font-size="9.5" fill="#475569">{_esc(_fmt_num(min_v))}</text>')
    parts.append(
        f'<text x="{w - pr}" y="{h - 8}" text-anchor="end" font-size="9.5" fill="#475569">{_esc(_fmt_num(max_v))}</text>'
    )
    parts.append(f'<text x="{pl - 4}" y="{pt + 8}" text-anchor="end" font-size="9" fill="#64748B">{max_c}</text>')

    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px;height:auto;" '
        f'role="img" aria-label="Distribution of {_esc(col.name)}">'
        + "".join(parts)
        + "</svg>"
    )


def _render_batch_svg(batch: BatchEffectResult) -> str:
    """Render SVG comparing batch means/medians side by side."""
    groups = batch.groups[:12]
    if not groups:
        return ""
    vals = [g.median for g in groups if g.median is not None]
    if not vals:
        return ""
    min_v = min(0.0, min(vals))
    max_v = max(vals)
    span = max(max_v - min_v, 1e-9)

    w = 460
    row_h = 26
    h = 24 + len(groups) * row_h
    pl, pr = 120, 90
    bw = w - pl - pr

    parts: List[str] = []
    for idx, g in enumerate(groups):
        y = 14 + idx * row_h
        med = g.median or 0.0
        bar_len = max(3.0, ((med - min_v) / span) * bw)
        color = "#B91C1C" if batch.flagged else "#1D4E89"
        lbl = g.batch if len(g.batch) <= 15 else g.batch[:13] + ".."
        parts.append(
            f'<text x="{pl - 8}" y="{y + 14}" text-anchor="end" font-size="11" fill="#1E293B">{_esc(lbl)}</text>'
            f'<rect x="{pl}" y="{y + 4}" width="{bar_len:.1f}" height="13" rx="2" fill="{color}" opacity="0.85"/>'
            f'<text x="{pl + bar_len + 6:.1f}" y="{y + 14}" font-size="10.5" fill="#334155">med={_esc(_fmt_num(med))} (n={g.n})</text>'
        )

    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px;height:auto;" '
        f'role="img" aria-label="Batch comparison for {_esc(batch.metric_column)}">'
        + "".join(parts)
        + "</svg>"
    )


def _render_curve_svg(curve: CurveResult) -> str:
    """Render scatter + OLS fit line SVG for calibration curve diagnostics."""
    pts = curve.std_points_xy
    if len(pts) < 3:
        return ""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    dx = max(max_x - min_x, 1e-9)
    dy = max(max_y - min_y, 1e-9)

    w, h = 420, 220
    pl, pr, pt, pb = 48, 20, 18, 34
    pw, ph = w - pl - pr, h - pt - pb

    def tx(x: float) -> float:
        return pl + ((x - min_x) / dx) * pw

    def ty(y: float) -> float:
        return pt + ph - ((y - min_y) / dy) * ph

    elems: List[str] = [
        f'<line x1="{pl}" y1="{pt + ph}" x2="{w - pr}" y2="{pt + ph}" stroke="#64748B" stroke-width="1.2"/>',
        f'<line x1="{pl}" y1="{pt}" x2="{pl}" y2="{pt + ph}" stroke="#64748B" stroke-width="1.2"/>',
    ]

    if curve.slope is not None and curve.intercept is not None:
        y1 = curve.slope * min_x + curve.intercept
        y2 = curve.slope * max_x + curve.intercept
        elems.append(
            f'<line x1="{tx(min_x):.1f}" y1="{ty(y1):.1f}" x2="{tx(max_x):.1f}" y2="{ty(y2):.1f}" '
            'stroke="#B91C1C" stroke-width="1.8" stroke-dasharray="4,2"/>'
        )

    for x, y in pts:
        elems.append(f'<circle cx="{tx(x):.1f}" cy="{ty(y):.1f}" r="3.5" fill="#0F2942"/>')

    elems.append(
        f'<text x="{w / 2:.1f}" y="{h - 8}" text-anchor="middle" font-size="10.5" fill="#334155">'
        f'{_esc(curve.conc_column)} (R² = {_esc(_fmt_num(curve.r_squared, 4))})</text>'
    )
    elems.append(
        f'<text x="{pl - 6}" y="{pt + 8}" text-anchor="end" font-size="9.5" fill="#475569">{_esc(_fmt_num(max_y))}</text>'
    )
    elems.append(
        f'<text x="{pl - 6}" y="{pt + ph}" text-anchor="end" font-size="9.5" fill="#475569">{_esc(_fmt_num(min_y))}</text>'
    )

    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px;height:auto;" '
        'role="img" aria-label="Calibration standard curve scatter plot">'
        + "".join(elems)
        + "</svg>"
    )


def render_html_report(report: AuditReport, lang: str = "en") -> str:
    """Render a self-contained single-file Swiss/Nature HTML audit report."""
    tr = UI_STRINGS.get(lang, UI_STRINGS["en"])
    score_color = "#15803D" if report.score >= 85 else ("#B45309" if report.score >= 65 else "#B91C1C")
    ring_circ = 2 * math.pi * 34
    ring_offset = ring_circ * (1.0 - max(0, min(100, report.score)) / 100.0)

    # Checklist HTML
    if not report.findings:
        checklist_html = f'<p class="empty-ok">{_esc(tr["no_findings"])}</p>'
    else:
        items: List[str] = []
        for f in report.findings:
            badge_cls = f"badge-{f.severity.lower()}"
            ex_html = (
                '<div class="examples"><code>' + "</code> <code>".join(_esc(e) for e in f.examples) + "</code></div>"
                if f.examples
                else ""
            )
            items.append(
                f"""<div class="finding-card finding-{f.severity.lower()}">
  <div class="finding-head">
    <span class="badge {badge_cls}">{_esc(f.severity)}</span>
    <span class="finding-col">{_esc(f.column)}</span>
    <strong class="finding-title">{_esc(f.title)}</strong>
    <span class="finding-code">{_esc(f.code)}</span>
  </div>
  <p class="finding-detail">{_esc(f.detail)}</p>
  <p class="finding-fix"><strong>Fix:</strong> {_esc(f.remediation)}</p>
  {ex_html}
</div>"""
            )
        checklist_html = "\n".join(items)

    # Gene-date table
    gene_html = ""
    if report.gene_date_hits:
        rows_html = "\n".join(
            f"<tr><td>{_esc(h.column)}</td><td class='num'>{h.row_number}</td>"
            f"<td><code>{_esc(h.observed)}</code></td><td>{_esc(h.corruption_type)}</td>"
            f"<td><strong>{_esc(', '.join(h.suggested_symbols) if h.suggested_symbols else 'Check accession / serial format')}</strong></td></tr>"
            for h in report.gene_date_hits[:50]
        )
        gene_html = f"""<section class="panel">
  <h2>{_esc(tr["gene_alert_title"])}</h2>
  <div class="table-wrap">
    <table>
      <thead><tr><th>{_esc(tr["gene_col"])}</th><th>{_esc(tr["gene_row"])}</th><th>{_esc(tr["gene_obs"])}</th><th>{_esc(tr["gene_type"])}</th><th>{_esc(tr["gene_sug"])}</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>
</section>"""

    # Numeric histograms
    num_cols = [c for c in report.columns if c.inferred_type == "numeric" and len(c.values) >= 2]
    hist_html = ""
    if num_cols:
        cards = []
        for c in num_cols[:8]:
            svg = _render_histogram_svg(c)
            cards.append(
                f"""<div class="hist-card">
  <div class="hist-title">{_esc(c.name)}</div>
  <div class="hist-meta">n={c.numeric_count} | med={_esc(_fmt_num(c.median))} | IQR={_esc(_fmt_num(c.iqr))} | outliers={c.iqr_outlier_count}/{c.mad_outlier_count}</div>
  {svg}
</div>"""
            )
        hist_html = f"""<section class="panel">
  <h2>{_esc(tr["hist_title"])}</h2>
  <p class="caption">Crimson solid line = median; amber dashed lines = 1.5x IQR fences (where inside data range).</p>
  <div class="hist-grid">{"".join(cards)}</div>
</section>"""

    # Batch section
    batch_html = ""
    if report.batch_effects:
        b_cards = []
        for b in report.batch_effects[:6]:
            status = "FLAGGED" if b.flagged else "OK"
            b_cards.append(
                f"""<div class="subpanel">
  <div class="subhead"><strong>{_esc(b.metric_column)}</strong> vs <code>{_esc(b.batch_column)}</code> — <span class="badge {'badge-warning' if b.flagged else 'badge-info'}">{status}</span> (F={_esc(_fmt_num(b.anova_f))}, eta^2={_esc(_fmt_num(b.eta_squared))}, KW p={_esc(_fmt_num(b.kruskal_p))})</div>
  {_render_batch_svg(b)}
</div>"""
            )
        batch_html = f'<section class="panel"><h2>{_esc(tr["batch_title"])}</h2>{"".join(b_cards)}</section>'

    # Curve section
    curve_html = ""
    if report.curve_result is not None:
        cr = report.curve_result
        curve_html = f"""<section class="panel">
  <h2>{_esc(tr["curve_title"])}</h2>
  <div class="two-col">
    <div>
      <p><strong>{_esc(cr.signal_column)}</strong> vs <strong>{_esc(cr.conc_column)}</strong> ({cr.standard_points} standards, {cr.unknown_count} unknowns)</p>
      <ul class="clean-list">
        <li>R²: <strong>{_esc(_fmt_num(cr.r_squared, 5))}</strong></li>
        <li>Slope / Intercept: {_esc(_fmt_num(cr.slope, 4))} / {_esc(_fmt_num(cr.intercept, 4))}</li>
        <li>Monotonic standard means: <strong>{"Yes" if cr.monotonic else "No"}</strong></li>
        <li>Extrapolated unknowns: <strong>{cr.extrapolated_count}</strong> | Negative signals: <strong>{cr.negative_signal_count}</strong></li>
      </ul>
    </div>
    <div>{_render_curve_svg(cr)}</div>
  </div>
</section>"""

    # qPCR section
    qpcr_html = ""
    if report.qpcr_summary is not None:
        qs = report.qpcr_summary
        qpcr_html = f"""<section class="panel">
  <h2>{_esc(tr["qpcr_title"])}</h2>
  <div class="kpi-mini">
    <div><span>Ct Column</span><strong>{_esc(qs.ct_column)}</strong></div>
    <div><span>Valid / Total</span><strong>{qs.valid_ct_count} / {qs.total_wells}</strong></div>
    <div><span>Undetermined</span><strong>{qs.undetermined_count}</strong></div>
    <div><span>Replicate SD &gt; 0.5</span><strong>{len(qs.high_sd_groups)} / {qs.replicate_groups_checked}</strong></div>
    <div><span>NTC Amplified (&lt;35)</span><strong>{len(qs.ntc_amplified_rows)}</strong></div>
  </div>
</section>"""

    # Column summary table
    col_rows = []
    for c in report.columns:
        col_rows.append(
            f"<tr><td><strong>{_esc(c.name)}</strong></td><td>{_esc(c.inferred_type)}</td>"
            f"<td class='num'>{c.missing_count} ({c.missing_rate * 100:.1f}%)</td>"
            f"<td class='num'>{c.unique_count}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.mean))}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.sd))}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.median))}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.iqr))}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.skewness, 2))}</td>"
            f"<td class='num'>{_esc(_fmt_num(c.jarque_bera_p, 3))}</td>"
            f"<td class='num'>{c.iqr_outlier_count} / {c.mad_outlier_count}</td></tr>"
        )

    # Clean summary section
    clean_html = ""
    if report.clean_result is not None:
        cl = report.clean_result
        acts = "".join(f"<li>{_esc(a)}</li>" for a in cl.actions)
        clean_html = f"""<section class="panel">
  <h2>{_esc(tr["clean_title"])}</h2>
  <p>Output: <code>{_esc(cl.output_path)}</code> ({cl.rows_written} rows, {cl.flagged_rows} flagged in <code>labqc_flags</code>)</p>
  <ul class="clean-list">{acts}</ul>
</section>"""

    return f"""<!DOCTYPE html>
<html lang="{_esc(lang)}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:;">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(tr["title"])} — {_esc(report.input_name)}</title>
<style>
  :root {{
    --navy: #0F2942;
    --slate: #334155;
    --muted: #64748B;
    --line: #CBD5E1;
    --bg: #F8FAFC;
    --card: #FFFFFF;
    --crit: #B91C1C;
    --warn: #B45309;
    --info: #1D4E89;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px 16px 40px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    background: var(--bg);
    color: #0F172A;
    line-height: 1.5;
    font-size: 14px;
  }}
  .container {{ max-width: 1120px; margin: 0 auto; }}
  .hero {{
    background: var(--card);
    border: 1px solid var(--line);
    border-top: 4px solid var(--navy);
    border-radius: 6px;
    padding: 20px 24px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 20px;
    margin-bottom: 16px;
  }}
  .eyebrow {{
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--info);
    font-weight: 700;
  }}
  h1 {{ margin: 4px 0 6px; font-size: 22px; color: var(--navy); }}
  .meta {{ font-size: 12px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .score-box {{ display: flex; align-items: center; gap: 14px; }}
  .score-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }}
  .score-grade {{ font-size: 20px; font-weight: 700; color: {score_color}; }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }}
  .kpi {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 12px 14px;
  }}
  .kpi span {{ display: block; font-size: 11px; color: var(--muted); text-transform: uppercase; }}
  .kpi strong {{ font-size: 18px; color: var(--navy); }}
  .kpi-crit strong {{ color: var(--crit); }}
  .kpi-warn strong {{ color: var(--warn); }}
  .panel {{
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 18px 22px;
    margin-bottom: 16px;
  }}
  h2 {{
    margin: 0 0 12px;
    font-size: 16px;
    color: var(--navy);
    border-bottom: 1px solid #E2E8F0;
    padding-bottom: 6px;
  }}
  .finding-card {{
    border: 1px solid #E2E8F0;
    border-left: 4px solid var(--info);
    border-radius: 4px;
    padding: 10px 14px;
    margin-bottom: 10px;
    background: #FCFDFE;
  }}
  .finding-critical {{ border-left-color: var(--crit); background: #FEF2F2; }}
  .finding-warning {{ border-left-color: var(--warn); background: #FFFBEB; }}
  .finding-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 4px; }}
  .badge {{
    display: inline-block;
    padding: 1px 7px;
    border-radius: 3px;
    font-size: 11px;
    font-weight: 700;
    color: #FFF;
  }}
  .badge-critical {{ background: var(--crit); }}
  .badge-warning {{ background: var(--warn); }}
  .badge-info {{ background: var(--info); }}
  .finding-col {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px;
    background: #E2E8F0;
    padding: 1px 6px;
    border-radius: 3px;
  }}
  .finding-code {{ margin-left: auto; font-size: 11px; color: var(--muted); font-family: ui-monospace, monospace; }}
  .finding-detail, .finding-fix {{ margin: 4px 0; font-size: 13px; color: #1E293B; }}
  .examples {{ margin-top: 6px; display: flex; flex-wrap: wrap; gap: 6px; }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px;
    background: #F1F5F9;
    padding: 1px 5px;
    border-radius: 3px;
  }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th, td {{ padding: 7px 9px; border-bottom: 1px solid #E2E8F0; text-align: left; }}
  th {{ border-top: 2px solid var(--navy); border-bottom: 1.5px solid var(--navy); color: var(--navy); font-weight: 600; }}
  td.num {{ text-align: right; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .hist-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }}
  .hist-card {{ border: 1px solid #E2E8F0; border-radius: 5px; padding: 10px 12px; background: #FFF; }}
  .hist-title {{ font-weight: 700; color: var(--navy); font-size: 13px; }}
  .hist-meta {{ font-size: 11px; color: var(--muted); margin-bottom: 6px; font-family: ui-monospace, monospace; }}
  .caption {{ font-size: 12px; color: var(--muted); margin: 0 0 10px; }}
  .two-col {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; align-items: center; }}
  .subpanel {{ margin-bottom: 14px; }}
  .subhead {{ margin-bottom: 6px; font-size: 13px; }}
  .kpi-mini {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }}
  .kpi-mini div {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 4px; padding: 10px; }}
  .kpi-mini span {{ display: block; font-size: 11px; color: var(--muted); }}
  .kpi-mini strong {{ font-size: 15px; color: var(--navy); }}
  .clean-list {{ margin: 6px 0 0 18px; padding: 0; }}
  .empty-ok {{ color: #15803D; font-weight: 600; margin: 0; }}
  footer {{
    margin-top: 20px;
    padding-top: 12px;
    border-top: 1px solid var(--line);
    font-size: 12px;
    color: var(--muted);
  }}
  footer a {{ color: var(--info); text-decoration: none; }}
  footer a:hover {{ text-decoration: underline; }}
  @media print {{
    body {{ background: #FFF; padding: 0; }}
    .panel, .hero {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="container">
  <header class="hero">
    <div>
      <div class="eyebrow">labqc-cli v{_esc(report.tool_version)} · {_esc(tr["subtitle"])}</div>
      <h1>{_esc(tr["title"])}: {_esc(report.input_name)}</h1>
      <div class="meta">SHA-256: {_esc(report.sha256[:16])}… | UTC: {_esc(report.timestamp_iso)} | Delimiter: '{_esc(report.delimiter)}'</div>
    </div>
    <div class="score-box">
      <svg width="84" height="84" viewBox="0 0 84 84" role="img" aria-label="Quality Score {report.score} out of 100">
        <circle cx="42" cy="42" r="34" fill="none" stroke="#E2E8F0" stroke-width="8"/>
        <circle cx="42" cy="42" r="34" fill="none" stroke="{score_color}" stroke-width="8"
          stroke-dasharray="{ring_circ:.2f}" stroke-dashoffset="{ring_offset:.2f}"
          stroke-linecap="round" transform="rotate(-90 42 42)"/>
        <text x="42" y="47" text-anchor="middle" font-size="18" font-weight="700" fill="{score_color}">{report.score}</text>
      </svg>
      <div>
        <div class="score-label">{_esc(tr["score_label"])}</div>
        <div class="score-grade">Grade {_esc(report.grade)}</div>
      </div>
    </div>
  </header>

  <section class="kpi-grid">
    <div class="kpi"><span>{_esc(tr["rows"])}</span><strong>{report.row_count:,}</strong></div>
    <div class="kpi"><span>{_esc(tr["cols"])}</span><strong>{report.col_count}</strong></div>
    <div class="kpi"><span>{_esc(tr["encoding"])}</span><strong>{_esc(report.encoding)}</strong></div>
    <div class="kpi"><span>{_esc(tr["mode"])}</span><strong>{_esc(report.detected_mode)}</strong></div>
    <div class="kpi kpi-crit"><span>{_esc(tr["critical"])}</span><strong>{report.critical_count}</strong></div>
    <div class="kpi kpi-warn"><span>{_esc(tr["warning"])}</span><strong>{report.warning_count}</strong></div>
    <div class="kpi"><span>{_esc(tr["info"])}</span><strong>{report.info_count}</strong></div>
  </section>

  <section class="panel">
    <h2>{_esc(tr["checklist_title"])}</h2>
    {checklist_html}
  </section>

  {gene_html}
  {qpcr_html}
  {curve_html}

  <section class="panel">
    <h2>{_esc(tr["missing_chart_title"])}</h2>
    {_render_missingness_svg(report.columns)}
  </section>

  {hist_html}
  {batch_html}

  <section class="panel">
    <h2>{_esc(tr["col_table_title"])}</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Column</th><th>Type</th><th>Missing</th><th>Unique</th>
            <th>Mean</th><th>SD</th><th>Median</th><th>IQR</th>
            <th>Skew</th><th>JB p</th><th>Outliers (IQR/MAD)</th>
          </tr>
        </thead>
        <tbody>{"".join(col_rows)}</tbody>
      </table>
    </div>
  </section>

  {clean_html}

  <footer>
    <div>{_esc(tr["footer_ruo"])}</div>
    <div>{_esc(tr["footer_credit"])} (<a href="https://autotool-lab-showcase.kanekiti1125.workers.dev/">https://autotool-lab-showcase.kanekiti1125.workers.dev/</a>)</div>
  </footer>
</div>
</body>
</html>
"""

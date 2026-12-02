"""Security, XSS, zero-CDN, and visualization tests for HTML report rendering."""

from __future__ import annotations

import re

from labqc.auditor import audit_csv_text
from labqc.demo_data import DEMO_ALL_CSV, DEMO_CURVE_CSV
from labqc.report_html import render_html_report


def test_html_report_has_zero_external_cdns_and_includes_ruo_and_autotool_footer() -> None:
    report = audit_csv_text(DEMO_ALL_CSV, "demo_all.csv")
    html_out = render_html_report(report, lang="en")

    # Zero external <script>, <link>, or unexpected https URLs
    assert "<script" not in html_out.lower()
    assert "Content-Security-Policy" in html_out
    assert "default-src 'none'" in html_out
    assert "fonts.googleapis.com" not in html_out
    assert "cdn.jsdelivr.net" not in html_out
    assert "unpkg.com" not in html_out

    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html_out))
    assert urls == {"https://autotool-lab-showcase.kanekiti1125.workers.dev/"}
    assert "Research Use Only (RUO)" in html_out
    assert "<svg" in html_out


def test_html_report_japanese_rendering() -> None:
    report = audit_csv_text(DEMO_CURVE_CSV, "demo_curve.csv", mode="curve")
    html_out = render_html_report(report, lang="ja")
    assert 'lang="ja"' in html_out
    assert "LabQC データ品質監査レポート" in html_out
    assert "研究用途専用（RUO）" in html_out
    assert "AutoTool Lab" in html_out


def test_xss_payloads_in_headers_cells_and_filename_are_strictly_escaped() -> None:
    xss_csv = (
        'sample_id,"<script>alert(1)</script>",batch\n'
        'S1,<img src=x onerror=alert(2)>,Plate_1</style><script>alert(3)</script>\n'
        'S1,"<svg onload=alert(4)>",Plate_1\n'
        'S2,1-Mar,Plate_2\n'
    )
    malicious_name = '"><script>alert(99)</script>.csv'
    report = audit_csv_text(xss_csv, input_name=malicious_name)
    html_out = render_html_report(report, lang="en")

    assert "<script>alert" not in html_out
    assert "<img src=x" not in html_out
    assert "<svg onload" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "&lt;script&gt;alert(99)&lt;/script&gt;" in html_out

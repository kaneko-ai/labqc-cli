"""Repository-wide checks for strict brand isolation and zero runtime dependencies."""

from __future__ import annotations

import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.9/3.10 fallback
    tomllib = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parent.parent

# Construct forbidden terms dynamically so this test file itself contains zero literal hits.
FORBIDDEN_PATTERNS = [
    re.compile(r"silicon" + r"\s*bench", re.IGNORECASE),
    re.compile(r"affiliate-authority-" + r"blog", re.IGNORECASE),
    re.compile("京都" + "大学"),
    re.compile("京" + "大"),
    re.compile(r"\bCC" + r"II\b", re.IGNORECASE),
    re.compile(r"/Users/" + r"user7"),
    # 公式リポジトリ（labqc-cli）および公式 MCP Registry ID（labqc-mcp）のみ許可し、他リポジトリや単独出現は禁止する
    re.compile(r"kaneko-" + r"ai(?!/labqc-(?:cli|mcp)\b)", re.IGNORECASE),
    re.compile(r"a8\." + r"net", re.IGNORECASE),
    re.compile(r"mos" + r"himo", re.IGNORECASE),
    re.compile(r"dmm\s*" + r"fx", re.IGNORECASE),
    re.compile("セルフ" + "バック"),
]


def test_zero_forbidden_brand_or_institution_mentions_across_repo() -> None:
    checked = 0
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(
            part in {".git", ".pytest_cache", "__pycache__", "dist", "build", ".venv", "venv"}
            for part in path.parts
        ):
            continue
        if path.suffix in {".pyc", ".whl", ".gz"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        checked += 1
        for pat in FORBIDDEN_PATTERNS:
            m = pat.search(text)
            assert m is None, f"Forbidden match '{m.group(0)}' in {path.relative_to(REPO_ROOT)}"
    assert checked >= 15


def test_pyproject_has_zero_runtime_dependencies() -> None:
    raw = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    if tomllib is not None:
        data = tomllib.loads(raw)
        assert data["project"]["dependencies"] == []
        assert data["project"]["license"]["text"] == "MIT"
        assert data["project"]["scripts"]["labqc"] == "labqc.cli:main"
        assert data["project"]["scripts"]["labqc-mcp"] == "labqc.mcp_server:main"
    else:  # pragma: no cover
        assert "dependencies = []" in raw
        assert 'labqc = "labqc.cli:main"' in raw


def test_zero_broken_404_repository_urls() -> None:
    """旧 404 リポジトリ URL の残存がないことと、pyproject.toml の公式 URL 整合を検証する。"""
    broken_pattern = re.compile(r"autotool-lab/" + r"labqc-cli", re.IGNORECASE)
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(
            part in {".git", ".pytest_cache", "__pycache__", "dist", "build", ".venv", "venv"}
            for part in path.parts
        ):
            continue
        if path.suffix in {".pyc", ".whl", ".gz"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        m = broken_pattern.search(text)
        assert m is None, f"Broken 404 URL '{m.group(0)}' in {path.relative_to(REPO_ROOT)}"

    raw = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    expected_repo_prefix = "https://github.com/kaneko-ai/labqc-cli"
    if tomllib is not None:
        data = tomllib.loads(raw)
        urls = data["project"]["urls"]
        assert urls["Homepage"] == expected_repo_prefix
        assert urls["Repository"] == expected_repo_prefix
        assert urls["Issues"] == f"{expected_repo_prefix}/issues"
    else:  # pragma: no cover
        assert f'Repository = "{expected_repo_prefix}"' in raw

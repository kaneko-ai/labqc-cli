# Contributing to labqc-cli

Thank you for considering a contribution to `labqc-cli`!

## Core Design Principles

1. **Zero runtime dependencies:** `src/labqc/` must rely exclusively on the Python 3.9+ standard library so researchers can run `labqc` in air-gapped or locked-down lab machines without dependency friction.
2. **100% offline & zero external CDNs:** Generated HTML reports must never link external scripts, stylesheets, or fonts.
3. **Never silently alter scientific meaning:** Ambiguous anomalies (such as `1-Mar` in a gene column) must be flagged transparently rather than guessed silently.
4. **Strict XSS & CSV safety:** Escape every user-supplied string before rendering into HTML/SVG, and refuse overwriting input files in place.

## Local Development Setup

```bash
git clone https://github.com/autotool-lab/labqc-cli.git
cd labqc-cli
uv run --with pytest pytest -v
```

Build distribution packages locally:

```bash
uv build
```

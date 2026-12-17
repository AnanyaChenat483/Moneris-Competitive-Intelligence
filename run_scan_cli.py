"""Run a full competitive-intelligence scan from the command line (cron / CI).

Usage: python run_scan_cli.py
Exit codes: 0 = scan completed (per-competitor warnings allowed),
1 = scan could not run at all (e.g. missing credentials),
2 = scan ran but warnings were raised for every competitor (treated as a
failed run so scheduled jobs don't look green when nothing worked).

When GITHUB_STEP_SUMMARY is set, a Markdown summary is appended to it.
"""

import os
import sys


def build_summary(result: dict) -> str:
    """Render a scan result dict as Markdown."""
    lines = [
        "## Competitive scan summary",
        "",
        f"- Competitors scanned: **{result['competitors_scanned']}**",
        f"- Website changes found: **{result['website_changes_found']}**",
        f"- News articles found: **{result['news_articles_found']}**",
        f"- Warnings: **{len(result['errors'])}**",
    ]
    if result["errors"]:
        lines += ["", "### Warnings", ""] + [f"- {e}" for e in result["errors"]]
    return "\n".join(lines) + "\n"


def exit_code_for(result: dict) -> int:
    """2 if nothing was scanned or every competitor raised a warning, else 0."""
    scanned = result["competitors_scanned"]
    if scanned == 0:
        return 2
    failed = {e.split(":", 1)[0] for e in result["errors"] if ":" in e}
    return 2 if scanned and len(failed) >= scanned else 0


def main() -> int:
    from scanner import run_scan  # deferred so build_summary is importable without credentials

    try:
        result = run_scan(progress_callback=print)
    except Exception as exc:
        print(f"Scan failed: {exc}", file=sys.stderr)
        return 1
    summary = build_summary(result)
    print("\n" + summary)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(summary)
    return exit_code_for(result)


if __name__ == "__main__":
    sys.exit(main())

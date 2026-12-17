"""Run a full competitive-intelligence scan from the command line (cron / CI).

Usage: python run_scan_cli.py
Exits 0 on success (even with per-competitor warnings), 1 if the scan could
not run at all (e.g. missing API key or database credentials).
"""

import sys

from scanner import run_scan


def main() -> int:
    try:
        result = run_scan(progress_callback=print)
    except Exception as exc:
        print(f"Scan failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"\nScanned {result['competitors_scanned']} competitors: "
        f"{result['website_changes_found']} website change(s), "
        f"{result['news_articles_found']} news article(s)."
    )
    for err in result["errors"]:
        print(f"WARNING: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

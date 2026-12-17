"""CSV export helpers for dashboard data."""

import csv
import io


def rows_to_csv(rows: list[dict]) -> bytes:
    """Serialize a list of dicts to UTF-8 CSV (with BOM so Excel opens it correctly).

    Columns are the union of all keys in first-seen order; nested values
    (lists/dicts) are stringified. Returns just a BOM for an empty list.
    """
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    if columns:
        writer.writeheader()
    for row in rows:
        writer.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")

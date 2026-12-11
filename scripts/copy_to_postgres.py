"""
Copy records from a local SQLite database into PostgreSQL.

    python scripts/copy_to_postgres.py data/agroclimatic.db "postgresql://USER:PASSWORD@HOST/DB" [workspace]

Records are validated and upserted by id, so running it twice duplicates nothing. The workspace
defaults to "default" (the administrator's). Settings such as the weather site are copied too.
On Streamlit Community Cloud, use Settings → Download backup and Restore instead.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agroclimatic.data.backup import export_backup, restore_backup  # noqa: E402
from agroclimatic.data.store import PostgresStore, Store  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    src_path, url = argv[1], argv[2]
    if not Path(src_path).exists():
        print(f"No such file: {src_path}")
        return 1
    src = Store(src_path)
    dst = PostgresStore(url, argv[3] if len(argv) == 4 else "default")
    report = restore_backup(dst, export_backup(src))
    for (key, value) in src._run("SELECT key, value FROM meta"):
        dst.set_meta(key, value)
    print(f"Copied {report.restored} records; {len(report.skipped)} skipped as invalid.")
    for col, rid, reason in report.skipped[:10]:
        print(f"  {col} {rid}: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

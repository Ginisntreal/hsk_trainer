"""
Đồng bộ toàn bộ dữ liệu JSON trong data/parsed_json/ vào data/hsk_trainer.db
dựa trên pipeline/schema.sql mà TUYỆT ĐỐI GIỮ NGUYÊN bảng srs_progress của người dùng.

Cách dùng:
    python pipeline/sync_db.py
    python pipeline/sync_db.py --book-code NEW_HSK_1
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pipeline.extract_book import (
    DEFAULT_DB_PATH,
    PARSED_JSON_DIR,
    import_json_to_db,
)


def count_srs_rows(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='srs_progress'"
        ).fetchone()
        if not row:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM srs_progress").fetchone()[0])
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Đồng bộ data/parsed_json/*.json vào SQLite mà không làm mất tiến độ SRS."
    )
    parser.add_argument("--book-code", default=None, help="Chỉ đồng bộ mã sách cụ thể (mặc định: tất cả sách)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Đường dẫn file SQLite database")
    args = parser.parse_args()

    srs_before = count_srs_rows(args.db)
    print(f"[Sync DB] Bắt đầu đồng bộ từ {PARSED_JSON_DIR} -> {args.db}")
    print(f"[Sync DB] Số bản ghi tiến độ SRS hiện có: {srs_before}")

    imported = import_json_to_db(
        json_dir=PARSED_JSON_DIR,
        db_path=args.db,
        book_code=args.book_code,
    )

    srs_after = count_srs_rows(args.db)
    print(f"[Sync DB] Đã đồng bộ {imported} bài học. Tiến độ SRS được bảo toàn: {srs_after}/{srs_before}.")


if __name__ == "__main__":
    main()

"""
Sinh file audio .mp3 cho toàn bộ từ mới và bài khóa hội thoại bằng edge-tts (async)
và cập nhật audio_path vào SQLite database.

Giọng nữ: zh-CN-XiaoxiaoNeural
Giọng nam: zh-CN-YunxiNeural

Cách dùng:
    python pipeline/gen_audio.py
    python pipeline/gen_audio.py --book-code NEW_HSK_1 --lesson 1
    python pipeline/gen_audio.py --force
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Optional

import edge_tts

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"
DEFAULT_DB_PATH = DATA_DIR / "hsk_trainer.db"

VOICE_FEMALE = "zh-CN-XiaoxiaoNeural"
VOICE_MALE = "zh-CN-YunxiNeural"


def text_hash(text: str, voice: str) -> str:
    return hashlib.sha1(f"{voice}:{text}".encode("utf-8")).hexdigest()[:10]


def voice_for_gender(gender: Optional[str]) -> str:
    return VOICE_MALE if (gender or "").lower() == "male" else VOICE_FEMALE


async def synthesize_if_needed(
    text: str,
    voice: str,
    output_path: Path,
    semaphore: asyncio.Semaphore,
    force: bool = False,
) -> bool:
    """
    Tạo file .mp3 bằng edge-tts. Trả về True nếu vừa tạo mới, False nếu bỏ qua vì đã tồn tại.
    """
    if not force and output_path.exists() and output_path.stat().st_size > 0:
        return False

    output_path.parent.mkdir(parents=True, exist_ok=True)
    async with semaphore:
        communicate = edge_tts.Communicate(text=text, voice=voice)
        await communicate.save(str(output_path))
    return True


async def generate_all_audio(
    db_path: Path = DEFAULT_DB_PATH,
    book_code: Optional[str] = None,
    lesson_no: Optional[int] = None,
    force: bool = False,
    concurrency: int = 4,
) -> None:
    if not db_path.exists():
        raise FileNotFoundError(f"Không tìm thấy database tại {db_path}. Hãy chạy seed_sample.py hoặc extract_book.py trước.")

    AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")

    where_clauses = []
    params: list = []
    if book_code:
        where_clauses.append("b.code = ?")
        params.append(book_code)
    if lesson_no is not None:
        where_clauses.append("l.lesson_no = ?")
        params.append(lesson_no)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    vocab_rows = conn.execute(
        f"""
        SELECT v.id, v.hanzi, v.audio_path, l.lesson_no, b.code AS book_code
        FROM vocab v
        JOIN lessons l ON l.id = v.lesson_id
        JOIN books b ON b.id = l.book_id
        {where_sql}
        ORDER BY b.id, l.lesson_no, v.id
        """,
        params,
    ).fetchall()

    dialogue_rows = conn.execute(
        f"""
        SELECT d.id, d.text_no, d.lines_json, l.lesson_no, b.code AS book_code
        FROM dialogues d
        JOIN lessons l ON l.id = d.lesson_id
        JOIN books b ON b.id = l.book_id
        {where_sql}
        ORDER BY b.id, l.lesson_no, d.text_no
        """,
        params,
    ).fetchall()

    semaphore = asyncio.Semaphore(max(1, concurrency))
    generated_count = 0
    skipped_count = 0

    # 1. Tạo audio cho từng từ mới
    vocab_tasks = []
    vocab_updates: list[tuple[str, int]] = []

    for row in vocab_rows:
        hanzi = (row["hanzi"] or "").strip()
        if not hanzi:
            continue
        voice = VOICE_FEMALE
        filename = f"vocab_{row['id']}_{text_hash(hanzi, voice)}.mp3"
        out_file = AUDIO_CACHE_DIR / filename
        public_path = f"/audio/{filename}"
        vocab_updates.append((public_path, row["id"]))
        vocab_tasks.append(
            synthesize_if_needed(hanzi, voice, out_file, semaphore, force=force)
        )

    if vocab_tasks:
        results = await asyncio.gather(*vocab_tasks)
        for created in results:
            if created:
                generated_count += 1
            else:
                skipped_count += 1

        conn.executemany("UPDATE vocab SET audio_path = ? WHERE id = ?", vocab_updates)
        conn.commit()

    # 2. Tạo audio cho từng dòng bài khóa hội thoại
    dlg_tasks = []
    dlg_payloads: list[tuple[int, list[dict]]] = []

    for row in dialogue_rows:
        try:
            lines = json.loads(row["lines_json"] or "[]")
        except json.JSONDecodeError:
            lines = []

        updated_lines = []
        for idx, line in enumerate(lines):
            zh = (line.get("zh") or "").strip()
            gender = line.get("gender", "female")
            voice = voice_for_gender(gender)
            if zh:
                filename = f"dlg_{row['id']}_l{idx + 1}_{text_hash(zh, voice)}.mp3"
                out_file = AUDIO_CACHE_DIR / filename
                line["audio_path"] = f"/audio/{filename}"
                dlg_tasks.append(
                    synthesize_if_needed(zh, voice, out_file, semaphore, force=force)
                )
            updated_lines.append(line)

        dlg_payloads.append((row["id"], updated_lines))

    if dlg_tasks:
        results = await asyncio.gather(*dlg_tasks)
        for created in results:
            if created:
                generated_count += 1
            else:
                skipped_count += 1

        conn.executemany(
            "UPDATE dialogues SET lines_json = ? WHERE id = ?",
            [(json.dumps(lines, ensure_ascii=False), dlg_id) for dlg_id, lines in dlg_payloads],
        )
        conn.commit()

    conn.close()
    print(
        f"[Audio] Hoàn tất! Tạo mới: {generated_count} file .mp3 | "
        f"Bỏ qua (đã có): {skipped_count} file | Thư mục: {AUDIO_CACHE_DIR}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Sinh audio .mp3 cho HSK Trainer bằng edge-tts.")
    parser.add_argument("--book-code", default=None, help="Lọc theo mã sách (VD: NEW_HSK_1)")
    parser.add_argument("--lesson", type=int, default=None, help="Lọc theo số thứ tự bài học (VD: 1)")
    parser.add_argument("--force", action="store_true", help="Tạo lại audio ngay cả khi file đã tồn tại")
    parser.add_argument("--concurrency", type=int, default=4, help="Số request edge-tts đồng thời (mặc định: 4)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Đường dẫn SQLite database")
    args = parser.parse_args()

    asyncio.run(
        generate_all_audio(
            db_path=args.db,
            book_code=args.book_code,
            lesson_no=args.lesson,
            force=args.force,
            concurrency=args.concurrency,
        )
    )


if __name__ == "__main__":
    main()

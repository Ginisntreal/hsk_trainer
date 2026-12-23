"""
HSK Trainer FastAPI Backend.
Phục vụ REST API cho sách, bài học, từ vựng, hội thoại, ngữ pháp, bài tập và SRS (SM-2),
đồng thời mount static files tại / và audio cache tại /audio.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pipeline.auto_update import apply_update, check_update
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "hsk_trainer.db"
SCHEMA_PATH = BASE_DIR / "pipeline" / "schema.sql"
AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"
STATIC_DIR = Path(__file__).resolve().parent / "static"

# Đảm bảo các thư mục static & audio tồn tại trước khi mount
AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)


def get_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def ensure_schema() -> None:
    if SCHEMA_PATH.exists():
        conn = get_db()
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
        conn.close()


def resolve_audio_url(audio_path: Optional[str]) -> Optional[str]:
    """
    Chuẩn hóa đường dẫn audio về '/audio/<filename>' và kiểm tra file có thực sự tồn tại không.
    Nếu chưa có file local -> trả về None để frontend fallback mượt sang Web Speech API (zh-CN).
    """
    if not audio_path:
        return None
    filename = audio_path.replace("\\", "/").split("/")[-1]
    if not filename:
        return None
    if (AUDIO_CACHE_DIR / filename).is_file():
        return f"/audio/{filename}"
    return None


def safe_json_loads(raw: Optional[str], fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


def compute_sm2(
    quality: int,
    ease_factor: float = 2.5,
    interval_days: int = 0,
    repetitions: int = 0,
) -> tuple[float, int, int, str]:
    """
    Thuật toán SM-2 cho SRS:
    - quality = 0 (Quên): reset repetitions = 0, interval_days = 0 (ôn lại ngay hôm nay)
    - quality = 3 (Khó): tiến chậm, cập nhật EF
    - quality = 5 (Thuộc): tiến chuẩn SM-2 (1 -> 6 -> interval * EF), tăng EF
    """
    q = max(0, min(5, int(quality)))
    new_ef = ease_factor + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    new_ef = round(max(1.3, new_ef), 2)

    if q < 3:
        new_reps = 0
        new_interval = 0
    else:
        new_reps = repetitions + 1
        if new_reps == 1:
            new_interval = 1
        elif new_reps == 2:
            new_interval = 6 if q >= 4 else 3
        else:
            factor = new_ef if q >= 4 else max(1.2, new_ef * 0.8)
            new_interval = max(1, round(interval_days * factor))

    next_date = (date.today() + timedelta(days=new_interval)).isoformat()
    return new_ef, new_interval, new_reps, next_date


# ---------------------------------------------------------------------------
# FastAPI App & Models
# ---------------------------------------------------------------------------

app = FastAPI(
    title="HSK Trainer Local API",
    description="Ứng dụng học tiếng Trung theo giáo trình New HSK (3.0) chạy Local.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SRSReviewRequest(BaseModel):
    vocab_id: int = Field(..., gt=0)
    quality: int = Field(..., ge=0, le=5, description="0: Quên, 3: Khó, 5: Thuộc")


@app.on_event("startup")
def on_startup() -> None:
    ensure_schema()


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {"status": "ok", "today": date.today().isoformat()}


@app.get("/api/books")
def list_books() -> list[dict[str, Any]]:
    today_str = date.today().isoformat()
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT
                b.id,
                b.code,
                b.title,
                b.total_lessons,
                COUNT(DISTINCT l.id) AS loaded_lessons,
                COUNT(DISTINCT v.id) AS total_vocab,
                COUNT(DISTINCT CASE
                    WHEN s.next_review_date IS NOT NULL AND s.next_review_date <= ?
                    THEN v.id
                END) AS due_count
            FROM books b
            LEFT JOIN lessons l ON l.book_id = b.id
            LEFT JOIN vocab v ON v.lesson_id = l.id
            LEFT JOIN srs_progress s ON s.vocab_id = v.id
            GROUP BY b.id
            ORDER BY b.id ASC
            """,
            (today_str,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/books/{book_id}/lessons")
def list_book_lessons(book_id: int) -> dict[str, Any]:
    today_str = date.today().isoformat()
    conn = get_db()
    try:
        book = conn.execute(
            "SELECT id, code, title, total_lessons FROM books WHERE id = ?",
            (book_id,),
        ).fetchone()
        if not book:
            raise HTTPException(status_code=404, detail="Không tìm thấy sách.")

        rows = conn.execute(
            """
            SELECT
                l.id,
                l.book_id,
                l.lesson_no,
                l.title_zh,
                l.title_pinyin,
                l.title_vi,
                l.objectives,
                COUNT(v.id) AS vocab_count,
                SUM(CASE WHEN s.vocab_id IS NOT NULL THEN 1 ELSE 0 END) AS reviewed_count,
                SUM(CASE WHEN s.repetitions >= 2 THEN 1 ELSE 0 END) AS mastered_count,
                SUM(CASE WHEN s.next_review_date IS NOT NULL AND s.next_review_date <= ? THEN 1 ELSE 0 END) AS due_count
            FROM lessons l
            LEFT JOIN vocab v ON v.lesson_id = l.id
            LEFT JOIN srs_progress s ON s.vocab_id = v.id
            WHERE l.book_id = ?
            GROUP BY l.id
            ORDER BY l.lesson_no ASC
            """,
            (today_str, book_id),
        ).fetchall()

        lessons = []
        for r in rows:
            vocab_count = r["vocab_count"] or 0
            reviewed_count = r["reviewed_count"] or 0
            mastered_count = r["mastered_count"] or 0
            due_count = r["due_count"] or 0
            progress_pct = round((reviewed_count / vocab_count) * 100) if vocab_count > 0 else 0
            lessons.append(
                {
                    "id": r["id"],
                    "book_id": r["book_id"],
                    "lesson_no": r["lesson_no"],
                    "title_zh": r["title_zh"],
                    "title_pinyin": r["title_pinyin"],
                    "title_vi": r["title_vi"],
                    "objectives": safe_json_loads(r["objectives"], []),
                    "vocab_count": vocab_count,
                    "reviewed_count": reviewed_count,
                    "mastered_count": mastered_count,
                    "due_count": due_count,
                    "progress_pct": progress_pct,
                }
            )

        return {
            "book": dict(book),
            "lessons": lessons,
        }
    finally:
        conn.close()


@app.get("/api/lessons/{lesson_id}")
def get_lesson_detail(lesson_id: int) -> dict[str, Any]:
    today_str = date.today().isoformat()
    conn = get_db()
    try:
        lesson = conn.execute(
            """
            SELECT
                l.id, l.book_id, l.lesson_no, l.title_zh, l.title_pinyin, l.title_vi, l.objectives,
                b.code AS book_code, b.title AS book_title
            FROM lessons l
            JOIN books b ON b.id = l.book_id
            WHERE l.id = ?
            """,
            (lesson_id,),
        ).fetchone()
        if not lesson:
            raise HTTPException(status_code=404, detail="Không tìm thấy bài học.")

        # Vocab + SRS
        vocab_rows = conn.execute(
            """
            SELECT
                v.id, v.lesson_id, v.text_no, v.hanzi, v.pinyin, v.pos,
                v.meaning_vi, v.han_viet, v.is_proper_noun, v.audio_path,
                s.ease_factor, s.interval_days, s.repetitions,
                s.next_review_date, s.last_reviewed_at
            FROM vocab v
            LEFT JOIN srs_progress s ON s.vocab_id = v.id
            WHERE v.lesson_id = ?
            ORDER BY v.text_no ASC, v.is_proper_noun ASC, v.id ASC
            """,
            (lesson_id,),
        ).fetchall()

        vocab_list = []
        for r in vocab_rows:
            next_rev = r["next_review_date"]
            reps = r["repetitions"]
            if reps is None:
                srs_status = "new"
            elif next_rev and next_rev <= today_str:
                srs_status = "due"
            elif reps >= 2:
                srs_status = "mastered"
            else:
                srs_status = "learning"

            vocab_list.append(
                {
                    "id": r["id"],
                    "lesson_id": r["lesson_id"],
                    "text_no": r["text_no"],
                    "hanzi": r["hanzi"],
                    "pinyin": r["pinyin"],
                    "pos": r["pos"],
                    "meaning_vi": r["meaning_vi"],
                    "han_viet": r["han_viet"],
                    "is_proper_noun": bool(r["is_proper_noun"]),
                    "audio_path": resolve_audio_url(r["audio_path"]),
                    "srs": {
                        "ease_factor": r["ease_factor"] if r["ease_factor"] is not None else 2.5,
                        "interval_days": r["interval_days"] if r["interval_days"] is not None else 0,
                        "repetitions": reps if reps is not None else 0,
                        "next_review_date": next_rev,
                        "last_reviewed_at": r["last_reviewed_at"],
                        "status": srs_status,
                        "is_due": bool(next_rev and next_rev <= today_str),
                    },
                }
            )

        # Dialogues
        dlg_rows = conn.execute(
            """
            SELECT id, lesson_id, text_no, context_zh, context_vi, lines_json
            FROM dialogues
            WHERE lesson_id = ?
            ORDER BY text_no ASC
            """,
            (lesson_id,),
        ).fetchall()

        dialogues_list = []
        for r in dlg_rows:
            raw_lines = safe_json_loads(r["lines_json"], [])
            lines = []
            for line in raw_lines:
                lines.append(
                    {
                        "speaker": line.get("speaker", "A"),
                        "gender": line.get("gender", "female"),
                        "zh": line.get("zh", ""),
                        "pinyin": line.get("pinyin", ""),
                        "vi": line.get("vi", ""),
                        "audio_path": resolve_audio_url(line.get("audio_path")),
                    }
                )
            dialogues_list.append(
                {
                    "id": r["id"],
                    "lesson_id": r["lesson_id"],
                    "text_no": r["text_no"],
                    "context_zh": r["context_zh"],
                    "context_vi": r["context_vi"],
                    "lines": lines,
                }
            )

        # Grammar notes & Tips
        grammar_rows = conn.execute(
            """
            SELECT id, lesson_id, note_type, title_zh, title_vi, explanation_vi, examples_json
            FROM grammar_notes
            WHERE lesson_id = ?
            ORDER BY CASE note_type WHEN 'grammar' THEN 0 ELSE 1 END, id ASC
            """,
            (lesson_id,),
        ).fetchall()

        grammar_list = [
            {
                "id": r["id"],
                "lesson_id": r["lesson_id"],
                "note_type": r["note_type"],
                "title_zh": r["title_zh"],
                "title_vi": r["title_vi"],
                "explanation_vi": r["explanation_vi"],
                "examples": safe_json_loads(r["examples_json"], []),
            }
            for r in grammar_rows
        ]

        # Exercises
        ex_rows = conn.execute(
            """
            SELECT id, lesson_id, ex_type, question_json
            FROM exercises
            WHERE lesson_id = ?
            ORDER BY id ASC
            """,
            (lesson_id,),
        ).fetchall()

        exercises_list = [
            {
                "id": r["id"],
                "lesson_id": r["lesson_id"],
                "ex_type": r["ex_type"],
                "question": safe_json_loads(r["question_json"], {}),
            }
            for r in ex_rows
        ]

        return {
            "info": {
                "id": lesson["id"],
                "book_id": lesson["book_id"],
                "book_code": lesson["book_code"],
                "book_title": lesson["book_title"],
                "lesson_no": lesson["lesson_no"],
                "title_zh": lesson["title_zh"],
                "title_pinyin": lesson["title_pinyin"],
                "title_vi": lesson["title_vi"],
                "objectives": safe_json_loads(lesson["objectives"], []),
            },
            "vocab": vocab_list,
            "dialogues": dialogues_list,
            "grammar_notes": grammar_list,
            "exercises": exercises_list,
        }
    finally:
        conn.close()


@app.get("/api/srs/due")
def get_srs_due(book_id: Optional[int] = Query(default=None)) -> dict[str, Any]:
    """
    Trả về danh sách từ vựng đến hạn ôn tập hôm nay (next_review_date <= today).
    """
    today_str = date.today().isoformat()
    conn = get_db()
    try:
        params: list[Any] = [today_str]
        book_filter = ""
        if book_id is not None:
            book_filter = "AND l.book_id = ?"
            params.append(book_id)

        rows = conn.execute(
            f"""
            SELECT
                v.id, v.lesson_id, v.text_no, v.hanzi, v.pinyin, v.pos,
                v.meaning_vi, v.han_viet, v.is_proper_noun, v.audio_path,
                l.lesson_no, l.title_zh AS lesson_title_zh,
                b.id AS book_id, b.code AS book_code, b.title AS book_title,
                s.ease_factor, s.interval_days, s.repetitions,
                s.next_review_date, s.last_reviewed_at
            FROM srs_progress s
            JOIN vocab v ON v.id = s.vocab_id
            JOIN lessons l ON l.id = v.lesson_id
            JOIN books b ON b.id = l.book_id
            WHERE s.next_review_date IS NOT NULL
              AND s.next_review_date <= ?
              {book_filter}
            ORDER BY s.next_review_date ASC, s.ease_factor ASC, v.id ASC
            """,
            params,
        ).fetchall()

        items = [
            {
                "id": r["id"],
                "lesson_id": r["lesson_id"],
                "lesson_no": r["lesson_no"],
                "lesson_title_zh": r["lesson_title_zh"],
                "book_id": r["book_id"],
                "book_code": r["book_code"],
                "book_title": r["book_title"],
                "text_no": r["text_no"],
                "hanzi": r["hanzi"],
                "pinyin": r["pinyin"],
                "pos": r["pos"],
                "meaning_vi": r["meaning_vi"],
                "han_viet": r["han_viet"],
                "is_proper_noun": bool(r["is_proper_noun"]),
                "audio_path": resolve_audio_url(r["audio_path"]),
                "srs": {
                    "ease_factor": r["ease_factor"],
                    "interval_days": r["interval_days"],
                    "repetitions": r["repetitions"],
                    "next_review_date": r["next_review_date"],
                    "last_reviewed_at": r["last_reviewed_at"],
                    "status": "due",
                    "is_due": True,
                },
            }
            for r in rows
        ]

        return {
            "today": today_str,
            "due_count": len(items),
            "items": items,
        }
    finally:
        conn.close()


@app.post("/api/srs/review")
def review_srs(payload: SRSReviewRequest) -> dict[str, Any]:
    """
    Chấm điểm SRS (0: Quên, 3: Khó, 5: Thuộc) theo thuật toán SM-2 và lưu vào srs_progress.
    """
    conn = get_db()
    try:
        vocab_row = conn.execute(
            "SELECT id, hanzi FROM vocab WHERE id = ?", (payload.vocab_id,)
        ).fetchone()
        if not vocab_row:
            raise HTTPException(status_code=404, detail="Không tìm thấy từ vựng.")

        current = conn.execute(
            """
            SELECT ease_factor, interval_days, repetitions
            FROM srs_progress
            WHERE vocab_id = ?
            """,
            (payload.vocab_id,),
        ).fetchone()

        ef = current["ease_factor"] if current else 2.5
        interval = current["interval_days"] if current else 0
        reps = current["repetitions"] if current else 0

        new_ef, new_interval, new_reps, next_review_date = compute_sm2(
            quality=payload.quality,
            ease_factor=ef,
            interval_days=interval,
            repetitions=reps,
        )
        now_iso = datetime.now().isoformat(timespec="seconds")

        conn.execute(
            """
            INSERT INTO srs_progress (
                vocab_id, ease_factor, interval_days, repetitions, next_review_date, last_reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(vocab_id) DO UPDATE SET
                ease_factor = excluded.ease_factor,
                interval_days = excluded.interval_days,
                repetitions = excluded.repetitions,
                next_review_date = excluded.next_review_date,
                last_reviewed_at = excluded.last_reviewed_at
            """,
            (payload.vocab_id, new_ef, new_interval, new_reps, next_review_date, now_iso),
        )
        conn.commit()

        today_str = date.today().isoformat()
        return {
            "vocab_id": payload.vocab_id,
            "hanzi": vocab_row["hanzi"],
            "quality": payload.quality,
            "srs": {
                "ease_factor": new_ef,
                "interval_days": new_interval,
                "repetitions": new_reps,
                "next_review_date": next_review_date,
                "last_reviewed_at": now_iso,
                "status": "due" if next_review_date <= today_str else ("mastered" if new_reps >= 2 else "learning"),
                "is_due": next_review_date <= today_str,
            },
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Auto-Update Routes
# ---------------------------------------------------------------------------

@app.get("/api/update/check")
def api_check_update() -> dict[str, Any]:
    """Kiểm tra phiên bản mới nhất trên GitHub so với version.json hiện tại."""
    return check_update()


@app.post("/api/update/apply")
def api_apply_update() -> dict[str, Any]:
    """Tải và áp dụng bản cập nhật từ GitHub, bảo toàn DB SRS & audio_cache."""
    return apply_update(verbose=False)


# ---------------------------------------------------------------------------
# Static Mounts (đặt sau các route /api)
# ---------------------------------------------------------------------------

app.mount("/audio", StaticFiles(directory=str(AUDIO_CACHE_DIR)), name="audio")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

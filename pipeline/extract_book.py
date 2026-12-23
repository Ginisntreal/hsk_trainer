"""
Bóc tách PDF giáo trình New HSK -> JSON (checkpoint) -> SQLite database.

Cách dùng:
    python pipeline/extract_book.py --pdf "data/raw_pdfs/HSK1 - Tiếng Việt (3.0).pdf" --book-code NEW_HSK_1 --lessons 1-15
    python pipeline/extract_book.py --pdf "data/raw_pdfs/HSK1 - Tiếng Việt (3.0).pdf" --book-code NEW_HSK_1 --lessons 1,2,3 --force
    python pipeline/extract_book.py --import-only --book-code NEW_HSK_1
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PARSED_JSON_DIR = DATA_DIR / "parsed_json"
DEFAULT_DB_PATH = DATA_DIR / "hsk_trainer.db"
SCHEMA_PATH = BASE_DIR / "pipeline" / "schema.sql"

# Cấu hình sẵn khoảng trang PDF (1-indexed, bao gồm cả trang đầu và trang cuối)
# cho sách "HSK1 - Tiếng Việt (3.0).pdf".
# Bài 12-15 (từ trang 101 trở đi, dạng ảnh scan) có thể chỉnh lại dễ dàng tại đây
# hoặc truyền qua file JSON với --page-config.
BOOK_CONFIGS: dict[str, dict] = {
    "NEW_HSK_1": {
        "title": "Giáo trình New HSK 1 (Bản 3.0 Tiếng Việt)",
        "total_lessons": 15,
        "lesson_pages": {
            1: (17, 20),
            2: (21, 25),
            3: (26, 33),
            4: (34, 42),
            5: (43, 50),
            6: (51, 60),
            7: (61, 69),
            8: (70, 76),
            9: (77, 85),
            10: (86, 93),
            11: (94, 101),
            12: (102, 110),
            13: (111, 118),
            14: (119, 127),
            15: (128, 137),
        },
    },
    "NEW_HSK_2": {
        "title": "Giáo trình New HSK 2 (Bản 3.0 Tiếng Việt)",
        "total_lessons": 15,
        "lesson_pages": {},
    },
    "NEW_HSK_3": {
        "title": "Giáo trình New HSK 3 (Bản 3.0 Tiếng Việt)",
        "total_lessons": 20,
        "lesson_pages": {},
    },
}


# ---------------------------------------------------------------------------
# Pydantic Schemas cho Gemini Structured Output
# ---------------------------------------------------------------------------

class VocabItem(BaseModel):
    text_no: int = Field(1, description="Số thứ tự bài khóa chứa từ này (1, 2 hoặc 3)")
    hanzi: str = Field(..., description="Chữ Hán giản thể")
    pinyin: str = Field(..., description="Phiên âm Pinyin có dấu thanh điệu chuẩn")
    pos: str = Field("", description="Từ loại (VD: 代, 动, 形, 名, 副, 助, 专名, 短语)")
    meaning_vi: str = Field(..., description="Nghĩa tiếng Việt theo giáo trình")
    han_viet: str = Field(..., description="Âm Hán Việt tương ứng của từng chữ Hán")
    is_proper_noun: bool = Field(False, description="True nếu là danh từ riêng (专名)")


class DialogueLine(BaseModel):
    speaker: str = Field(..., description="Tên nhân vật hoặc A/B")
    gender: Literal["male", "female"] = Field(
        "female", description="Giới tính nhân vật để chọn giọng đọc: 'male' hoặc 'female'"
    )
    zh: str = Field(..., description="Câu thoại tiếng Trung giản thể")
    pinyin: str = Field(..., description="Phiên âm Pinyin của câu thoại")
    vi: str = Field(..., description="Bản dịch tiếng Việt tự nhiên, sát nghĩa")


class DialogueItem(BaseModel):
    text_no: int = Field(..., description="Số thứ tự bài khóa (1, 2 hoặc 3)")
    context_zh: str = Field("", description="Bối cảnh hội thoại bằng tiếng Trung (nếu có)")
    context_vi: str = Field("", description="Bối cảnh hội thoại bằng tiếng Việt")
    lines: list[DialogueLine] = Field(default_factory=list)


class GrammarExample(BaseModel):
    zh: str = Field(..., description="Câu ví dụ tiếng Trung")
    pinyin: str = Field(..., description="Phiên âm Pinyin của câu ví dụ")
    vi: str = Field(..., description="Nghĩa tiếng Việt của câu ví dụ")


class GrammarNoteItem(BaseModel):
    note_type: Literal["grammar", "tip"] = Field(
        "grammar",
        description="'grammar' cho Lớp học Tiểu Ngữ/Ngữ pháp, 'tip' cho Tiểu Ngữ giúp sức/Mẹo giao tiếp",
    )
    title_zh: str = Field("", description="Tiêu đề tiếng Trung của điểm ngữ pháp hoặc mẹo")
    title_vi: str = Field(..., description="Tiêu đề tiếng Việt ngắn gọn, dễ hiểu")
    explanation_vi: str = Field(..., description="Giải thích chi tiết bằng tiếng Việt")
    examples: list[GrammarExample] = Field(default_factory=list)


class ExerciseQuestion(BaseModel):
    prompt_vi: str = Field(..., description="Yêu cầu hoặc câu hỏi bằng tiếng Việt")
    prompt_zh: str = Field("", description="Câu tiếng Trung có chỗ trống (___) hoặc ngữ cảnh")
    pinyin: str = Field("", description="Pinyin hỗ trợ (nếu cần)")
    options: list[str] = Field(
        default_factory=list,
        description="Danh sách 4 lựa chọn cho bài tập 'mcq'; để trống [] nếu là 'fill_blank'",
    )
    answer: str = Field(..., description="Đáp án đúng chính xác")
    explanation_vi: str = Field("", description="Giải thích ngắn gọn tại sao chọn đáp án này")


class ExerciseItem(BaseModel):
    ex_type: Literal["fill_blank", "mcq"] = Field(..., description="Loại bài tập: 'fill_blank' hoặc 'mcq'")
    question: ExerciseQuestion


class LessonExtraction(BaseModel):
    lesson_no: int = Field(..., description="Số thứ tự bài học (1-15)")
    title_zh: str = Field(..., description="Tiêu đề bài học bằng chữ Hán")
    title_pinyin: str = Field(..., description="Pinyin của tiêu đề bài học")
    title_vi: str = Field(..., description="Tiêu đề bài học bằng tiếng Việt")
    objectives: list[str] = Field(default_factory=list, description="Danh sách mục tiêu bài học bằng tiếng Việt")
    vocab: list[VocabItem] = Field(default_factory=list, description="Toàn bộ từ mới và danh từ riêng của bài")
    dialogues: list[DialogueItem] = Field(default_factory=list, description="Các bài khóa hội thoại (thường gồm 3 bài)")
    grammar_notes: list[GrammarNoteItem] = Field(default_factory=list, description="Lớp học Tiểu Ngữ (ngữ pháp) và Tiểu Ngữ giúp sức (mẹo)")
    exercises: list[ExerciseItem] = Field(default_factory=list, description="Các bài tập tổng hợp chuyển hóa thành mcq và fill_blank")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

EXTRACTION_PROMPT = """Bạn là chuyên gia biên soạn giáo trình tiếng Trung New HSK 3.0 dành cho người Việt.
Hãy đọc kỹ tất cả các trang ảnh đính kèm của **Bài {lesson_no}** từ sách "Giáo trình New HSK (bản 3.0 tiếng Việt)" và trích xuất đầy đủ, chính xác thành JSON theo đúng schema:

1. **Thông tin bài học**: `lesson_no`, `title_zh`, `title_pinyin`, `title_vi`, và mảng `objectives` (Mục tiêu học tập bằng tiếng Việt).
2. **Từ mới (`vocab`)**:
   - Liệt kê đầy đủ toàn bộ từ mới và danh từ riêng (`专名` -> `is_proper_noun: true`) gắn đúng `text_no` (1, 2 hoặc 3).
   - Bổ sung chính xác âm **Hán Việt (`han_viet`)** cho từng từ (VD: 你 -> Nhĩ, 谢谢 -> Tạ tạ, 再见 -> Tái kiến).
   - Pinyin phải có dấu thanh điệu chuẩn Unicode (ā á ǎ à...).
3. **Bài khóa hội thoại (`dialogues`)**:
   - Trích xuất đủ các bài khóa (thường 课文 1, 2, 3), ghi rõ bối cảnh (`context_zh`, `context_vi`).
   - Mỗi dòng hội thoại có `speaker`, `gender` ('male' hoặc 'female' dựa theo tên/hình minh họa nhân vật; ví dụ AI小语/玛丽/安妮 là 'female', 大卫/麦克/王朋 là 'male'), `zh`, `pinyin`, `vi`.
4. **Ngữ pháp & Mẹo (`grammar_notes`)**:
   - Mục "Lớp học Tiểu Ngữ / Ngữ pháp" gán `note_type: "grammar"`.
   - Mục "Tiểu Ngữ giúp sức / Mẹo văn hóa / Lưu ý giao tiếp" gán `note_type: "tip"`.
   - Đầy đủ ví dụ (`zh`, `pinyin`, `vi`).
5. **Bài tập (`exercises`)**:
   - Chuyển đổi các bài tập luyện tập trọng tâm của bài thành tối thiểu 4–6 câu trắc nghiệm (`mcq`, có 4 lựa chọn) và điền vào chỗ trống (`fill_blank`) để người học làm trực tuyến và tự chấm điểm được.
   - Luôn có `answer` chính xác và `explanation_vi` ngắn gọn.

Trả về JSON thuần túy theo đúng schema yêu cầu."""


def parse_lessons_arg(lessons_str: str) -> list[int]:
    """Parse '1-15' hoặc '1,2,5-7' thành danh sách số nguyên đã sắp xếp."""
    result: set[int] = set()
    for part in lessons_str.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start, end = int(start_s.strip()), int(end_s.strip())
            if start > end:
                start, end = end, start
            result.update(range(start, end + 1))
        else:
            result.add(int(part))
    return sorted(result)


def render_pdf_pages_to_png(pdf_path: Path, start_page: int, end_page: int, dpi: int = 150) -> list[bytes]:
    """Render các trang PDF (1-indexed, inclusive) thành danh sách ảnh PNG bytes."""
    try:
        import pymupdf as fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "Chưa cài đặt PyMuPDF. Hãy chạy: pip install pymupdf"
        ) from exc

    images: list[bytes] = []
    with fitz.open(str(pdf_path)) as doc:
        total_pages = len(doc)
        clamped_start = max(1, min(start_page, total_pages))
        clamped_end = max(clamped_start, min(end_page, total_pages))
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)

        for page_num in range(clamped_start, clamped_end + 1):
            page = doc[page_num - 1]
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            images.append(pix.tobytes("png"))

    return images


def extract_lesson_with_gemini(
    lesson_no: int,
    page_images: list[bytes],
    model_name: str = "gemini-2.5-flash",
) -> LessonExtraction:
    """Gửi ảnh các trang của 1 bài lên Gemini Vision và nhận Structured Output."""
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_key_here":
        raise RuntimeError(
            "Thiếu biến môi trường GEMINI_API_KEY. Hãy tạo file .env từ .env.example và điền API key."
        )

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError(
            "Chưa cài đặt google-genai. Hãy chạy: pip install google-genai"
        ) from exc

    client = genai.Client(api_key=api_key)
    contents: list = [EXTRACTION_PROMPT.format(lesson_no=lesson_no)]
    for img_bytes in page_images:
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=LessonExtraction,
            temperature=0.1,
        ),
    )

    if response.parsed is not None and isinstance(response.parsed, LessonExtraction):
        data = response.parsed
    else:
        raw_text = response.text or ""
        data = LessonExtraction.model_validate_json(raw_text)

    data.lesson_no = lesson_no
    return data


def init_db(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Khởi tạo SQLite DB với schema.sql và bật WAL + Foreign Keys."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(schema_sql)
    conn.commit()
    return conn


def upsert_lesson_data(
    conn: sqlite3.Connection,
    book_code: str,
    book_title: str,
    total_lessons: int,
    lesson_data: dict,
) -> int:
    """
    Upsert 1 bài học vào SQLite mà KHÔNG làm mất bảng srs_progress hay audio_path đã có.
    Trả về lesson_id.
    """
    cur = conn.cursor()

    # 1. Upsert book (không dùng INSERT OR REPLACE để tránh ON DELETE CASCADE)
    cur.execute(
        """
        INSERT INTO books (code, title, total_lessons)
        VALUES (?, ?, ?)
        ON CONFLICT(code) DO UPDATE SET
            title = excluded.title,
            total_lessons = MAX(books.total_lessons, excluded.total_lessons)
        """,
        (book_code, book_title, total_lessons),
    )
    book_id = cur.execute("SELECT id FROM books WHERE code = ?", (book_code,)).fetchone()["id"]

    # 2. Upsert lesson
    lesson_no = int(lesson_data["lesson_no"])
    objectives_json = json.dumps(lesson_data.get("objectives", []), ensure_ascii=False)
    cur.execute(
        """
        INSERT INTO lessons (book_id, lesson_no, title_zh, title_pinyin, title_vi, objectives)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(book_id, lesson_no) DO UPDATE SET
            title_zh = excluded.title_zh,
            title_pinyin = excluded.title_pinyin,
            title_vi = excluded.title_vi,
            objectives = excluded.objectives
        """,
        (
            book_id,
            lesson_no,
            lesson_data.get("title_zh", f"第{lesson_no}课"),
            lesson_data.get("title_pinyin", ""),
            lesson_data.get("title_vi", f"Bài {lesson_no}"),
            objectives_json,
        ),
    )
    lesson_id = cur.execute(
        "SELECT id FROM lessons WHERE book_id = ? AND lesson_no = ?",
        (book_id, lesson_no),
    ).fetchone()["id"]

    # 3. Upsert vocab — giữ nguyên id và audio_path cũ để không mất srs_progress!
    existing_vocab_rows = cur.execute(
        "SELECT id, hanzi, audio_path FROM vocab WHERE lesson_id = ?",
        (lesson_id,),
    ).fetchall()
    existing_vocab_map = {row["hanzi"]: (row["id"], row["audio_path"]) for row in existing_vocab_rows}

    for item in lesson_data.get("vocab", []):
        hanzi = item["hanzi"].strip()
        text_no = int(item.get("text_no", 1))
        pinyin = item.get("pinyin", "").strip()
        pos = item.get("pos", "").strip()
        meaning_vi = item.get("meaning_vi", "").strip()
        han_viet = item.get("han_viet", "").strip()
        is_proper_noun = 1 if item.get("is_proper_noun") else 0
        incoming_audio = item.get("audio_path")

        if hanzi in existing_vocab_map:
            vocab_id, old_audio = existing_vocab_map[hanzi]
            cur.execute(
                """
                UPDATE vocab
                SET text_no = ?, pinyin = ?, pos = ?, meaning_vi = ?,
                    han_viet = ?, is_proper_noun = ?, audio_path = COALESCE(?, audio_path)
                WHERE id = ?
                """,
                (text_no, pinyin, pos, meaning_vi, han_viet, is_proper_noun, incoming_audio or old_audio, vocab_id),
            )
        else:
            cur.execute(
                """
                INSERT INTO vocab (
                    lesson_id, text_no, hanzi, pinyin, pos,
                    meaning_vi, han_viet, is_proper_noun, audio_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lesson_id, text_no, hanzi, pinyin, pos, meaning_vi, han_viet, is_proper_noun, incoming_audio),
            )

    # 4. Upsert dialogues — giữ audio_path của từng câu nếu text trùng khớp
    for dlg in lesson_data.get("dialogues", []):
        text_no = int(dlg["text_no"])
        old_dlg = cur.execute(
            "SELECT lines_json FROM dialogues WHERE lesson_id = ? AND text_no = ?",
            (lesson_id, text_no),
        ).fetchone()
        old_audio_by_zh: dict[str, str] = {}
        if old_dlg and old_dlg["lines_json"]:
            try:
                for old_line in json.loads(old_dlg["lines_json"]):
                    if old_line.get("zh") and old_line.get("audio_path"):
                        old_audio_by_zh[old_line["zh"]] = old_line["audio_path"]
            except json.JSONDecodeError:
                pass

        normalized_lines = []
        for line in dlg.get("lines", []):
            zh_text = line.get("zh", "").strip()
            normalized_lines.append(
                {
                    "speaker": line.get("speaker", "A").strip(),
                    "gender": line.get("gender", "female") if line.get("gender") in ("male", "female") else "female",
                    "zh": zh_text,
                    "pinyin": line.get("pinyin", "").strip(),
                    "vi": line.get("vi", "").strip(),
                    "audio_path": line.get("audio_path") or old_audio_by_zh.get(zh_text),
                }
            )

        cur.execute(
            """
            INSERT INTO dialogues (lesson_id, text_no, context_zh, context_vi, lines_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(lesson_id, text_no) DO UPDATE SET
                context_zh = excluded.context_zh,
                context_vi = excluded.context_vi,
                lines_json = excluded.lines_json
            """,
            (
                lesson_id,
                text_no,
                dlg.get("context_zh", "").strip(),
                dlg.get("context_vi", "").strip(),
                json.dumps(normalized_lines, ensure_ascii=False),
            ),
        )

    # 5. Refresh grammar_notes (không ảnh hưởng srs_progress)
    cur.execute("DELETE FROM grammar_notes WHERE lesson_id = ?", (lesson_id,))
    for note in lesson_data.get("grammar_notes", []):
        note_type = note.get("note_type", "grammar")
        if note_type not in ("grammar", "tip"):
            note_type = "grammar"
        examples = note.get("examples", [])
        cur.execute(
            """
            INSERT INTO grammar_notes (
                lesson_id, note_type, title_zh, title_vi, explanation_vi, examples_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lesson_id,
                note_type,
                note.get("title_zh", "").strip(),
                note.get("title_vi", "").strip(),
                note.get("explanation_vi", "").strip(),
                json.dumps(examples, ensure_ascii=False),
            ),
        )

    # 6. Refresh exercises (không ảnh hưởng srs_progress)
    cur.execute("DELETE FROM exercises WHERE lesson_id = ?", (lesson_id,))
    for ex in lesson_data.get("exercises", []):
        ex_type = ex.get("ex_type", "mcq")
        if ex_type not in ("fill_blank", "mcq"):
            ex_type = "mcq"
        question_obj = ex.get("question") if "question" in ex else ex.get("question_json", {})
        if isinstance(question_obj, str):
            question_json_str = question_obj
        else:
            question_json_str = json.dumps(question_obj, ensure_ascii=False)
        cur.execute(
            """
            INSERT INTO exercises (lesson_id, ex_type, question_json)
            VALUES (?, ?, ?)
            """,
            (lesson_id, ex_type, question_json_str),
        )

    conn.commit()
    return lesson_id


def import_json_to_db(
    json_dir: Path = PARSED_JSON_DIR,
    db_path: Path = DEFAULT_DB_PATH,
    book_code: Optional[str] = None,
    book_title: Optional[str] = None,
    total_lessons: Optional[int] = None,
) -> int:
    """
    Đọc toàn bộ file JSON checkpoint trong data/parsed_json/ và nạp/upsert vào hsk_trainer.db
    mà không làm mất bảng srs_progress.
    """
    conn = init_db(db_path)
    pattern = f"{book_code}_lesson_*.json" if book_code else "*_lesson_*.json"
    json_files = sorted(json_dir.glob(pattern))
    if not json_files:
        print(f"[Import] Không tìm thấy file JSON nào khớp '{pattern}' trong {json_dir}")
        conn.close()
        return 0

    imported_count = 0
    file_re = re.compile(r"^(?P<code>.+)_lesson_(?P<no>\d+)\.json$")

    for jf in json_files:
        match = file_re.match(jf.name)
        inferred_code = match.group("code") if match else (book_code or "NEW_HSK_1")
        cfg = BOOK_CONFIGS.get(inferred_code, {})
        resolved_title = book_title or cfg.get("title", inferred_code)
        resolved_total = total_lessons or cfg.get("total_lessons", 15)

        payload = json.loads(jf.read_text(encoding="utf-8"))
        lesson_id = upsert_lesson_data(
            conn=conn,
            book_code=inferred_code,
            book_title=resolved_title,
            total_lessons=resolved_total,
            lesson_data=payload,
        )
        imported_count += 1
        print(
            f"[Import] Đã nạp {jf.name} -> {inferred_code} / Bài {payload.get('lesson_no')} "
            f"(lesson_id={lesson_id})"
        )

    conn.close()
    print(f"[Import] Hoàn tất! Tổng số bài đã nạp/cập nhật: {imported_count}")
    return imported_count


def load_page_map(book_code: str, page_config_path: Optional[Path]) -> dict[int, tuple[int, int]]:
    page_map: dict[int, tuple[int, int]] = dict(
        BOOK_CONFIGS.get(book_code, {}).get("lesson_pages", {})
    )
    if page_config_path:
        raw = json.loads(page_config_path.read_text(encoding="utf-8"))
        for k, v in raw.items():
            page_map[int(k)] = (int(v[0]), int(v[1]))
    return page_map


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bóc tách PDF New HSK bằng PyMuPDF + Gemini Vision -> JSON -> SQLite."
    )
    parser.add_argument("--pdf", type=Path, help="Đường dẫn file PDF giáo trình gốc")
    parser.add_argument("--book-code", default="NEW_HSK_1", help="Mã sách (VD: NEW_HSK_1, NEW_HSK_2)")
    parser.add_argument("--book-title", default=None, help="Tên hiển thị của sách (tùy chọn)")
    parser.add_argument("--total-lessons", type=int, default=None, help="Tổng số bài của sách")
    parser.add_argument("--lessons", default="1-15", help="Danh sách bài cần bóc tách (VD: 1-15 hoặc 1,2,3)")
    parser.add_argument("--page-config", type=Path, default=None, help="File JSON ánh xạ {lesson_no: [start, end]}")
    parser.add_argument("--dpi", type=int, default=150, help="Độ phân giải render PNG (mặc định: 150)")
    parser.add_argument("--model", default="gemini-2.5-flash", help="Model Gemini Vision (mặc định: gemini-2.5-flash)")
    parser.add_argument("--force", action="store_true", help="Ghi đè file JSON checkpoint nếu đã tồn tại")
    parser.add_argument("--import-only", action="store_true", help="Chỉ nạp các file JSON đã có vào SQLite")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Đường dẫn SQLite database")

    args = parser.parse_args()
    PARSED_JSON_DIR.mkdir(parents=True, exist_ok=True)

    if not args.import_only:
        if not args.pdf:
            parser.error("Cần truyền --pdf <đường_dẫn_pdf> (hoặc dùng --import-only để nạp JSON có sẵn).")
        if not args.pdf.exists():
            print(f"[Lỗi] Không tìm thấy file PDF: {args.pdf}", file=sys.stderr)
            sys.exit(1)

        lesson_numbers = parse_lessons_arg(args.lessons)
        page_map = load_page_map(args.book_code, args.page_config)

        for lesson_no in lesson_numbers:
            checkpoint_path = PARSED_JSON_DIR / f"{args.book_code}_lesson_{lesson_no:02d}.json"
            if checkpoint_path.exists() and not args.force:
                print(f"[Skip] Bài {lesson_no:02d} đã có checkpoint tại {checkpoint_path.name} (dùng --force để trích xuất lại).")
                continue

            if lesson_no not in page_map:
                print(
                    f"[Cảnh báo] Chưa cấu hình khoảng trang PDF cho {args.book_code} Bài {lesson_no}. "
                    f"Hãy cập nhật BOOK_CONFIGS hoặc truyền --page-config."
                )
                continue

            start_p, end_p = page_map[lesson_no]
            print(f"[Extract] Bài {lesson_no:02d}: Đang render trang {start_p}–{end_p} (DPI={args.dpi})...")
            images = render_pdf_pages_to_png(args.pdf, start_p, end_p, dpi=args.dpi)
            print(f"[Extract] Bài {lesson_no:02d}: Gửi {len(images)} ảnh tới {args.model}...")
            extracted = extract_lesson_with_gemini(
                lesson_no=lesson_no,
                page_images=images,
                model_name=args.model,
            )
            checkpoint_path.write_text(
                extracted.model_dump_json(indent=2, exclude_none=False),
                encoding="utf-8",
            )
            print(f"[Saved] Đã lưu checkpoint: {checkpoint_path}")

    import_json_to_db(
        json_dir=PARSED_JSON_DIR,
        db_path=args.db,
        book_code=args.book_code,
        book_title=args.book_title,
        total_lessons=args.total_lessons,
    )


if __name__ == "__main__":
    main()

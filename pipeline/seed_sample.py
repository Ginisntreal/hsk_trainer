"""
Khởi tạo database hsk_trainer.db từ pipeline/schema.sql và nạp dữ liệu mẫu chuẩn
của Bài 1: "AI小语，你好！" (Giáo trình New HSK 1 - bản 3.0 tiếng Việt)
để có thể chạy Web UI và test ngay lập tức mà không cần Gemini API.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pipeline.extract_book import (
    DEFAULT_DB_PATH,
    PARSED_JSON_DIR,
    init_db,
    upsert_lesson_data,
)

SAMPLE_BOOK_CODE = "NEW_HSK_1"
SAMPLE_BOOK_TITLE = "Giáo trình New HSK 1 (Bản 3.0 Tiếng Việt)"
SAMPLE_TOTAL_LESSONS = 15

SAMPLE_LESSON_1 = {
    "lesson_no": 1,
    "title_zh": "AI小语，你好！",
    "title_pinyin": "AI Xiǎoyǔ, nǐ hǎo!",
    "title_vi": "Chào AI Tiểu Ngữ!",
    "objectives": [
        "Biết cách chào hỏi tiếng Trung trong tình huống thân mật và trang trọng (你好, 您好, 你们好).",
        "Biết cách hỏi thăm sức khỏe và đáp lại tự nhiên (你好吗？ / 我很好，谢谢！).",
        "Biết nói lời cảm ơn, xin lỗi, đáp lại và chào tạm biệt (谢谢, 不客气, 对不起, 没关系, 再见).",
    ],
    "vocab": [
        {
            "text_no": 1,
            "hanzi": "你",
            "pinyin": "nǐ",
            "pos": "代",
            "meaning_vi": "bạn, anh, chị, cậu",
            "han_viet": "Nhĩ",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "好",
            "pinyin": "hǎo",
            "pos": "形",
            "meaning_vi": "tốt, khỏe, đẹp",
            "han_viet": "Hảo",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "吗",
            "pinyin": "ma",
            "pos": "助",
            "meaning_vi": "không, à (trợ từ nghi vấn cuối câu)",
            "han_viet": "Ma",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "我",
            "pinyin": "wǒ",
            "pos": "代",
            "meaning_vi": "tôi, tớ, mình",
            "han_viet": "Ngã",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "很",
            "pinyin": "hěn",
            "pos": "副",
            "meaning_vi": "rất",
            "han_viet": "Ngận",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "谢谢",
            "pinyin": "xièxie",
            "pos": "动",
            "meaning_vi": "cảm ơn",
            "han_viet": "Tạ tạ",
            "is_proper_noun": False,
        },
        {
            "text_no": 1,
            "hanzi": "小语",
            "pinyin": "Xiǎoyǔ",
            "pos": "专名",
            "meaning_vi": "Tiểu Ngữ (tên trợ lý học tiếng Trung AI)",
            "han_viet": "Tiểu Ngữ",
            "is_proper_noun": True,
        },
        {
            "text_no": 2,
            "hanzi": "您",
            "pinyin": "nín",
            "pos": "代",
            "meaning_vi": "ngài, ông, bà, thầy, cô (kính ngữ của 你)",
            "han_viet": "Nâm",
            "is_proper_noun": False,
        },
        {
            "text_no": 2,
            "hanzi": "你们",
            "pinyin": "nǐmen",
            "pos": "代",
            "meaning_vi": "các bạn, các anh chị",
            "han_viet": "Nhĩ môn",
            "is_proper_noun": False,
        },
        {
            "text_no": 2,
            "hanzi": "不客气",
            "pinyin": "bú kèqi",
            "pos": "短语",
            "meaning_vi": "không có gì, đừng khách sáo",
            "han_viet": "Bất khách khí",
            "is_proper_noun": False,
        },
        {
            "text_no": 3,
            "hanzi": "对不起",
            "pinyin": "duìbuqǐ",
            "pos": "动",
            "meaning_vi": "xin lỗi",
            "han_viet": "Đối bất khởi",
            "is_proper_noun": False,
        },
        {
            "text_no": 3,
            "hanzi": "没关系",
            "pinyin": "méi guānxi",
            "pos": "短语",
            "meaning_vi": "không sao đâu, không có gì",
            "han_viet": "Một quan hệ",
            "is_proper_noun": False,
        },
        {
            "text_no": 3,
            "hanzi": "再见",
            "pinyin": "zàijiàn",
            "pos": "动",
            "meaning_vi": "tạm biệt, hẹn gặp lại",
            "han_viet": "Tái kiến",
            "is_proper_noun": False,
        },
    ],
    "dialogues": [
        {
            "text_no": 1,
            "context_zh": "在教室里，大卫第一次见到AI小语。",
            "context_vi": "Trong lớp học, Đại Vệ lần đầu gặp trợ lý AI Tiểu Ngữ.",
            "lines": [
                {
                    "speaker": "大卫 (Đại Vệ)",
                    "gender": "male",
                    "zh": "AI小语，你好！",
                    "pinyin": "AI Xiǎoyǔ, nǐ hǎo!",
                    "vi": "AI Tiểu Ngữ, xin chào!",
                },
                {
                    "speaker": "AI小语 (Tiểu Ngữ)",
                    "gender": "female",
                    "zh": "你好！你好吗？",
                    "pinyin": "Nǐ hǎo! Nǐ hǎo ma?",
                    "vi": "Xin chào! Bạn có khỏe không?",
                },
                {
                    "speaker": "大卫 (Đại Vệ)",
                    "gender": "male",
                    "zh": "我很好，谢谢！你呢？",
                    "pinyin": "Wǒ hěn hǎo, xièxie! Nǐ ne?",
                    "vi": "Tôi rất khỏe, cảm ơn! Còn bạn thì sao?",
                },
                {
                    "speaker": "AI小语 (Tiểu Ngữ)",
                    "gender": "female",
                    "zh": "我也很好。",
                    "pinyin": "Wǒ yě hěn hǎo.",
                    "vi": "Tôi cũng rất khỏe.",
                },
            ],
        },
        {
            "text_no": 2,
            "context_zh": "在学校门口，学生们向老师问好。",
            "context_vi": "Ở cổng trường, các học sinh chào hỏi thầy giáo.",
            "lines": [
                {
                    "speaker": "玛丽 (Mary)",
                    "gender": "female",
                    "zh": "老师，您好！",
                    "pinyin": "Lǎoshī, nín hǎo!",
                    "vi": "Thưa thầy, em chào thầy ạ!",
                },
                {
                    "speaker": "王老师 (Thầy Vương)",
                    "gender": "male",
                    "zh": "你们好！",
                    "pinyin": "Nǐmen hǎo!",
                    "vi": "Chào các em!",
                },
                {
                    "speaker": "玛丽 (Mary)",
                    "gender": "female",
                    "zh": "谢谢老师！",
                    "pinyin": "Xièxie lǎoshī!",
                    "vi": "Em cảm ơn thầy ạ!",
                },
                {
                    "speaker": "王老师 (Thầy Vương)",
                    "gender": "male",
                    "zh": "不客气！",
                    "pinyin": "Bú kèqi!",
                    "vi": "Không có gì đâu!",
                },
            ],
        },
        {
            "text_no": 3,
            "context_zh": "下课后，大卫不小心撞到了玛丽。",
            "context_vi": "Sau giờ học, Đại Vệ vô tình va nhẹ vào Mary rồi chào tạm biệt.",
            "lines": [
                {
                    "speaker": "大卫 (Đại Vệ)",
                    "gender": "male",
                    "zh": "对不起！",
                    "pinyin": "Duìbuqǐ!",
                    "vi": "Xin lỗi nhé!",
                },
                {
                    "speaker": "玛丽 (Mary)",
                    "gender": "female",
                    "zh": "没关系！",
                    "pinyin": "Méi guānxi!",
                    "vi": "Không sao đâu!",
                },
                {
                    "speaker": "大卫 (Đại Vệ)",
                    "gender": "male",
                    "zh": "再见！",
                    "pinyin": "Zàijiàn!",
                    "vi": "Tạm biệt!",
                },
                {
                    "speaker": "玛丽 (Mary)",
                    "gender": "female",
                    "zh": "再见！",
                    "pinyin": "Zàijiàn!",
                    "vi": "Tạm biệt!",
                },
            ],
        },
    ],
    "grammar_notes": [
        {
            "note_type": "tip",
            "title_zh": "小语助阵：“您”的用法",
            "title_vi": "Tiểu Ngữ giúp sức: Cách dùng kính ngữ \"您\" (nín)",
            "explanation_vi": (
                "Chữ 您 (nín) là dạng tôn kính của 你 (nǐ), cấu tạo gồm chữ 你 ở trên và bộ 心 (tâm – trái tim) ở dưới, "
                "mang ý nghĩa đặt người đối diện trong lòng để bày tỏ sự kính trọng. "
                "Thường dùng khi giao tiếp với thầy cô giáo, người lớn tuổi, cấp trên hoặc khách hàng. "
                "Lưu ý: Trong tiếng Trung chuẩn thường KHÔNG nói '您们', khi chào nhiều người lớn tuổi hoặc cấp trên có thể dùng '你们好' hoặc '大家好'."
            ),
            "examples": [
                {
                    "zh": "老师，您好！",
                    "pinyin": "Lǎoshī, nín hǎo!",
                    "vi": "Thưa thầy/cô, em chào thầy/cô ạ!",
                },
                {
                    "zh": "您好，谢谢您！",
                    "pinyin": "Nín hǎo, xièxie nín!",
                    "vi": "Xin chào ngài, cảm ơn ngài ạ!",
                },
            ],
        },
        {
            "note_type": "grammar",
            "title_zh": "小语课堂：三声变调与问候句",
            "title_vi": "Lớp học Tiểu Ngữ: Biến điệu thanh 3 và câu hỏi với \"吗\"",
            "explanation_vi": (
                "1. Biến điệu thanh 3: Khi hai âm tiết mang thanh 3 đứng liền nhau (3 + 3), âm tiết thứ nhất đọc gần giống thanh 2 (2 + 3), "
                "nhưng khi viết Pinyin vẫn giữ nguyên dấu thanh 3 gốc. Ví dụ: 你好 (nǐ hǎo -> đọc như ní hǎo), 很好 (hěn hǎo -> đọc như hén hǎo).\n"
                "2. Câu hỏi với trợ từ 吗 (ma): Chỉ cần thêm 吗 vào cuối câu trần thuật để biến thành câu hỏi Có/Không."
            ),
            "examples": [
                {
                    "zh": "你好吗？",
                    "pinyin": "Nǐ hǎo ma?",
                    "vi": "Bạn có khỏe không?",
                },
                {
                    "zh": "我很好，谢谢！",
                    "pinyin": "Wǒ hěn hǎo, xièxie!",
                    "vi": "Tôi rất khỏe, cảm ơn!",
                },
            ],
        },
    ],
    "exercises": [
        {
            "ex_type": "mcq",
            "question": {
                "prompt_vi": "Khi gặp thầy cô giáo vào buổi sáng, bạn nên chào câu nào để thể hiện sự lễ phép?",
                "prompt_zh": "老师，______！",
                "pinyin": "Lǎoshī, ______!",
                "options": ["您好", "再见", "对不起", "不客气"],
                "answer": "您好",
                "explanation_vi": "Dùng kính ngữ '您好' (nín hǎo) để chào thầy cô, người lớn tuổi hoặc cấp trên.",
            },
        },
        {
            "ex_type": "mcq",
            "question": {
                "prompt_vi": "Khi có người vô tình va vào bạn và nói \"对不起！\", bạn nên đáp lại thế nào?",
                "prompt_zh": "A: 对不起！  B: ______！",
                "pinyin": "A: Duìbuqǐ!  B: ______!",
                "options": ["没关系", "谢谢", "你好", "你们好"],
                "answer": "没关系",
                "explanation_vi": "'没关系' (méi guānxi) nghĩa là 'Không sao đâu', là câu đáp chuẩn cho lời xin lỗi '对不起'.",
            },
        },
        {
            "ex_type": "fill_blank",
            "question": {
                "prompt_vi": "Điền từ thích hợp (chữ Hán) để đáp lại lời cảm ơn:",
                "prompt_zh": "A: 谢谢！  B: ______！",
                "pinyin": "Gợi ý: bú kèqi",
                "options": [],
                "answer": "不客气",
                "explanation_vi": "Đáp lại '谢谢' (cảm ơn) bằng '不客气' (không có gì / đừng khách sáo).",
            },
        },
    ],
}


def seed() -> None:
    conn = init_db(DEFAULT_DB_PATH)
    lesson_id = upsert_lesson_data(
        conn=conn,
        book_code=SAMPLE_BOOK_CODE,
        book_title=SAMPLE_BOOK_TITLE,
        total_lessons=SAMPLE_TOTAL_LESSONS,
        lesson_data=SAMPLE_LESSON_1,
    )
    conn.close()

    # Lưu kèm bản JSON checkpoint mẫu để tham khảo định dạng chuẩn
    PARSED_JSON_DIR.mkdir(parents=True, exist_ok=True)
    checkpoint_file = PARSED_JSON_DIR / f"{SAMPLE_BOOK_CODE}_lesson_01.json"
    if not checkpoint_file.exists():
        checkpoint_file.write_text(
            json.dumps(SAMPLE_LESSON_1, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"[Seed] Đã khởi tạo DB tại: {DEFAULT_DB_PATH}")
    print(f"[Seed] Đã nạp dữ liệu mẫu Bài 1 (AI小语，你好！) -> lesson_id={lesson_id}")
    print(f"[Seed] Thống kê: {len(SAMPLE_LESSON_1['vocab'])} từ mới (gồm 1 danh từ riêng), "
          f"{len(SAMPLE_LESSON_1['dialogues'])} bài khóa, "
          f"{len(SAMPLE_LESSON_1['grammar_notes'])} thẻ ngữ pháp/mẹo, "
          f"{len(SAMPLE_LESSON_1['exercises'])} câu bài tập.")


if __name__ == "__main__":
    seed()

"""
AI chấm chữ Hán viết tay trên giấy qua Camera/Webcam.
Hỗ trợ 2 chế độ (dùng thuần `requests`, không cần thêm thư viện nặng):
  1. Gemini Vision REST API (mặc định: gemini-2.5-flash)
  2. Ollama Local Vision API (mặc định: http://localhost:11434, qwen2.5vl:7b)
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Optional

import requests

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_SETTINGS: dict[str, str] = {
    "ai_provider": "gemini",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "qwen2.5vl:7b",
}


def read_env_gemini_key() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key and env_key != "your_key_here":
        return env_key
    env_file = BASE_DIR / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("GEMINI_API_KEY="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                if val and val != "your_key_here":
                    return val
    return ""


def strip_data_url_prefix(image_base64: str) -> tuple[str, str]:
    """Tách mime_type và chuỗi base64 thuần từ data URL."""
    s = (image_base64 or "").strip()
    if s.startswith("data:") and "," in s:
        header, data = s.split(",", 1)
        mime = header[5:].split(";", 1)[0] or "image/jpeg"
        return mime, data.strip()
    return "image/jpeg", s


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse JSON an toàn kể cả khi model bọc trong markdown ```json ... ```."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        obj = json.loads(match.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError("AI không trả về định dạng JSON hợp lệ.")


def build_prompt(
    target_hanzi: str = "",
    target_pinyin: str = "",
    target_meaning_vi: str = "",
    memory_mode: bool = False,
) -> str:
    if target_hanzi.strip():
        mode_desc = (
            "CHẾ ĐỘ KIỂM TRA TRÍ NHỚ (người học KHÔNG nhìn chữ mẫu, tự nhớ và viết ra giấy)."
            if memory_mode
            else "CHẾ ĐỘ TẬP VIẾT THEO MẪU (người học nhìn mẫu và tập viết ra giấy)."
        )
        target_block = (
            f"Từ/chữ đích cần viết: \"{target_hanzi}\" "
            f"(Pinyin: {target_pinyin or 'không rõ'}, Nghĩa: {target_meaning_vi or 'không rõ'}).\n"
            f"Bối cảnh: {mode_desc}"
        )
    else:
        target_block = (
            "CHẾ ĐỘ NHẬN DIỆN TỰ DO: Không có chữ đích trước. "
            "Hãy tự nhận diện chính xác chữ Hán người học viết trên giấy và chấm độ đẹp/cân đối."
        )

    return f"""Bạn là giáo viên dạy viết chữ Hán (HSK) tận tâm cho người Việt.
Hãy quan sát kỹ bức ảnh chụp chữ Hán viết tay trên giấy (nằm trong khung ô mễ) và đánh giá chính xác, khách quan, chi tiết bằng tiếng Việt.

{target_block}

Hãy trả về DUY NHẤT một object JSON với đúng các trường sau:
{{
  "recognized_hanzi": "Chữ Hán bạn nhìn thấy trên giấy (để rỗng \"\" nếu giấy trắng hoặc quá mờ không đọc được)",
  "is_correct": true hoặc false (so với từ đích; nếu chế độ tự do thì true khi nhận diện được chữ Hán rõ ràng),
  "beauty_score": số nguyên từ 0 đến 10 (0 nếu giấy trống/sai hoàn toàn; 1-4: Cần cải thiện; 5-6: Trung bình; 7-8: Đẹp; 9-10: Xuất sắc),
  "beauty_label": "Xuất sắc" | "Đẹp" | "Khá" | "Cần cải thiện" | "Chưa đọc được",
  "is_blank_or_unreadable": true hoặc false,
  "forgotten_assessment": true nếu người học có dấu hiệu quên bài (viết sai chữ, viết nhầm sang chữ khác, thiếu/sai bộ thủ nghiêm trọng, hoặc để giấy trống), ngược lại false,
  "stroke_issues": ["Liệt kê 1-3 lỗi nét/bố cục cụ thể bằng tiếng Việt, VD: 'Nét phẩy hơi ngắn', 'Bộ Nhân hơi lệch sang trái'"],
  "improvement_tips_vi": "1-2 câu nhận xét ngắn gọn, cụ thể cách sửa để chữ viết cân đối và đẹp hơn trong ô mễ",
  "memory_comment_vi": "Nhận xét về mức độ nhớ bài: nếu đúng thì khen ngắn gọn; nếu quên/viết sai nét thì chỉ rõ phần bị quên hoặc nhầm và gợi ý mẹo nhớ theo bộ thủ/âm Hán Việt",
  "suggested_srs_quality": 0 (nếu quên/sai chữ) hoặc 3 (nếu đúng chữ nhưng còn lúng túng/xấu/thiếu nét nhẹ) hoặc 5 (nếu viết đúng và đẹp >= 7 điểm)
}}

Lưu ý:
- Chấm công tâm nhưng khích lệ người mới học HSK 1.
- Nếu ảnh bị mờ, tối, nghiêng hoặc không thấy chữ viết tay trên giấy, đặt is_blank_or_unreadable = true và nhắc người dùng chỉnh lại giấy/ánh sáng.
- Chỉ xuất JSON thuần, không thêm văn bản giải thích bên ngoài."""


def normalize_evaluation(raw: dict[str, Any], target_hanzi: str = "") -> dict[str, Any]:
    recognized = str(raw.get("recognized_hanzi", "") or "").strip()
    is_blank = bool(raw.get("is_blank_or_unreadable", False))
    if not recognized:
        is_blank = True

    is_correct = bool(raw.get("is_correct", False))
    if is_blank:
        is_correct = False

    try:
        score = int(round(float(raw.get("beauty_score", 0))))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(10, score))

    label = str(raw.get("beauty_label", "") or "").strip()
    if not label:
        if is_blank:
            label = "Chưa đọc được"
        elif score >= 9:
            label = "Xuất sắc"
        elif score >= 7:
            label = "Đẹp"
        elif score >= 5:
            label = "Khá"
        else:
            label = "Cần cải thiện"

    forgotten = bool(raw.get("forgotten_assessment", False))
    if target_hanzi.strip() and (not is_correct) and (not is_blank):
        forgotten = True

    issues_raw = raw.get("stroke_issues", [])
    if isinstance(issues_raw, str):
        issues = [issues_raw] if issues_raw.strip() else []
    elif isinstance(issues_raw, list):
        issues = [str(x).strip() for x in issues_raw if str(x).strip()]
    else:
        issues = []

    try:
        srs_q = int(raw.get("suggested_srs_quality", 5 if is_correct and score >= 7 else (3 if is_correct else 0)))
    except (TypeError, ValueError):
        srs_q = 5 if is_correct and score >= 7 else (3 if is_correct else 0)
    if srs_q not in (0, 3, 5):
        srs_q = 5 if srs_q >= 4 else (3 if srs_q >= 2 else 0)

    return {
        "recognized_hanzi": recognized,
        "is_correct": is_correct,
        "beauty_score": score,
        "beauty_label": label,
        "is_blank_or_unreadable": is_blank,
        "forgotten_assessment": forgotten,
        "stroke_issues": issues,
        "improvement_tips_vi": str(raw.get("improvement_tips_vi", "") or "").strip(),
        "memory_comment_vi": str(raw.get("memory_comment_vi", "") or "").strip(),
        "suggested_srs_quality": srs_q,
    }


def call_gemini_vision(
    api_key: str,
    model: str,
    mime_type: str,
    raw_b64: str,
    prompt: str,
    timeout: int = 35,
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": raw_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    resp = requests.post(
        url,
        params={"key": api_key},
        json=payload,
        timeout=timeout,
    )
    if resp.status_code == 400 or resp.status_code == 403:
        detail = ""
        try:
            detail = resp.json().get("error", {}).get("message", resp.text)
        except Exception:
            detail = resp.text
        raise RuntimeError(f"Gemini API Key không hợp lệ hoặc bị từ chối: {detail}")
    if resp.status_code == 429:
        raise RuntimeError("Gemini API tạm hết hạn mức (rate limit). Hãy đợi vài giây rồi thử lại.")
    resp.raise_for_status()

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini không trả về kết quả phân tích cho ảnh này.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    return extract_json_object(text)


def call_ollama_vision(
    ollama_url: str,
    model: str,
    raw_b64: str,
    prompt: str,
    timeout: int = 90,
) -> dict[str, Any]:
    endpoint = f"{ollama_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2},
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [raw_b64],
            }
        ],
    }
    try:
        resp = requests.post(endpoint, json=payload, timeout=timeout)
    except requests.ConnectionError as exc:
        raise RuntimeError(
            f"Không kết nối được tới Ollama Local tại {ollama_url}. Hãy mở ứng dụng Ollama trên máy trước."
        ) from exc

    if resp.status_code == 404:
        raise RuntimeError(
            f"Không tìm thấy model '{model}' trong Ollama. Hãy chạy: ollama pull {model}"
        )
    resp.raise_for_status()
    data = resp.json()
    text = data.get("message", {}).get("content", "")
    return extract_json_object(text)


def list_ollama_models(ollama_url: str, timeout: int = 3) -> list[str]:
    endpoint = f"{ollama_url.rstrip('/')}/api/tags"
    resp = requests.get(endpoint, timeout=timeout)
    resp.raise_for_status()
    models = resp.json().get("models") or []
    return [str(m.get("name", "")) for m in models if m.get("name")]


def evaluate_handwriting(
    image_base64: str,
    settings: dict[str, str],
    target_hanzi: str = "",
    target_pinyin: str = "",
    target_meaning_vi: str = "",
    memory_mode: bool = False,
) -> dict[str, Any]:
    mime_type, raw_b64 = strip_data_url_prefix(image_base64)
    if not raw_b64 or len(raw_b64) < 100:
        raise ValueError("Ảnh chụp không hợp lệ hoặc bị rỗng.")

    provider = (settings.get("ai_provider") or "gemini").strip().lower()
    prompt = build_prompt(
        target_hanzi=target_hanzi,
        target_pinyin=target_pinyin,
        target_meaning_vi=target_meaning_vi,
        memory_mode=memory_mode,
    )

    if provider == "ollama":
        ollama_url = (settings.get("ollama_url") or DEFAULT_SETTINGS["ollama_url"]).strip()
        ollama_model = (settings.get("ollama_model") or DEFAULT_SETTINGS["ollama_model"]).strip()
        raw_result = call_ollama_vision(ollama_url, ollama_model, raw_b64, prompt)
        used_label = f"Ollama ({ollama_model})"
    else:
        api_key = (settings.get("gemini_api_key") or "").strip() or read_env_gemini_key()
        if not api_key:
            raise RuntimeError(
                "Chưa có Gemini API Key. Hãy bấm nút 'Cài đặt AI' để dán API Key miễn phí (hoặc chuyển sang Ollama Local)."
            )
        gemini_model = (settings.get("gemini_model") or DEFAULT_SETTINGS["gemini_model"]).strip()
        raw_result = call_gemini_vision(api_key, gemini_model, mime_type, raw_b64, prompt)
        used_label = f"Gemini ({gemini_model})"

    normalized = normalize_evaluation(raw_result, target_hanzi=target_hanzi)
    normalized["provider_used"] = used_label
    return normalized

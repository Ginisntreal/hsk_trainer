"""
Hệ thống tự động cập nhật HSK Trainer trực tiếp từ GitHub (không cần cài Git).
Hỗ trợ cả Public Repo và Private Repo (qua github_token trong updater_config.json).

Cách dùng CLI:
    python pipeline/auto_update.py --check
    python pipeline/auto_update.py --apply
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = BASE_DIR / "version.json"
CONFIG_FILE = BASE_DIR / "updater_config.json"
CONFIG_EXAMPLE_FILE = BASE_DIR / "updater_config.example.json"

# Chỉ ghi đè đúng danh sách cho phép này; TUYỆT ĐỐI KHÔNG đụng vào DB, audio_cache, python_portable, .env, updater_config.json
UPDATE_DIRS = [
    "app",
    "pipeline",
    "data/parsed_json",
]
UPDATE_FILES = [
    "version.json",
    "requirements_runtime.txt",
    "HocTiengTrung.bat",
    "CapNhat.bat",
]


def load_local_version() -> dict[str, Any]:
    if not VERSION_FILE.exists():
        return {"version": "0.0.0", "updated_at": "", "changelog": ""}
    try:
        return json.loads(VERSION_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"version": "0.0.0", "updated_at": "", "changelog": ""}


def load_updater_config() -> dict[str, Any]:
    cfg_path = CONFIG_FILE if CONFIG_FILE.exists() else CONFIG_EXAMPLE_FILE
    if not cfg_path.exists():
        return {"repo_owner": "", "repo_name": "hsk_trainer", "branch": "main", "github_token": ""}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return {
            "repo_owner": str(data.get("repo_owner", "")).strip(),
            "repo_name": str(data.get("repo_name", "hsk_trainer")).strip(),
            "branch": str(data.get("branch", "main")).strip() or "main",
            "github_token": str(data.get("github_token", "")).strip(),
        }
    except Exception:
        return {"repo_owner": "", "repo_name": "hsk_trainer", "branch": "main", "github_token": ""}


def is_config_ready(cfg: dict[str, Any]) -> bool:
    owner = cfg.get("repo_owner", "")
    repo = cfg.get("repo_name", "")
    return bool(owner and repo and owner != "YOUR_GITHUB_USERNAME")


def parse_version_tuple(ver: str) -> tuple[int, ...]:
    cleaned = str(ver or "0.0.0").strip().lstrip("vV")
    parts = []
    for seg in cleaned.split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])


def file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_github_headers(token: str, raw: bool = False) -> dict[str, str]:
    headers = {"User-Agent": "HSK-Trainer-Updater/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    headers["Accept"] = "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
    return headers


def fetch_remote_version(cfg: dict[str, Any], timeout: int = 12) -> dict[str, Any]:
    owner = cfg["repo_owner"]
    repo = cfg["repo_name"]
    branch = cfg["branch"]
    token = cfg["github_token"]

    if token:
        # Private repo: dùng GitHub Contents API với Bearer token
        url = f"https://api.github.com/repos/{owner}/{repo}/contents/version.json?ref={branch}"
        resp = requests.get(url, headers=build_github_headers(token, raw=True), timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and "content" in data and data.get("encoding") == "base64":
            decoded = base64.b64decode(data["content"]).decode("utf-8")
            return json.loads(decoded)
        return data

    # Public repo: dùng Raw URL (nhanh, không bị rate-limit API)
    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/version.json?t={int(time.time())}"
    resp = requests.get(raw_url, headers={"User-Agent": "HSK-Trainer-Updater/1.0"}, timeout=timeout)
    if resp.status_code == 404:
        # Fallback thử trường hợp repo có thư mục con hsk_trainer/
        alt_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/hsk_trainer/version.json?t={int(time.time())}"
        resp = requests.get(alt_url, headers={"User-Agent": "HSK-Trainer-Updater/1.0"}, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def check_update() -> dict[str, Any]:
    """
    Kiểm tra phiên bản mới nhất trên GitHub so với version.json hiện tại.
    """
    local_info = load_local_version()
    current_ver = str(local_info.get("version", "1.0.0"))
    cfg = load_updater_config()

    if not is_config_ready(cfg):
        return {
            "configured": False,
            "has_update": False,
            "current_version": current_ver,
            "latest_version": current_ver,
            "changelog": "",
            "updated_at": local_info.get("updated_at", ""),
            "message": "Chưa cấu hình GitHub repo trong updater_config.json.",
        }

    try:
        remote_info = fetch_remote_version(cfg)
        latest_ver = str(remote_info.get("version", current_ver))
        has_update = parse_version_tuple(latest_ver) > parse_version_tuple(current_ver)
        return {
            "configured": True,
            "has_update": has_update,
            "current_version": current_ver,
            "latest_version": latest_ver,
            "changelog": str(remote_info.get("changelog", "")),
            "updated_at": str(remote_info.get("updated_at", "")),
            "message": (
                f"Đã có phiên bản mới v{latest_ver}!"
                if has_update
                else f"Bạn đang dùng phiên bản mới nhất (v{current_ver})."
            ),
        }
    except Exception as exc:
        return {
            "configured": True,
            "has_update": False,
            "current_version": current_ver,
            "latest_version": current_ver,
            "changelog": "",
            "updated_at": local_info.get("updated_at", ""),
            "error": str(exc),
            "message": f"Không thể kết nối GitHub để kiểm tra cập nhật: {exc}",
        }


def locate_project_root(extracted_dir: Path) -> Path:
    """
    Tìm thư mục gốc chứa version.json & app/ bên trong zipball giải nén từ GitHub.
    Hỗ trợ cả repo đặt code ở root hoặc đặt trong thư mục con hsk_trainer/.
    """
    top_entries = [p for p in extracted_dir.iterdir() if p.is_dir()]
    if not top_entries:
        return extracted_dir
    repo_root = top_entries[0]
    if (repo_root / "app").is_dir() and (repo_root / "pipeline").is_dir():
        return repo_root
    nested = repo_root / "hsk_trainer"
    if (nested / "app").is_dir() and (nested / "pipeline").is_dir():
        return nested
    return repo_root


def apply_update(verbose: bool = True) -> dict[str, Any]:
    """
    Tải zipball từ GitHub, ghi đè an toàn các thư mục/file cho phép,
    cập nhật pip nếu requirements_runtime.txt đổi, chạy sync_db.py và gen_audio.py.
    """
    logs: list[str] = []

    def log(msg: str) -> None:
        logs.append(msg)
        if verbose:
            print(msg, flush=True)

    local_before = load_local_version()
    current_ver = str(local_before.get("version", "1.0.0"))
    cfg = load_updater_config()

    if not is_config_ready(cfg):
        msg = "[Lỗi] Chưa cấu hình repo_owner/repo_name trong updater_config.json."
        log(msg)
        return {
            "ok": False,
            "updated_from": current_ver,
            "updated_to": current_ver,
            "restart_required": False,
            "message": msg,
            "logs": logs,
        }

    owner = cfg["repo_owner"]
    repo = cfg["repo_name"]
    branch = cfg["branch"]
    token = cfg["github_token"]
    zip_url = f"https://api.github.com/repos/{owner}/{repo}/zipball/{branch}"

    req_hash_before = file_sha256(BASE_DIR / "requirements_runtime.txt")
    backend_hash_before = file_sha256(BASE_DIR / "app" / "main.py")

    tmp_dir = Path(tempfile.mkdtemp(prefix="hsk_trainer_update_"))
    try:
        log(f"[1/6] Đang tải bản cập nhật từ GitHub ({owner}/{repo}@{branch})...")
        zip_path = tmp_dir / "update.zip"
        with requests.get(
            zip_url,
            headers=build_github_headers(token, raw=False),
            stream=True,
            timeout=60,
        ) as resp:
            resp.raise_for_status()
            with zip_path.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 128):
                    if chunk:
                        f.write(chunk)

        log("[2/6] Đang giải nén gói cập nhật...")
        extract_dir = tmp_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        src_root = locate_project_root(extract_dir)

        log("[3/6] Đang cập nhật mã nguồn và bài học (giữ nguyên DB, SRS, audio_cache, .env)...")
        for rel_dir in UPDATE_DIRS:
            src_dir = src_root / rel_dir
            dst_dir = BASE_DIR / rel_dir
            if src_dir.is_dir():
                dst_dir.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)
                log(f"  ✓ Đã cập nhật thư mục: {rel_dir}/")

        for rel_file in UPDATE_FILES:
            src_file = src_root / rel_file
            dst_file = BASE_DIR / rel_file
            if src_file.is_file():
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
                log(f"  ✓ Đã cập nhật file: {rel_file}")

        req_hash_after = file_sha256(BASE_DIR / "requirements_runtime.txt")
        backend_hash_after = file_sha256(BASE_DIR / "app" / "main.py")
        restart_required = backend_hash_before != backend_hash_after

        if req_hash_after and req_hash_after != req_hash_before:
            log("[4/6] Phát hiện requirements_runtime.txt thay đổi -> Đang cài bổ sung thư viện...")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "-r",
                    str(BASE_DIR / "requirements_runtime.txt"),
                    "--quiet",
                    "--no-warn-script-location",
                ],
                cwd=str(BASE_DIR),
                check=True,
            )
            restart_required = True
        else:
            log("[4/6] Thư viện runtime không thay đổi -> Bỏ qua bước cài pip.")

        log("[5/6] Đang đồng bộ bài học mới vào SQLite (bảo toàn tiến độ SRS)...")
        sync_proc = subprocess.run(
            [sys.executable, str(BASE_DIR / "pipeline" / "sync_db.py")],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        for line in sync_proc.stdout.strip().splitlines():
            log(f"  {line}")

        log("[6/6] Đang tạo giọng đọc offline (.mp3) cho các từ/câu mới (bỏ qua file đã có)...")
        audio_proc = subprocess.run(
            [sys.executable, str(BASE_DIR / "pipeline" / "gen_audio.py")],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if audio_proc.returncode == 0:
            for line in audio_proc.stdout.strip().splitlines():
                log(f"  {line}")
        else:
            log("  [Cảnh báo] Không thể tạo audio ngay lúc này (sẽ tự dùng giọng đọc trình duyệt).")

        local_after = load_local_version()
        new_ver = str(local_after.get("version", current_ver))
        changelog = str(local_after.get("changelog", ""))

        final_msg = (
            f"Cập nhật thành công lên v{new_ver}! Hãy nhấp chuột phải vào biểu tượng HSK Trainer ở khay hệ thống chọn 'Khởi động lại server' (hoặc mở lại HSK_Trainer.exe)."
            if restart_required
            else f"Cập nhật thành công lên v{new_ver}! Hãy tải lại trang (F5) để dùng ngay bài học/giao diện mới."
        )
        log(f"\n[Hoàn tất] {final_msg}")

        return {
            "ok": True,
            "updated_from": current_ver,
            "updated_to": new_ver,
            "changelog": changelog,
            "restart_required": restart_required,
            "message": final_msg,
            "logs": logs,
        }
    except Exception as exc:
        err_msg = f"Cập nhật thất bại: {exc}"
        log(f"[Lỗi] {err_msg}")
        return {
            "ok": False,
            "updated_from": current_ver,
            "updated_to": current_ver,
            "restart_required": False,
            "message": err_msg,
            "logs": logs,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiểm tra và tự động cập nhật HSK Trainer từ GitHub.")
    parser.add_argument("--check", action="store_true", help="Chỉ kiểm tra xem có phiên bản mới không")
    parser.add_argument("--apply", action="store_true", help="Tải và áp dụng bản cập nhật mới nhất")
    args = parser.parse_args()

    if args.apply:
        res = apply_update(verbose=True)
        sys.exit(0 if res["ok"] else 1)
    else:
        res = check_update()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if not res.get("error") else 1)


if __name__ == "__main__":
    main()

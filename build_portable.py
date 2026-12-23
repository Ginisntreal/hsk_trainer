"""
Đóng gói HSK Trainer thành bộ Portable chạy trực tiếp trên Windows
(không cần cài Python hay Git trên máy người nhận).

Cách dùng:
    python build_portable.py
    python build_portable.py --include-audio   # (Tùy chọn) Đóng gói kèm sẵn toàn bộ .mp3

Kết quả:
    dist_portable/HSK_Trainer/
    dist_portable/HSK_Trainer_Portable.zip
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DIST_ROOT = BASE_DIR / "dist_portable"
CACHE_DIR = DIST_ROOT / ".cache"
PORTABLE_DIR = DIST_ROOT / "HSK_Trainer"
PYTHON_PORTABLE_DIR = PORTABLE_DIR / "python_portable"
ZIP_OUTPUT = DIST_ROOT / "HSK_Trainer_Portable.zip"

PYTHON_VERSION = "3.11.9"
PYTHON_EMBED_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_PTH_NAME = "python311._pth"
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
LAUNCHER_DIR = BASE_DIR / "launcher"
LAUNCHER_CS = LAUNCHER_DIR / "HSKTrainerLauncher.cs"
LAUNCHER_ICO = LAUNCHER_DIR / "hsk_trainer.ico"


def download_file(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  [Cache] Dùng lại file đã tải: {dest.name}")
        return dest
    print(f"  [Download] Đang tải {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "HSK-Trainer-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"  [Download] Xong ({size_mb:.2f} MB)")
    return dest


def patch_pth_file(python_dir: Path) -> None:
    pth_file = python_dir / PYTHON_PTH_NAME
    if not pth_file.exists():
        # Fallback tìm bất kỳ file *._pth nào
        candidates = list(python_dir.glob("*._pth"))
        if not candidates:
            raise FileNotFoundError(f"Không tìm thấy file ._pth trong {python_dir}")
        pth_file = candidates[0]

    lines = pth_file.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    has_parent = False
    has_import_site = False

    for line in lines:
        stripped = line.strip()
        if stripped == "#import site" or stripped == "import site":
            new_lines.append("import site")
            has_import_site = True
        else:
            if stripped == "..":
                has_parent = True
            new_lines.append(line)

    if not has_parent:
        # Thêm '..' trước 'import site' để nhận module dự án (app, pipeline)
        insert_idx = new_lines.index("import site") if has_import_site else len(new_lines)
        new_lines.insert(insert_idx, "..")
    if not has_import_site:
        new_lines.append("import site")

    pth_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print(f"  [Patch] Đã cập nhật {pth_file.name} (bật import site + thêm đường dẫn '..')")


def build_exe_launcher(output_exe: Path) -> None:
    """Tạo icon và biên dịch launcher/HSKTrainerLauncher.cs thành file .exe không hiện CMD."""
    if not CSC_EXE.exists():
        raise FileNotFoundError(f"Không tìm thấy trình biên dịch C# Windows tại {CSC_EXE}")
    if not LAUNCHER_CS.exists():
        raise FileNotFoundError(f"Không tìm thấy mã nguồn launcher tại {LAUNCHER_CS}")

    if not LAUNCHER_ICO.exists():
        subprocess.run(
            [sys.executable, str(LAUNCHER_DIR / "generate_icon.py"), str(LAUNCHER_ICO)],
            check=True,
        )

    output_exe.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(CSC_EXE),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        f"/win32icon:{LAUNCHER_ICO}",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.Drawing.dll",
        "/reference:System.Net.Http.dll",
        f"/out:{output_exe}",
        str(LAUNCHER_CS),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Biên dịch HSK_Trainer.exe thất bại:\n{proc.stdout}\n{proc.stderr}")
    size_kb = output_exe.stat().st_size / 1024
    print(f"  [Build EXE] Đã tạo {output_exe.name} ({size_kb:.1f} KB, không hiện CMD, có System Tray)")


def copy_project_files(include_audio: bool = False) -> None:
    ignore_pycache = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")

    # Copy thư mục
    for rel_dir in ["app", "pipeline", "data/parsed_json"]:
        src = BASE_DIR / rel_dir
        dst = PORTABLE_DIR / rel_dir
        if src.is_dir():
            shutil.copytree(src, dst, ignore=ignore_pycache, dirs_exist_ok=True)
            print(f"  [Copy] {rel_dir}/")

    # Tạo sẵn thư mục data/audio_cache
    audio_dst = PORTABLE_DIR / "data" / "audio_cache"
    audio_dst.mkdir(parents=True, exist_ok=True)
    if include_audio and (BASE_DIR / "data" / "audio_cache").is_dir():
        shutil.copytree(BASE_DIR / "data" / "audio_cache", audio_dst, dirs_exist_ok=True)
        mp3_count = len(list(audio_dst.glob("*.mp3")))
        print(f"  [Copy] data/audio_cache/ ({mp3_count} file .mp3)")

    # Copy các file đơn lẻ (chỉ để duy nhất HSK_Trainer.exe làm file chạy ở thư mục gốc Portable)
    for rel_file in [
        "version.json",
        "requirements_runtime.txt",
        "README.md",
    ]:
        src = BASE_DIR / rel_file
        if src.is_file():
            shutil.copy2(src, PORTABLE_DIR / rel_file)
            print(f"  [Copy] {rel_file}")

    # Copy updater_config.json (nếu có) hoặc copy bản example thành updater_config.json
    cfg_src = BASE_DIR / "updater_config.json"
    cfg_example = BASE_DIR / "updater_config.example.json"
    if cfg_src.is_file():
        shutil.copy2(cfg_src, PORTABLE_DIR / "updater_config.json")
        print("  [Copy] updater_config.json")
    elif cfg_example.is_file():
        shutil.copy2(cfg_example, PORTABLE_DIR / "updater_config.json")
        print("  [Copy] updater_config.example.json -> updater_config.json")


def create_portable_zip() -> float:
    if ZIP_OUTPUT.exists():
        ZIP_OUTPUT.unlink()
    print(f"[7/7] Đang nén {PORTABLE_DIR.name}/ -> {ZIP_OUTPUT.name} ...")
    with zipfile.ZipFile(ZIP_OUTPUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(PORTABLE_DIR.rglob("*")):
            if file_path.is_file():
                arcname = Path(PORTABLE_DIR.name) / file_path.relative_to(PORTABLE_DIR)
                zf.write(file_path, arcname=str(arcname))
    size_mb = ZIP_OUTPUT.stat().st_size / (1024 * 1024)
    return size_mb


def build(include_audio: bool = False) -> None:
    print("============================================================")
    print("  HSK Trainer - Đóng gói bản Portable cho Windows (64-bit)")
    print("============================================================")

    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    if PORTABLE_DIR.exists():
        print("[1/7] Dọn dẹp bản build cũ trong dist_portable/HSK_Trainer/ ...")
        shutil.rmtree(PORTABLE_DIR)
    else:
        print("[1/7] Chuẩn bị thư mục dist_portable/HSK_Trainer/ ...")
    PORTABLE_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[2/7] Tải và giải nén Python {PYTHON_VERSION} Embeddable (64-bit)...")
    py_zip = download_file(PYTHON_EMBED_URL, CACHE_DIR / f"python-{PYTHON_VERSION}-embed-amd64.zip")
    PYTHON_PORTABLE_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(py_zip, "r") as zf:
        zf.extractall(PYTHON_PORTABLE_DIR)
    patch_pth_file(PYTHON_PORTABLE_DIR)

    python_exe = PYTHON_PORTABLE_DIR / "python.exe"
    if not python_exe.exists():
        raise FileNotFoundError(f"Không tìm thấy {python_exe} sau khi giải nén!")

    print("[3/7] Tải get-pip.py và cài đặt pip vào python_portable/ ...")
    get_pip_py = download_file(GET_PIP_URL, CACHE_DIR / "get-pip.py")
    subprocess.run(
        [str(python_exe), str(get_pip_py), "--no-warn-script-location"],
        cwd=str(PYTHON_PORTABLE_DIR),
        check=True,
    )

    print("[4/7] Cài đặt thư viện runtime (requirements_runtime.txt) vào python_portable/ ...")
    subprocess.run(
        [
            str(python_exe),
            "-m",
            "pip",
            "install",
            "-r",
            str(BASE_DIR / "requirements_runtime.txt"),
            "--no-warn-script-location",
            "--no-cache-dir",
        ],
        cwd=str(BASE_DIR),
        check=True,
    )

    print("[5/7] Sao chép mã nguồn, bài học JSON và biên dịch HSK_Trainer.exe ...")
    copy_project_files(include_audio=include_audio)
    portable_exe = PORTABLE_DIR / "HSK_Trainer.exe"
    build_exe_launcher(portable_exe)
    # Đặt thêm 1 bản HSK_Trainer.exe ở thư mục gốc dự án để dùng trực tiếp trên máy dev
    shutil.copy2(portable_exe, BASE_DIR / "HSK_Trainer.exe")

    print("[6/7] Khởi tạo SQLite DB ban đầu (đủ 15 bài, chưa có tiến độ SRS) ...")
    subprocess.run(
        [str(python_exe), str(PORTABLE_DIR / "pipeline" / "sync_db.py")],
        cwd=str(PORTABLE_DIR),
        check=True,
    )

    # Dọn dẹp __pycache__ sinh ra trong quá trình sync_db
    for cache_dir in PORTABLE_DIR.rglob("__pycache__"):
        shutil.rmtree(cache_dir, ignore_errors=True)

    size_mb = create_portable_zip()
    print("\n============================================================")
    print(f"  HOÀN TẤT ĐÓNG GÓI PORTABLE!")
    print(f"  File ZIP : {ZIP_OUTPUT}")
    print(f"  Dung lượng: {size_mb:.2f} MB")
    print("============================================================")


def main() -> None:
    parser = argparse.ArgumentParser(description="Đóng gói bản Portable HSK Trainer cho Windows.")
    parser.add_argument(
        "--include-audio",
        action="store_true",
        help="Đóng gói kèm sẵn toàn bộ file .mp3 từ data/audio_cache/",
    )
    args = parser.parse_args()
    build(include_audio=args.include_audio)


if __name__ == "__main__":
    main()

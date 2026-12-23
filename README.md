# HSK Trainer — Ứng dụng học tiếng Trung Local (New HSK 3.0)

Ứng dụng web chạy hoàn toàn trên máy cá nhân (Windows) bám sát **Giáo trình New HSK 1 (Bản 3.0 tiếng Việt)** gồm đủ 15 bài học:
- **Từ mới & Tập viết**: Flashcard 3D lật mặt (phím tắt `Space`, `←`, `→`), âm Hán Việt, tập viết thứ tự nét bằng **Hanzi Writer** (ô mễ), chấm điểm **SRS (SM-2)**.
- **Bài khóa (课文 1–3)**: Hội thoại bong bóng chat phân vai nam/nữ, bật/tắt Pinyin & nghĩa tiếng Việt, phát cả đoạn tốc độ `0.75x` / `1.0x`.
- **Ngữ pháp & Mẹo (Tiểu Ngữ)**: Lớp học Tiểu Ngữ & Tiểu Ngữ giúp sức, bấm trực tiếp vào câu ví dụ để nghe phát âm.
- **Luyện tập**: Trắc nghiệm & điền từ trực tiếp, chấm điểm và hiện giải thích ngay.

---

## 1. Cách dùng bản Portable `.exe` (Khuyên dùng — không cần cài Python/Git)

1. Giải nén file **`HSK_Trainer_Portable.zip`** vào bất kỳ thư mục nào trên Windows.
2. Nhấp đúp vào **`HSK_Trainer.exe`**:
   - Không hiện cửa sổ CMD đen, ứng dụng mở trực tiếp trong **cửa sổ App riêng** gọn gàng.
   - Khi học xong hoặc muốn cập nhật, nhấp chuột phải vào biểu tượng chữ **汉** (màu đỏ) ở khay hệ thống góc dưới phải màn hình để: **Mở lại app**, **Cập nhật từ GitHub**, **Khởi động lại server**, hoặc **Thoát**.
3. Khi có bài học/tính năng mới, bấm nút **"Cập nhật ngay"** ở góc dưới bên trái giao diện web (hoặc chuột phải icon khay hệ thống → **Cập nhật từ GitHub**). Toàn bộ tiến độ **SRS** của bạn được giữ nguyên tuyệt đối.

---

## 2. Cài đặt từ mã nguồn Git (dành cho lập trình viên)

**Yêu cầu**: Máy tính Windows đã cài [Python 3.10+](https://www.python.org/downloads/) (nhớ tick *Add Python to PATH*) và [Git](https://git-scm.com/).

1. Tải mã nguồn về máy:
   ```powershell
   git clone <đường-dẫn-repo-của-bạn>
   cd hsk_trainer
   ```
2. Nhấp đúp vào **`setup_for_friend.bat`** để tự động:
   - Cài đặt các thư viện cần thiết (`requirements.txt`).
   - Nạp toàn bộ dữ liệu bài học từ `data/parsed_json/` vào SQLite (`data/hsk_trainer.db`).
   - Tạo sẵn giọng đọc tiếng Trung offline (`.mp3`) bằng `edge-tts`.
3. Nhấp đúp vào **`start_app.bat`** để khởi động ứng dụng — trình duyệt sẽ tự mở tại http://127.0.0.1:8000.

---

## 2. Cập nhật khi có bài học hoặc tính năng mới

Khi có bản cập nhật mới (ví dụ thêm HSK 2, HSK 3 hoặc tính năng giao diện mới), bạn chỉ cần:
1. Nhấp đúp vào **`update.bat`**.
2. Script sẽ tự chạy `git pull`, cập nhật thư viện, đồng bộ bài học mới vào database và tạo audio cho những từ mới chưa có.

> **Lưu ý**: File `data/hsk_trainer.db` nằm trong `.gitignore` và script `pipeline/sync_db.py` chỉ upsert bài học mà **tuyệt đối giữ nguyên bảng `srs_progress`**, nên lịch sử ôn tập SRS của bạn sẽ không bao giờ bị mất khi cập nhật.

---

## 3. Dành cho người biên soạn (thêm giáo trình mới từ PDF)

1. Tạo file `.env` từ `.env.example` và điền `GEMINI_API_KEY`.
2. Đặt file PDF vào `data/raw_pdfs/`.
3. Chạy bóc tách và tạo audio:
   ```powershell
   python pipeline\extract_book.py --pdf "data\raw_pdfs\HSK1 - Tiếng Việt (3.0).pdf" --book-code NEW_HSK_1 --lessons 1-15
   python pipeline\gen_audio.py --book-code NEW_HSK_1
   ```
4. Commit và push thư mục `data/parsed_json/` lên Git để mọi người chạy `update.bat` lấy về.

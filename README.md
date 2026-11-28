<div align="center">

# WordPress Agent

**Viết bài SEO, chỉnh ảnh làm nét AI cục bộ và đồng bộ 2 chiều với nhiều website WordPress / WooCommerce — chạy ngay trên máy của bạn.**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![WooCommerce](https://img.shields.io/badge/WordPress-WooCommerce-21759B?logo=wordpress&logoColor=white)
![Gradio](https://img.shields.io/badge/UI-Gradio_6-4F46E5)
![AI](https://img.shields.io/badge/AI_Upscaler-Real--ESRGAN_ONNX-0F172A)
![Platform](https://img.shields.io/badge/Windows_1--Click_%7C_macOS_%7C_Linux-lightgrey)

<img src="docs/screenshots/r6_01_dashboard.png" alt="WordPress Agent Dashboard" width="900">

</div>

---

## Giới thiệu

WordPress Agent giúp bạn viết bài sản phẩm chuẩn SEO bằng Gemini AI, làm nét/cắt ảnh bằng **Real-ESRGAN AI cục bộ (chạy offline)**, chỉnh sửa & đồng bộ 2 chiều với WordPress như trang quản trị gốc, rồi đăng ngay hoặc hẹn giờ lên nhiều website cùng lúc.

Toàn bộ dữ liệu, ảnh và khoá API nằm ngay trên máy của bạn — không đi qua máy chủ trung gian nào ngoài Gemini và website WordPress của bạn.

## Tính năng nổi bật

| Tính năng | Mô tả |
|---|---|
| **Cài đặt 1-Click trên Windows** | File `WordPressAgent-Setup.exe` kèm sẵn Python 3.12 nhúng, toàn bộ thư viện và model AI Real-ESRGAN. Bấm Next → Finish là chạy offline, không cần cài Python hay mở terminal. |
| **AI viết bài chuẩn SEO** | Bảng thông số, ưu điểm, mô tả ngắn, điểm SEO tham khảo. Hỗ trợ tạo đơn lẻ và hàng loạt (CSV/Excel), mỗi website nhận phiên bản riêng tránh trùng lặp. |
| **Đồng bộ 2 chiều WordPress** | Kéo bài/sản phẩm từ WordPress về máy, lọc nâng cao theo khoảng ngày / trạng thái / thiếu ảnh / chưa có danh mục, sửa và đẩy ngược lên web kèm cảnh báo xung đột & page builder. |
| **Studio ảnh & Làm nét AI cục bộ** | Chạy Real-ESRGAN ONNX offline (`Làm nét giữ cỡ`, `Phóng to 2x`, `4x`), kéo thanh trượt **TRƯỚC / SAU** căn chỉnh chính xác từng pixel, cắt ảnh tương tác, danh sách ảnh dọc trực quan. |
| **Ghi đè ảnh giữ nguyên URL WP** | Đi kèm mini-plugin `wp-plugin/wpa-media-replace` giúp thay ảnh nét hơn ngay trên WordPress mà không đổi đường dẫn ảnh cũ (bảo toàn SEO, có khôi phục gốc). |
| **Hẹn giờ đăng linh hoạt** | Lịch đăng công khai đặt sẵn trên WordPress (`future`) nên vẫn lên đúng giờ dù đã tắt máy. |
| **Tổng quan theo khoảng ngày** | KPI, biểu đồ theo ngày và thống kê theo từng website với bộ lọc ngày linh hoạt. |

---

## Ảnh giao diện thực tế

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/r6_04_create_images_vlist.png" alt="Tạo bài và Chỉnh ảnh nhanh"><br><sub><b>Tạo bài → Ảnh & Chỉnh nhanh:</b> danh sách ảnh dọc cắt vuông, thanh trượt TRƯỚC/SAU căn chỉnh 0px và làm nét AI ngay cạnh nhau.</sub></td>
    <td width="50%"><img src="docs/screenshots/r6_05_studio_slider_2x.png" alt="Studio ảnh 2x Real-ESRGAN AI"><br><sub><b>Studio ảnh:</b> phóng to/làm nét 2x Real-ESRGAN AI offline, so sánh trực tiếp và ghi đè giữ nguyên URL WordPress.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/r6_06_studio_crop.png" alt="Cắt ảnh tương tác"><br><sub><b>Studio ảnh → Cắt ảnh:</b> kéo góc cắt ảnh tương tác trực tiếp ngay trong ứng dụng.</sub></td>
    <td width="50%"><img src="docs/screenshots/r6_02_posts.png" alt="Quản lý bài viết và đồng bộ WP"><br><sub><b>Bài viết:</b> đồng bộ 2 chiều WordPress, lọc theo khoảng ngày, danh mục, trạng thái và chỉnh chi tiết toàn chiều rộng.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/r6_03_create_content.png" alt="Tạo bài nội dung và xem trước"><br><sub><b>Tạo bài:</b> thanh nhập nhanh gọn gàng, xem trước từng website, sửa HTML và thanh thao tác dính đáy.</sub></td>
    <td width="50%"><img src="docs/screenshots/r6_07_settings.png" alt="Cài đặt Website và Template"><br><sub><b>Cài đặt:</b> quản lý kết nối WooCommerce/WP, logo watermark và mẫu prompt AI.</sub></td>
  </tr>
</table>

---

## Cài đặt và chạy

### Cách 1 (Khuyên dùng cho Windows): Bộ cài 1-Click — Không cần cài Python

> Xem hướng dẫn đầy đủ từng bước kèm ảnh chụp màn hình tại **[docs/HUONG_DAN_CAI_DAT_WINDOWS.md](docs/HUONG_DAN_CAI_DAT_WINDOWS.md)**.

1. Tải file **`WordPressAgent-Setup-x.y.z.exe`** tại mục **[Releases](https://github.com/iamqazolp/wordpressagent/releases)** (hoặc tải bản mới nhất trong tab **Actions → Build Windows 1-Click Installer → Artifacts**).
2. Bấm đúp file `.exe` → bấm **Next → Install → Finish** (nếu Windows SmartScreen hỏi, chọn **More info → Run anyway**). Không cần quyền Admin, không cần cài Python.
3. Mở biểu tượng **WordPress Agent** ngoài Desktop, điền **khoá Gemini API** (lần đầu) và sử dụng ngay tại <http://127.0.0.1:7860>.

### Cách 2 (macOS / Linux / Windows chạy từ mã nguồn)

**Yêu cầu:** Python **3.11 hoặc 3.12** ([tải tại python.org](https://www.python.org/downloads/), trên Windows nhớ tick **Add python.exe to PATH**) và kết nối Internet ở lần cài đầu tiên.

1. Giải nén `wordpress-agent-x.y.z.zip` (hoặc `git clone`) vào một thư mục cố định.
2. **Windows:** bấm đúp `WordPressAgent.pyw` (hoặc `Mo-ung-dung.bat`).
   **macOS / Linux:** chạy `./install.sh` rồi `./run.sh` (hoặc `python3 WordPressAgent.pyw`).
3. Điền **khoá Gemini API** khi được hỏi; trình duyệt tự mở tại <http://127.0.0.1:7860>.

### Cấu hình `.env`

File `.env` được tạo tự động khi chạy lần đầu, thường không cần sửa tay:

| Biến | Ý nghĩa |
|---|---|
| `GEMINI_API_KEY` | Khoá AI Gemini (bắt buộc) |
| `GEMINI_BASE_URL`, `GEMINI_MODEL` | Địa chỉ và mô hình AI (đã đặt sẵn) |
| `SERP_API_KEY` | Tuỳ chọn: tự tìm tài liệu sản phẩm trên Google. Để trống thì nhập URL tham khảo thủ công |
| `ENCRYPTION_KEY` | Tự sinh để mã hoá mật khẩu website — **không sửa hoặc xoá** |
| `PORT` | Cổng chạy, mặc định `7860` |
| `APP_USER`, `APP_PASSWORD` | Tuỳ chọn: bật đăng nhập khi chia sẻ trong mạng LAN |

---

## Kết nối Website WordPress / WooCommerce

Vào tab **Cài đặt → Website**, chọn **Thêm website mới** và điền:

| Ô | Lấy ở đâu |
|---|---|
| **URL** | Địa chỉ website, ví dụ `https://example.com` |
| **WooCommerce Key / Secret** (`ck_…` / `cs_…`) | WP Admin: **WooCommerce → Cài đặt → Nâng cao → REST API → Thêm khoá** (quyền **Đọc/Ghi**) |
| **WP Username + Application Password** | WP Admin: **Người dùng → Hồ sơ → Application Passwords** → đặt tên → *Add*. **Bắt buộc để tải & thay ảnh** |

Bấm **Kiểm tra kết nối** rồi **Lưu cấu hình**. Toàn bộ khoá và mật khẩu đều được mã hoá Fernet trước khi lưu vào SQLite.

### Plugin giữ nguyên URL ảnh WordPress (tuỳ chọn cho Studio ảnh)
Để dùng nút **Ghi đè giữ URL** trên ảnh đã đăng WordPress mà không làm hỏng đường dẫn SEO cũ: nén thư mục [`wp-plugin/wpa-media-replace`](wp-plugin/wpa-media-replace) thành `.zip` rồi cài qua **WP Admin → Plugin → Cài mới → Tải plugin lên**.

---

## Sao lưu & Cập nhật

- **Tự động sao lưu DB:** mỗi 20 giờ khi mở ứng dụng vào `data/backups/` (giữ 7 bản).
- **Sao lưu đầy đủ (DB + `.env` + logo):** bấm nút **Sao lưu** trong cửa sổ khởi động, hoặc chạy `backup.bat` / `./backup.sh`.
- **Cập nhật phiên bản mới:** chạy lại `WordPressAgent-Setup.exe` bản mới (hoặc giải nén ZIP bản mới đè lên thư mục cũ). File `.env`, cơ sở dữ liệu `data/wordpress_agent.db`, ảnh đã lưu và `backups/` **không bị ghi đè**.

---

## Dành cho nhà phát triển

```bash
python tools/install_deps.py                          # tạo .venv và cài thư viện (ưu tiên uv)
pip install -r requirements-dev.txt                   # pytest, pyflakes
python -m pytest -q                                   # chạy toàn bộ test (430+ tests)
python tools/make_release.py                          # đóng gói dist/wordpress-agent-<VERSION>.zip
python installer/windows/stage_bundle.py --source-only # kiểm tra staging sạch cho bộ cài Windows
```

### Đóng gói `WordPressAgent-Setup.exe` tự động bằng GitHub Actions
Workflow [`.github/workflows/build-windows-installer.yml`](.github/workflows/build-windows-installer.yml) chạy trên `windows-latest`:
- Tự động chạy khi push lên `main`, push tag `v*` (tự tạo GitHub Release), hoặc bấm **Run workflow** trong tab **Actions**.
- Đóng gói Python 3.12 độc lập (kèm Tkinter) + toàn bộ thư viện + model AI `realesr-general-x4v3.onnx` vào Inno Setup 6 (`installer/windows/WordPressAgent.iss`), sau đó chạy silent install + offline smoke test trước khi xuất file `.exe`.

Kiến trúc phân lớp `ui/ → services/ → core/ → db/` được bảo vệ tự động bởi `tests/test_architecture.py`.

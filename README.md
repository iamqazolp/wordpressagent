<div align="center">

# WordPress Agent

**Viết bài SEO bằng AI, đồng bộ 2 chiều và quản lý đăng / hẹn đăng cho nhiều website WordPress / WooCommerce — chạy gọn ngay trên máy của bạn.**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![WooCommerce](https://img.shields.io/badge/WordPress-WooCommerce-21759B?logo=wordpress&logoColor=white)
![Gradio](https://img.shields.io/badge/UI-Gradio_6-4F46E5)
![Platform](https://img.shields.io/badge/Windows_1--Click_%7C_macOS_%7C_Linux-lightgrey)

<img src="docs/screenshots/v18_01_create.png" alt="WordPress Agent — Tạo bài" width="900">

</div>

---

## Giới thiệu

WordPress Agent tập trung vào **6 tab phẳng, gọn nhẹ và ít cuộn trang** cho công việc viết và quản lý bài hằng ngày:

1. **Tạo bài** — Nhập tên sản phẩm, chọn website & mẫu prompt, để AI viết bài chuẩn SEO, gắn ảnh/danh mục/giá rồi đăng ngay, lưu kho hoặc hẹn giờ đăng.
2. **Crawl & Xào bài** — Quét sản phẩm từ một website nguồn, để AI viết lại kèm ảnh và giá, rồi lưu kho, đăng ngay hoặc hẹn giờ đăng rải.
3. **Kho bài** — Lưu trữ và đồng bộ 2 chiều với WordPress, lọc nâng cao, chỉnh sửa nội dung/giá/trạng thái và cập nhật ngược lên web kèm cảnh báo xung đột.
4. **Quản lý bài WP** — Duyệt, sửa trực tiếp bài viết/sản phẩm đang có trên WordPress/WooCommerce hoặc đưa vào thùng rác an toàn.
5. **Hẹn đăng** — Theo dõi toàn bộ lịch đăng đang chờ, chỉnh danh mục/tag, huỷ lịch hoặc xoá lịch.
6. **Cài đặt** — Quản lý kết nối website WordPress/WooCommerce (kèm watermark tuỳ chọn) và mẫu prompt AI.

Toàn bộ dữ liệu, ảnh và khoá API nằm ngay trên máy của bạn — không đi qua máy chủ trung gian nào ngoài API AI và website WordPress của bạn.

## Tính năng nổi bật

| Tính năng | Mô tả |
|---|---|
| **Cài đặt 1-Click trên Windows** | File `WordPressAgent-Setup.exe` đóng gói sẵn Python 3.12 nhúng và toàn bộ thư viện. Bấm Next → Finish là chạy ngay, không cần cài Python hay mở terminal. |
| **AI viết bài chuẩn SEO** | Tạo bài chi tiết có bảng thông số, ưu điểm, mô tả ngắn, điểm SEO tham khảo; hỗ trợ viết phiên bản riêng cho từng website tránh trùng lặp. |
| **Đồng bộ 2 chiều WordPress** | Kéo bài/sản phẩm từ WordPress về kho, lọc theo ngày / trạng thái / danh mục / thiếu ảnh, chỉnh sửa và cập nhật ngược lên web có cảnh báo xung đột & page builder. |
| **Quản lý trực tiếp trên WP** | Xem, sửa tiêu đề, nội dung, giá, trạng thái bài đang sống trên WordPress và đưa vào thùng rác an toàn (không xoá vĩnh viễn). |
| **Hẹn giờ đăng linh hoạt** | Hẹn chung 1 giờ hoặc mỗi website 1 giờ; lịch đăng công khai đặt sẵn trên WordPress (`future`) nên vẫn tự lên đúng giờ ngay cả khi tắt máy. |

---

## Ảnh giao diện thực tế (v1.8.0)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/v18_01_create.png" alt="Tab Tạo bài"><br><sub><b>1. Tạo bài:</b> thanh tạo nhanh 1 dòng, bố cục 2 cột rõ ràng, điểm SEO, tải ảnh gọn, hẹn đăng và thanh nút dính đáy.</sub></td>
    <td width="50%"><img src="docs/screenshots/v18_02_kho_bai.png" alt="Tab Kho bài"><br><sub><b>2. Kho bài:</b> lọc nhanh + bộ lọc nâng cao theo ngày/đồng bộ, đồng bộ 2 chiều WP và chỉnh chi tiết không lồng tab.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/v18_03_quan_ly_wp.png" alt="Tab Quản lý bài WP"><br><sub><b>3. Quản lý bài WP:</b> tải danh sách bài/sản phẩm trực tiếp từ WordPress để sửa nhanh hoặc đưa vào thùng rác.</sub></td>
    <td width="50%"><img src="docs/screenshots/v18_04_hen_dang.png" alt="Tab Hẹn đăng"><br><sub><b>4. Hẹn đăng:</b> theo dõi lịch đăng, chỉnh danh mục/tag của lịch đang chờ và huỷ/xoá nhanh.</sub></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/screenshots/v18_05_cai_dat.png" alt="Tab Cài đặt" width="600"><br><sub><b>5. Cài đặt:</b> quản lý kết nối WooCommerce/WordPress, logo watermark tuỳ chọn và mẫu prompt AI.</sub></td>
  </tr>
</table>

---

## Cài đặt và chạy

### Cách 1 (Khuyên dùng cho Windows): Bộ cài 1-Click — Không cần cài Python

> Xem hướng dẫn đầy đủ từng bước kèm ảnh chụp màn hình tại **[docs/HUONG_DAN_CAI_DAT_WINDOWS.md](docs/HUONG_DAN_CAI_DAT_WINDOWS.md)**.

1. Tải file **`WordPressAgent-Setup-1.9.0.exe`** tại mục **[Releases](https://github.com/iamqazolp/wordpressagent/releases/latest)**.
2. Bấm đúp file `.exe` → bấm **Next → Install → Finish** (nếu Windows SmartScreen hỏi, chọn **More info → Run anyway**). Không cần quyền Admin, không cần cài Python.
3. Mở biểu tượng **WordPress Agent** ngoài Desktop, điền **khoá API** (lần đầu) và sử dụng ngay tại <http://127.0.0.1:7860>.

### Cách 2 (macOS / Linux / Windows chạy từ mã nguồn)

**Yêu cầu:** Python **3.11 hoặc 3.12** ([tải tại python.org](https://www.python.org/downloads/), trên Windows nhớ tick **Add python.exe to PATH**) và kết nối Internet ở lần cài đầu tiên.

1. Giải nén `wordpress-agent-1.9.0.zip` (hoặc `git clone`) vào một thư mục cố định.
2. **Windows:** bấm đúp `WordPressAgent.pyw` (hoặc `Mo-ung-dung.bat`).
   **macOS / Linux:** chạy `./install.sh` rồi `./run.sh` (hoặc `python3 WordPressAgent.pyw`).
3. Điền **khoá API** khi được hỏi; trình duyệt tự mở tại <http://127.0.0.1:7860>.

### Cấu hình `.env`

File `.env` được tạo tự động khi chạy lần đầu, thường không cần sửa tay:

| Biến | Ý nghĩa |
|---|---|
| `GEMINI_API_KEY` | Khoá API AI (bắt buộc) |
| `GEMINI_BASE_URL`, `GEMINI_MODEL` | Địa chỉ và mô hình AI (mặc định `gpt-6.1-terra`) |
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
| **WP Username + Application Password** | WP Admin: **Thành viên → Hồ sơ → Mật khẩu ứng dụng** → đặt tên → *Thêm mới*. **Bắt buộc để tải ảnh & đồng bộ bài** |

Bấm **Kiểm tra kết nối** rồi **Lưu cấu hình**. Toàn bộ khoá và mật khẩu đều được mã hoá Fernet trước khi lưu vào SQLite.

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
python -m pytest -q                                   # chạy toàn bộ test (440+ tests)
python tools/make_release.py                          # đóng gói dist/wordpress-agent-<VERSION>.zip
python installer/windows/stage_bundle.py --source-only # kiểm tra staging sạch cho bộ cài Windows
```

### Đóng gói `WordPressAgent-Setup.exe` tự động bằng GitHub Actions
Workflow [`.github/workflows/build-windows-installer.yml`](.github/workflows/build-windows-installer.yml) chạy trên `windows-latest`:
- Tự động chạy khi push lên `main`, push tag `v*` (tự tạo GitHub Release), hoặc bấm **Run workflow** trong tab **Actions**.
- Đóng gói Python 3.12 độc lập (kèm Tkinter & VC++ DLL) + toàn bộ thư viện vào Inno Setup 6 (`installer/windows/WordPressAgent.iss`), sau đó chạy silent install + kiểm thử E2E trên đường dẫn có dấu tiếng Việt trước khi xuất file `.exe`.

Kiến trúc phân lớp `ui/ → services/ → core/ → db/` được bảo vệ tự động bởi `tests/test_architecture.py`.

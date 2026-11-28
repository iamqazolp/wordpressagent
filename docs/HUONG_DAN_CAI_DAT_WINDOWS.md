# Hướng dẫn cài đặt & sử dụng WordPress Agent trên Windows (1-Click)

Bộ cài **`WordPressAgent-Setup.exe`** đóng gói sẵn **Python 3.12 nhúng + toàn bộ thư viện + model AI làm nét ảnh Real-ESRGAN (chạy offline)** bằng Inno Setup. Người dùng **không cần tự cài Python**, **không cần mở dòng lệnh**, **không cần quyền quản trị viên (Admin)** và không bị báo nhầm virus như bản đóng gói PyInstaller.

---

## Phần 1 — Cài đặt 1-Click trên Windows (2 phút)

### Bước 1: Tải file bộ cài
1. Mở trang **Releases** trên GitHub của dự án:
   - `https://github.com/iamqazolp/wordpressagent/releases`
   *(Hoặc tải bản build mới nhất trong tab **Actions → Build Windows 1-Click Installer → Artifacts**).*
2. Tải file **`WordPressAgent-Setup-<phiên-bản>.exe`** (Windows 10 / 11 64-bit).

### Bước 2: Vượt cảnh báo Windows SmartScreen (nếu xuất hiện)
Vì đây là bộ cài nội bộ chưa mua chứng chỉ ký số thương mại (Code Signing), lần đầu mở file `.exe` Windows Defender SmartScreen có thể hiện màn hình xanh *"Windows protected your PC"*:

1. Bấm chữ **`More info`** (Thông tin khác).
2. Bấm nút **`Run anyway`** (Vẫn chạy).

> Bạn có thể đối chiếu mã SHA-256 của file `.exe` với tệp `SHA256SUMS.txt` đi kèm trên trang Release bằng lệnh PowerShell:
> ```powershell
> Get-FileHash .\WordPressAgent-Setup-1.7.0.exe -Algorithm SHA256
> ```

### Bước 3: Bấm Next → Install → Finish
1. Chọn thư mục cài đặt (mặc định: `%LOCALAPPDATA%\WordPress Agent`, hoàn toàn không hỏi quyền Admin và ghi dữ liệu mượt mà).
2. Tick chọn **Create a Desktop shortcut (Tạo biểu tượng ngoài Desktop)**.
3. Bấm **Install** (chờ khoảng 15–30 giây giải nén).
4. Bấm **Finish** (tick **Open WordPress Agent now** để mở ứng dụng ngay).

---

## Phần 2 — Lần mở đầu tiên & Cấu hình nhanh

1. Bấm đúp biểu tượng **WordPress Agent** ngoài Desktop (hoặc Start Menu → *WordPress Agent*).
2. Cửa sổ khởi động nhỏ xuất hiện (không có cửa sổ đen terminal). Vì thư viện và model AI đã cài sẵn, ứng dụng **không cần tải thư viện từ Internet**.
3. Nếu là lần chạy đầu tiên, hộp thoại **Khoá API** sẽ hỏi:
   - **Khoá Gemini API** *(bắt buộc — để AI viết bài)*: lấy miễn phí tại <https://aistudio.google.com/app/apikey>.
   - **Khoá SerpAPI** *(tuỳ chọn)*: tự tìm tài liệu tham khảo trên Google.
4. Sau khoảng 5–15 giây, trình duyệt tự động mở tại **`http://127.0.0.1:7860`**.

> **Lưu ý:** Thu nhỏ cửa sổ khởi động khi đang làm việc (đừng bấm X nếu chưa muốn dừng ứng dụng). Khi muốn tắt, bấm **Dừng ứng dụng** trong cửa sổ khởi động hoặc nút **Tắt ứng dụng** ở góc trên bên phải trang web.

---

## Phần 3 — Hướng dẫn nhanh 5 Tab giao diện (kèm ảnh thực tế)

### 1. Tab `Tổng quan` — Theo dõi hiệu suất theo khoảng ngày
- Lọc nhanh theo khoảng ngày (*Tất cả / Hôm nay / 7 ngày / 30 ngày / Tháng này / Tự chọn Từ ngày – Đến ngày*).
- Xem 6 chỉ số KPI (*Tổng bài, Đã đăng, Đã lưu, Lỗi, Thùng rác/Mất, Lịch chờ*), biểu đồ cột theo ngày và bảng tổng hợp theo từng website.

![Tổng quan Dashboard](screenshots/r6_01_dashboard.png)

---

### 2. Tab `Bài viết` — Đồng bộ 2 chiều với WordPress như quản trị gốc
- Gồm 3 mục con: **Danh sách & Sửa**, **Lịch đăng**, **Duyệt trực tiếp WP**.
- Bấm **Đồng bộ từ WP** để kéo bài/sản phẩm hiện có trên WordPress về máy, lọc theo từ khoá, website, trạng thái, danh mục, khoảng ngày, hoặc bài thiếu ảnh / chưa có danh mục.
- Chọn bài bất kỳ để mở 3 sub-tab rộng toàn màn hình: **Nội dung & Xem trước**, **Ảnh & Chỉnh nhanh**, **Đồng bộ WP**.
- Sửa xong bấm **Lưu** hoặc **Đẩy lên WP** (có tự động cảnh báo xung đột nếu bài trên web vừa bị người khác sửa, và cảnh báo nếu bài dùng Elementor/Flatsome/WPBakery).

![Quản lý bài viết và bộ lọc](screenshots/r6_02_posts.png)

---

### 3. Tab `Tạo bài` — Viết bài SEO & chỉnh ảnh ngay trong 1 màn hình
- **Thanh trên gọn gàng:** nhập *Tên sản phẩm*, chọn các *Website*, chọn *Mẫu prompt* và bấm **Tạo bài viết** (chế độ *Đơn lẻ* hoặc *Hàng loạt CSV/Excel*).
- **Sub-tab `Nội dung & Xem trước`:** xem trước bài viết chuẩn HTML cho từng website, kiểm tra điểm SEO, chỉnh tiêu đề, giá, danh mục & tag.

![Tạo bài nội dung và xem trước](screenshots/r6_03_create_content.png)

- **Sub-tab `Ảnh & Chỉnh nhanh`:**
  - Cột trái hiển thị **Danh sách ảnh dọc** (ảnh thu nhỏ cắt vuông bên trái, tên tệp + kích thước `W×H · KB · EXT` bên phải). Bấm vào bất kỳ dòng nào để chuyển ảnh đang sửa.
  - Khung giữa & phải mở sẵn **Chỉnh ảnh nhanh**: kéo thanh trượt **TRƯỚC / SAU** (căn chỉnh chính xác từng pixel), chọn **Làm nét AI** (*Làm nét giữ cỡ / Phóng to 2x / Phóng to 4x*), **Cắt ảnh**, xoay/lật, đổi kích thước, rồi bấm **Áp dụng chỉnh sửa** → **Lưu ảnh này vào bài**.
  - Thanh nút dính đáy luôn sẵn sàng: **Lưu vào kho**, **Đăng lên website**, **Kiểm tra trùng**.

![Tạo bài danh sách ảnh dọc và chỉnh ảnh nhanh](screenshots/r6_04_create_images_vlist.png)

---

### 4. Tab `Studio ảnh` — Làm nét AI offline, Cắt ảnh & Ghi đè giữ nguyên URL WordPress
- Hỗ trợ cả **Ảnh từ máy** và **Ảnh trên WordPress**.
- **Chế độ `So sánh`:** chạy model **Real-ESRGAN AI** cục bộ (không cần Internet, không tốn API), kéo thanh trượt **TRƯỚC / SAU** kiểm tra độ sắc nét rõ rệt.

![Studio ảnh làm nét AI 2x](screenshots/r6_05_studio_slider_2x.png)

- **Chế độ `Cắt ảnh`:** kéo 4 góc khung cắt tương tác → bấm **Confirm crop** → **Áp dụng cắt**.

![Studio ảnh cắt ảnh tương tác](screenshots/r6_06_studio_crop.png)

- **Ghi đè giữ nguyên URL trên WordPress:** muốn thay ảnh mờ bằng ảnh đã làm nét AI mà **giữ nguyên 100% đường dẫn URL cũ** (không hỏng link SEO, không gãy bài viết cũ):
  1. Vào thư mục cài đặt ứng dụng → mở thư mục `wp-plugin/` → nén thư mục `wpa-media-replace` thành file `.zip`.
  2. Trong WordPress Admin: **Plugin → Cài mới → Tải plugin lên** → chọn file zip vừa tạo → **Kích hoạt**.
  3. Quay lại **Studio ảnh → Ảnh trên WordPress**, chỉnh ảnh xong bấm **Ghi đè giữ URL** (có nút **Khôi phục gốc** nếu muốn hoàn tác).

---

### 5. Tab `Cài đặt` — Kết nối Website & Mẫu Prompt
- Quản lý danh sách website WordPress / WooCommerce (nhập URL, WooCommerce Key/Secret, WP Username + Application Password, logo Watermark) và bấm **Kiểm tra kết nối**.
- Quản lý các mẫu Prompt AI theo từng ngành hàng ở tab con **Template**.

![Cài đặt website và watermark](screenshots/r6_07_settings.png)

---

## Phần 4 — Sao lưu, Cập nhật & Xử lý sự cố

### Sao lưu dữ liệu
- Ứng dụng **tự động sao lưu** cơ sở dữ liệu mỗi 20 giờ vào `data\backups\` (giữ 7 bản gần nhất).
- Để sao lưu đầy đủ (gồm cơ sở dữ liệu + `.env` chứa khoá mã hoá + logo watermark): bấm nút **Sao lưu** trong cửa sổ khởi động, hoặc mở **Start Menu → WordPress Agent → Backup Data**. File zip lưu trong thư mục `backups\`.
- **Quan trọng:** không gửi file `.env` hoặc file backup zip cho người lạ vì có chứa khoá API và khoá mã hoá mật khẩu website.

### Cập nhật lên phiên bản mới (không mất dữ liệu)
1. Tắt WordPress Agent nếu đang chạy.
2. Tải file `WordPressAgent-Setup-<phiên-bản-mới>.exe` và bấm **Next → Install → Finish** đè lên thư mục cũ.
3. Bộ cài **tự động giữ nguyên** file `.env`, cơ sở dữ liệu `data\wordpress_agent.db`, ảnh đã lưu và các bản sao lưu cũ.

### Xử lý sự cố thường gặp
| Hiện tượng | Cách xử lý |
|---|---|
| Windows SmartScreen hiện màn hình xanh | Bấm **More info → Run anyway** (chỉ hỏi 1 lần duy nhất khi cài). |
| Lần đầu mở chờ 15–30 giây | Bình thường (Windows Defender quét file lần đầu); các lần sau mở chỉ mất vài giây. |
| Báo thiếu `GEMINI_API_KEY` | Bấm nút **Khoá API…** trên cửa sổ khởi động, dán khoá rồi bấm **Khởi động lại**. |
| Cổng `7860` đang bị chiếm | Bấm **Mở trình duyệt** nếu app đã mở sẵn, hoặc sửa `PORT=7861` trong file `.env` (Start Menu → *Open App Folder*). |
| Muốn chuyển sang máy tính mới | Chạy **Sao lưu**, cài bộ cài `.exe` ở máy mới, rồi chép file `.env` và thư mục `data\` sang thư mục cài đặt của máy mới. |

---

## Phần 5 — Dành cho quản trị repo: Tự động build bộ cài trên GitHub Actions

Mọi lần thay đổi code được **tự động đóng gói** trên máy ảo `windows-latest` của GitHub Actions qua workflow [`.github/workflows/build-windows-installer.yml`](../.github/workflows/build-windows-installer.yml):

### Cách 1: Phát hành bản chính thức (khuyên dùng — tự tạo GitHub Release)
```bash
# 1. Cập nhật số phiên bản trong file VERSION (ví dụ 1.7.0) và commit
git tag v1.7.0
git push origin main --tags
```
Sau ~5–8 phút, GitHub Actions tự động:
1. Tải Python 3.12 độc lập kèm Tkinter + cài toàn bộ thư viện (`requirements.txt` + `onnxruntime` + `tzdata`) + nhúng model AI `realesr-general-x4v3.onnx`.
2. Biên dịch file **`WordPressAgent-Setup-1.7.0.exe`** bằng Inno Setup 6.
3. Chạy **cài đặt im lặng (silent install) & kiểm thử smoke test offline** ngay trên máy Windows ảo.
4. Đăng cả `WordPressAgent-Setup-1.7.0.exe`, `wordpress-agent-1.7.0.zip` và `SHA256SUMS.txt` lên mục **GitHub Releases**.

### Cách 2: Chạy build thủ công ngay trên trình duyệt
1. Vào GitHub repo → tab **Actions** → chọn **Build Windows 1-Click Installer**.
2. Bấm **Run workflow** (có thể tick **Create/update GitHub Release** nếu muốn xuất thẳng ra Releases).
3. Chờ hoàn tất và tải bộ cài trong mục **Artifacts** (hoặc **Releases**).

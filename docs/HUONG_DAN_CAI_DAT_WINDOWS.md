# Hướng dẫn cài đặt & sử dụng chi tiết — WordPress Agent (v1.8)

Tài liệu hướng dẫn từng bước từ lúc tải bộ cài đến khi vận hành hằng ngày cho người dùng **không cần biết kỹ thuật / lập trình**.

> **Tải bộ cài Windows 1-Click mới nhất (`WordPressAgent-Setup-1.9.0.exe`):**
> https://github.com/iamqazolp/wordpressagent/releases/latest

---

## Mục lục
1. [Cài đặt 1-Click trên Windows (2 phút)](#1-cài-đặt-1-click-trên-windows-2-phút)
2. [Lần mở đầu tiên & nhập khoá API](#2-lần-mở-đầu-tiên--nhập-khoá-api)
3. [Tab `Cài đặt` — Kết nối Website WordPress / WooCommerce & Mẫu Prompt](#3-tab-cài-đặt--kết-nối-website-wordpress--woocommerce--mẫu-prompt)
4. [Tab `Tạo bài` — Viết bài SEO, đăng ngay hoặc hẹn giờ](#4-tab-tạo-bài--viết-bài-seo-đăng-ngay-hoặc-hẹn-giờ)
5. [Tab `Kho bài` — Đồng bộ 2 chiều, lọc bài & sửa bài cũ](#5-tab-kho-bài--đồng-bộ-2-chiều-lọc-bài--sửa-bài-cũ)
6. [Tab `Quản lý bài WP` — Sửa & xoá an toàn trực tiếp trên WordPress](#6-tab-quản-lý-bài-wp--sửa--xoá-an-toàn-trực-tiếp-trên-wordpress)
7. [Tab `Hẹn đăng` — Theo dõi, sửa danh mục & huỷ lịch đăng](#7-tab-hẹn-đăng--theo-dõi-sửa-danh-mục--huỷ-lịch-đăng)
8. [Sao lưu, chuyển máy tính mới & cập nhật phiên bản](#8-sao-lưu-chuyển-máy-tính-mới--cập-nhật-phiên-bản)
9. [Xử lý sự cố thường gặp (FAQ)](#9-xử-lý-sự-cố-thường-gặp-faq)

---

## 1. Cài đặt 1-Click trên Windows (2 phút)

Bộ cài **`WordPressAgent-Setup.exe`** đã đóng gói sẵn **Python 3.12 nhúng, bộ DLL hệ thống và toàn bộ thư viện**. Bạn **không cần cài Python**, **không cần mở dòng lệnh**, **không cần quyền quản trị (Admin)**.

### Bước 1: Tải file bộ cài
1. Mở trang tải bản phát hành mới nhất: https://github.com/iamqazolp/wordpressagent/releases/latest
2. Ở mục **Assets**, bấm tải duy nhất tệp **`WordPressAgent-Setup-1.9.0.exe`** (hỗ trợ Windows 10 / 11 bản 64-bit).

### Bước 2: Qua màn hình cảnh báo Windows SmartScreen (nếu xuất hiện)
Vì đây là phần mềm nội bộ chưa đăng ký chứng chỉ ký số thương mại, lần đầu mở file `.exe` Windows có thể hiện bảng xanh *"Windows protected your PC"*:
1. Bấm vào dòng chữ **`More info`** *(Thông tin khác)*.
2. Bấm nút **`Run anyway`** *(Vẫn chạy)*.

### Bước 3: Cài đặt (Next → Install → Finish)
1. **Chọn thư mục cài đặt:** để nguyên mặc định `%LOCALAPPDATA%\WordPress Agent` (nên giữ mặc định để ứng dụng lưu dữ liệu mượt mà không bị Windows chặn quyền ghi).
2. Tick chọn **`Create a Desktop shortcut (Tạo biểu tượng ngoài Desktop)`**.
3. Bấm **`Install`** và chờ khoảng 15–30 giây giải nén.
4. Khi hoàn tất, giữ tick **`Open WordPress Agent now`** rồi bấm **`Finish`**.

---

## 2. Lần mở đầu tiên & nhập khoá API

### 2.1. Cửa sổ khởi động (Launcher)
Khi mở biểu tượng **WordPress Agent** ngoài Desktop, một cửa sổ điều khiển nhỏ sẽ hiện lên (không có cửa sổ đen dòng lệnh):

| Nút trên cửa sổ | Chức năng |
|---|---|
| **Khởi động** | Bật ứng dụng (mặc định tự chạy ngay khi mở cửa sổ). |
| **Mở trình duyệt** | Mở lại giao diện web tại `http://127.0.0.1:7860` nếu bạn lỡ đóng tab trình duyệt. |
| **Dừng ứng dụng** | Tắt ứng dụng an toàn trước khi tắt máy hoặc cập nhật bản mới. |
| **Khởi động lại** | Khởi động lại sau khi đổi khoá API hoặc đổi cổng `PORT`. |
| **Khoá API…** | Nhập hoặc đổi khoá AI API / SerpAPI bất cứ lúc nào. |
| **Sao lưu** | Đóng gói toàn bộ dữ liệu + cấu hình + logo thành 1 file `.zip` an toàn trong thư mục `backups\`. |
| **Nhật ký** | Mở file `logs\app.log` để gửi cho kỹ thuật nếu gặp lỗi. |

> **Lưu ý:** Khi đang sử dụng, hãy **thu nhỏ (Minimize)** cửa sổ khởi động xuống thanh taskbar — đừng bấm dấu `X` trừ khi bạn muốn tắt ứng dụng. Bạn cũng có thể bấm nút **Tắt ứng dụng** ở góc trên bên phải trang web để tắt nhanh.

### 2.2. Nhập khoá API (bắt buộc để AI viết bài)
Lần chạy đầu tiên, hộp thoại **Khoá API** sẽ tự mở ra:
1. Dán **khoá API được cấp** (hoặc tạo tại https://aistudio.google.com/app/apikey) vào ô **Khoá API (bắt buộc)**.
2. Ô **Khoá SerpAPI (tuỳ chọn):** để trống nếu không dùng (khi viết bài bạn vẫn có thể dán link tham khảo thủ công).
3. Bấm **Lưu** → chờ khoảng 5–15 giây, trình duyệt sẽ tự động mở **`http://127.0.0.1:7860`**.

---

## 3. Tab `Cài đặt` — Kết nối Website WordPress / WooCommerce & Mẫu Prompt

Mở tab **`Cài đặt`** trên thanh menu đầu trang.

![Tab Cài đặt Website](screenshots/v18_05_cai_dat.png)

### 3.1. Lấy thông tin kết nối từ trang quản trị WordPress (WP Admin)
Để ứng dụng có thể đăng bài, sửa bài, tải ảnh và đồng bộ 2 chiều, bạn cần chuẩn bị **2 bộ khoá** cho mỗi website:

1. **WooCommerce Key & Secret (`ck_...` / `cs_...`)** *(dùng cho sản phẩm WooCommerce)*:
   - Vào **WP Admin → WooCommerce → Cài đặt → Nâng cao → REST API → Thêm khoá**.
   - Mô tả: `WordPress Agent`.
   - Quyền hạn: chọn **`Đọc/Ghi` (Read/Write)**.
   - Bấm **Tạo mã API**, sao chép **Consumer key (`ck_...`)** và **Consumer secret (`cs_...`)**.
2. **WP Username & Application Password** *(bắt buộc để tải ảnh, sửa bài blog và đồng bộ)*:
   - Vào **WP Admin → Thành viên (Users) → Hồ sơ (Profile)**.
   - Cuộn xuống mục **Mật khẩu ứng dụng (Application Passwords)**.
   - Nhập tên: `WordPress Agent` → bấm **Thêm mật khẩu ứng dụng mới**.
   - Sao chép chuỗi mật khẩu vừa hiện ra (dạng `xxxx xxxx xxxx xxxx`) và tên đăng nhập WordPress (**WP Username**).

### 3.2. Thêm website vào WordPress Agent
1. Trong **`Cài đặt → Website`**, chọn **`Thêm website mới`**.
2. Điền **Tên website** (tên gợi nhớ), **URL** (đầy đủ `https://tenmien.com`), **WooCommerce Key / Secret**, **WP Username** và **WP App Password**.
3. *(Tuỳ chọn)* Mở mục **`Watermark logo (tùy chọn)`** nếu muốn đóng logo lên ảnh khi đăng: tải logo nền trong suốt (`.png` hoặc `.webp`), chọn **Vị trí** và **Độ mờ**.
4. Bấm **`Kiểm tra kết nối`** trên thanh nút dính đáy:
   - Nếu cả WooCommerce và WordPress đều báo thành công → bấm **`Lưu cấu hình`**.
   - Toàn bộ khoá và mật khẩu đều được **mã hoá Fernet** trước khi lưu trên máy bạn.

### 3.3. Quản lý Mẫu Prompt AI (`Cài đặt → Mẫu prompt`)
- Chọn mẫu prompt có sẵn hoặc tạo mẫu mới theo từng ngành hàng (ví dụ: *Đèn trang trí*, *Máy móc công nghiệp*, *Thiết bị gia dụng*) để AI viết đúng giọng văn, bố cục bảng thông số và từ khoá SEO của shop bạn.

---

## 4. Tab `Tạo bài` — Viết bài SEO, đăng ngay hoặc hẹn giờ

Mở ứng dụng là vào thẳng màn hình **`Tạo bài`** — mọi thao tác nằm gọn trên một màn hình 2 cột duy nhất:

![Tab Tạo bài](screenshots/v18_01_create.png)

### Bước 1 — Nhập tên sản phẩm & để AI viết bài
1. Trên thanh trên cùng, nhập **Tên sản phẩm** (ví dụ: `Pa lăng cáp điện 1T x 12M`).
2. Tick chọn 1 hoặc nhiều **Website** cần đăng.
3. Chọn **Mẫu prompt** phù hợp.
   - Tick **`Riêng mỗi site`** nếu đăng nhiều website cùng lúc để AI tự viết phiên bản riêng cho từng web (tránh trùng lặp nội dung).
4. *(Tuỳ chọn)* Mở mục **`Ghi chú AI & URL tham khảo`** bên cột trái để dán link tham khảo hoặc thông số kỹ thuật riêng.
5. Bấm **`Tạo bài viết`** (hoặc nhấn `Ctrl/Cmd + Enter`).

### Bước 2 — Xem trước, kiểm tra SEO, thêm ảnh & danh mục
1. Chọn **Website xem trước** để kiểm tra từng bản bài viết; xem nội dung hoàn chỉnh ở cột phải hoặc bấm **`Xem / sửa HTML`** để chỉnh trực tiếp mã HTML.
2. Kiểm tra **Điểm SEO** tham khảo và sửa **Tiêu đề bài viết** nếu cần.
3. Kéo thả hoặc bấm **`Ảnh sản phẩm`** để đính kèm ảnh; ảnh tải lên hiển thị ngay ở danh sách ảnh dọc phía dưới. Giữ tick **`Nén WebP khi đăng`** và **`Đóng watermark`** (nếu có cấu hình logo).
4. Trong mục **`Danh mục & tag`**, bấm **`AI gợi ý`** để AI tự chọn đúng danh mục có thật trên website (hoặc bấm **`Làm mới danh mục`** nếu vừa tạo danh mục mới trên WordPress).

### Bước 3 — Chọn giá, trạng thái rồi Đăng ngay, Lưu kho hoặc Hẹn giờ
1. Mở mục **`Giá, trạng thái & hẹn đăng`**:
   - Nhập **Giá gốc / Giá khuyến mại** (nếu là sản phẩm WooCommerce).
   - Chọn **Loại bài** (*Sản phẩm WooCommerce* hoặc *Bài viết Blog*) và **Trạng thái** (*Nháp WP* hoặc *Công khai*).
2. Dùng thanh nút dính đáy để thao tác nhanh bất kỳ lúc nào:
   - **`Kiểm tra trùng`**: kiểm tra xem website đã có bài/sản phẩm trùng tên chưa trước khi đăng.
   - **`Lưu vào kho`**: lưu vào cơ sở dữ liệu trên máy (chưa gửi lên WordPress).
   - **`Đăng lên website`**: tải ảnh và đăng ngay lên các website đã chọn.
3. Hoặc cuộn tới phần **`Hẹn giờ đăng`** ở cột trái → chọn nhanh (*+30 phút, +1 giờ, +2 giờ, Mai 08:00…*) hoặc chọn giờ riêng cho từng website → bấm **`Đặt lịch đăng`**.

> **Lưu ý về hẹn giờ:**
> - Hẹn giờ ở trạng thái **Công khai (`publish`)**: bài được đặt lịch sẵn trên WordPress (`future`), nên **sẽ tự lên đúng giờ ngay cả khi bạn đã tắt máy tính**.
> - Hẹn giờ ở trạng thái **Nháp (`draft`)**: cần mở WordPress Agent vào lúc tới giờ để ứng dụng đẩy bài lên.

---

### Tab `Crawl & Xào bài` — Lấy sản phẩm từ website khác và viết lại

1. Dán link danh mục, hoặc nhiều link sản phẩm (mỗi dòng 1 link), rồi bấm **`Quét sản phẩm`**.
2. Tích chọn sản phẩm muốn lấy. Bấm vào một dòng để xem trước ảnh, giá và thông số.
3. Chọn website đích, quy tắc giá và đầu ra: **Lưu vào Kho bài** (nên dùng để duyệt trước), **Đăng ngay** hoặc **Hẹn giờ đăng rải**.
4. Bấm **`Bắt đầu xào bài`**. Tiến độ và kết quả hiện ngay đầu cột trái.

---

## 5. Tab `Kho bài` — Đồng bộ 2 chiều, lọc bài & sửa bài cũ

![Tab Kho bài](screenshots/v18_02_kho_bai.png)

### 5.1. Đồng bộ bài viết cũ từ WordPress về kho
1. Chọn **Website** cần kéo bài (hoặc để *Tất cả*) rồi bấm **`Đồng bộ từ WP`**.
2. Toàn bộ sản phẩm/bài viết đang có trên WordPress sẽ được kéo về lưu trên máy, kèm tiêu đề, nội dung, giá, SKU, tồn kho, danh mục, ảnh và trạng thái đồng bộ.

### 5.2. Lọc & tìm bài nhanh
- **Thanh lọc chính:** tìm theo *Tên, ID, SKU*, lọc theo *Website* và *Trạng thái*.
- **Bộ lọc nâng cao (bấm để mở):** lọc theo *Đồng bộ* (*Đã đồng bộ / Chưa đẩy / Xung đột*), *Danh mục*, *Sắp xếp*, *Ngày tạo* (*Hôm nay / 7 ngày / 30 ngày / Tháng này* hoặc *Từ ngày – Đến ngày*), tick **`Thiếu ảnh`** hoặc **`Chưa có danh mục`**.

### 5.3. Sửa bài viết & cập nhật ngược lên WordPress
1. Bấm chọn trực tiếp 1 dòng trong bảng (hoặc chọn ở ô **Bài viết đang mở**).
2. Chỉnh sửa tiêu đề, giá, loại bài, trạng thái, danh mục/tag, ảnh, SKU/kho/slug/mô tả ngắn ở cột trái và xem trước / sửa HTML ở cột phải.
3. Trên thanh nút dính đáy:
   - **`Lưu`**: lưu chỉnh sửa trong kho trên máy.
   - **`Cập nhật lên WP`** (hoặc **`Đăng lên WP`** nếu bài chưa đăng): đẩy nội dung/giá/trạng thái mới lên đúng bài cũ trên WordPress (không tạo bài trùng).
   - **`Xóa`**: xác nhận 2 bước để xoá bản ghi trong kho trên máy (**không xoá bài trên website**).

> **Bảo vệ an toàn khi sửa bài cũ:**
> - **Phát hiện xung đột (Conflict):** nếu bài trên website vừa được người khác sửa trong WP Admin sau lần bạn kéo về, ứng dụng sẽ hiện cảnh báo để bạn chọn **Lấy bản từ WP** hoặc **Ghi đè lên WP**.
> - **Cảnh báo Page Builder:** nếu bài được thiết kế bằng *Elementor, Flatsome UX Builder, WPBakery, Divi, Bricks*, ứng dụng sẽ cảnh báo rõ trước khi ghi đè HTML.

---

## 6. Tab `Quản lý bài WP` — Sửa & xoá an toàn trực tiếp trên WordPress

![Tab Quản lý bài WP](screenshots/v18_03_quan_ly_wp.png)

1. Chọn **Website**, **Loại** (*Sản phẩm WooCommerce* hoặc *Bài viết Blog*), **Trạng thái**, nhập từ khoá (nếu cần) rồi bấm **`Tải danh sách`**.
2. Chọn 1 bài trong bảng (hoặc ô **Chọn bài cần quản lý**) → bấm **`Mở chi tiết`**.
3. Chỉnh sửa trực tiếp tiêu đề, trạng thái, giá, danh mục, tag, mô tả ngắn, nội dung HTML rồi bấm **`Lưu lên WordPress`**.
4. Muốn xoá bài trên website: mở mục **`Đưa vào thùng rác WordPress`**, tick xác nhận và bấm nút chuyển thùng rác — bài sẽ nằm trong **Thùng rác (Trash)** của WordPress (vẫn khôi phục được trong WP Admin, không bao giờ xoá mất vĩnh viễn).

---

## 7. Tab `Hẹn đăng` — Theo dõi, sửa danh mục & huỷ lịch đăng

![Tab Hẹn đăng](screenshots/v18_04_hen_dang.png)

1. Xem danh sách toàn bộ lịch đang chờ, đã đăng hoặc lỗi (bấm **`Làm mới`** để cập nhật).
2. Bấm vào 1 dòng trong bảng, khung **Lịch đang chọn** sẽ hiện tên sản phẩm, website và giờ đăng:
   - Với lịch đang chờ, bạn có thể sửa lại **Danh mục & tag** ngay ở khung bên phải.
   - Bấm **`Hủy lịch`** để dừng lịch (chuyển bài đã đặt sẵn trên WordPress về bản nháp để không tự đăng).
   - Bấm **`Xóa lịch`** để xoá dòng lịch khỏi danh sách.

---

## 8. Sao lưu, chuyển máy tính mới & cập nhật phiên bản

### 8.1. Sao lưu dữ liệu
- **Tự động:** mỗi 20 giờ khi mở ứng dụng, hệ thống tự chụp cơ sở dữ liệu vào `data\backups\` (giữ 7 bản gần nhất).
- **Sao lưu đầy đủ (khuyên làm mỗi tuần và trước khi đổi máy):**
  - Bấm nút **`Sao lưu`** ngay trên cửa sổ khởi động WordPress Agent (hoặc **Start Menu → WordPress Agent → Backup Data**).
  - File sao lưu lưu tại `backups\wordpress-agent-backup-YYYYMMDD-HHMMSS.zip`, chứa cơ sở dữ liệu `wordpress_agent.db`, file `.env` (chứa khoá mã hoá `ENCRYPTION_KEY`) và logo watermark.
  - **Bảo mật:** cất file backup ở nơi riêng tư (Google Drive cá nhân / USB), **không gửi công khai** vì chứa khoá API và khoá giải mã mật khẩu website.

### 8.2. Cập nhật lên phiên bản mới (không mất dữ liệu)
1. Bấm **Dừng ứng dụng** và đóng cửa sổ WordPress Agent.
2. Tải file `WordPressAgent-Setup-<phiên-bản-mới>.exe` mới nhất và chạy **Next → Install → Finish** đè lên thư mục cài đặt cũ.
3. Bộ cài **tự động giữ nguyên** file `.env`, toàn bộ bài viết & danh sách website trong `data\wordpress_agent.db`, thư mục ảnh và các bản sao lưu.

### 8.3. Chuyển ứng dụng sang máy tính Windows khác
1. Trên máy cũ: bấm **Sao lưu** để lấy file backup mới nhất (hoặc mở **Start Menu → WordPress Agent → Open App Folder** rồi chép file `.env` và thư mục `data\`).
2. Trên máy mới: cài `WordPressAgent-Setup.exe` như bình thường, mở **Open App Folder**, dán đè file `.env` và thư mục `data\` sang → mở lại ứng dụng là có nguyên vẹn toàn bộ website, mật khẩu, bài viết và mẫu prompt.

---

## 9. Xử lý sự cố thường gặp (FAQ)

| Hiện tượng | Nguyên nhân & Cách xử lý |
|---|---|
| Windows hiện màn hình xanh *"Windows protected your PC"* | Bộ cài nội bộ chưa mua chứng chỉ ký số. Bấm **`More info`** → **`Run anyway`** (chỉ hỏi 1 lần khi cài). |
| Lần đầu mở ứng dụng chờ 15–30 giây mới mở web | Bình thường do Windows Defender quét tệp mới lần đầu. Từ lần mở thứ 2 trở đi chỉ mất vài giây. |
| Báo thiếu `GEMINI_API_KEY` khi tạo bài | Bấm nút **`Khoá API…`** trên cửa sổ khởi động → dán khoá API → bấm **`Khởi động lại`**. |
| Kiểm tra kết nối báo lỗi `401` dù Application Password đúng | Một số hosting chặn header `Authorization` hoặc bật plugin bảo mật (Wordfence / iThemes) chặn REST API. Nhờ kỹ thuật hosting mở header `Authorization` cho WordPress REST API. |
| Không sửa/xoá được bài cũ (báo lỗi `403` / `405`) | Tường lửa hosting (ModSecurity / Cloudflare) đang chặn phương thức `PUT` hoặc `DELETE`. Cần whitelist IP hoặc mở `PUT/DELETE` cho đường dẫn `/wp-json/`. |
| Báo lỗi *"Cổng 7860 đang được dùng"* | Ứng dụng đã mở sẵn ở cửa sổ khác → bấm **`Mở trình duyệt`**. Nếu do phần mềm khác chiếm cổng, mở **Start Menu → WordPress Agent → Open App Folder**, mở file `.env` bằng Notepad và đổi `PORT=7861`, rồi mở lại app. |
| Cần hỗ trợ kỹ thuật | Bấm nút **`Nhật ký`** trên cửa sổ khởi động và gửi tệp `logs\app.log` (kèm `logs\launcher.log` nếu có) cùng ảnh chụp màn hình lỗi. **Lưu ý: tuyệt đối KHÔNG gửi file `.env`.** |

---

## Phụ lục — Dành cho quản trị dự án (tự động build bản cài mới)

Mỗi khi cập nhật mã nguồn, GitHub Actions (`.github/workflows/build-windows-installer.yml`) tự động chạy toàn bộ unit/integration test trên Windows, đóng gói **`WordPressAgent-Setup.exe`**, chạy **E2E kiểm thử cài đặt thực tế trên đường dẫn có dấu tiếng Việt** (`C:\Temp\Người Dùng Test\WordPress Agent`), rồi đăng lên mục Releases:

```bash
# 1. Cập nhật số phiên bản trong file VERSION (ví dụ 1.9.0) và commit
git tag v1.9.0
git push origin main --tags
```
*(Hoặc vào tab **Actions → Build Windows 1-Click Installer → Run workflow** để chạy build thủ công ngay trên trình duyệt).*

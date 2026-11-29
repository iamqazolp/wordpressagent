# Hướng dẫn cài đặt & sử dụng chi tiết — WordPress Agent (v1.7)

Tài liệu hướng dẫn từng bước từ lúc tải bộ cài đến khi vận hành hằng ngày cho người dùng **không cần biết kỹ thuật / lập trình**.

> **Tải bộ cài Windows 1-Click mới nhất (`WordPressAgent-Setup-1.7.1.exe`):**  
> https://github.com/iamqazolp/wordpressagent/releases/latest

---

## Mục lục
1. [Cài đặt 1-Click trên Windows (2 phút)](#1-cài-đặt-1-click-trên-windows-2-phút)
2. [Lần mở đầu tiên & lấy khoá Gemini API](#2-lần-mở-đầu-tiên--lấy-khoá-gemini-api)
3. [Kết nối Website WordPress / WooCommerce & Mẫu Prompt](#3-kết-nối-website-wordpress--woocommerce--mẫu-prompt)
4. [Cài plugin giữ nguyên URL ảnh WordPress (WPA Media Replace)](#4-cài-plugin-giữ-nguyên-url-ảnh-wordpress-wpa-media-replace)
5. [Tab `Tổng quan` — Theo dõi hiệu suất theo khoảng ngày](#5-tab-tổng-quan--theo-dõi-hiệu-suất-theo-khoảng-ngày)
6. [Tab `Tạo bài` — Viết bài SEO, chỉnh ảnh nhanh, đăng & hẹn giờ](#6-tab-tạo-bài--viết-bài-seo-chỉnh-ảnh-nhanh-đăng--hẹn-giờ)
7. [Tab `Bài viết` — Đồng bộ 2 chiều, sửa bài cũ & xoá bài an toàn](#7-tab-bài-viết--đồng-bộ-2-chiều-sửa-bài-cũ--xoá-bài-an-toàn)
8. [Tab `Studio ảnh` — Làm nét AI offline, cắt ảnh & thay ảnh không đổi URL](#8-tab-studio-ảnh--làm-nét-ai-offline-cắt-ảnh--thay-ảnh-không-đổi-url)
9. [Sao lưu, chuyển máy tính mới & cập nhật phiên bản](#9-sao-lưu-chuyển-máy-tính-mới--cập-nhật-phiên-bản)
10. [Xử lý sự cố thường gặp (FAQ)](#10-xử-lý-sự-cố-thường-gặp-faq)

---

## 1. Cài đặt 1-Click trên Windows (2 phút)

Bộ cài **`WordPressAgent-Setup.exe`** đã đóng gói sẵn **Python 3.12 nhúng, bộ DLL hệ thống, toàn bộ thư viện và model AI làm nét ảnh Real-ESRGAN (chạy offline)**. Bạn **không cần cài Python**, **không cần mở dòng lệnh**, **không cần quyền quản trị (Admin)**.

### Bước 1: Tải file bộ cài
1. Mở trang tải bản phát hành mới nhất: https://github.com/iamqazolp/wordpressagent/releases/latest
2. Ở mục **Assets**, bấm tải duy nhất tệp **`WordPressAgent-Setup-1.7.1.exe`** (khoảng 105 MB, hỗ trợ Windows 10 / 11 bản 64-bit).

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

## 2. Lần mở đầu tiên & lấy khoá Gemini API

### 2.1. Cửa sổ khởi động (Launcher)
Khi mở biểu tượng **WordPress Agent** ngoài Desktop, một cửa sổ điều khiển nhỏ sẽ hiện lên (không có cửa sổ đen dòng lệnh):

| Nút trên cửa sổ | Chức năng |
|---|---|
| **Khởi động** | Bật ứng dụng (mặc định tự chạy ngay khi mở cửa sổ). |
| **Mở trình duyệt** | Mở lại giao diện web tại `http://127.0.0.1:7860` nếu bạn lỡ đóng tab trình duyệt. |
| **Dừng ứng dụng** | Tắt ứng dụng an toàn trước khi tắt máy hoặc cập nhật bản mới. |
| **Khởi động lại** | Khởi động lại sau khi đổi khoá API hoặc đổi cổng `PORT`. |
| **Khoá API…** | Nhập hoặc đổi khoá Gemini API / SerpAPI bất cứ lúc nào. |
| **Sao lưu** | Đóng gói toàn bộ dữ liệu + cấu hình + logo thành 1 file `.zip` an toàn trong thư mục `backups\`. |
| **Nhật ký** | Mở file `logs\app.log` để gửi cho kỹ thuật nếu gặp lỗi. |

> **Lưu ý:** Khi đang sử dụng, hãy **thu nhỏ (Minimize)** cửa sổ khởi động xuống thanh taskbar — đừng bấm dấu `X` trừ khi bạn muốn tắt ứng dụng. Bạn cũng có thể bấm nút **Tắt ứng dụng** ở góc trên bên phải trang web để tắt nhanh.

### 2.2. Cách lấy & nhập khoá Gemini API (bắt buộc để AI viết bài)
Lần chạy đầu tiên, hộp thoại **Khoá API** sẽ tự mở ra:
1. Truy cập https://aistudio.google.com/app/apikey và đăng nhập bằng tài khoản Google.
2. Bấm **`Create API key`** → sao chép chuỗi khoá (bắt đầu bằng `AIza...` hoặc khoá proxy nội bộ nếu được cấp).
3. Dán vào ô **Khoá Gemini API (bắt buộc)** trong cửa sổ **Khoá API** của ứng dụng.
4. Ô **Khoá SerpAPI (tuỳ chọn):** để trống nếu không dùng (khi viết bài bạn vẫn có thể dán link tham khảo thủ công).
5. Bấm **Lưu** → chờ khoảng 5–15 giây, trình duyệt sẽ tự động mở **`http://127.0.0.1:7860`**.

---

## 3. Kết nối Website WordPress / WooCommerce & Mẫu Prompt

Mở tab **`Cài đặt`** trên thanh menu đầu trang.

![Cài đặt Website và Watermark](screenshots/r6_07_settings.png)

### 3.1. Lấy thông tin kết nối từ trang quản trị WordPress (WP Admin)
Để ứng dụng có thể đăng bài, sửa bài, tải ảnh và đồng bộ 2 chiều, bạn cần chuẩn bị **2 bộ khoá** cho mỗi website:

1. **WooCommerce Key & Secret (`ck_...` / `cs_...`)** *(dùng cho sản phẩm WooCommerce)*:
   - Vào **WP Admin → WooCommerce → Cài đặt → Nâng cao → REST API → Thêm khoá**.
   - Mô tả: `WordPress Agent`.
   - Quyền hạn: chọn **`Đọc/Ghi` (Read/Write)**.
   - Bấm **Tạo mã API**, sao chép **Consumer key (`ck_...`)** và **Consumer secret (`cs_...`)**.
2. **WP Username & Application Password** *(bắt buộc để tải ảnh, sửa bài blog và thay ảnh giữ nguyên URL)*:
   - Vào **WP Admin → Thành viên (Users) → Hồ sơ (Profile)**.
   - Cuộn xuống mục **Mật khẩu ứng dụng (Application Passwords)**.
   - Nhập tên: `WordPress Agent` → bấm **Thêm mật khẩu ứng dụng mới**.
   - Sao chép chuỗi mật khẩu vừa hiện ra (dạng `xxxx xxxx xxxx xxxx`) và tên đăng nhập WordPress (**WP Username**).

### 3.2. Thêm website vào WordPress Agent
1. Trong **`Cài đặt → Website`**, chọn **`Thêm website mới`**.
2. Điền **Tên website** (tên gợi nhớ), **URL** (đầy đủ `https://tenmien.com`), **WooCommerce Key / Secret**, **WP Username** và **WP App Password**.
3. *(Tuỳ chọn)* Mục **Watermark:** tải logo nền trong suốt (`.png` hoặc `.webp`), chọn **Vị trí** (*Dưới phải, Dưới trái, Trên phải, Trên trái, Giữa*) và **Độ mờ** (`0.1` – `1.0`).
4. Bấm **`Kiểm tra kết nối`** trên thanh nút dính đáy:
   - Nếu cả WooCommerce và WordPress đều báo xanh → bấm **`Lưu cấu hình`**.
   - Toàn bộ khoá và mật khẩu đều được **mã hoá Fernet** trước khi lưu trên máy bạn.

### 3.3. Quản lý Mẫu Prompt AI (`Cài đặt → Template`)
- Chọn mẫu prompt có sẵn hoặc tạo mẫu mới theo từng ngành hàng (ví dụ: *Đèn trang trí*, *Máy móc công nghiệp*, *Thiết bị gia dụng*) để AI viết đúng giọng văn, bố cục bảng thông số và từ khoá SEO của shop bạn.

---

## 4. Cài plugin giữ nguyên URL ảnh WordPress (WPA Media Replace)

> Chỉ cần làm **1 lần duy nhất cho mỗi website** nếu bạn muốn dùng tính năng **Làm nét AI và ghi đè ảnh trên web mà không thay đổi đường dẫn URL cũ** (giữ nguyên 100% link SEO và không làm hỏng ảnh trong bài viết cũ).

1. Trong WordPress Agent, vào tab **`Studio ảnh` → tab con `WordPress`**.
2. Mở mục thu gọn **`Plugin giữ URL (WPA Media Replace)`** → bấm nút tải file **`wpa-media-replace.zip`** về máy.
3. Đăng nhập **WP Admin** của website → vào **Plugin → Cài mới (Add New) → Tải plugin lên (Upload Plugin)**.
4. Chọn file `wpa-media-replace.zip` → bấm **Cài đặt ngay (Install Now)** → bấm **Kích hoạt Plugin (Activate)**.
5. Quay lại WordPress Agent → chọn website trong **Studio ảnh → WordPress**, trạng thái plugin sẽ tự động báo sẵn sàng.

---

## 5. Tab `Tổng quan` — Theo dõi hiệu suất theo khoảng ngày

![Tổng quan Dashboard](screenshots/r6_01_dashboard.png)

1. **Lọc theo khoảng ngày:** chọn nhanh *Tất cả / Hôm nay / 7 ngày gần nhất / 30 ngày gần nhất / Tháng này*, hoặc tự nhập **Từ ngày – Đến ngày** (`YYYY-MM-DD`) rồi bấm **`Lọc ngày`**.
2. **6 thẻ KPI:** xem nhanh *Tổng bài, Đã đăng, Đã lưu, Lỗi, Thùng rác / Mất, Lịch chờ* trong đúng khoảng ngày đã chọn.
3. **Biểu đồ theo ngày & Bảng theo website:** theo dõi tiến độ đăng bài hằng ngày và sản lượng của từng website.
4. **Bài viết gần đây:** bấm trực tiếp **Mở** để xem bài ngoài web hoặc **Sửa** để mở thẳng trình soạn thảo trong WP Admin.

---

## 6. Tab `Tạo bài` — Viết bài SEO, chỉnh ảnh nhanh, đăng & hẹn giờ

### 6.1. Tạo bài đơn lẻ (`Đơn lẻ`)

#### Bước 1 — Nhập thông tin & để AI viết bài
![Tạo bài nội dung và xem trước](screenshots/r6_03_create_content.png)

1. Nhập **Tên sản phẩm** (ví dụ: `Pa lăng cáp điện 1T x 12M`).
2. Tick chọn 1 hoặc nhiều **Website** cần đăng.
3. Chọn **Mẫu prompt** phù hợp.
   - Tick **`Riêng từng site`** nếu đăng cùng lúc nhiều website: AI sẽ tự viết lại từng phiên bản nội dung khác nhau để tránh bị Google đánh trùng lặp nội dung.
4. *(Tuỳ chọn)* Mở mục ghi chú / URL tham khảo nếu muốn đưa thêm thông số riêng hoặc link sản phẩm mẫu cho AI đọc.
5. Bấm **`Tạo bài viết`**.

#### Bước 2 — Xem trước, kiểm tra SEO & chỉnh sửa (`Nội dung & Xem trước`)
1. Chọn **Website xem trước** để kiểm tra bản bài viết của từng website.
2. Kiểm tra **Điểm SEO** tham khảo và sửa trực tiếp **Tiêu đề**, **Mô tả ngắn**.
3. Bấm **`Xem / sửa HTML`** nếu muốn chỉnh sửa trực tiếp mã HTML bài viết.
4. Mở **`Danh mục & tag`** → bấm **`AI gợi ý`** để AI tự chọn đúng danh mục có thật trên website (hoặc bấm **`Làm mới danh mục`** nếu bạn vừa thêm danh mục mới trên WordPress).

#### Bước 3 — Quản lý & làm nét ảnh ngay cạnh bài viết (`Ảnh & Chỉnh nhanh`)
![Tạo bài danh sách ảnh dọc và chỉnh ảnh nhanh](screenshots/r6_04_create_images_vlist.png)

1. Kéo thả hoặc bấm **`Tải ảnh sản phẩm`** (hỗ trợ tải nhiều ảnh cùng lúc).
2. Cột trái hiển thị **Danh sách ảnh dọc**: mỗi dòng gồm ảnh thu nhỏ cắt vuông bên trái và tên file + kích thước (`W×H · KB · JPG`) bên phải. **Bấm trực tiếp vào bất kỳ dòng nào** để chuyển sang chỉnh ảnh đó (ảnh đang chọn có huy hiệu **`Đang sửa`**).
3. Khung giữa & phải là **Chỉnh ảnh nhanh**:
   - **Làm nét AI:** chọn *Tắt / Làm nét (giữ cỡ) / Phóng to 2x / Phóng to 4x* (chạy Real-ESRGAN AI cục bộ).
   - **Xoay / Lật:** bấm nhanh *Xoay trái, Xoay phải, Lật ngang, Đặt lại*.
   - **Cắt ảnh:** chuyển sang tab con **`Cắt ảnh`** để cắt bỏ viền thừa.
   - **Kích thước & Mức nén file:** chọn giữ nguyên hoặc kích thước vuông/chuẩn WooCommerce (`800×800`, `1000×1000`…), chọn cách đặt vào khung (*Thêm viền trắng* hoặc *Cắt vừa khung*).
   - Bấm **`Áp dụng chỉnh sửa`** → kéo thanh trượt **`TRƯỚC / SAU`** để kiểm tra độ sắc nét.
   - Ưng ý rồi bấm **`Lưu ảnh này vào bài`** (hoặc **`Áp dụng cho tất cả ảnh`** để xử lý đồng loạt toàn bộ ảnh trong bài).
4. Mở mục **`Xử lý khi đăng`** (nếu cần): bật/tắt *Nén WebP*, *Đóng Watermark logo* hoặc *Tách nền* cho lần đăng này.

#### Bước 4 — Lưu kho, Đăng ngay hoặc Hẹn giờ (`Đăng & Hẹn giờ` & Thanh nút dính đáy)
1. Vào sub-tab **`Đăng & Hẹn giờ`** chọn:
   - **Loại bài:** *Sản phẩm WooCommerce* (`product`) hoặc *Bài viết Blog* (`post`).
   - **Trạng thái khi đăng:** khuyên dùng **`Nháp (draft)`** để kiểm tra lại trên web trước, hoặc **`Công khai (publish)`** để lên web luôn.
   - **Giá gốc / Giá khuyến mãi** (nếu là sản phẩm WooCommerce).
2. Thanh thao tác dính đáy luôn hiển thị để bạn bấm nhanh mà không phải cuộn trang:
   - **`Kiểm tra trùng`**: quét xem website đã có bài/sản phẩm nào trùng tên chưa trước khi đăng.
   - **`Lưu vào kho`**: lưu nháp vào cơ sở dữ liệu trên máy (chưa gửi lên WordPress).
   - **`Đăng lên website`**: tải ảnh và đăng ngay lên các website đã chọn.
   - Hoặc bấm **`Đặt lịch hẹn giờ`** (chọn nhanh *+30 phút, +1 giờ, +2 giờ, Sáng mai 8h…* hoặc hẹn từng giờ riêng cho từng website).

> **Lưu ý về hẹn giờ:**
> - Hẹn giờ ở trạng thái **Công khai (`publish`)**: bài được đặt lịch sẵn trên WordPress (`future`), nên **sẽ tự lên đúng giờ ngay cả khi bạn đã tắt máy tính**.
> - Hẹn giờ ở trạng thái **Nháp (`draft`)**: cần mở WordPress Agent vào lúc tới giờ để ứng dụng đẩy bài lên.

### 6.2. Tạo bài hàng loạt từ Excel / CSV (`Hàng loạt (CSV)`)
1. Chuẩn bị file `.csv` hoặc `.xlsx` theo đúng file mẫu trong thư mục cài đặt `samples\bulk_products_sample.csv` gồm các cột:
   - `product_name` *(bắt buộc)*: tên sản phẩm
   - `ref_urls` *(tuỳ chọn)*: link tham khảo
   - `notes` *(tuỳ chọn)*: ghi chú thông số / điểm nhấn
   - `regular_price`, `sale_price` *(tuỳ chọn)*: giá gốc và giá khuyến mãi
2. Tải file lên, chọn Website & Mẫu prompt → bấm **`Tạo hàng loạt`**. Toàn bộ bài viết sẽ được lưu gọn vào kho.
3. Trong mục **Xử lý bài đã tạo**, chọn các bài cần đăng rồi bấm **Đăng ngay** hoặc **Hẹn giờ giãn cách** (ví dụ cách nhau 30 phút giữa mỗi sản phẩm).

---

## 7. Tab `Bài viết` — Đồng bộ 2 chiều, sửa bài cũ & xoá bài an toàn

![Quản lý bài viết và bộ lọc](screenshots/r6_02_posts.png)

Tab **`Bài viết`** gồm 3 mục con: **`Danh sách & Sửa`**, **`Lịch đăng`**, và **`Duyệt trực tiếp WP`**.

### 7.1. Đồng bộ bài viết cũ từ WordPress về máy
1. Ở mục **`Danh sách & Sửa`**, chọn Website cần kéo bài (hoặc để *Tất cả*) rồi bấm **`Đồng bộ từ WP`**.
2. Toàn bộ sản phẩm/bài viết đang có trên WordPress sẽ được kéo về lưu trên máy tính, kèm tiêu đề, nội dung, giá, SKU, tồn kho, danh mục, ảnh và trạng thái đồng bộ.

### 7.2. Lọc & tìm bài nhanh
- **Hàng lọc 1:** tìm theo *Tên, ID, SKU*, lọc theo *Website*, *Trạng thái* (*Đã đăng / Nháp / Đã lưu / Đã hẹn giờ / Lỗi / Thùng rác*), *Trạng thái đồng bộ* (*Đã đồng bộ / Chưa đẩy / Xung đột*).
- **Hàng lọc 2:** lọc theo *Danh mục*, *Sắp xếp*, *Ngày tạo* (*Mọi ngày / Hôm nay / 7 ngày / 30 ngày / Tháng này* hoặc *Từ ngày – Đến ngày*), tick **`Thiếu ảnh`** hoặc **`Chưa có danh mục`** để rà soát nhanh bài cần bổ sung.
- Bấm **`Xóa lọc`** để quay về toàn bộ danh sách.

### 7.3. Sửa bài viết cũ & Đẩy ngược lên WordPress
1. Bấm chọn 1 bài trong bảng (hoặc chọn ở ô **Chọn bài viết**).
2. Chỉnh sửa trong 3 sub-tab toàn màn hình:
   - **`Nội dung & Xem trước`**: sửa tiêu đề, giá gốc/KM, SKU, tình trạng kho, slug, trạng thái, mô tả ngắn, danh mục/tag và xem trước / sửa trực tiếp HTML.
   - **`Ảnh & Chỉnh nhanh`**: quản lý danh sách ảnh dọc của bài, thêm ảnh mới hoặc làm nét/cắt ảnh ngay tại chỗ.
   - **`Đồng bộ WP`**: kiểm tra trùng, liên kết với ID bài có sẵn trên WordPress, làm mới trạng thái hoặc đưa bài vào thùng rác WordPress.
3. Trên thanh nút dính đáy:
   - Bấm **`Lưu`**: lưu chỉnh sửa trên máy.
   - Bấm **`Đẩy lên WP`** (hoặc **`Cập nhật WP`**): cập nhật thẳng nội dung/giá/trạng thái mới lên đúng bài cũ trên WordPress (không tạo bài trùng).
   - Bấm **`Xóa`**: chỉ xoá bản ghi trong kho trên máy tính, **không xoá bài trên website**.

> **Bảo vệ an toàn khi sửa bài cũ:**
> - **Phát hiện xung đột (Conflict):** nếu bài trên website vừa được người khác sửa trong WP Admin sau lần bạn kéo về, ứng dụng sẽ hiện cảnh báo — bạn có thể chọn **Tải bản mới từ WP** để cập nhật về máy trước, hoặc bật **Ghi đè bắt buộc** nếu chắc chắn muốn dùng bản trên máy.
> - **Cảnh báo Page Builder:** nếu bài/sản phẩm được thiết kế bằng *Elementor, Flatsome UX Builder, WPBakery, Divi, Bricks*, ứng dụng sẽ hiện cảnh báo rõ để bạn cân nhắc trước khi ghi đè HTML làm mất bố cục.

### 7.4. Thao tác hàng loạt & Lịch đăng
- Mở mục **`Thao tác hàng loạt`** để đổi trạng thái, cập nhật giá, đẩy lên WP, hẹn giờ hoặc xoá nhiều bài cùng lúc.
- Tab con **`Lịch đăng`**: xem các bài đang hẹn giờ, sửa danh mục/tag cho lịch đang chờ, **Huỷ lịch** (chuyển bài đã đặt sẵn trên WP về bản nháp để không tự đăng) hoặc **Xoá khỏi danh sách**.

### 7.5. Duyệt & Xoá bài trực tiếp trên WordPress (`Duyệt trực tiếp WP`)
- Xem trực tiếp danh sách sản phẩm / bài viết đang nằm trên server WordPress, mở chi tiết từng bài, sửa nhanh nội dung hoặc ảnh.
- Muốn xoá bài trên website: tick xác nhận và bấm **Đưa vào thùng rác WP** — bài sẽ được chuyển vào **Thùng rác (Trash)** của WordPress (bạn vẫn khôi phục lại được trong WP Admin, không bao giờ xoá mất vĩnh viễn).

---

## 8. Tab `Studio ảnh` — Làm nét AI offline, cắt ảnh & thay ảnh không đổi URL

Tab **`Studio ảnh`** giúp xử lý ảnh chuyên sâu bằng **Real-ESRGAN AI chạy hoàn toàn offline trên máy bạn** (không tốn phí API, không gửi ảnh ra ngoài).

### 8.1. Làm nét & phóng to ảnh từ máy tính (`Ảnh từ máy`)
![Studio ảnh làm nét AI 2x](screenshots/r6_05_studio_slider_2x.png)

1. Kéo thả một hoặc nhiều ảnh vào ô **`Tải ảnh lên`**.
2. Cột trái hiện **Danh sách ảnh dọc** — bấm vào từng dòng để chuyển ảnh đang sửa.
3. Cột phải chọn:
   - **Cài đặt nhanh (1 chạm):** các preset có sẵn cho ảnh sản phẩm WooCommerce.
   - **Làm nét AI:**
     - `Làm nét (giữ cỡ)`: giữ nguyên kích thước gốc nhưng tăng độ rõ chi tiết và chữ rất rõ rệt.
     - `Phóng to 2x` / `Phóng to 4x`: tăng độ phân giải gấp 2 hoặc 4 lần cho ảnh bị nhỏ, mờ, vỡ hạt.
   - **Kích thước & Mức nén file:** đổi kích thước vuông/chuẩn web, chọn định dạng (`.jpg`, `.png`, `.webp`) và mức nén dung lượng.
4. Bấm **`Áp dụng chỉnh sửa`** trên thanh nút dính đáy → kéo thanh trượt **`TRƯỚC / SAU`** ở khung giữa để so sánh trực tiếp độ sắc nét.
5. Dùng các nút **`Xoay trái`**, **`Xoay phải`**, **`Lật ngang`**, **`Lật dọc`**, **`Đặt lại gốc`** nếu cần, rồi bấm **`Tải xuống`** để lưu ảnh đã hoàn thiện về máy.

### 8.2. Cắt ảnh tương tác (`Cắt ảnh`)
![Studio ảnh cắt ảnh tương tác](screenshots/r6_06_studio_crop.png)

1. Chuyển sang tab con **`Cắt ảnh`** ngay phía trên khung xem ảnh.
2. Chọn tỷ lệ khung cắt (*Tự do*, *1:1 Vuông*, *4:3*, *16:9*, *3:4*) rồi kéo thả các góc/cạnh của khung cắt để chọn vùng ảnh mong muốn.
3. Bấm **`Áp dụng cắt`** — ảnh sẽ được cắt ở độ phân giải gốc tối đa và tự quay về khung **`So sánh`**.

### 8.3. Thay ảnh mờ trên WordPress bằng ảnh nét AI — **GIỮ NGUYÊN 100% URL** (`WordPress`)
> Yêu cầu đã cài plugin **`wpa-media-replace.zip`** theo [Phần 4](#4-cài-plugin-giữ-nguyên-url-ảnh-wordpress-wpa-media-replace).

1. Chuyển sang tab con **`WordPress`** ở cột trái và chọn **Website**.
2. Chọn ảnh cần làm nét bằng 1 trong 2 cách:
   - **Cách 1 (nhanh nhất):** dán thẳng đường dẫn URL ảnh trên web (ví dụ `https://shop.com/wp-content/uploads/2026/05/sp-01.jpg`) vào ô **URL ảnh WordPress** → bấm **`Nạp từ URL`**.
   - **Cách 2:** nhập từ khoá tên file vào **Thư viện Media** → bấm **`Tải thư viện`** → bấm trực tiếp vào dòng ảnh muốn sửa.
3. Chọn **`Làm nét (giữ cỡ)`** hoặc **`Phóng to 2x`**, cắt ảnh (nếu muốn) → bấm **`Áp dụng chỉnh sửa`** để xem trước kết quả trên thanh trượt **TRƯỚC / SAU**.
4. Bấm **`Ghi đè giữ URL`** trên thanh nút dính đáy:
   - Ứng dụng tự động giữ đúng định dạng đuôi file gốc (`.jpg`/`.png`/`.webp`), lưu bản sao lưu ảnh gốc ngay trên host, ghi đè file nét mới vào đúng đường dẫn cũ, tái tạo các cỡ thumbnail và xoá cache.
   - **Đường dẫn URL ảnh giữ nguyên 100%** — toàn bộ bài viết, sản phẩm và thứ hạng ảnh trên Google không bị gãy link.
5. Nếu chưa ưng ý sau khi ghi đè, chỉ cần bấm **`Khôi phục gốc`** để hoàn tác nguyên vẹn về ảnh ban đầu.

> **Mẹo nhỏ:** Sau khi bấm *Ghi đè giữ URL*, nếu bạn mở lại link ảnh trên trình duyệt mà vẫn thấy ảnh mờ cũ, hãy nhấn **`Ctrl + F5`** (Windows) hoặc **`Cmd + Shift + R`** (macOS) để xoá cache trình duyệt là sẽ thấy ngay ảnh nét mới.

---

## 9. Sao lưu, chuyển máy tính mới & cập nhật phiên bản

### 9.1. Sao lưu dữ liệu
- **Tự động:** mỗi 20 giờ khi mở ứng dụng, hệ thống tự chụp cơ sở dữ liệu vào `data\backups\` (giữ 7 bản gần nhất).
- **Sao lưu đầy đủ (khuyên làm mỗi tuần và trước khi đổi máy):**
  - Bấm nút **`Sao lưu`** ngay trên cửa sổ khởi động WordPress Agent (hoặc **Start Menu → WordPress Agent → Backup Data**).
  - File sao lưu lưu tại thư mục `backups\wordpress-agent-backup-YYYYMMDD-HHMMSS.zip`, chứa đủ cơ sở dữ liệu `wordpress_agent.db`, file `.env` (chứa khoá mã hoá `ENCRYPTION_KEY`) và logo watermark.
  - **Bảo mật:** cất file backup ở nơi riêng tư (Google Drive cá nhân / USB), **không gửi công khai** vì chứa khoá API và khoá giải mã mật khẩu website.

### 9.2. Cập nhật lên phiên bản mới (không mất dữ liệu)
1. Bấm **Dừng ứng dụng** và đóng cửa sổ WordPress Agent.
2. Tải file `WordPressAgent-Setup-<phiên-bản-mới>.exe` mới nhất và chạy **Next → Install → Finish** đè lên thư mục cài đặt cũ.
3. Bộ cài **tự động giữ nguyên** file `.env`, toàn bộ bài viết & danh sách website trong `data\wordpress_agent.db`, thư mục ảnh và các bản sao lưu.

### 9.3. Chuyển ứng dụng sang máy tính Windows khác
1. Trên máy cũ: bấm **Sao lưu** để lấy file backup mới nhất (hoặc mở **Start Menu → WordPress Agent → Open App Folder** rồi chép file `.env` và thư mục `data\`).
2. Trên máy mới: cài `WordPressAgent-Setup.exe` như bình thường, mở **Open App Folder**, dán đè file `.env` và thư mục `data\` sang → mở lại ứng dụng là có nguyên vẹn toàn bộ website, mật khẩu, bài viết và mẫu prompt.

---

## 10. Xử lý sự cố thường gặp (FAQ)

| Hiện tượng | Nguyên nhân & Cách xử lý |
|---|---|
| Windows hiện màn hình xanh *"Windows protected your PC"* | Bộ cài nội bộ chưa mua chứng chỉ ký số. Bấm **`More info`** → **`Run anyway`** (chỉ hỏi 1 lần khi cài). |
| Lần đầu mở ứng dụng chờ 15–30 giây mới mở web | Bình thường do Windows Defender quét tệp mới lần đầu. Từ lần mở thứ 2 trở đi chỉ mất vài giây. |
| Báo thiếu `GEMINI_API_KEY` khi tạo bài | Bấm nút **`Khoá API…`** trên cửa sổ khởi động → dán khoá Gemini → bấm **`Khởi động lại`**. |
| Kiểm tra kết nối báo lỗi `401` dù Application Password đúng | Một số hosting chặn header `Authorization` hoặc bật plugin bảo mật (Wordfence / iThemes) chặn REST API. Nhờ kỹ thuật hosting mở header `Authorization` cho WordPress REST API. |
| Không sửa/xoá được bài cũ (báo lỗi `403` / `405`) | Tường lửa hosting (ModSecurity / Cloudflare) đang chặn phương thức `PUT` hoặc `DELETE`. Cần whitelist IP hoặc mở `PUT/DELETE` cho đường dẫn `/wp-json/`. |
| Đã bấm `Ghi đè giữ URL` nhưng mở web vẫn thấy ảnh cũ | Do cache trình duyệt hoặc CDN (Cloudflare / LiteSpeed). Nhấn **`Ctrl + F5`** trên trình duyệt hoặc xoá cache Cloudflare. |
| Báo lỗi *"Cổng 7860 đang được dùng"* | Ứng dụng đã mở sẵn ở cửa sổ khác → bấm **`Mở trình duyệt`**. Nếu do phần mềm khác chiếm cổng, mở **Start Menu → WordPress Agent → Open App Folder**, mở file `.env` bằng Notepad và đổi `PORT=7861`, rồi mở lại app. |
| Báo *"Chưa cài plugin WPA Media Replace"* trong Studio ảnh | Tải `wpa-media-replace.zip` ngay trong mục *Plugin giữ URL* ở Studio ảnh và cài vào WP Admin theo [Phần 4](#4-cài-plugin-giữ-nguyên-url-ảnh-wordpress-wpa-media-replace). |
| Báo lỗi không đọc được ảnh hoặc AI chạy chậm | Ảnh quá lớn (> 4000px) chạy `Phóng to 4x` trên CPU sẽ tốn vài chục giây. Với ảnh sản phẩm web thông thường, nên dùng **`Làm nét (giữ cỡ)`** hoặc **`Phóng to 2x`** (rất nhanh và đủ nét). |
| Cần hỗ trợ kỹ thuật | Bấm nút **`Nhật ký`** trên cửa sổ khởi động và gửi tệp `logs\app.log` (kèm `logs\launcher.log` nếu có) cùng ảnh chụp màn hình lỗi. **Lưu ý: tuyệt đối KHÔNG gửi file `.env`.** |

---

## Phụ lục — Dành cho quản trị dự án (tự động build bản cài mới)

Mỗi khi cập nhật mã nguồn, GitHub Actions (`.github/workflows/build-windows-installer.yml`) tự động chạy **441 unit/integration test trên Windows**, đóng gói **`WordPressAgent-Setup.exe`**, chạy **E2E kiểm thử cài đặt thực tế trên đường dẫn có dấu tiếng Việt** (`C:\Temp\Người Dùng Test\WordPress Agent`), rồi đăng lên mục Releases:

```bash
# 1. Cập nhật số phiên bản trong file VERSION (ví dụ 1.7.2) và commit
git tag v1.7.2
git push origin main --tags
```
*(Hoặc vào tab **Actions → Build Windows 1-Click Installer → Run workflow** để chạy build thủ công ngay trên trình duyệt).*

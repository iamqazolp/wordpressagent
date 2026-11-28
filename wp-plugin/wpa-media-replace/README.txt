=== WPA Media Replace ===
Contributors: wordpressagent
Tags: media, replace, rest-api, image, seo
Requires at least: 5.8
Tested up to: 6.7
Requires PHP: 7.4
Stable tag: 1.0.0
License: GPLv2 or later
License URI: https://www.gnu.org/licenses/gpl-2.0.html

Ghi de tep anh trong WordPress Media Library giu nguyen 100% URL goc qua REST API cho WordPress Agent Image Studio.

== Description ==

WPA Media Replace bo sung 3 REST API endpoint bao mat cho phep WordPress Agent nang cap do net, chinh kich thuoc va ghi de truc tiep anh cu ma khong lam hong lien ket anh hoac SEO:

* `GET /wp-json/wpa-media/v1/health` - Kiem tra trang thai plugin.
* `POST /wp-json/wpa-media/v1/replace/{id}` - Sao luu anh cu, ghi de dung duong dan tep goc, tao lai thumbnail va xoa cache.
* `POST /wp-json/wpa-media/v1/restore/{id}` - Khoi phuc anh goc tu thu muc `wp-content/uploads/wpa-backups/`.

Bao mat va an toan:

* Yeu cau xac thuc WordPress (Application Password) va kiem tra quyen `upload_files` + `edit_post`.
* Xac thuc MIME thuc te cua anh va yeu cau trung dinh dang voi tep goc de URL khong bao gio thay doi.
* Tu dong sao luu anh goc vao `wp-content/uploads/wpa-backups/` (duoc bao ve boi `.htaccess` va `index.php`).
* Tu dong xoa cache WP Rocket, LiteSpeed Cache, W3 Total Cache, WP Super Cache, SiteGround Optimizer va Nginx Helper.

== Installation ==

1. Tai tep `wpa-media-replace.zip` tu tab Image Studio trong WordPress Agent.
2. Vao WP Admin -> Plugins -> Add New -> Upload Plugin.
3. Chon tep `wpa-media-replace.zip`, bam Install Now va Activate.
4. Quay lai WordPress Agent -> Image Studio -> bam "Kiem tra plugin" de xac nhan ket noi.

== Changelog ==

= 1.0.0 =
* Phien ban dau tien: ho tro health check, ghi de anh giu nguyen URL, sao luu/khoi phuc va xoa cache.

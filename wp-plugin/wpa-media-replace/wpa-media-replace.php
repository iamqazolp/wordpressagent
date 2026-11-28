<?php
/**
 * Plugin Name: WPA Media Replace
 * Plugin URI:  https://github.com/wordpressagent/wpa-media-replace
 * Description: REST API endpoints cho WordPress Agent de ghi de file anh giu nguyen URL goc, tu dong sao luu, tao lai thumbnail va xoa cache.
 * Version:     1.0.0
 * Author:      WordPress Agent
 * Requires at least: 5.8
 * Requires PHP: 7.4
 * License:     GPLv2 or later
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPA_MEDIA_REPLACE_VERSION', '1.0.0' );
define( 'WPA_MEDIA_REPLACE_NAMESPACE', 'wpa-media/v1' );

/**
 * Dang ky cac REST API route cua WPA Media Replace.
 */
function wpa_media_replace_register_routes() {
	register_rest_route(
		WPA_MEDIA_REPLACE_NAMESPACE,
		'/health',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpa_media_replace_health',
			'permission_callback' => 'wpa_media_replace_permission_check',
		)
	);

	register_rest_route(
		WPA_MEDIA_REPLACE_NAMESPACE,
		'/replace/(?P<id>\d+)',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpa_media_replace_handle_replace',
			'permission_callback' => 'wpa_media_replace_attachment_permission_check',
			'args'                => array(
				'id' => array(
					'required'          => true,
					'validate_callback' => function ( $param ) {
						return is_numeric( $param ) && (int) $param > 0;
					},
				),
			),
		)
	);

	register_rest_route(
		WPA_MEDIA_REPLACE_NAMESPACE,
		'/restore/(?P<id>\d+)',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpa_media_replace_handle_restore',
			'permission_callback' => 'wpa_media_replace_attachment_permission_check',
			'args'                => array(
				'id' => array(
					'required'          => true,
					'validate_callback' => function ( $param ) {
						return is_numeric( $param ) && (int) $param > 0;
					},
				),
			),
		)
	);
}
add_action( 'rest_api_init', 'wpa_media_replace_register_routes' );

/**
 * Kiem tra quyen tai len tap tin.
 *
 * @return bool|WP_Error
 */
function wpa_media_replace_permission_check() {
	if ( ! current_user_can( 'upload_files' ) ) {
		return new WP_Error(
			'wpa_forbidden',
			'Tai khoan khong co quyen upload_files.',
			array( 'status' => 403 )
		);
	}
	return true;
}

/**
 * Kiem tra quyen tai len va chinh sua attachment cu the.
 *
 * @param WP_REST_Request $request Request hien tai.
 * @return bool|WP_Error
 */
function wpa_media_replace_attachment_permission_check( WP_REST_Request $request ) {
	$base_check = wpa_media_replace_permission_check();
	if ( is_wp_error( $base_check ) ) {
		return $base_check;
	}

	$attachment_id = (int) $request['id'];
	if ( $attachment_id > 0 && get_post( $attachment_id ) && ! current_user_can( 'edit_post', $attachment_id ) ) {
		return new WP_Error(
			'wpa_forbidden_attachment',
			'Tai khoan khong co quyen chinh sua tep media nay.',
			array( 'status' => 403 )
		);
	}
	return true;
}

/**
 * Tra ve duong dan thu muc sao luu an toan trong wp-content/uploads/wpa-backups/.
 *
 * @return string|WP_Error
 */
function wpa_media_replace_get_backup_dir() {
	$uploads = wp_upload_dir();
	if ( ! empty( $uploads['error'] ) ) {
		return new WP_Error( 'wpa_uploads_error', $uploads['error'], array( 'status' => 500 ) );
	}

	$backup_dir = trailingslashit( $uploads['basedir'] ) . 'wpa-backups';
	if ( ! is_dir( $backup_dir ) ) {
		if ( ! wp_mkdir_p( $backup_dir ) ) {
			return new WP_Error(
				'wpa_backup_dir_failed',
				'Khong tao duoc thu muc sao luu wpa-backups.',
				array( 'status' => 500 )
			);
		}
	}

	$htaccess = trailingslashit( $backup_dir ) . '.htaccess';
	if ( ! file_exists( $htaccess ) ) {
		@file_put_contents( $htaccess, "Order deny,allow\nDeny from all\n" );
	}
	$index_php = trailingslashit( $backup_dir ) . 'index.php';
	if ( ! file_exists( $index_php ) ) {
		@file_put_contents( $index_php, "<?php\n// Silence is golden.\n" );
	}

	return $backup_dir;
}

/**
 * Anh xa duoi file anh duoc ho tro sang MIME hop le.
 *
 * @param string $ext Duoi file (chu thuong, khong co dau cham).
 * @return string|null
 */
function wpa_media_replace_expected_mime_for_ext( $ext ) {
	$map = array(
		'jpg'  => 'image/jpeg',
		'jpeg' => 'image/jpeg',
		'png'  => 'image/png',
		'webp' => 'image/webp',
		'gif'  => 'image/gif',
	);
	$key = strtolower( trim( (string) $ext ) );
	return isset( $map[ $key ] ) ? $map[ $key ] : null;
}

/**
 * Endpoint GET /wp-json/wpa-media/v1/health
 *
 * @return WP_REST_Response
 */
function wpa_media_replace_health() {
	$backup_dir = wpa_media_replace_get_backup_dir();
	$writable   = ! is_wp_error( $backup_dir ) && is_writable( $backup_dir );

	return rest_ensure_response(
		array(
			'ok'                  => true,
			'plugin'              => 'wpa-media-replace',
			'version'             => WPA_MEDIA_REPLACE_VERSION,
			'backup_dir_writable' => $writable,
			'message'             => 'San sang',
		)
	);
}

/**
 * Xoa cac anh thumbnail cu cua attachment truoc khi tao lai metadata.
 *
 * @param int    $attachment_id ID attachment.
 * @param string $target_path   Duong dan file chinh.
 */
function wpa_media_replace_cleanup_old_sizes( $attachment_id, $target_path ) {
	$old_meta = wp_get_attachment_metadata( $attachment_id );
	if ( ! is_array( $old_meta ) || empty( $old_meta['sizes'] ) || ! is_array( $old_meta['sizes'] ) ) {
		return;
	}
	$dir = trailingslashit( dirname( $target_path ) );
	foreach ( $old_meta['sizes'] as $size_data ) {
		if ( empty( $size_data['file'] ) ) {
			continue;
		}
		$thumb_path = $dir . wp_basename( $size_data['file'] );
		if ( $thumb_path !== $target_path && file_exists( $thumb_path ) && is_file( $thumb_path ) ) {
			@unlink( $thumb_path );
		}
	}
}

/**
 * Tao lai metadata va thumbnail cho attachment ma KHONG kich hoat big_image_size_threshold (-scaled).
 *
 * @param int    $attachment_id ID attachment.
 * @param string $target_path   Duong dan file chinh.
 * @return array
 */
function wpa_media_replace_regenerate_metadata( $attachment_id, $target_path ) {
	if ( ! function_exists( 'wp_generate_attachment_metadata' ) ) {
		require_once ABSPATH . 'wp-admin/includes/image.php';
	}

	wpa_media_replace_cleanup_old_sizes( $attachment_id, $target_path );

	add_filter( 'big_image_size_threshold', '__return_false', 999 );
	try {
		$new_meta = wp_generate_attachment_metadata( $attachment_id, $target_path );
	} finally {
		remove_filter( 'big_image_size_threshold', '__return_false', 999 );
	}

	if ( is_array( $new_meta ) && ! is_wp_error( $new_meta ) ) {
		wp_update_attachment_metadata( $attachment_id, $new_meta );
	} else {
		$new_meta = wp_get_attachment_metadata( $attachment_id );
	}

	wp_update_post(
		array(
			'ID'                => $attachment_id,
			'post_modified'     => current_time( 'mysql' ),
			'post_modified_gmt' => current_time( 'mysql', 1 ),
		)
	);
	clean_attachment_cache( $attachment_id );

	return is_array( $new_meta ) ? $new_meta : array();
}

/**
 * Xoa cache cac plugin pho bien sau khi thay the/khoi phuc anh.
 *
 * @param int $attachment_id ID attachment.
 * @return array Danh sach cache da duoc xoa.
 */
function wpa_media_replace_purge_caches( $attachment_id ) {
	$purged = array();

	// WP Rocket
	if ( function_exists( 'rocket_clean_domain' ) ) {
		rocket_clean_domain();
		$purged[] = 'wp-rocket';
	} elseif ( function_exists( 'rocket_clean_post' ) ) {
		rocket_clean_post( $attachment_id );
		$purged[] = 'wp-rocket';
	}

	// LiteSpeed Cache
	if ( defined( 'LSCWP_V' ) || has_action( 'litespeed_purge_all' ) ) {
		do_action( 'litespeed_purge_all' );
		$purged[] = 'litespeed';
	}

	// W3 Total Cache
	if ( function_exists( 'w3tc_flush_all' ) ) {
		w3tc_flush_all();
		$purged[] = 'w3tc';
	}

	// WP Super Cache
	if ( function_exists( 'wp_cache_clear_cache' ) ) {
		wp_cache_clear_cache();
		$purged[] = 'wp-super-cache';
	}

	// SiteGround Optimizer
	if ( function_exists( 'sg_cachepress_purge_cache' ) ) {
		sg_cachepress_purge_cache();
		$purged[] = 'sg-optimizer';
	}

	// Nginx Helper
	if ( has_action( 'rt_nginx_helper_purge_all' ) ) {
		do_action( 'rt_nginx_helper_purge_all' );
		$purged[] = 'nginx-helper';
	}

	return $purged;
}

/**
 * Ghi de tep mot cach an toan (copy vao tep tam cung thu muc roi rename).
 *
 * @param string $source_path Tep nguon.
 * @param string $target_path Tep dich.
 * @return true|WP_Error
 */
function wpa_media_replace_atomic_overwrite( $source_path, $target_path ) {
	$dir      = dirname( $target_path );
	$tmp_dest = trailingslashit( $dir ) . '.wpa_tmp_' . wp_generate_password( 12, false ) . '_' . wp_basename( $target_path );

	if ( ! @copy( $source_path, $tmp_dest ) ) {
		return new WP_Error( 'wpa_write_failed', 'Khong ghi duoc tep anh moi vao thu muc uploads.', array( 'status' => 500 ) );
	}

	$stat = @stat( $dir );
	if ( is_array( $stat ) && isset( $stat['mode'] ) ) {
		$perms = $stat['mode'] & 0000666;
		@chmod( $tmp_dest, $perms );
	}

	if ( ! @rename( $tmp_dest, $target_path ) ) {
		@unlink( $tmp_dest );
		return new WP_Error( 'wpa_rename_failed', 'Khong the thay the tep anh goc tren o dia.', array( 'status' => 500 ) );
	}

	return true;
}

/**
 * Endpoint POST /wp-json/wpa-media/v1/replace/{id}
 *
 * @param WP_REST_Request $request Request hien tai.
 * @return WP_REST_Response|WP_Error
 */
function wpa_media_replace_handle_replace( WP_REST_Request $request ) {
	$attachment_id = (int) $request['id'];
	$post          = get_post( $attachment_id );

	if ( ! $post || 'attachment' !== $post->post_type ) {
		return new WP_Error( 'wpa_not_found', 'Khong tim thay tep media tuong ung.', array( 'status' => 404 ) );
	}

	$target_path = get_attached_file( $attachment_id );
	if ( ! $target_path || ! file_exists( $target_path ) ) {
		return new WP_Error( 'wpa_file_missing', 'Tep anh goc khong ton tai tren may chu.', array( 'status' => 404 ) );
	}

	$files = $request->get_file_params();
	if ( empty( $files['file'] ) || ! is_array( $files['file'] ) ) {
		return new WP_Error( 'wpa_no_file', 'Thieu tep anh tai len (truong file).', array( 'status' => 400 ) );
	}

	$uploaded = $files['file'];
	if ( ! isset( $uploaded['error'] ) || UPLOAD_ERR_OK !== (int) $uploaded['error'] ) {
		return new WP_Error( 'wpa_upload_error', 'Loi tai tep anh len may chu.', array( 'status' => 400 ) );
	}

	$tmp_name = isset( $uploaded['tmp_name'] ) ? (string) $uploaded['tmp_name'] : '';
	if ( '' === $tmp_name || ! file_exists( $tmp_name ) || ! is_readable( $tmp_name ) ) {
		return new WP_Error( 'wpa_tmp_missing', 'Khong doc duoc tep tam da tai len.', array( 'status' => 400 ) );
	}

	$orig_ext      = strtolower( pathinfo( $target_path, PATHINFO_EXTENSION ) );
	$expected_mime = wpa_media_replace_expected_mime_for_ext( $orig_ext );
	if ( ! $expected_mime ) {
		return new WP_Error(
			'wpa_unsupported_original',
			'Dinh dang anh goc khong duoc ho tro ghi de.',
			array( 'status' => 400 )
		);
	}

	$uploaded_name = ! empty( $uploaded['name'] ) ? sanitize_file_name( $uploaded['name'] ) : wp_basename( $target_path );
	$uploaded_ext  = strtolower( pathinfo( $uploaded_name, PATHINFO_EXTENSION ) );
	$uploaded_expected_mime = wpa_media_replace_expected_mime_for_ext( $uploaded_ext );
	if ( $uploaded_expected_mime !== $expected_mime ) {
		return new WP_Error(
			'wpa_format_mismatch',
			sprintf( 'Dinh dang anh tai len (.%s) khong khop anh goc (.%s). Hay giu nguyen dinh dang goc de bao toan URL.', $uploaded_ext, $orig_ext ),
			array( 'status' => 400 )
		);
	}

	$checked = wp_check_filetype_and_ext( $tmp_name, $uploaded_name );
	$img_info = @getimagesize( $tmp_name );
	$detected_mime = ! empty( $checked['type'] ) ? $checked['type'] : ( is_array( $img_info ) && ! empty( $img_info['mime'] ) ? $img_info['mime'] : '' );

	if ( ! $img_info || $detected_mime !== $expected_mime ) {
		return new WP_Error(
			'wpa_invalid_image',
			sprintf( 'Tep tai len khong phai anh %s hop le.', strtoupper( $orig_ext ) ),
			array( 'status' => 400 )
		);
	}

	// Sao luu anh goc vao wp-content/uploads/wpa-backups/
	$backup_dir = wpa_media_replace_get_backup_dir();
	if ( is_wp_error( $backup_dir ) ) {
		return $backup_dir;
	}

	$backup_file = trailingslashit( $backup_dir ) . sprintf( 'attachment-%d.%s', $attachment_id, $orig_ext );
	if ( ! @copy( $target_path, $backup_file ) ) {
		return new WP_Error( 'wpa_backup_failed', 'Khong the tao ban sao luu truoc khi ghi de.', array( 'status' => 500 ) );
	}

	// Ghi nhan URL goc truoc khi ghi de de xac minh URL khong doi
	$url_before = wp_get_attachment_url( $attachment_id );

	// Ghi de tep chinh (URL khong bao gio thay doi)
	$overwrite = wpa_media_replace_atomic_overwrite( $tmp_name, $target_path );
	if ( is_wp_error( $overwrite ) ) {
		return $overwrite;
	}

	$new_meta  = wpa_media_replace_regenerate_metadata( $attachment_id, $target_path );
	$purged    = wpa_media_replace_purge_caches( $attachment_id );
	$url_after = wp_get_attachment_url( $attachment_id );

	$width     = isset( $new_meta['width'] ) ? (int) $new_meta['width'] : (int) $img_info[0];
	$height    = isset( $new_meta['height'] ) ? (int) $new_meta['height'] : (int) $img_info[1];
	$file_size = file_exists( $target_path ) ? (int) filesize( $target_path ) : 0;

	return rest_ensure_response(
		array(
			'ok'               => true,
			'id'               => $attachment_id,
			'url'              => $url_after,
			'url_preserved'    => ( $url_before === $url_after ),
			'width'            => $width,
			'height'           => $height,
			'file_size'        => $file_size,
			'mime_type'        => $expected_mime,
			'backup_available' => file_exists( $backup_file ),
			'caches_purged'    => $purged,
			'message'          => 'Da ghi de anh va giu nguyen URL goc.',
		)
	);
}

/**
 * Endpoint POST /wp-json/wpa-media/v1/restore/{id}
 *
 * @param WP_REST_Request $request Request hien tai.
 * @return WP_REST_Response|WP_Error
 */
function wpa_media_replace_handle_restore( WP_REST_Request $request ) {
	$attachment_id = (int) $request['id'];
	$post          = get_post( $attachment_id );

	if ( ! $post || 'attachment' !== $post->post_type ) {
		return new WP_Error( 'wpa_not_found', 'Khong tim thay tep media tuong ung.', array( 'status' => 404 ) );
	}

	$target_path = get_attached_file( $attachment_id );
	if ( ! $target_path ) {
		return new WP_Error( 'wpa_file_missing', 'Khong xac dinh duoc duong dan tep goc.', array( 'status' => 404 ) );
	}

	$backup_dir = wpa_media_replace_get_backup_dir();
	if ( is_wp_error( $backup_dir ) ) {
		return $backup_dir;
	}

	$orig_ext    = strtolower( pathinfo( $target_path, PATHINFO_EXTENSION ) );
	$backup_file = trailingslashit( $backup_dir ) . sprintf( 'attachment-%d.%s', $attachment_id, $orig_ext );
	if ( ! file_exists( $backup_file ) ) {
		return new WP_Error(
			'wpa_no_backup',
			'Khong tim thay ban sao luu cho anh nay.',
			array( 'status' => 404 )
		);
	}

	$overwrite = wpa_media_replace_atomic_overwrite( $backup_file, $target_path );
	if ( is_wp_error( $overwrite ) ) {
		return $overwrite;
	}

	$new_meta  = wpa_media_replace_regenerate_metadata( $attachment_id, $target_path );
	$purged    = wpa_media_replace_purge_caches( $attachment_id );
	$file_size = file_exists( $target_path ) ? (int) filesize( $target_path ) : 0;

	return rest_ensure_response(
		array(
			'ok'            => true,
			'id'            => $attachment_id,
			'url'           => wp_get_attachment_url( $attachment_id ),
			'width'         => isset( $new_meta['width'] ) ? (int) $new_meta['width'] : 0,
			'height'        => isset( $new_meta['height'] ) ? (int) $new_meta['height'] : 0,
			'file_size'     => $file_size,
			'caches_purged' => $purged,
			'message'       => 'Da khoi phuc anh goc thanh cong.',
		)
	);
}
